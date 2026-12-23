"""品質地圖（M11c，PLAN.md 第 5.31 節 D、O）：俯視的每一格有多清楚，為什麼。

    python -m gs3d_pipeline.webui.quality_map <場景> [--run <export run>]

- 每一格的數字：點的大小與密度、看得到它的照片數、距離、角度範圍、和實拍的差異、細節保留。
- compute() 只計算與列出驗證的數據，結果檔不含等級；map_view() 讀取時才分級，改界線不用重算。
- 等級依點的大小（使用者看過 room_001 的數據後同意，2026-12-23），代表模型畫得多細：不是和實物的誤差，
  也不是通過或未過的門檻。「和實拍的差異」的驗證沒有通過，不用來分級。物品場景不分級。
- MapRunner：網站按「開始計算」時，以另一個程序執行上面的指令，一次一個。
- 照片「看得到」一格 = COLMAP 在那張照片裡找到這一格的 3 個以上稀疏點；被擋住的不會找到，所以不用另外算遮擋。
- 「和實拍的差異」不比亮度：每張照片的曝光不同，訓練時另外校正，直接相減比的主要是曝光。
- 限制：稀疏點都在有紋理的地方；沒有紋理的地方（白牆）沒有誤差的數字。
- 只用 CPU（NumPy、OpenCV），不影響執行中的訓練。結果寫入 workspace/cache/quality/<場景>/<export run>.json。

程式來源：
  ① NumPy；OpenCV cv2.GaussianBlur、cv2.Sobel；Python 標準函式庫 subprocess
     - [引用] SSIM 的對比與結構項：Wang et al., "Image Quality Assessment: From Error Visibility to Structural
       Similarity", IEEE TIP 2004（C2 = (0.03 L)²、11×11、σ = 1.5 的高斯視窗）
     - [引用] 等級相關：Spearman (1904)，由等級的 Pearson 相關算出
  ② 本專題既有模組：core/gs_ply（read_ply）、core/colmap_model（逐張讀取）、core/images（imread）、
     webui/versions（version_chain、export_dir）、webui/showcase（train_dataset、val_renders）、
     webui/jobs（JobError）、webui/readers（tail_lines）
  ③ 自行撰寫（M11c，2026-12-23）
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.core.colmap_model import iter_images_bin, read_cameras_bin, read_points_xyz_bin
from gs3d_pipeline.core.gs_ply import read_ply
from gs3d_pipeline.core.images import imread
from gs3d_pipeline.runtime.errors import Gs3dError, InputError
from gs3d_pipeline.runtime.io import write_json_atomic
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui.jobs import JobError
from gs3d_pipeline.webui.readers import NotFound, read_json_safe, tail_lines
from gs3d_pipeline.webui.showcase import train_dataset, val_renders
from gs3d_pipeline.webui.versions import current_export, export_dir, version_chain

SCHEMA_VERSION = 1
CELL_M = {"room": 0.5, "object": 0.05}
RING_M = {"room": 1.0, "object": 0.1}
ROOM_TOP_M = 2.0                            # 教室只看地板以上這麼高：天花板會蓋掉地板與家具
FLOOR_BAND_M = 0.05                         # 距離表的「地板」：地板上下 5 公分（同第 5.31 節 A）
MIN_ALPHA = 0.5
MIN_POINTS = 3                              # 一張照片在這一格至少有這麼多稀疏點，才算看得到
MIN_SAMPLES = 20                            # 誤差至少要有這麼多個位置，才列出
NEEDED = ("export", "cleanup", "train", "align")
METRICS = (("size_mm", "點的大小"), ("density", "點的密度"), ("photos", "照片數"), ("distance_m", "拍攝距離"),
           ("span_deg", "角度範圍"), ("board_m", "離標定板的距離"))
# 等級與點的大小上限（mm，不含）；界線由使用者依 room_001 的數據同意（第 5.31 節 O），只用在空間場景
GRADES = (("fine", "細緻", 15.0), ("normal", "普通", 30.0), ("rough", "偏粗", 50.0), ("coarse", "粗糙", float("inf")))
UNKNOWN = "unknown"
MIN_CELL_POINTS = 20                        # 模型在一格裡少於這麼多點：資料不足
FEW_PHOTOS = 50                             # 偏粗、粗糙的格子，照片少於這個數量時建議補拍


# ================================================================ 基本運算
def group_median(cells: np.ndarray, values: np.ndarray, n: int) -> np.ndarray:
    """每一格的中位數（偶數個時取中間偏後的一個）；沒有資料時 NaN。"""
    order = np.lexsort((values, cells))
    count = np.bincount(cells, minlength=n)
    start = np.cumsum(count) - count
    out = np.full(n, np.nan)
    has = count > 0
    out[has] = values[order][start[has] + count[has] // 2]
    return out


def ranks(v: np.ndarray) -> np.ndarray:
    """等級；相同的值用平均等級。"""
    _, inverse, count = np.unique(v, return_inverse=True, return_counts=True)
    last = np.cumsum(count)
    out: np.ndarray = (last - (count - 1) / 2)[inverse]
    return out


def spearman(a: np.ndarray, b: np.ndarray) -> tuple[float | None, int]:
    """（等級相關, 個數）；少於 10 個，或其中一個全部相同時 None。"""
    ok = np.isfinite(a) & np.isfinite(b)
    n = int(ok.sum())
    if n < 10:
        return None, n
    ra, rb = ranks(a[ok]), ranks(b[ok])
    if ra.std() == 0 or rb.std() == 0:
        return None, n
    return float(np.corrcoef(ra, rb)[0, 1]), n


def angle_span(angles: np.ndarray) -> float:
    """水平方向涵蓋的角度（度）：360 − 最大的空隙。"""
    if len(angles) < 2:
        return 0.0
    a = np.sort(angles)
    gaps = np.diff(np.r_[a, a[0] + 2 * np.pi])
    return float(np.degrees(2 * np.pi - gaps.max()))


def difference_maps(photo: np.ndarray, model: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """（和實拍的差異, 細節保留），逐像素；輸入是灰階。

    差異 = 1 − SSIM 的對比與結構項：0 = 相同；細節保留 = 模型的梯度 ÷ 照片的梯度：1 = 一樣清楚。
    """
    import cv2

    def blur(x: np.ndarray) -> np.ndarray:
        # [引用] OpenCV cv2.GaussianBlur；視窗大小與 σ 依 Wang et al. 2004
        out: np.ndarray = cv2.GaussianBlur(x, (11, 11), 1.5)
        return out

    def gradient(x: np.ndarray) -> np.ndarray:
        gx, gy = cv2.Sobel(x, cv2.CV_32F, 1, 0), cv2.Sobel(x, cv2.CV_32F, 0, 1)
        return np.sqrt(blur(gx * gx + gy * gy))

    a, b = photo.astype(np.float32), model.astype(np.float32)
    ma, mb = blur(a), blur(b)
    va, vb, cov = blur(a * a) - ma * ma, blur(b * b) - mb * mb, blur(a * b) - ma * mb
    c2 = (0.03 * 255) ** 2
    diff = 1 - (2 * cov + c2) / (np.maximum(va, 0) + np.maximum(vb, 0) + c2)
    return diff, gradient(b) / np.maximum(gradient(a), 1.0)


# ================================================================ 格子
@dataclass(frozen=True)
class Grid:
    """俯視的格子；格線對齊標定板（座標原點）。"""

    cell: float
    i0: int                                 # z 方向第一格的編號（z = i0 × cell）
    j0: int
    nz: int
    nx: int
    y_min: float
    y_max: float

    def locate(self, xyz: np.ndarray) -> np.ndarray:
        """每一點所在的格子編號（列 × 欄數 + 欄）；在範圍或高度之外時 −1。"""
        j = np.floor(xyz[:, 0] / self.cell).astype(np.int64) - self.j0
        i = np.floor(xyz[:, 2] / self.cell).astype(np.int64) - self.i0
        ok = (i >= 0) & (i < self.nz) & (j >= 0) & (j < self.nx) & (xyz[:, 1] >= self.y_min) & (xyz[:, 1] <= self.y_max)
        return np.where(ok, i * self.nx + j, -1)

    def centers(self) -> np.ndarray:
        """每一格中心的 (x, z)。"""
        i, j = np.divmod(np.arange(self.nz * self.nx), self.nx)
        return np.c_[(j + self.j0 + 0.5) * self.cell, (i + self.i0 + 0.5) * self.cell]


def make_grid(xyz: np.ndarray, cell: float, y_min: float, y_max: float) -> Grid:
    """範圍 = 水平座標的 0.5–99.5 百分位：少數飄在外面的點不會讓地圖變得很大。"""
    inside = xyz[(xyz[:, 1] >= y_min) & (xyz[:, 1] <= y_max)]
    if len(inside) == 0:
        raise InputError("模型在要看的高度範圍內沒有任何點")
    lo, hi = np.percentile(inside[:, [0, 2]], [0.5, 99.5], axis=0)
    j0, i0 = (int(v) for v in np.floor(lo / cell))
    j1, i1 = (int(v) for v in np.floor(hi / cell))
    return Grid(cell, i0, j0, i1 - i0 + 1, j1 - j0 + 1, y_min, y_max)


# ================================================================ 照片
def photo_stats(grid: Grid, dataset: Path, train: Path, progress: Callable[[str], None]) -> dict[str, np.ndarray]:
    """每一格：看得到的訓練照片數、水平距離的中位數、角度範圍；測試照片的差異與細節保留（中位數）、位置的個數。"""
    import cv2

    sparse = dataset / "sparse" / "0"
    n = grid.nz * grid.nx
    ids, xyz = read_points_xyz_bin(sparse / "points3D.bin")
    where = np.full(int(ids.max()) + 1 if len(ids) else 1, -1, np.int64)       # 稀疏點的編號 → 格子
    where[ids] = grid.locate(xyz)
    widths = {k: c.width for k, c in read_cameras_bin(sparse / "cameras.bin").items()}

    centers: dict[str, np.ndarray] = {}
    seen: dict[str, np.ndarray] = {}                                           # 影像 → 看得到的格子
    marks: dict[str, tuple[np.ndarray, np.ndarray, int]] = {}                  # 影像 → 位置、格子、影像寬
    names: list[str] = []
    for im in iter_images_bin(sparse / "images.bin"):
        names.append(im.name)
        cells = np.where(im.point3D_ids < len(where), where[np.minimum(im.point3D_ids, len(where) - 1)], -1)
        ok = cells >= 0
        count = np.bincount(cells[ok], minlength=n)
        seen[im.name] = np.flatnonzero(count >= MIN_POINTS)
        centers[im.name] = im.center()
        marks[im.name] = im.xys[ok].astype(np.float32), cells[ok].astype(np.int32), widths[im.camera_id]
    renders = val_renders(train, names)
    tests = {name for name, _ in renders}
    progress(f"相機位置 {len(names)} 張，稀疏點 {len(ids)} 個，測試照片 {len(renders)} 張")

    pairs = [(seen[name], np.broadcast_to(centers[name][[0, 2]], (len(seen[name]), 2)))
             for name in names if name not in tests]
    cell = np.concatenate([c for c, _ in pairs]) if pairs else np.zeros(0, np.int64)
    delta = (np.concatenate([p for _, p in pairs]) if pairs else np.zeros((0, 2))) - grid.centers()[cell]
    photos = np.bincount(cell, minlength=n)
    distance = group_median(cell, np.hypot(delta[:, 0], delta[:, 1]), n)
    span = np.zeros(n)
    order = np.argsort(cell, kind="stable")
    angle = np.arctan2(delta[:, 1], delta[:, 0])[order]
    ends = np.cumsum(photos)
    for k in np.flatnonzero(photos):
        span[k] = angle_span(angle[ends[k] - photos[k]:ends[k]])

    at, diffs, details = [], [], []
    for k, (name, png) in enumerate(renders, 1):
        img = imread(png, cv2.IMREAD_GRAYSCALE)
        xys, cells, width = marks[name]
        if img is None or len(xys) == 0:
            continue
        half = img.shape[1] // 2                                               # 左半實拍、右半模型
        diff, detail = difference_maps(img[:, :half], img[:, half:2 * half])
        uv = np.floor(xys * (half / width)).astype(np.int64)                   # 用縮小的影像訓練時換算位置
        u, v = np.clip(uv[:, 0], 0, half - 1), np.clip(uv[:, 1], 0, img.shape[0] - 1)
        at.append(cells)
        diffs.append(diff[v, u])
        details.append(detail[v, u])
        if k % 25 == 0:
            progress(f"測試照片 {k} / {len(renders)}")
    where_at = np.concatenate(at).astype(np.int64) if at else np.zeros(0, np.int64)
    samples = np.bincount(where_at, minlength=n)
    few = samples < MIN_SAMPLES
    error = group_median(where_at, np.concatenate(diffs) if diffs else np.zeros(0), n)
    detail_kept = group_median(where_at, np.concatenate(details) if details else np.zeros(0), n)
    error[few] = detail_kept[few] = np.nan
    return {"photos": photos.astype(float), "distance_m": distance, "span_deg": span, "error": error,
            "detail": detail_kept, "samples": samples.astype(float)}


# ================================================================ 計算
def compute(paths: ProjectPaths, assets: Path, scene: str, run: str | None = None,
            progress: Callable[[str], None] = lambda text: None) -> dict[str, Any]:
    """一個版本的品質地圖；run 省略時用目前採用的版本。結果同時寫進快取。"""
    run = run or current_export(assets, scene)
    if not run:
        raise InputError(f"場景 {scene} 還沒有採用的版本，請用 --run 指定")
    cfg = read_json_safe(export_dir(paths, scene, run) / "site" / "assets" / f"{scene}.json")
    cfg = cfg if isinstance(cfg, dict) else {}
    chain = {s: v.split(",")[0] for s, v in version_chain(paths, scene, run).items()}
    missing = [s for s in NEEDED if s not in chain]
    if missing:
        raise InputError(f"版本 {run} 找不到這些步驟的紀錄：{'、'.join(missing)}")
    cleanup, train, align = (step_dir(paths.runs_dir, s, scene) / chain[s] for s in ("cleanup", "train", "align"))

    kind = "room" if cfg.get("type") == "room" and isinstance(cfg.get("room"), dict) else "object"
    floor = float(cfg["room"]["floor_y_m"]) if kind == "room" else 0.0
    g = read_ply(cleanup / "cleaned.ply")
    solid = g.alpha() > MIN_ALPHA
    xyz, size_mm = g.means[solid].astype(float), g.axis_lengths()[solid].max(axis=1) * 1000.0
    progress(f"模型 {len(g)} 個點，其中不透明的 {len(xyz)} 個")
    grid = make_grid(xyz, CELL_M[kind], floor - 2 * FLOOR_BAND_M if kind == "room" else -FLOOR_BAND_M,
                     floor + ROOM_TOP_M if kind == "room" else float("inf"))
    n = grid.nz * grid.nx
    at = grid.locate(xyz)
    ok = at >= 0
    count = np.bincount(at[ok], minlength=n)
    centers = grid.centers()
    cells: dict[str, np.ndarray] = {
        "points": count.astype(float), "size_mm": group_median(at[ok], size_mm[ok], n), "density": count / grid.cell**2,
        "board_m": np.hypot(centers[:, 0], centers[:, 1]), **photo_stats(grid, train_dataset(paths, train, align),
                                                                         train, progress)}
    used = np.flatnonzero((cells["points"] > 0) | (cells["photos"] > 0))
    out: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "scene": scene, "export_run": run, "type": kind,
        "runs": {s: chain[s] for s in NEEDED}, "created": datetime.now().isoformat(timespec="seconds"),
        "grid": {"cell_m": grid.cell, "origin_xz": [grid.j0 * grid.cell, grid.i0 * grid.cell], "nx": grid.nx,
                 "nz": grid.nz, "floor_y": floor},
        "rings": ring_table(xyz, size_mm, floor, kind, cells),
        "validation": validate(cells),
        "cells": [{"i": int(k // grid.nx), "j": int(k % grid.nx),
                   **{name: None if not np.isfinite(v[k]) else round(float(v[k]), 4) for name, v in cells.items()}}
                  for k in used]}
    write_json_atomic(cache_path(paths, scene, run), out)
    return out


def cache_path(paths: ProjectPaths, scene: str, run: str) -> Path:
    return paths.workspace / "cache" / "quality" / scene / f"{run}.json"


# ================================================================ 驗證
def _median(v: np.ndarray) -> float | None:
    v = v[np.isfinite(v)]
    return float(np.median(v)) if len(v) else None


def ring_table(xyz: np.ndarray, size_mm: np.ndarray, floor: float, kind: str,
               cells: Mapping[str, np.ndarray]) -> list[dict[str, Any]]:
    """依離標定板的距離：地板上的點數與大小（和第 5.31 節 A 對照），以及同一圈各格的中位數。"""
    step = RING_M[kind]
    on_floor = np.abs(xyz[:, 1] - floor) <= FLOOR_BAND_M
    ring = np.floor(np.hypot(xyz[on_floor, 0], xyz[on_floor, 2]) / step).astype(np.int64)
    cell_ring = np.floor(cells["board_m"] / step).astype(np.int64)
    busy = (cells["points"] > 0) | (cells["photos"] > 0)
    out = []
    for r in range(int(cell_ring[busy].max()) + 1 if busy.any() else 0):
        here = busy & (cell_ring == r)
        out.append({"from_m": round(r * step, 3), "to_m": round((r + 1) * step, 3), "cells": int(here.sum()),
                    "floor_points": int((ring == r).sum()), "floor_mm": _median(size_mm[on_floor][ring == r]),
                    **{k: _median(cells[k][here]) for k in ("photos", "distance_m", "span_deg", "error", "detail")}})
    return out


def validate(cells: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """每個數字和「差異」「細節保留」有沒有關係，以及依點的大小分四等份後的差異。只列數據，不下結論。"""
    links = []
    for key, title in METRICS:
        (e, n), (d, _) = spearman(cells[key], cells["error"]), spearman(cells[key], cells["detail"])
        links.append({"key": key, "title": title, "error": e, "detail": d, "n": n})
    size, error = cells["size_mm"], cells["error"]
    ok = np.isfinite(size) & np.isfinite(error)
    quarters = []
    if ok.sum() >= 8:
        for part in np.array_split(np.flatnonzero(ok)[np.argsort(size[ok], kind="stable")], 4):
            quarters.append({"cells": len(part), "size_from": float(size[part].min()),
                             "size_to": float(size[part].max()), "error": _median(error[part]),
                             "detail": _median(cells["detail"][part]), "photos": _median(cells["photos"][part])})
    return {"links": links, "quarters": quarters, "with_error": int(np.isfinite(error).sum())}


# ================================================================ 分級與網頁
def grade(points: float, size_mm: float | None) -> str:
    if size_mm is None or points < MIN_CELL_POINTS:
        return UNKNOWN
    return next(key for key, _, below in GRADES if size_mm < below)


def advice(level: str, photos: float) -> str | None:
    """shoot = 補拍、tune = 調整訓練設定或檢查錄影；不用處理時 None。"""
    if level not in ("rough", "coarse"):
        return None
    return "shoot" if photos < FEW_PHOTOS else "tune"


def read_map(paths: ProjectPaths, scene: str, run: str) -> dict[str, Any] | None:
    data = read_json_safe(cache_path(paths, scene, run))
    return data if isinstance(data, dict) and data.get("schema_version") == SCHEMA_VERSION else None


def map_view(paths: ProjectPaths, scene: str, run: str) -> dict[str, Any]:
    """GET /api/next/quality/<場景>/<run> 的 map：結果檔加上等級與建議；還沒算過時 {"ready": False}。"""
    data = read_map(paths, scene, run)
    if data is None:
        return {"ready": False}
    keep = ("i", "j", "points", "size_mm", "photos", "distance_m", "span_deg", "detail", "board_m")
    cells = [{k: c.get(k) for k in keep} for c in data["cells"]]
    out: dict[str, Any] = {"ready": True, "type": data["type"], "grid": data["grid"], "created": data["created"],
                           "cells": cells, "levels": None, "rings": None}
    if data["type"] != "room":
        for c in cells:                                    # 物品場景的尺度不同：只看相對的大小
            c["enough"] = c["size_mm"] is not None and c["points"] >= MIN_CELL_POINTS
        return out
    for c in cells:
        c["grade"] = grade(c["points"], c["size_mm"])
        c["advice"] = advice(c["grade"], c["photos"])
    keys = [*(k for k, _, _ in GRADES), UNKNOWN]
    edges = [0.0, *(below for _, _, below in GRADES)]
    out["levels"] = [{"key": k, "title": title, "from_mm": edges[i], "to_mm": None if below == float("inf") else below,
                      "cells": sum(c["grade"] == k for c in cells)} for i, (k, title, below) in enumerate(GRADES)]
    out["levels"].append({"key": UNKNOWN, "title": "資料不足", "from_mm": None, "to_mm": None,
                          "cells": sum(c["grade"] == UNKNOWN for c in cells)})
    step = RING_M["room"]
    n_rings = 1 + max((int(c["board_m"] // step) for c in cells), default=-1)
    out["rings"] = [{"from_m": r * step, "to_m": (r + 1) * step,
                     "cells": {k: sum(c["grade"] == k and c["board_m"] // step == r for c in cells) for k in keys}}
                    for r in range(n_rings)]
    out["few_photos"] = FEW_PHOTOS
    return out


def _launch(cmd: Sequence[str], log: Path, cwd: Path) -> subprocess.Popen[bytes]:
    with open(log, "wb") as f:
        return subprocess.Popen(list(cmd), stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, cwd=cwd)


class MapRunner:
    """在另一個程序計算，一次一個；輸出寫在結果檔旁邊的 .log。狀態只在記憶體裡：網站重開後要再按一次。"""

    def __init__(self, paths: ProjectPaths,
                 launcher: Callable[[Sequence[str], Path, Path], subprocess.Popen[bytes]] = _launch) -> None:
        self.paths = paths
        self.launcher = launcher
        self._lock = threading.Lock()
        self._now: tuple[str, str] | None = None
        self._proc: subprocess.Popen[bytes] | None = None

    def start(self, scene: str, run: str) -> None:
        """scene 由呼叫端檢查過；run 要是有網頁檔案的版本。"""
        export_dir(self.paths, scene, run)
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                if self._now == (scene, run):                  # 重複按
                    return
                raise JobError("正在計算另一張品質地圖，等它完成再開始")
            log = cache_path(self.paths, scene, run).with_suffix(".log")
            log.parent.mkdir(parents=True, exist_ok=True)
            cmd = [sys.executable, "-m", "gs3d_pipeline.webui.quality_map", scene, "--run", run,
                   "--root", str(self.paths.root), "--workspace", str(self.paths.workspace)]
            self._proc = self.launcher(cmd, log, self.paths.root)
            self._now = (scene, run)

    def state(self, scene: str, run: str) -> dict[str, Any] | None:
        """{state: running | failed, message: 輸出的最後一行}；沒有在算、已經算完時 None。"""
        with self._lock:
            if self._now != (scene, run) or self._proc is None:
                return None
            code = self._proc.poll()
        if code == 0:
            return None
        lines = [x for x in tail_lines(cache_path(self.paths, scene, run).with_suffix(".log"), 5)[0] if x.strip()]
        return {"state": "running" if code is None else "failed", "message": lines[-1].strip() if lines else ""}


# ================================================================ 終端機
def _text(v: float | None, digits: int) -> str:
    return "—" if v is None else f"{v:.{digits}f}"


def report(out: Mapping[str, Any]) -> str:
    """驗證的數據（終端機用）。"""
    v = out["validation"]
    lines = [f"場景 {out['scene']}，版本 {out['export_run']}，每格 {out['grid']['cell_m']} m，"
             f"{len(out['cells'])} 格，其中 {v['with_error']} 格有和實拍的差異", "",
             "一、依離標定板的距離（地板 = 上下 5 公分）",
             "距離(m)\t格數\t地板點數\t地板點大小(mm)\t照片數\t拍攝距離(m)\t角度範圍\t差異\t細節保留"]
    lines += ["\t".join([f"{r['from_m']}–{r['to_m']}", str(r["cells"]), str(r["floor_points"]), _text(r["floor_mm"], 1),
                         _text(r["photos"], 0), _text(r["distance_m"], 2), _text(r["span_deg"], 0),
                         _text(r["error"], 3), _text(r["detail"], 2)]) for r in out["rings"]]
    lines += ["", "二、等級相關（−1 到 1；0 = 沒有關係。差異越大越糟、細節保留越小越糟）",
              "數字\t和差異\t和細節保留\t格數"]
    lines += [f"{x['title']}\t{_text(x['error'], 2)}\t{_text(x['detail'], 2)}\t{x['n']}" for x in v["links"]]
    lines += ["", "三、依點的大小分成四等份（小到大）", "點大小(mm)\t格數\t差異\t細節保留\t照片數"]
    lines += [f"{q['size_from']:.1f}–{q['size_to']:.1f}\t{q['cells']}\t{_text(q['error'], 3)}\t"
              f"{_text(q['detail'], 2)}\t{_text(q['photos'], 0)}" for q in v["quarters"]]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m gs3d_pipeline.webui.quality_map", description="品質地圖的計算與驗證")
    ap.add_argument("scene")
    ap.add_argument("--run", help="export run；省略時用目前採用的版本")
    ap.add_argument("--root", type=Path, help="專案根目錄（同 gs3d --root）")
    ap.add_argument("--workspace", type=Path, help="工作區（同 gs3d --workspace）")
    args = ap.parse_args(argv)
    try:
        from gs3d_pipeline.webui.app import web_dir_of

        paths = ProjectPaths.discover(args.root, args.workspace)
        out = compute(paths, web_dir_of(paths) / "assets", args.scene, args.run, lambda text: print(text, flush=True))
    except (Gs3dError, NotFound) as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return 1
    print("\n" + report(out))
    print(f"\n結果：{paths.ws_rel(cache_path(paths, args.scene, str(out['export_run'])))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
