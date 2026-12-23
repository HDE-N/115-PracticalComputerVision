"""新網站「用錄影建立場景」的後端（M11b，PLAN.md 第 5.31 節 N）：錄影清單、重建前的檢查、建立場景檔。

- recordings_view()：伺服器上的錄影依場景資料夾分組，附上檢查結果。
- check_recording()：一份錄影平均抽最多 SAMPLES 張，只用 CPU；在重建之前找出會浪費時間的問題。
  - 每一項的 state：ok 良好、warn 注意（可以繼續）、bad 不能用（重建一定會停止）、info 只列數字（沒有定過標準）。
  - 判斷沿用現有的檢查定義：params.yaml 的門檻、core/rig.py 的 rig_drift 與 moved_lenses；這裡不另外定標準。
  - 結果存 workspace/cache/intake/<場景>/<錄影>.json 與 .jpg；錄影的大小變了就不算數。
- Checker：在網站的背景執行緒依序檢查，一次一份。
- create_scene()：由範本建立場景檔。場景名稱和錄影記錄的不同時，在 incoming/<新名稱>/ 建立硬連結，
  只有 session.json 是新的（ingest 要求它的 scene 和場景相同）；原本的錄影不動。

程式來源：
  ① OpenCV（opencv-python 4.11）cv2.imdecode、cv2.resize、cv2.solvePnP（失真係數順序 k1 k2 p1 p2 k3 k4 k5 k6）、
     cv2.Rodrigues；NumPy；Python 標準函式庫 concurrent.futures、threading、shutil
  ② 本專題既有模組：core/video（read_index）、core/capture（measure_gray）、core/quad（版面、縮圖轉正）、
     core/charuco（CharucoBoard）、core/rig（標定、鏡頭移位）、pipeline/datasets（local_sessions）、
     webui/scenes（find_calibration、new_scene）、webui/jobs（incoming_sessions）
  ③ 自行撰寫（M11b，2026-12-23）
"""

from __future__ import annotations

import logging
import math
import shutil
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.adapters.pi import SCENE_RE, dir_size, incoming_dir
from gs3d_pipeline.config.loader import list_scenes, load_config
from gs3d_pipeline.config.schema import ParamsConfig
from gs3d_pipeline.core.capture import SUMS_NAME, measure_gray, read_sums, sha256_file
from gs3d_pipeline.core.charuco import CharucoBoard
from gs3d_pipeline.core.colmap_model import Image, Model
from gs3d_pipeline.core.geometry import R_to_qvec
from gs3d_pipeline.core.quad import (
    QUAD_FILE,
    QuadLayout,
    crop,
    is_quad_session,
    parse_layout,
    quad_tiles,
    tile_thumbs,
)
from gs3d_pipeline.core.rig import (
    DRIFT_MIN_PAIRS,
    moved_lenses,
    rig_drift,
    select_rig_profile,
    session_calibration,
)
from gs3d_pipeline.core.video import read_index, seg_number
from gs3d_pipeline.pipeline.datasets import SUMMARY_NAME, local_sessions
from gs3d_pipeline.runtime.errors import Gs3dError
from gs3d_pipeline.runtime.io import link_or_copy, load_yaml, write_json_atomic, write_text_atomic
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui import overview as OV
from gs3d_pipeline.webui import scenes as SC
from gs3d_pipeline.webui.readers import read_json_safe

log = logging.getLogger("gs3d.webui")

SCHEMA_VERSION = 1
SAMPLES = 240                   # 每份錄影最多抽幾張
WORKERS = 6                     # 同時解碼幾張（CPU；訓練中也可以檢查）
SHEET_TIMES = 4                 # 縮圖的列數（平均分布的時間）
SHEET_CELL = 240                # 縮圖每格的邊長（px）
QUAD_MAX_PER_CAM = {"object": 500, "room": 1200}    # B0397：每顆鏡頭最多挑幾張（同 table_002、room_001）
FLOOR_MARGIN_M = 0.18           # 教室的裁切框底面比地板再低多少（同 room_001：地板 −0.52、底面 −0.70）
MAX_BOARD_HEIGHT_CM = 200
KINDS = {"object": "tabletop", "room": "room"}


class IntakeError(JB.JobError):
    """送出的內容不能用：網頁回 400，訊息直接給使用者看。"""


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


# ================================================================ 抽樣
@dataclass(frozen=True)
class Shot:
    """一張抽樣的影像：檔案中的一段。cam 為 None 時是 B0397 的 4 合 1。"""

    index: int
    t_s: float
    cam: int | None
    path: Path
    offset: int
    nbytes: int                 # -1 = 整個檔案（照片）

    def decode(self, gray: bool) -> np.ndarray | None:
        """無法解碼（例：空的檔案）時 None。"""
        import cv2

        with open(self.path, "rb") as f:
            f.seek(self.offset)
            data = f.read(self.nbytes)
        if not data:
            return None
        flag = cv2.IMREAD_GRAYSCALE if gray else cv2.IMREAD_COLOR
        return cv2.imdecode(np.frombuffer(data, np.uint8), flag)  # [引用] OpenCV：JPEG 解碼


def _evenly(items: Sequence[Any], n: int) -> list[Any]:
    if len(items) <= n:
        return list(items)
    return [items[int(i)] for i in np.unique(np.linspace(0, len(items) - 1, n).round())]


def _streams(quad: bool, cams: Sequence[int]) -> list[tuple[str, int | None]]:
    return [("quad", None)] if quad else [(f"cam{c}", c) for c in cams]


def _video_frames(d: Path, stream: str, cam: int | None) -> list[tuple[int, int | None, Path, int, int]]:
    """一個影像串流的所有影格（時間 ns, 相機, 檔案, 位移, 長度），依時間。"""
    out: list[tuple[int, int | None, Path, int, int]] = []
    for seg in (p for p in d.iterdir() if seg_number(p.name) is not None):
        mj, table = seg / f"{stream}.mjpeg", seg / f"{stream}.csv"
        if not mj.is_file() or not table.is_file():
            continue
        idx = read_index(table, mj.stat().st_size)
        out += [(int(t), cam, mj, int(o), int(n)) for t, o, n in zip(idx.t_ns, idx.offset, idx.nbytes, strict=True)]
    return sorted(out, key=lambda x: x[0])


def sample_shots(d: Path, session: Mapping[str, Any], cams: Sequence[int], n: int = SAMPLES) -> list[Shot]:
    """平均分布的抽樣。錄影的 t_s 從第一張算起；照片的 t_s 是第幾組。"""
    quad = is_quad_session(session)
    streams = _streams(quad, cams)
    each = max(1, n // len(streams))
    rows: list[tuple[float, int | None, Path, int, int]] = []
    if session.get("mode") == "video":
        frames = [_video_frames(d, s, c) for s, c in streams]
        t0 = min((f[0][0] for f in frames if f), default=0)
        rows = [((t - t0) / 1e9, c, p, o, nb) for f in frames for t, c, p, o, nb in _evenly(f, each)]
    else:
        groups = sorted(p for p in d.iterdir() if p.is_dir() and p.name.startswith("group_"))
        for name, cam in streams:
            files = [(float(i), g / (QUAD_FILE if quad else f"{name}.jpg")) for i, g in enumerate(groups)]
            rows += [(t, cam, p, 0, -1) for t, p in _evenly([x for x in files if x[1].is_file()], each)]
    return [Shot(i, *r) for i, r in enumerate(rows)]


# ================================================================ 量測
def _measure(shot: Shot, layout: QuadLayout | None, board: CharucoBoard, thumb_w: int) -> list[dict[str, Any]]:
    """一張影像 → 每顆鏡頭一列：清晰度、亮度、看到的標定板角點；無法解碼時 []。"""
    gray = shot.decode(gray=True)
    if gray is None:
        return []
    tiles: dict[int | None, np.ndarray] = {}
    if layout is None:
        tiles[shot.cam] = gray
    else:
        tiles.update({c: np.ascontiguousarray(crop(gray, r)) for c, r in layout.rects.items()})
    out = []
    for cam, img in tiles.items():
        m = measure_gray(img, thumb_w)
        corners, ids = board.detect(img)
        out.append({"shot": shot.index, "t_s": shot.t_s, "cam": cam, "lap_var": m["lap_var"], "mean": m["mean"],
                    "sat_ratio": m["sat_ratio"], "corners": corners, "ids": ids})
    return out


def lens_drift(rows: Sequence[Mapping[str, Any]], prof: Mapping[str, Any], cams: Sequence[int], board: CharucoBoard,
               min_corners: int) -> list[dict[str, Any]]:
    """同一張 4 合 1 裡，cam0 和另一顆都看到標定板時，兩顆的角度和標定差多少（判斷同 sfm 的「鏡頭移位」）。"""
    import cv2

    images: dict[int, Image] = {}
    pairs: dict[str, dict[int, str]] = {}
    for r in rows:
        points = board.obj_all[r["ids"]]
        if len(points) < min_corners or np.linalg.matrix_rank(points - points.mean(axis=0)) < 2:
            continue                                         # 角點太少，或全部在一直線上：算不出姿態
        # FULL_OPENCV：fx fy cx cy k1 k2 p1 p2 k3 k4 k5 k6
        p = np.asarray(prof["cameras"][r["cam"]]["params"], np.float64)
        K = np.array([[p[0], 0, p[2]], [0, p[1], p[3]], [0, 0, 1.0]])
        # [引用] OpenCV cv2.solvePnP：由板子角點的實際位置與像素位置求相機姿態
        ok, rvec, tvec = cv2.solvePnP(points, np.asarray(r["corners"], np.float64), K, p[4:12])
        if not ok:
            continue
        name = f"{r['shot']}/cam{r['cam']}"
        i = len(images) + 1
        images[i] = Image(i, R_to_qvec(cv2.Rodrigues(rvec)[0]), tvec.reshape(3), int(r["cam"]), name)
        pairs.setdefault(str(r["shot"]), {})[int(r["cam"])] = name
    return rig_drift(Model({}, images, {}), prof, cams, pairs, {})


# ================================================================ 每一項的說明
def _item(key: str, title: str, state: str, value: str, advice: str = "") -> dict[str, str]:
    return {"key": key, "title": title, "state": state, "value": value, "advice": advice}


def _recording_item(session: Mapping[str, Any], summary: Mapping[str, Any], P: ParamsConfig) -> dict[str, str]:
    cams = [_dict(c) for c in _dict(summary.get("cameras")).values()]
    drop = max((float(c.get("drop_ratio") or 0) for c in cams), default=0.0)
    notes = [str(w) for w in summary.get("warnings") or []]
    problems, advice = [], []
    if not summary:
        problems.append("沒有正常結束的紀錄")
        advice.append("最後一段可能不完整。")
    if session.get("mode") == "video" and drop > P.ingest.video.max_drop_ratio:
        problems.append(f"掉了 {drop:.1%} 的畫面")
        advice.append("檢查相機的排線與供電。")
    if any("電壓" in w for w in notes):
        advice.append("樹莓派供電不足，請換電源。")
    if notes:
        problems.append(f"{len(notes)} 個警告，例：{notes[0]}")
    if problems:
        return _item("recording", "錄影", "warn", "；".join(problems), "".join(advice))
    return _item("recording", "錄影", "ok", "沒有掉畫面，也沒有警告" if cams else "沒有警告")


def _calibration_item(when: str | None, rig: Path | None, reason: str) -> dict[str, str]:
    title = "鏡頭標定"
    if when is None:
        return _item("calibration", title, "warn", "沒有記錄拍攝當時的標定",
                     "會用伺服器目前的標定；之後鏡頭移動過的話，結果會不準。")
    if rig is None:
        return _item("calibration", title, "bad", f"伺服器上沒有 {when} 的標定",
                     f"請先把樹莓派的 rig.yaml 放進 configs/{SC.RIG_HISTORY}/。")
    if reason:
        return _item("calibration", title, "warn", "這份標定不能直接使用", reason)
    return _item("calibration", title, "ok", f"用 {when.replace('T', ' ')[:16]} 的標定")


def _board_item(rows: Sequence[Mapping[str, Any]], n_shots: int, P: ParamsConfig) -> dict[str, str]:
    seen = {r["shot"]: r["t_s"] for r in rows if len(r["ids"]) >= P.align.min_corners}
    end = max((r["t_s"] for r in rows), default=0.0) or 1.0
    part = [0, 0, 0]
    for t in seen.values():
        part[min(2, int(3 * t / end))] += 1
    value = f"抽樣 {n_shots} 張，{len(seen)} 張看得到（前段 {part[0]}、中段 {part[1]}、後段 {part[2]}）"
    if len(seen) < P.align.min_views:
        return _item("board", "標定板", "warn", value,
                     "看到標定板的畫面太少，可能無法換算成實際尺寸。請在板子旁慢慢繞一圈再錄一次。")
    return _item("board", "標定板", "ok", value,
                 "" if all(part) else "建議開頭、中間、結尾都拍到標定板，才能發現途中的變化。")


def _lens_item(drift: Sequence[Mapping[str, Any]], max_deg: float) -> dict[str, str]:
    title = "鏡頭有沒有移位"
    if not drift:
        return _item("lens", title, "info", "沒有兩顆鏡頭同時看到標定板，無法檢查")
    moved = moved_lenses(drift, max_deg)
    if moved:
        return _item("lens", title, "warn", "、".join(f"RX{r['cam']} 偏了 {r['offset_deg']:.1f}°" for r in moved),
                     f"超過 {max_deg:g}°，鏡頭可能鬆動。請鎖緊、重新標定；這份錄影仍可以重建。")
    top = max(drift, key=lambda r: float(r["offset_deg"]))
    value = f"和標定最多差 {top['offset_deg']:.1f}°（RX{top['cam']}，{top['n']} 組）"
    if any(r["n"] < DRIFT_MIN_PAIRS for r in drift):
        return _item("lens", title, "info", value, f"有鏡頭少於 {DRIFT_MIN_PAIRS} 組，數字只能參考。")
    return _item("lens", title, "ok", value)


def _light_items(rows: Sequence[Mapping[str, Any]], P: ParamsConfig) -> list[dict[str, str]]:
    """亮度、清晰度：只列數字。過暗、過曝、模糊的定義同 preprocess。"""
    Q = P.preprocess
    n = len(rows)
    dark = sum(r["mean"] < Q.dark_mean_min for r in rows) / n
    sat = sum(r["sat_ratio"] > Q.saturated_max_ratio for r in rows) / n
    blur = sum(r["lap_var"] < Q.blur_abs_min for r in rows) / n
    mean = float(np.mean([r["mean"] for r in rows]))
    return [_item("light", "亮度", "info", f"平均 {mean:.0f}（最亮 255）；太暗 {dark:.0%}、過曝 {sat:.0%}",
                  "太暗時，牆面和角落會比較模糊；多開燈會有幫助。" if dark > 0 else ""),
            _item("sharp", "清晰度", "info", f"模糊的畫面 {blur:.0%}",
                  "重建時會自動跳過模糊的畫面。" if blur > 0 else "")]


# ================================================================ 檢查一份錄影
def cache_path(paths: ProjectPaths, scene: str, session: str) -> Path:
    return paths.workspace / "cache" / "intake" / scene / f"{session}.json"


def _contact_sheet(shots: Sequence[Shot], layout: QuadLayout | None, dst: Path) -> bool:
    """幾個時間點的縮圖：一列一個時間，一欄一顆鏡頭（B0397 依 display_rotation 轉正）。"""
    import cv2

    rows = []
    streams = sorted({s.cam for s in shots}, key=lambda c: -1 if c is None else c)
    picked = [_evenly([s for s in shots if s.cam == c], SHEET_TIMES) for c in streams]
    for same_time in zip(*picked, strict=False):
        cells: list[np.ndarray] = []
        for shot in same_time:
            img = shot.decode(gray=False)
            if img is None:
                continue
            w = SHEET_CELL * (1 if layout is None else 2)
            small = cv2.resize(img, (w, max(1, round(img.shape[0] * w / img.shape[1]))), interpolation=cv2.INTER_AREA)
            if layout is None:
                cells.append(small)
            else:
                cells += [c for _, c in sorted(tile_thumbs(small, layout, SHEET_CELL).items())]
        if cells:
            rows.append(np.hstack(cells))
    if not rows or len({r.shape for r in rows}) != 1:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    return bool(cv2.imwrite(str(dst), np.vstack(rows)))


def check_recording(paths: ProjectPaths, scene: str, session_name: str,
                    progress: Callable[[float], None] = lambda f: None, samples: int = SAMPLES) -> dict[str, Any]:
    """檢查一份錄影並存檔；progress 收到 0–1。"""
    d = incoming_dir(paths, scene) / session_name
    session, summary = read_json_safe(d / "session.json"), _dict(read_json_safe(d / SUMMARY_NAME))
    if not isinstance(session, dict):
        raise IntakeError(f"讀不到 {scene}/{session_name} 的 session.json")
    size = dir_size(d)                                       # 先記大小：檢查途中檔案變多時，結果不算數
    cfg = load_config(paths).model
    P = cfg.params
    try:
        layout = parse_layout(session) if is_quad_session(session) else None
        cams = layout.cams if layout else sorted(int(c["id"]) for c in session["cameras"])
    except (KeyError, TypeError, ValueError) as e:
        raise IntakeError(f"session.json 的相機資料不完整：{e}") from None

    when = session_calibration(session)
    rig = SC.find_calibration(paths, when) if when else None
    prof: dict[str, Any] | None = None
    reason = ""
    if rig is not None:
        first = _dict((session["cameras"] or [{}])[0])
        wh = list(layout.tile) if layout else first.get("opened_size")
        prof, reason = select_rig_profile(load_yaml(rig), session.get("profile"), cams, wh, session.get("camera"),
                                          quad_tiles(session))

    board_cfg = cfg.board.model_dump()
    local = threading.local()                                # OpenCV 的偵測器一個執行緒用一個

    def one(shot: Shot) -> list[dict[str, Any]]:
        if not hasattr(local, "board"):
            local.board = CharucoBoard(board_cfg)
        return _measure(shot, layout, local.board, P.preprocess.thumb_width)

    shots = sample_shots(d, session, cams, samples)
    rows: list[dict[str, Any]] = []
    n_bad = 0
    with ThreadPoolExecutor(WORKERS) as ex:
        for i, got in enumerate(ex.map(one, shots), 1):
            rows += got
            n_bad += not got
            progress(i / len(shots))

    items = [_recording_item(session, summary, P), _calibration_item(when, rig, reason)]
    if rows:
        items.append(_board_item(rows, len(shots), P))
        if layout is not None and prof is not None:
            drift = lens_drift(rows, prof, cams, CharucoBoard(board_cfg), P.align.min_corners)
            items.append(_lens_item(drift, P.sfm.rig_drift_max_deg))
        items += _light_items(rows, P)
    if n_bad or not shots:
        items.insert(0, _item("decode", "影像", "warn" if rows else "bad",
                              f"抽樣 {len(shots)} 張，{n_bad} 張無法讀取" if shots else "找不到任何影像",
                              "請重新下載這份錄影。"))
    out = cache_path(paths, scene, session_name)
    sheet = out.with_suffix(".jpg")
    has_sheet = _contact_sheet(shots, layout, sheet)
    result = {"schema_version": SCHEMA_VERSION, "scene": scene, "session": session_name, "bytes": size, "items": items,
              "sheet": paths.ws_rel(sheet) if has_sheet else None}
    write_json_atomic(out, result)
    return result


def cached_check(paths: ProjectPaths, scene: str, session: str, size: int) -> dict[str, Any] | None:
    r = read_json_safe(cache_path(paths, scene, session))
    same = isinstance(r, dict) and r.get("schema_version") == SCHEMA_VERSION and r.get("bytes") == size
    return r if same else None


class Checker:
    """依序在背景檢查錄影。狀態只在記憶體裡：網站重開後，還沒完成的要再按一次。"""

    def __init__(self, paths: ProjectPaths, run: Callable[..., Any] = check_recording) -> None:
        self.paths = paths
        self.run = run
        self._lock = threading.Lock()
        self._todo: list[tuple[str, str]] = []
        self._state: dict[tuple[str, str], dict[str, Any]] = {}
        self._thread: threading.Thread | None = None

    def submit(self, scene: str, session: str) -> None:
        check_recording_name(self.paths, scene, session)
        key = (scene, session)
        with self._lock:
            if self._state.get(key, {}).get("state") in ("waiting", "running"):
                return
            self._state[key] = {"state": "waiting", "progress": 0.0, "error": None}
            self._todo.append(key)
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, name="gs3d-intake", daemon=True)
                self._thread.start()

    def state(self, scene: str, session: str) -> dict[str, Any] | None:
        with self._lock:
            s = self._state.get((scene, session))
            return dict(s) if s else None

    def _loop(self) -> None:
        while True:
            with self._lock:
                if not self._todo:
                    self._thread = None
                    return
                key = self._todo.pop(0)
                entry = self._state[key]
                entry["state"] = "running"

            def progress(f: float, entry: dict[str, Any] = entry) -> None:
                entry["progress"] = f

            try:
                self.run(self.paths, *key, progress=progress)
                error = None
            except (JB.JobError, Gs3dError) as e:
                error = str(e)
            except Exception as e:                           # 一份錄影有問題不能讓後面的都停下來
                log.exception("檢查錄影失敗")
                error = f"未預期的錯誤：{type(e).__name__}: {e}"
            with self._lock:
                if error is None:
                    del self._state[key]                     # 結果在快取檔
                else:
                    entry.update(state="error", error=error)


# ================================================================ 清單
def check_recording_name(paths: ProjectPaths, scene: Any, session: Any) -> tuple[str, str]:
    """伺服器上確實有這份錄影（路徑只由這裡通過的名稱組成）。"""
    if not isinstance(scene, str) or not SCENE_RE.match(scene) or session not in JB.incoming_sessions(paths, scene):
        raise IntakeError(f"伺服器上沒有這份錄影：{scene}/{session}")
    return scene, str(session)


def recordings_view(paths: ProjectPaths, checker: Checker) -> dict[str, Any]:
    """GET /api/next/recordings：依場景資料夾分組，最近拍的在前。"""
    titles = OV.scene_titles(paths)
    groups: dict[str, dict[str, Any]] = {}
    for s in local_sessions(paths):
        scene, name = str(s["scene"]), str(s["session"])
        info = _dict(read_json_safe(incoming_dir(paths, scene) / name / "session.json"))
        g = groups.setdefault(scene, {"scene": scene, "title": titles.get(scene, scene),
                                      "has_config": s["has_scene_config"], "sessions": []})
        g["sessions"].append({
            **{k: s[k] for k in ("session", "mode", "profile", "created", "cameras", "duration_s", "groups", "bytes",
                                 "ended")},
            "calibrated": session_calibration(info), "copied_from": info.get("copied_from"),
            "check": cached_check(paths, scene, name, s["bytes"]), "checking": checker.state(scene, name)})
    where = paths.workspace if paths.workspace.is_dir() else paths.root
    return {"groups": list(groups.values()), "free_bytes": shutil.disk_usage(where).free}


# ================================================================ 建立場景
def _number(v: Any, what: str, low: float, high: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not low <= v <= high:
        raise IntakeError(f"{what}要是 {low:g} 到 {high:g} 之間的數字")
    return float(v)


def scene_overrides(paths: ProjectPaths, kind: str, quad_video: bool, board_height_cm: float) -> dict[str, Any]:
    """依相機與標定板的高度決定的設定（範本的預設：2 顆相機、標定板放在地板上）。"""
    out: dict[str, Any] = {}
    if quad_video:
        out["preprocess"] = {"video": {"max_per_cam": QUAD_MAX_PER_CAM[kind]}}
    if kind == "room" and board_height_cm > 0:
        floor = round(-(board_height_cm / 100 + load_config(paths).model.board.thickness_mm / 1000), 4)
        out["crop_auto"] = {"room_y_min_m": round(floor - FLOOR_MARGIN_M, 4)}
        out["evaluate"] = {"table_y_m": floor}
    return out


def _copy_sessions(paths: ProjectPaths, source: str, sessions: Sequence[str], name: str) -> Path:
    """incoming/<name>/ 底下建立同一批檔案的硬連結；session.json 是新的檔案。回傳新的資料夾。"""
    dst = incoming_dir(paths, name)
    try:
        dst.mkdir()                                          # 已經存在時失敗：不會混進或刪到別的錄影
    except FileExistsError:
        raise IntakeError(f"已經有名稱是 {name} 的錄影資料夾，請換一個場景名稱") from None
    try:
        for s in sessions:
            src = incoming_dir(paths, source) / s
            for f in sorted(p for p in src.rglob("*") if p.is_file()):
                rel = f.relative_to(src)
                if rel not in (Path("session.json"), Path(SUMS_NAME)):
                    link_or_copy(f, dst / s / rel)
            info = _dict(read_json_safe(src / "session.json"))
            new = dst / s / "session.json"
            write_json_atomic(new, {**info, "scene": name, "copied_from": f"{source}/{s}"})
            if (src / SUMS_NAME).is_file():                  # 照片的清單包含 session.json：換成新檔的 SHA-256
                sums = {**read_sums(src / SUMS_NAME), "session.json": sha256_file(new)}
                write_text_atomic(dst / s / SUMS_NAME, "".join(f"{v}  {k}\n" for k, v in sums.items()))
    except BaseException:
        shutil.rmtree(dst, ignore_errors=True)               # 只刪剛才建立的連結，原本的檔案還在
        raise
    return dst


def create_scene(paths: ProjectPaths, body: Mapping[str, Any]) -> dict[str, Any]:
    """POST /api/next/scenes：選到的錄影 + 描述 → 場景檔。"""
    raw, source, kind = body.get("sessions"), body.get("source"), body.get("kind")
    if not isinstance(raw, list) or not raw:
        raise IntakeError("請至少選一份錄影")
    if kind not in KINDS:
        raise IntakeError("請選擇是桌上的物品還是房間")
    sessions = sorted({check_recording_name(paths, source, s)[1] for s in raw if isinstance(s, str)})
    if len(sessions) != len(raw):
        raise IntakeError("sessions 要是錄影名稱的清單")
    source = str(source)
    infos = [_dict(read_json_safe(incoming_dir(paths, source) / s / "session.json")) for s in sessions]
    if len(infos) > 1 and any(i.get("mode") != "video" for i in infos):
        raise IntakeError("只有錄影可以合併多份；照片請只選一份")
    for key, text in (("profile", "對焦設定檔"), ("camera", "相機")):
        if len({str(i.get(key)) for i in infos}) > 1:
            raise IntakeError(f"選到的錄影用了不同的{text}，不能一起重建")
    if len({session_calibration(i) for i in infos}) > 1:
        raise IntakeError("選到的錄影用了不同的標定（內外參），不能一起重建，請分成不同的場景")

    name = body.get("name")
    if not isinstance(name, str) or not SCENE_RE.fullmatch(name):
        raise IntakeError("名稱只能用英文、數字、底線和減號，而且要以英文或數字開頭")
    if name in list_scenes(paths, include_templates=True):
        raise IntakeError(f"已經有名稱是 {name} 的場景，請換一個")
    height = _number(body.get("board_height_cm") or 0, "標定板的高度", 0, MAX_BOARD_HEIGHT_CM)
    dims = body.get("object_dims_mm") if kind == "object" else None
    quad_video = is_quad_session(infos[0]) and infos[0].get("mode") == "video"
    overrides = scene_overrides(paths, str(kind), quad_video, height)

    copied = None
    if name == source:
        every = [_dict(read_json_safe(incoming_dir(paths, source) / s / "session.json"))
                 for s in JB.incoming_sessions(paths, source)]
        if len({t for t in map(session_calibration, every) if t}) > 1:
            raise IntakeError(f"{source} 裡還有用別的標定拍的錄影。請換一個場景名稱，就只會使用選到的錄影")
    else:
        if name in OV.result_scenes(paths):
            raise IntakeError(f"{name} 已經有重建的結果，請換一個名稱")
        copied = _copy_sessions(paths, source, sessions, name)
    try:
        SC.new_scene(paths, {"template": KINDS[str(kind)], "name": name, "description": body.get("description"),
                             "profile": infos[0].get("profile") or "", "crop": "auto", "object_dims_mm": dims},
                     overrides=overrides)
    except Exception as e:
        if copied is not None:                               # 沒有建立成功：只刪剛才建立的連結
            shutil.rmtree(copied, ignore_errors=True)
        if isinstance(e, (SC.SceneFileError, Gs3dError)):
            raise IntakeError(str(e)) from None
        raise
    return {"scene": name, "sessions": sessions, "copied": copied is not None}
