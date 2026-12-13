"""Pi 端標定（PLAN.md 第 7 節）：ChArUco 偵測、各相機內參、雙相機 rig 外參；拍完立刻在 Pi 上計算，看到誤差可以馬上補拍。

移植自原資料夾 common/pi_calib.py，計算方式不變（單元測試以合成資料對照原版，summary 的數值必須相同）：
  - 內參：cv2.calibrateCameraExtended（Zhang 平面標定），RMS 超過門檻時逐張剔除誤差最大的照片
    （同 1151125 calib_intrinsic.py）
  - 外參：cv2.stereoCalibrateExtended（固定內參，最小化兩台相機的重投影誤差），誤差超過門檻時同樣逐組剔除
長度單位：標定板座標 mm；寫入 config/rig.yaml 的 cam_from_rig.t 為公尺。

標定 session 之下的 calib/（同原版）：
  detections_cache.json（偵測快取，補拍後只偵測新照片）、exclude.json（手動排除的組）、
  latest.txt（最近一次通過的 run）、run_<時間>/{summary.json, per_group_errors.csv, coverage_cam{i}.png}

和原版不同的地方（都不影響計算結果）：
  - write_rig_yaml：取代前先把舊檔備份到 backup_dir（config/rig_history/rig_<時間>.yaml）；驗證時另確認其他設定檔都還在
  - RIG_HEADER 與 source.tool 的文字改成 pi_rig
  - BoardCounter 改成接收 board.yaml 的內容（dict）
  - 新增 rig_state（目前的對焦 vs rig.yaml 標定時的對焦）、config_files
  - 為符合 ruff：zip 加 strict=True（長度本來就相同）、os.replace 改 Path.replace、串列相加改成展開、未用的變數加底線

程式來源：
  ① OpenCV cv2.aruco（CharucoBoard、CharucoDetector）、calibrateCameraExtended、stereoCalibrateExtended、solvePnP、
     projectPoints、Rodrigues、imdecode、imencode；numpy；PyYAML；Python 標準函式庫 csv、hashlib、json、time
  ② 原資料夾 common/pi_calib.py（CalibBoard、偵測與快取、內參、外參、每組建議、分布圖、角點圖、排除、run_calibration、
     rig_profile_from_summary、write_rig_yaml）、common/pi_common.py（BoardCounter）；
     pi_rig.storage（fsync 寫檔）、pi_rig.config（load_yaml）、pi_rig.cameras（now_iso）
  ③ 自行撰寫：rig_state、config_files、write_rig_yaml 的備份
"""

from __future__ import annotations

import csv
import hashlib
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import yaml

from pi_rig.cameras import now_iso
from pi_rig.config import load_yaml
from pi_rig.storage import fsync_dir, write_bytes_fsync, write_json_fsync

Progress = Callable[[int, int, str], None]

DEFAULT_PARAMS = {   # 與 1151125 config/params.yaml 的 intrinsic / extrinsic 相同；實際值以 config/calib.yaml 為準
    "max_baseline_err_pct": 2.0,
    "intrinsic": {"min_corners": 6, "min_images": 10, "max_rms_px": 0.5, "reject_worst": True,
                  "max_reject_ratio": 0.2, "coverage_grid": [8, 6], "min_coverage": 0.6},
    "extrinsic": {"min_common_corners": 6, "min_pairs": 5, "max_rms_px": 1.0, "reject_worst": True,
                  "max_reject_ratio": 0.2},
}


def timestamp() -> str:
    return time.strftime("%Y%m%d_%H%M%S")


def merged_params(params_calib: dict | None) -> dict:
    out = json.loads(json.dumps(DEFAULT_PARAMS))
    for k, v in (params_calib or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def config_files(config_path: Path | str, cfg: dict[str, Any]) -> dict[str, Path]:
    """標定用的設定檔都和 pi.yaml 放在同一個資料夾（同原資料夾 S5）。"""
    d = Path(config_path).resolve().parent
    return {"board": d / str(cfg.get("board_yaml") or "board.yaml"), "calib": d / "calib.yaml",
            "rig": d / "rig.yaml", "history": d / "rig_history"}


# ---------------------------------------------------------------- 標定板
class CalibBoard:
    """依 config/board.yaml 建立 ChArUco 板（mm），偵測角點（含次像素精修）。"""

    def __init__(self, board_cfg: dict):
        # [引用] OpenCV cv2.aruco CharucoBoard / CharucoDetector（OpenCV 4.7 之後的 API）：同原版 pi_calib.CalibBoard
        d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, board_cfg["dictionary"]))
        self.sx, self.sy = int(board_cfg["squares_x"]), int(board_cfg["squares_y"])
        self.board = cv2.aruco.CharucoBoard((self.sx, self.sy), float(board_cfg["square_length_mm"]),
                                            float(board_cfg["marker_length_mm"]), d)
        self.board.setLegacyPattern(bool(board_cfg.get("legacy_pattern", False)))
        cp = cv2.aruco.CharucoParameters()
        cp.tryRefineMarkers = True
        self.detector = cv2.aruco.CharucoDetector(self.board, cp, cv2.aruco.DetectorParameters())
        self.obj_all = np.asarray(self.board.getChessboardCorners(), np.float64)   # (N,3) mm, z=0
        self.max_corners = len(self.obj_all)
        keys = ("dictionary", "squares_x", "squares_y", "square_length_mm", "marker_length_mm", "legacy_pattern")
        self.signature = hashlib.sha1(json.dumps({k: board_cfg.get(k) for k in keys},
                                                 sort_keys=True).encode()).hexdigest()[:12]

    def detect(self, gray) -> tuple[np.ndarray, np.ndarray]:
        corners, ids, _, _ = self.detector.detectBoard(gray)
        if ids is None or len(ids) == 0:
            return np.zeros((0, 2), np.float64), np.zeros((0,), np.int32)
        return corners.reshape(-1, 2).astype(np.float64), ids.reshape(-1).astype(np.int32)

    def object_points(self, ids) -> np.ndarray:
        return self.obj_all[np.asarray(ids, int)]


class BoardCounter:
    """拍攝時數 ChArUco 角點（只用於提示；不精修，同原資料夾 pi_common.BoardCounter）。"""

    def __init__(self, board_cfg: dict):
        b = board_cfg
        dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, b["dictionary"]))
        board = cv2.aruco.CharucoBoard((int(b["squares_x"]), int(b["squares_y"])),
                                       float(b["square_length_mm"]), float(b["marker_length_mm"]), dictionary)
        board.setLegacyPattern(bool(b.get("legacy_pattern", False)))
        self.detector = cv2.aruco.CharucoDetector(board)
        self.max_corners = (int(b["squares_x"]) - 1) * (int(b["squares_y"]) - 1)

    def count(self, img) -> int:
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        _, ids, _, _ = self.detector.detectBoard(g)
        return 0 if ids is None else len(ids)


def is_degenerate(obj: np.ndarray, ratio: float = 0.05) -> bool:
    """角點少於 4 個或幾乎共線時無法可靠求解（同 1151125 board.is_degenerate）。"""
    if len(obj) < 4:
        return True
    xy = obj[:, :2] - obj[:, :2].mean(axis=0)
    s = np.linalg.svd(xy, compute_uv=False)
    return bool(s[0] == 0 or s[1] / s[0] < ratio)


def read_gray(path: Path):
    data = np.fromfile(str(path), np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE) if data.size else None


# ---------------------------------------------------------------- 偵測（快取：重拍後只偵測新照片）
def list_groups(session_dir: Path) -> list[str]:
    return sorted(p.name for p in session_dir.glob("group_*") if p.is_dir() and p.name.split("_")[-1].isdigit())


def detect_session(session_dir: Path, board: CalibBoard, cam_ids: list[int], progress: Progress | None = None) -> dict:
    """回傳 {group: {cam: {"size": [w,h], "ids": [...], "corners": [[x,y],...]}}}。

    結果快取在 calib/detections_cache.json（檔案大小相同就沿用）。
    """
    cache_path = session_dir / "calib" / "detections_cache.json"
    cache = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    if cache.get("board") != board.signature:
        cache = {"board": board.signature, "images": {}}
    images = cache.setdefault("images", {})
    groups = list_groups(session_dir)
    todo = [(g, c) for g in groups for c in cam_ids]
    out: dict = {}
    changed = False
    for k, (g, c) in enumerate(todo):
        p = session_dir / g / f"cam{c}.jpg"
        if not p.exists():
            continue
        key = f"{g}/cam{c}.jpg"
        st = p.stat()
        hit = images.get(key)
        if not hit or hit.get("bytes") != st.st_size:
            gray = read_gray(p)
            if gray is None:
                hit = {"bytes": st.st_size, "size": None, "ids": [], "corners": []}
            else:
                corners, ids = board.detect(gray)
                hit = {"bytes": st.st_size, "size": [int(gray.shape[1]), int(gray.shape[0])],
                       "ids": ids.tolist(), "corners": np.round(corners, 3).tolist()}
            images[key] = hit
            changed = True
        out.setdefault(g, {})[c] = hit
        if progress:
            progress(k + 1, len(todo), f"偵測角點 {key}")
    if changed:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_fsync(cache_path, json.dumps(cache, ensure_ascii=False).encode("utf-8"))
    return out


# ---------------------------------------------------------------- 內參
def coverage_ratio(corner_sets: list[np.ndarray], size, grid) -> float:
    gw, gh = int(grid[0]), int(grid[1])
    hit = np.zeros((gh, gw), bool)
    for c in corner_sets:
        if len(c):
            xi = np.clip((c[:, 0] / size[0] * gw).astype(int), 0, gw - 1)
            yi = np.clip((c[:, 1] / size[1] * gh).astype(int), 0, gh - 1)
            hit[yi, xi] = True
    return float(hit.mean())


def reproj_rms(obj, img, rvec, tvec, K, dist) -> float:
    proj, _ = cv2.projectPoints(obj, rvec, tvec, K, dist)
    return float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - img) ** 2, axis=1))))


def calibrate_intrinsic(board: CalibBoard, dets: dict, cam: int, p: dict, excluded: set[str]) -> dict:
    """單台相機內參。dets 為 detect_session 的結果。"""
    records, valid, size = [], [], None
    for g in sorted(dets):
        d = dets[g].get(cam)
        if d is None:
            continue
        rec = {"group": g, "n_corners": len(d["ids"]), "used": False, "error_px": None, "reason": ""}
        records.append(rec)
        if d["size"] is None:
            rec["reason"] = "無法讀取"
            continue
        if size is None:
            size = tuple(d["size"])
        ids = np.asarray(d["ids"], np.int32)
        corners = np.asarray(d["corners"], np.float64).reshape(-1, 2)
        if g in excluded:
            rec["reason"] = "手動排除"
        elif tuple(d["size"]) != size:
            rec["reason"] = f"解析度不符 {d['size']}"
        elif len(ids) < int(p["min_corners"]):
            rec["reason"] = f"角點不足（{len(ids)} < {p['min_corners']}）"
        elif is_degenerate(board.object_points(ids)):
            rec["reason"] = "角點近乎共線"
        else:
            rec["_obj"], rec["_img"] = board.object_points(ids), corners
            valid.append(rec)
    res = {"cam": cam, "image_size": list(size) if size else None, "n_total": len(records), "n_valid": len(valid),
           "records": records, "passed": False, "problems": [], "warnings": []}
    if len(valid) < 4:
        res["problems"].append(f"可用照片只有 {len(valid)} 張，至少需要 {max(4, int(p['min_images']))} 張")
        return res

    used, history = list(valid), []
    max_reject = int(np.floor(len(valid) * float(p["max_reject_ratio"])))
    while True:
        obj = [r["_obj"].astype(np.float32).reshape(-1, 1, 3) for r in used]
        img = [r["_img"].astype(np.float32).reshape(-1, 1, 2) for r in used]
        # [引用] OpenCV calibrateCameraExtended：Zhang 平面標定，另回傳每張照片的重投影誤差（同原版）
        rms, K, dist, _rvecs, _tvecs, _, _, per_view = cv2.calibrateCameraExtended(obj, img, size, None, None)
        per_view = per_view.reshape(-1)
        worst = int(np.argmax(per_view))
        history.append({"n_images": len(used), "rms_px": round(float(rms), 4),
                        "worst": used[worst]["group"], "worst_px": round(float(per_view[worst]), 4)})
        if (rms <= float(p["max_rms_px"]) or not p.get("reject_worst", True)
                or len(valid) - len(used) >= max_reject or len(used) - 1 < int(p["min_images"])):
            break
        r = used.pop(worst)
        r["reason"] = f"誤差最大而自動剔除（第 {len(history)} 輪，{per_view[worst]:.3f} px）"
    for r, e in zip(used, per_view, strict=True):
        r["used"], r["error_px"] = True, round(float(e), 4)
    for r in valid:   # 剔除的照片也以最終參數計算誤差，方便判斷
        if not r["used"]:
            ok, rv, tv = cv2.solvePnP(r["_obj"], r["_img"], K, dist)
            if ok:
                r["error_px"] = round(reproj_rms(r["_obj"], r["_img"], rv, tv, K, dist), 4)
    coverage = coverage_ratio([r["_img"] for r in used], size, p["coverage_grid"])
    res.update({"rms_px": round(float(rms), 4), "K": K.tolist(), "dist": dist.reshape(-1).tolist(),
                "n_used": len(used), "coverage": round(coverage, 3), "history": history,
                "_used_corners": [r["_img"] for r in used]})
    if rms > float(p["max_rms_px"]):
        res["problems"].append(f"RMS {rms:.3f} px 超過門檻 {p['max_rms_px']} px")
    if len(used) < int(p["min_images"]):
        res["problems"].append(f"採用 {len(used)} 張，少於 {p['min_images']} 張")
    if coverage < float(p["min_coverage"]):
        res["warnings"].append(f"角點涵蓋率 {coverage:.0%} 偏低（建議 ≥ {float(p['min_coverage']):.0%}），"
                               "請補拍標定板在畫面四角、邊緣")
    res["passed"] = not res["problems"]
    return res


# ---------------------------------------------------------------- 外參（2 台相機）
def calibrate_extrinsic(board: CalibBoard, dets: dict, cams: tuple[int, int], intr: dict, p: dict,
                        excluded: set[str]) -> dict:
    a, b = cams
    Ka, Da = np.asarray(intr[a]["K"]), np.asarray(intr[a]["dist"])
    Kb, Db = np.asarray(intr[b]["K"]), np.asarray(intr[b]["dist"])
    size = tuple(intr[a]["image_size"])
    records, valid = [], []
    for g in sorted(dets):
        da, db = dets[g].get(a), dets[g].get(b)
        if not da or not db or da["size"] is None or db["size"] is None:
            continue
        common = sorted(set(da["ids"]) & set(db["ids"]))
        rec = {"group": g, "n_common": len(common), "used": False, "error_px": None, "reason": ""}
        if len(common) == 0:
            continue
        records.append(rec)
        ia = dict(zip(da["ids"], da["corners"], strict=True))
        ib = dict(zip(db["ids"], db["corners"], strict=True))
        obj = board.object_points(common)
        if g in excluded:
            rec["reason"] = "手動排除"
        elif len(common) < int(p["min_common_corners"]):
            rec["reason"] = f"兩台共同角點不足（{len(common)} < {p['min_common_corners']}）"
        elif is_degenerate(obj):
            rec["reason"] = "角點近乎共線"
        else:
            rec["_obj"] = obj
            rec["_a"] = np.asarray([ia[i] for i in common], np.float64)
            rec["_b"] = np.asarray([ib[i] for i in common], np.float64)
            valid.append(rec)
    res = {"cams": [a, b], "n_pairs_total": len(records), "n_pairs_valid": len(valid), "records": records,
           "passed": False, "problems": [], "warnings": []}
    if len(valid) < int(p["min_pairs"]):
        res["problems"].append(f"兩台同時拍到標定板的可用組只有 {len(valid)} 組，至少需要 {p['min_pairs']} 組")
        return res
    used, history = list(valid), []
    max_reject = int(np.floor(len(valid) * float(p["max_reject_ratio"])))
    crit = (cv2.TERM_CRITERIA_COUNT + cv2.TERM_CRITERIA_EPS, 100, 1e-6)
    while True:
        obj = [r["_obj"].astype(np.float32).reshape(-1, 1, 3) for r in used]
        pa = [r["_a"].astype(np.float32).reshape(-1, 1, 2) for r in used]
        pb = [r["_b"].astype(np.float32).reshape(-1, 1, 2) for r in used]
        # [引用] OpenCV stereoCalibrateExtended：固定內參（CALIB_FIX_INTRINSIC）求兩台的相對位姿，
        #        另回傳每組的誤差（同原版）
        out = cv2.stereoCalibrateExtended(obj, pa, pb, Ka.copy(), Da.copy(), Kb.copy(), Db.copy(), size,
                                          np.eye(3), np.zeros((3, 1)), flags=cv2.CALIB_FIX_INTRINSIC, criteria=crit)
        rms, R, T, per_view = out[0], out[5], out[6], out[11]
        per_group = np.sqrt((np.asarray(per_view, np.float64).reshape(len(used), 2) ** 2).mean(axis=1))
        worst = int(np.argmax(per_group))
        history.append({"n_pairs": len(used), "rms_px": round(float(rms), 4),
                        "worst": used[worst]["group"], "worst_px": round(float(per_group[worst]), 4)})
        if (rms <= float(p["max_rms_px"]) or not p.get("reject_worst", True)
                or len(valid) - len(used) >= max_reject or len(used) - 1 < int(p["min_pairs"])):
            break
        r = used.pop(worst)
        r["reason"] = f"誤差最大而自動剔除（第 {len(history)} 輪，{per_group[worst]:.3f} px）"
    pv = np.asarray(per_view, np.float64).reshape(len(used), 2)
    for r, e, (ea, eb) in zip(used, per_group, pv, strict=True):
        r["used"], r["error_px"] = True, round(float(e), 4)
        r["error_a_px"], r["error_b_px"] = round(float(ea), 4), round(float(eb), 4)
    for r in valid:   # 剔除的組：以 cam a 的 PnP 位姿 + 求得的 R、T 計算兩台的誤差
        if not r["used"]:
            ok, rv, tv = cv2.solvePnP(r["_obj"], r["_a"], Ka, Da)
            if ok:
                Ra = cv2.Rodrigues(rv)[0]
                rvb = cv2.Rodrigues(R @ Ra)[0]
                tvb = R @ tv + T
                ea = reproj_rms(r["_obj"], r["_a"], rv, tv, Ka, Da)
                eb = reproj_rms(r["_obj"], r["_b"], rvb, tvb, Kb, Db)
                r["error_px"] = round(float(np.sqrt((ea ** 2 + eb ** 2) / 2)), 4)
    baseline_mm = float(np.linalg.norm(T))
    res.update({"rms_px": round(float(rms), 4), "R": np.asarray(R).tolist(), "T_mm": np.asarray(T).reshape(-1).tolist(),
                "baseline_mm": round(baseline_mm, 3), "n_used": len(used), "history": history})
    if rms > float(p["max_rms_px"]):
        res["problems"].append(f"外參 RMS {rms:.3f} px 超過門檻 {p['max_rms_px']} px")
    res["passed"] = not res["problems"]
    return res


# ---------------------------------------------------------------- 視覺化
def coverage_image(corner_sets: list[np.ndarray], size, grid, width: int = 480):
    """角點分布圖：深色底、格線，沒有角點的格子標紅（提醒補拍）。"""
    w, h = int(size[0]), int(size[1])
    s = width / w
    img = np.full((int(h * s), width, 3), 30, np.uint8)
    gw, gh = int(grid[0]), int(grid[1])
    hit = np.zeros((gh, gw), bool)
    for c in corner_sets:
        for x, y in c:
            hit[min(gh - 1, int(y / h * gh)), min(gw - 1, int(x / w * gw))] = True
    for j in range(gh):
        for i in range(gw):
            if not hit[j, i]:
                x0, y0 = int(i * width / gw), int(j * img.shape[0] / gh)
                x1, y1 = int((i + 1) * width / gw), int((j + 1) * img.shape[0] / gh)
                cv2.rectangle(img, (x0, y0), (x1, y1), (40, 40, 140), -1)
    for i in range(1, gw):
        cv2.line(img, (int(i * width / gw), 0), (int(i * width / gw), img.shape[0]), (80, 80, 80), 1)
    for j in range(1, gh):
        cv2.line(img, (0, int(j * img.shape[0] / gh)), (width, int(j * img.shape[0] / gh)), (80, 80, 80), 1)
    for c in corner_sets:
        for x, y in c:
            cv2.circle(img, (int(x * s), int(y * s)), 1, (90, 220, 120), -1)
    return img


def draw_detection(path: Path, d: dict, width: int = 640):
    """在照片上畫出偵測到的角點（縮小顯示用）。"""
    data = np.fromfile(str(path), np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_REDUCED_COLOR_2)
    if img is None:
        return None
    s = img.shape[1] / d["size"][0] if d.get("size") else 0.5
    for x, y in d.get("corners", []):   # 原版同時走訪 ids（未使用），兩者長度相同
        cv2.circle(img, (int(x * s), int(y * s)), 5, (0, 255, 0), 2)
    cv2.putText(img, f"corners {len(d.get('ids', []))}", (10, 32), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
    if img.shape[1] > width:
        img = cv2.resize(img, (width, int(img.shape[0] * width / img.shape[1])), interpolation=cv2.INTER_AREA)
    return img


# ---------------------------------------------------------------- 整體流程
def load_excluded(session_dir: Path) -> set[str]:
    p = session_dir / "calib" / "exclude.json"
    try:
        return set(json.loads(p.read_text(encoding="utf-8")).get("groups", []))
    except (OSError, ValueError):
        return set()


def save_excluded(session_dir: Path, groups: set[str]) -> None:
    p = session_dir / "calib" / "exclude.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    write_json_fsync(p, {"updated": now_iso(), "groups": sorted(groups),
                         "note": "只記錄不採用的組，原始影像不刪除"})


def _clean(obj):
    """移除以 _ 開頭的內部欄位、numpy 轉成 list（存成 json 用）。"""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, list):
        return [_clean(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, np.floating | np.integer):
        return obj.item()
    return obj


def run_calibration(session_dir: Path, board_cfg: dict, cam_ids: list[int], params_calib: dict | None,
                    measured_baseline_mm: float | None = None, focus: dict | None = None,
                    progress: Progress | None = None) -> dict:
    """偵測 → 內參 → 外參 → 門檻判定，結果存到 <session>/calib/run_<時間>/。回傳摘要（可直接轉 json）。"""
    t0 = time.monotonic()
    p = merged_params(params_calib)
    board = CalibBoard(board_cfg)
    excluded = load_excluded(session_dir)
    dets = detect_session(session_dir, board, cam_ids, progress)
    if progress:
        progress(1, 1, "計算內參")
    intr = {c: calibrate_intrinsic(board, dets, c, p["intrinsic"], excluded) for c in cam_ids}
    extr = None
    if len(cam_ids) >= 2 and all(intr[c].get("K") for c in cam_ids[:2]):
        if progress:
            progress(1, 1, "計算外參")
        extr = calibrate_extrinsic(board, dets, (cam_ids[0], cam_ids[1]), intr, p["extrinsic"], excluded)
    problems = [f"cam{c}：{x}" for c in cam_ids for x in intr[c]["problems"]]
    warnings = [f"cam{c}：{x}" for c in cam_ids for x in intr[c]["warnings"]]
    baseline = None
    if extr is not None:
        problems += extr["problems"]
        warnings += extr["warnings"]
        if extr.get("baseline_mm") is not None:
            baseline = {"calibrated_mm": extr["baseline_mm"], "measured_mm": measured_baseline_mm, "err_pct": None}
            if measured_baseline_mm:
                err = abs(extr["baseline_mm"] - float(measured_baseline_mm)) / float(measured_baseline_mm) * 100
                baseline["err_pct"] = round(err, 2)
                if err > float(p["max_baseline_err_pct"]):
                    problems.append(f"基線 {extr['baseline_mm']:.1f} mm 與實測 {measured_baseline_mm} mm 差 {err:.1f}%"
                                    f"（門檻 {p['max_baseline_err_pct']}%）")
            else:
                warnings.append("尚未輸入游標卡尺實測的相機間距，無法驗證基線")
    elif len(cam_ids) >= 2:
        problems.append("內參未完成，無法計算外參")

    # 每組的建議（給重拍判斷）
    groups = {}
    for g in sorted(dets):
        row = {"group": g, "excluded": g in excluded, "cams": {}}
        for c in cam_ids:
            r = next((r for r in intr[c]["records"] if r["group"] == g), None)
            if r:
                row["cams"][c] = {k: r[k] for k in ("n_corners", "used", "error_px", "reason")}
        if extr is not None:
            r = next((r for r in extr["records"] if r["group"] == g), None)
            if r:
                row["stereo"] = {k: r.get(k) for k in ("n_common", "used", "error_px", "reason")}
        groups[g] = row
    lim_i = float(p["intrinsic"]["max_rms_px"])
    lim_e = float(p["extrinsic"]["max_rms_px"])
    for row in groups.values():
        bad = []
        for c, r in row["cams"].items():
            if r["error_px"] is not None and r["error_px"] > 2 * lim_i:
                bad.append(f"cam{c} 誤差 {r['error_px']:.2f} px")
            elif r["reason"] and r["reason"] != "手動排除" and r["n_corners"]:
                bad.append(f"cam{c} {r['reason']}")
        st = row.get("stereo")
        if st and st["error_px"] is not None and st["error_px"] > 2 * lim_e:
            bad.append(f"雙相機誤差 {st['error_px']:.2f} px")
        row["suggest_retake"] = bool(bad) and not row["excluded"]
        row["issues"] = bad

    run_dir = session_dir / "calib" / f"run_{timestamp()}"
    run_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "time": now_iso(), "session": session_dir.name, "run": run_dir.name, "params": p, "board": board_cfg,
        "focus_absolute": focus or {}, "excluded": sorted(excluded),
        "n_groups": len(dets), "passed": not problems, "problems": problems, "warnings": warnings,
        "intrinsic": {c: {k: v for k, v in intr[c].items() if k != "records"} for c in cam_ids},
        "extrinsic": {k: v for k, v in extr.items() if k != "records"} if extr else None,
        "baseline": baseline, "groups": groups, "seconds": round(time.monotonic() - t0, 1),
    }
    summary = _clean(summary)
    write_json_fsync(run_dir / "summary.json", summary)
    with open(run_dir / "per_group_errors.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["group", "excluded",
                    *[f"cam{c}_{k}" for c in cam_ids for k in ("corners", "used", "error_px", "reason")],
                    "stereo_common", "stereo_used", "stereo_error_px", "stereo_reason", "suggest_retake"])
        for g, row in groups.items():
            line = [g, row["excluded"]]
            for c in cam_ids:
                r = row["cams"].get(c, {})
                line += [r.get("n_corners"), r.get("used"), r.get("error_px"), r.get("reason")]
            st = row.get("stereo") or {}
            line += [st.get("n_common"), st.get("used"), st.get("error_px"), st.get("reason"), row["suggest_retake"]]
            w.writerow(line)
    for c in cam_ids:
        if intr[c].get("image_size"):
            img = coverage_image(intr[c].get("_used_corners", []), intr[c]["image_size"],
                                 p["intrinsic"]["coverage_grid"])
            ok, buf = cv2.imencode(".png", img)
            if ok:
                write_bytes_fsync(run_dir / f"coverage_cam{c}.png", buf.tobytes())
    if summary["passed"]:
        write_bytes_fsync(session_dir / "calib" / "latest.txt", (run_dir.name + "\n").encode())
    fsync_dir(run_dir)
    return summary


# ---------------------------------------------------------------- 寫入 config/rig.yaml
RIG_HEADER = """# 相機內參與 rig 外參（pi_rig 標定後自動寫入，請勿手動修改數值）
# 寫入者：pi_rig 網頁「標定」→「寫入 rig.yaml」（pi_rig/calib.py，計算方式同原資料夾 common/pi_calib.py）
# 每個對焦設定檔（object / room / outdoor）各一組；內參與「解析度 + 每台相機的對焦值」綁定，兩者改變就要重新標定。
# 每次寫入前，舊檔備份在 config/rig_history/。
# 外參定義：P_cam_i = R_i · P_rig + t_i（rig 座標 = cam0 相機座標），t 單位：公尺。
# COLMAP FULL_OPENCV 參數順序：fx, fy, cx, cy, k1, k2, p1, p2, k3, k4, k5, k6
"""
SOURCE_TOOL = "pi_rig calib（Pi，OpenCV calibrateCamera + stereoCalibrate）"


def rig_profile_from_summary(summary: dict, session_dir: Path) -> dict:
    """把 run_calibration 的結果轉成 config/rig.yaml 的 profiles.<profile> 內容。"""
    intr, extr = summary["intrinsic"], summary["extrinsic"]
    cam_ids = sorted(int(c) for c in intr)
    cams = {}
    for c in cam_ids:
        ic = intr[str(c)] if str(c) in intr else intr[c]
        K = np.asarray(ic["K"])
        d = list(ic["dist"]) + [0.0] * (8 - len(ic["dist"]))   # k1 k2 p1 p2 k3 k4 k5 k6
        if c == cam_ids[0]:
            R, t = np.eye(3), np.zeros(3)
        else:
            R, t = np.asarray(extr["R"]), np.asarray(extr["T_mm"]) / 1000.0
        cams[c] = {
            "model": "FULL_OPENCV",
            "params": [float(v) for v in [K[0, 0], K[1, 1], K[0, 2], K[1, 2], *d[:8]]],
            "image_size": ic["image_size"],
            "rms_px": ic["rms_px"], "n_images": ic["n_used"], "coverage": ic["coverage"],
            "focus_absolute": (summary.get("focus_absolute") or {}).get(f"cam{c}"),
            "cam_from_rig": {"R": np.round(R, 9).tolist(), "t": np.round(t, 9).tolist()},
        }
    return {
        "calibrated": summary["time"], "source": {"session": str(session_dir), "run": summary["run"],
                                                    "tool": SOURCE_TOOL},
        "image_size": cams[cam_ids[0]]["image_size"],
        "cameras": cams,
        "stereo_rms_px": extr["rms_px"] if extr else None,
        "baseline_m": round(extr["baseline_mm"] / 1000.0, 6) if extr else None,
        "baseline_measured_mm": (summary.get("baseline") or {}).get("measured_mm"),
        "baseline_err_pct": (summary.get("baseline") or {}).get("err_pct"),
        "passed": summary["passed"],
    }


class _NoAliasDumper(yaml.SafeDumper):
    """不輸出 &id001 這類 YAML 別名，讓 rig.yaml 好讀。"""

    def ignore_aliases(self, data):
        return True


def write_rig_yaml(path: Path, profile: str, prof: dict, backup_dir: Path | None = None) -> Path | None:
    """更新 rig.yaml 的 profiles.<profile>（保留其他設定檔），寫入後重新讀取驗證。

    backup_dir 不是 None 且 rig.yaml 已存在時，取代前先備份成 backup_dir/rig_<時間>.yaml；回傳備份路徑。
    驗證失敗時不改原檔、不留備份，丟出 ValueError。
    """
    path = Path(path)
    cur = load_yaml(path) if path.exists() else {}
    cur.setdefault("profiles", {})
    if cur["profiles"] is None:
        cur["profiles"] = {}
    others = set(cur["profiles"]) - {profile}
    cur["profiles"][profile] = prof
    # [引用] PyYAML dump：default_flow_style=None 讓短串列寫成一行（同原版）
    text = RIG_HEADER + "\n" + yaml.dump(cur, Dumper=_NoAliasDumper, allow_unicode=True, sort_keys=False,
                                          default_flow_style=None, width=120)
    tmp = path.with_name(path.name + ".tmp")
    write_bytes_fsync(tmp, text.encode("utf-8"))
    back = load_yaml(tmp)
    profiles = back.get("profiles") or {}
    if (profiles.get(profile) or {}).get("cameras") is None or not others <= set(profiles):
        tmp.unlink(missing_ok=True)
        raise ValueError("rig.yaml 寫入驗證失敗")
    backup = None
    if backup_dir is not None and path.exists():
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / f"rig_{timestamp()}.yaml"
        n = 1
        while backup.exists():   # 同一秒內寫第二次
            backup = backup_dir / f"rig_{timestamp()}_{n}.yaml"
            n += 1
        write_bytes_fsync(backup, path.read_bytes())
        fsync_dir(backup_dir)
    tmp.replace(path)
    fsync_dir(path.parent)
    return backup


# ---------------------------------------------------------------- 標定狀態（對焦對照）
def rig_state(rig_path: Path, profile: str | None, focus: dict[int, Any]) -> dict[str, Any]:
    """目前的對焦（pi.yaml 的設定值）和 rig.yaml 標定時記錄的對焦比較。

    state：ok（已標定，對焦一致）、mismatch（對焦不同，需要重新標定）、none（未標定）、error（rig.yaml 讀不到）。
    """
    if not profile:
        return {"state": "none", "text": "沒有套用設定檔，無法對照標定"}
    try:
        rig = load_yaml(rig_path) if Path(rig_path).is_file() else {}
    except (OSError, yaml.YAMLError) as e:
        return {"state": "error", "text": f"rig.yaml 讀取失敗：{e}"}
    prof = (rig.get("profiles") or {}).get(profile) or {}
    cams = prof.get("cameras") or {}
    if not cams:
        return {"state": "none", "text": f"設定檔 {profile} 未標定"}
    diffs = []
    for cid, want in sorted(focus.items()):
        got = (cams.get(cid) or cams.get(str(cid)) or {}).get("focus_absolute")
        if want is None or got is None or int(got) != int(want):
            diffs.append(f"cam{cid} {want} ≠ {got}")
    base = {"calibrated": prof.get("calibrated"), "passed": prof.get("passed")}
    if diffs:
        return {**base, "state": "mismatch", "text": f"對焦和標定時不同（{'、'.join(diffs)}），需要重新標定"}
    return {**base, "state": "ok", "text": f"已標定，對焦一致（{prof.get('calibrated')}）"}
