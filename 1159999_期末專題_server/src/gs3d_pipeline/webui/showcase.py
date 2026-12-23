"""新網站的展示內容（M10e，PLAN.md 第 5.27 節 J）：實拍與模型的比較、製作過程、累計數字。

- shots()：一個場景可以比較的視角。來源是訓練時沒有用到的測試視角（gsplat/renders/val_step*.png，左實拍、右模型）。
- shot_jpeg()：其中一張的實拍或模型，依相機姿態轉正並裁成 4:3；兩邊用同一個轉換，不調整亮度與顏色。
- story_view()：從錄影到 3D 的每一步：實際的圖、數字與耗時。
- totals()：所有場景的累計數字。
- 全部只讀檔案；轉好的影像只留在記憶體（lru_cache），不寫入工作區。

程式來源：
  ① NumPy；OpenCV（imencode、getRotationMatrix2D、warpAffine）；Python 標準函式庫 functools、struct
     - [引用] images.bin 的欄位順序：COLMAP 文件「Output Format / Binary File Format」
     - [引用] 測試影像的編號：gsplat simple_trainer.py 的 Dataset（每 test_every 張取 1 張）與 Runner.eval（檔名）
  ② 本專題既有模組：core/images（imread）、webui/overview（result_chain、results_view、scene_titles）
  ③ 自行撰寫（M10e，2026-12-22）；M11c（2026-12-23）：pair_shots（兩個版本的同一張測試照片）
"""

from __future__ import annotations

import math
import re
import struct
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.core.images import imread
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import overview as OV
from gs3d_pipeline.webui.readers import NotFound, read_json_safe

SHOTS_MAX = 12
OUT_W, OUT_H = 1200, 900
JPEG_QUALITY = 86
# 上方向量在畫面上的長度 = sin（視線和鉛直線的夾角）：1 是平視，0 是正對天花板或地板（沒有明確的上方）。
# 俯視太多時，腳下那一點會在畫面裡，它下面的東西看起來是顛倒的；所以先用較平視的，張數不夠才依序放寬
UPRIGHT_LEVELS = (0.8, 0.7, 0.5, 0.35)
RENDER_RE = re.compile(r"^val_step(\d+)_(\d+)\.png$")   # [引用] gsplat simple_trainer.py Runner.eval 的檔名
ORDER_RE = re.compile(r"^\d{6}__")                       # core/holdout.py 的 holdout_name 加的序號
KINDS = {"photo": 0, "model": 1}
# 每一步要放的圖（檔名開頭，先寫的優先）；沒有列的步驟不放圖
STORY_IMAGES: dict[str, tuple[str, ...]] = {
    "ingest": ("contact_sheet",), "preprocess": ("timeline",), "sfm": ("camera_path",), "align": ("detect_sample",),
    "cleanup": ("cleanup_check",), "evaluate": ("floorplan", "measure_check"),
}


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


# ================================================================ 比較用的視角
@dataclass(frozen=True)
class Shot:
    png: str                                # 左半是實拍、右半是模型
    angle: float                            # 逆時針轉多少度會變正


def read_up_vectors(images_bin: Path) -> dict[str, tuple[float, float]]:
    """影像名稱 → 世界的上方（y 軸）在畫面上的方向（x 向右、y 向下）。只讀每張的姿態與名稱，略過二維點。"""
    out: dict[str, tuple[float, float]] = {}
    with open(images_bin, "rb") as f:
        (n,) = struct.unpack("<Q", f.read(8))
        for _ in range(n):
            _, qw, qx, qy, qz, *_ = struct.unpack("<I4d3dI", f.read(64))
            name = bytearray()
            while (c := f.read(1)) not in (b"\x00", b""):
                name += c
            (points,) = struct.unpack("<Q", f.read(8))
            f.seek(24 * points, 1)
            # R 的第 2 欄 = R @ [0, 1, 0]：aligned 模型的世界座標 y 朝上
            out[name.decode("utf-8")] = (2 * (qx * qy - qw * qz), 1 - 2 * (qx * qx + qz * qz))
    return out


def _test_names(names: Iterable[str], test_every: Any) -> list[str]:
    """第 i 個 = val_step*_{i:04d}.png 的影像名稱：gsplat 依檔名排序，每 test_every 張取 1 張。

    不能用 train 的 test_views.txt：錄影的整段留出會改名、改變順序，清單則依原本的檔名排序，兩者的第 i 張不同。
    """
    return sorted(names)[::test_every if isinstance(test_every, int) and test_every > 0 else 8]


def _time_key(name: str) -> str:
    """cam0__000045696.jpg、000033__cam0__000045696.jpg → 000045696.jpg：依拍攝時間，不是依相機。"""
    return name.split("__")[-1]


def train_dataset(paths: ProjectPaths, train: Path, align: Path) -> Path:
    """訓練實際讀的 dataset（stats 的 dataset_dir）；沒有紀錄或不在這個工作區時（匯入的原版 run）用 align 的。"""
    ref = _dict(read_json_safe(train / "stats.json")).get("dataset_dir")
    own = paths.workspace / str(ref) if ref else None
    return own if own is not None and (own / "sparse" / "0" / "images.bin").is_file() else align / "dataset"


@dataclass(frozen=True)
class View:
    """一張測試影像：name = 影像名稱、level = 平視的程度、size = 對照圖的檔案大小。"""

    name: str
    level: float
    size: int
    shot: Shot


def val_renders(train: Path, names: Iterable[str]) -> list[tuple[str, Path]]:
    """（測試影像的名稱, 對照圖），依編號；names 是 dataset 全部的影像。有多次評估時只用最後一次。"""
    pngs: dict[int, dict[int, Path]] = {}                        # 步數 → 編號 → 檔案
    for p in (train / "gsplat" / "renders").glob("val_step*.png"):
        if m := RENDER_RE.match(p.name):
            pngs.setdefault(int(m.group(1)), {})[int(m.group(2))] = p
    tests = _test_names(names, _dict(read_json_safe(train / "stats.json")).get("test_every"))
    last = pngs[max(pngs)] if pngs else {}
    return [(tests[i], p) for i, p in sorted(last.items()) if i < len(tests)]


def _views(train_dir: str, dataset_dir: str) -> tuple[View, ...]:
    model = Path(dataset_dir) / "sparse" / "0" / "images.bin"
    if not model.is_file() or not any((Path(train_dir) / "gsplat" / "renders").glob("val_step*.png")):
        return ()
    ups = read_up_vectors(model)
    out = []
    for name, p in val_renders(Path(train_dir), ups):
        ux, uy = ups[name]
        shot = Shot(str(p), math.degrees(math.atan2(ux, -uy)))
        out.append(View(name, math.hypot(ux, uy), p.stat().st_size, shot))
    return tuple(out)


def pick_views(views: Sequence[View]) -> list[View]:
    """依拍攝時間平均挑最多 SHOTS_MAX 張：先用較平視的，每一段時間取檔案最大（內容最多）的一張。"""
    found: list[View] = []
    for level in UPRIGHT_LEVELS:
        found = sorted((v for v in views if v.level >= level), key=lambda v: _time_key(v.name))
        if len(found) >= SHOTS_MAX:
            break
    groups = [g for g in np.array_split(np.arange(len(found)), min(SHOTS_MAX, max(len(found), 1))) if len(g)]
    return [max((found[int(k)] for k in g), key=lambda v: v.size) for g in groups]


@lru_cache(maxsize=32)
def _shots(train_dir: str, dataset_dir: str) -> tuple[Shot, ...]:
    return tuple(v.shot for v in pick_views(_views(train_dir, dataset_dir)))


def shots(paths: ProjectPaths, scene: str) -> tuple[Shot, ...]:
    """目前版本的比較視角；沒有訓練結果時為空。"""
    chain = OV.result_chain(paths, scene)
    if not chain.get("train") or not chain.get("align"):
        return ()
    train = step_dir(paths.runs_dir, "train", scene) / chain["train"][0]
    align = step_dir(paths.runs_dir, "align", scene) / chain["align"][0]
    return _shots(str(train), str(train_dataset(paths, train, align)))


@lru_cache(maxsize=16)
def _pairs(a: tuple[str, str], b: tuple[str, str]) -> tuple[tuple[Shot, Shot], ...]:
    first, second = ({ORDER_RE.sub("", v.name): v for v in _views(*side)} for side in (a, b))
    return tuple((v.shot, second[ORDER_RE.sub("", v.name)].shot)
                 for v in pick_views([v for k, v in first.items() if k in second]))


def pair_shots(paths: ProjectPaths, scene: str, a: Mapping[str, str], b: Mapping[str, str],
               ) -> tuple[tuple[Shot, Shot], ...]:
    """兩個版本都沒有拿來訓練的同一張照片（M11c）。a、b：versions.version_chain 的結果。

    依原始檔名配對：錄影的整段留出會在前面加序號，兩個版本的張數不同時序號也不同。
    """
    sides = []
    for c in (a, b):
        if not c.get("train") or not c.get("align"):
            return ()
        train = step_dir(paths.runs_dir, "train", scene) / c["train"]
        align = step_dir(paths.runs_dir, "align", scene) / c["align"].split(",")[0]
        sides.append((str(train), str(train_dataset(paths, train, align))))
    return _pairs(sides[0], sides[1])


def pair_jpeg(pairs: Sequence[tuple[Shot, Shot]], index: int, kind: str) -> bytes:
    """kind：photo（實拍）、a、b（兩個版本的模型畫面）。"""
    if kind not in ("photo", "a", "b") or not 0 <= index < len(pairs):
        raise NotFound("沒有這張影像")
    return _jpegs(pairs[index][kind == "b"])[kind != "photo"]


def upright(img: np.ndarray, angle: float) -> np.ndarray:
    """逆時針轉 angle 度，裁成轉正後放得下的最大 4:3 範圍，縮放到 OUT_W × OUT_H。"""
    import cv2

    h, w = img.shape[:2]
    c, s = abs(math.cos(math.radians(angle))), abs(math.sin(math.radians(angle)))
    unit = min(w / (4 * c + 3 * s), h / (4 * s + 3 * c))         # 4u × 3u 的直立方框剛好在轉動後的影像內
    # [引用] OpenCV getRotationMatrix2D：角度為正 = 逆時針（原點在左上角）
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, OUT_W / (4 * unit))
    m[0, 2] += OUT_W / 2 - w / 2
    m[1, 2] += OUT_H / 2 - h / 2
    out: np.ndarray = cv2.warpAffine(img, m, (OUT_W, OUT_H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out


@lru_cache(maxsize=160)
def _jpegs(shot: Shot) -> tuple[bytes, bytes]:
    """（實拍, 模型）；一次解碼、兩張一起做。"""
    import cv2

    img = imread(Path(shot.png))
    if img is None:
        raise NotFound(f"讀不到影像：{Path(shot.png).name}")
    half = img.shape[1] // 2
    out = []
    for part in (img[:, :half], img[:, half:2 * half]):
        ok, buf = cv2.imencode(".jpg", upright(part, shot.angle), [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if not ok:
            raise NotFound(f"影像轉換失敗：{Path(shot.png).name}")
        out.append(bytes(buf))
    return out[0], out[1]


def shot_jpeg(paths: ProjectPaths, scene: str, index: int, kind: str) -> bytes:
    found = shots(paths, scene)
    if kind not in KINDS or not 0 <= index < len(found):
        raise NotFound(f"場景 {scene} 沒有這張影像")
    return _jpegs(found[index])[KINDS[kind]]


# ================================================================ 製作過程
def _merged(paths: ProjectPaths, scene: str, step: str, names: Sequence[str]) -> list[dict[str, Any]]:
    return [_dict(read_json_safe(step_dir(paths.runs_dir, step, scene) / n / "stats.json")) for n in names]


def _wan(n: float) -> str:
    """123456 → 「12.3 萬」、30000 → 「3 萬」；一萬以下照寫，結尾留空格接單位（「120 張」、「3 萬張」）。"""
    if n < 1e4:
        return f"{n:,.0f} "
    return f"{n / 1e4:.{0 if n >= 1e6 else 1}f}".removesuffix(".0") + " 萬"


def step_facts(step: str, stats: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """一步的實際數字（最多三個）；沒有紀錄的不列。"""
    st = stats[0] if stats else {}
    out: list[dict[str, str]] = []

    def add(label: str, value: str | None) -> None:
        if value is not None:
            out.append({"label": label, "value": value})

    def count(label: str, key: str, unit: str) -> None:
        v = _num(st.get(key))
        add(label, None if v is None else f"{_wan(v)}{unit}")

    if step == "ingest":
        seconds = sum(_num(s.get("duration_s")) or 0 for s in stats)
        images = sum(_num(s.get("n_images")) or 0 for s in stats)
        add("錄影長度", f"{seconds / 60:.0f} 分鐘" if seconds else None)
        add("影像總數", f"{_wan(images)}張" if images else None)
    elif step == "preprocess":
        count("原本的影像", "n_frames", "張")
        kept = _num(st.get("n_images_kept")) or _num(st.get("n_kept"))
        add("挑選後", None if kept is None else f"{_wan(kept)}張")
    elif step == "sfm":
        n, total = _num(st.get("n_registered")), _num(st.get("n_input_images"))
        add("找到拍攝位置", None if n is None or not total else f"{n:,.0f} / {total:,.0f} 張")
        count("比對出的空間點", "n_points3D", "個")
    elif step == "align":
        count("看到標定板的影像", "n_images_with_board", "張")
        v = _num(st.get("square_err_pct"))
        add("尺寸誤差", None if v is None else "小於 0.01%" if v < 0.01 else f"{v:.2f}%")
    elif step == "train":
        count("練習次數", "max_steps_effective", "次")
        count("模型的點數", "num_gaussians", "個")
        v = _num(st.get("psnr"))
        add("畫面還原度", None if v is None else f"{v:.1f} dB")
    elif step == "cleanup":
        count("清除前", "n_input", "個點")
        count("清除後", "n_cleaned", "個點")
    elif step == "evaluate":
        room, obj = _dict(st.get("room")), _dict(st.get("object"))
        dims = [_num(room.get(k)) for k in ("length_m", "width_m", "height_m")]
        if all(d is not None for d in dims):
            add("房間大小", " × ".join(f"{d:.1f}" for d in dims if d is not None) + " 公尺")
        dims = [_num(obj.get(k)) for k in ("length_mm", "width_mm", "height_mm")]
        if all(d is not None for d in dims):
            add("最大的物品", " × ".join(f"{d / 10:.1f}" for d in dims if d is not None) + " 公分")
    elif step == "export":
        count("網頁模型的點數", "n_gaussians", "個")
        v = _num(st.get("splat_mb"))
        add("檔案大小", None if v is None else f"{v:.0f} MB")
    return out


def story_view(paths: ProjectPaths, scene: str) -> dict[str, Any]:
    """GET /api/next/story/<場景>：每一步的圖、數字與耗時。"""
    r, chain = OV.results_view(paths, scene), OV.result_chain(paths, scene)
    steps = []
    for s in r["steps"]:
        name = s["step"]
        images = [im for head in STORY_IMAGES.get(name, ()) for im in s["images"]
                  if Path(im["path"]).name.startswith(head)]
        steps.append({"step": name, "title": s["title"], "what": s["what"], "seconds": s["seconds"],
                      "image": images[0] if images else None,
                      "facts": step_facts(name, _merged(paths, scene, name, chain[name]))})
    return {"scene": scene, "title": r["title"], "total_s": r["total_s"], "steps": steps,
            "shots": len(shots(paths, scene))}


# ================================================================ 首頁
def scene_summary(paths: ProjectPaths, scene: str) -> dict[str, Any]:
    """一個場景的數字：錄影秒數、使用的影像、模型點數、計算時間。"""
    chain = OV.result_chain(paths, scene)
    stats = {s: _merged(paths, scene, s, names) for s, names in chain.items()}

    def first(step: str, key: str) -> float | None:
        return _num(stats[step][0].get(key)) if stats.get(step) else None

    seconds = [_num(_dict(read_json_safe(step_dir(paths.runs_dir, s, scene) / n / "timing.json")).get("total_s"))
               for s, names in chain.items() for n in names]
    return {"scene": scene, "shots": len(shots(paths, scene)),
            "recorded_s": sum(_num(s.get("duration_s")) or 0 for s in stats.get("ingest", [])),
            "images": first("sfm", "n_registered"), "compute_s": sum(s for s in seconds if s is not None),
            "points": first("export", "n_gaussians") or first("train", "num_gaussians"),
            "done": len([s for s in PIPELINE_ORDER if s in chain])}


def showcase_view(paths: ProjectPaths) -> dict[str, Any]:
    """GET /api/next/showcase：有訓練結果的場景與全部的累計數字。"""
    titles = OV.scene_titles(paths)
    scenes = [{**scene_summary(paths, s), "title": titles.get(s, s)} for s in OV.result_scenes(paths)]
    scenes = [s for s in scenes if s["points"]]
    return {"scenes": scenes, "totals": {
        "scenes": len(scenes), "recorded_s": sum(s["recorded_s"] for s in scenes),
        "images": sum(s["images"] or 0 for s in scenes), "points": sum(s["points"] or 0 for s in scenes),
        "compute_s": sum(s["compute_s"] for s in scenes)}}
