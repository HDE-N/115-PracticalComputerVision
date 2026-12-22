"""多相機 rig：標定設定檔的選用、外參一致性檢查、COLMAP rig 設定、sequential 配對清單（sfm 使用）。

rig.yaml（Pi 端標定寫入）的設定檔：cameras.<id>.params（FULL_OPENCV：fx fy cx cy k1 k2 p1 p2 k3 k4 k5 k6）、
cameras.<id>.cam_from_rig.R / t（公尺；本專題 rig 座標 = cam0）、image_size、passed。
設定以 dict 傳入（步驟傳 config 的 rig 區段），core 不 import config。

程式來源：
  ① OpenCV（opencv-python 4.11）：cv2.undistortPoints、cv2.findEssentialMat、cv2.recoverPose（兩視幾何）；NumPy
     [引用] COLMAP rig 設定檔格式（COLMAP 文件 rigs）：image_prefix、ref_sensor、
       cam_from_rig_rotation [w, x, y, z]、cam_from_rig_translation [x, y, z]
  ② 移植自原資料夾 S8/sfm.py（2026-12-12，判斷與數值不變，只補型別）：
     cam_from_ref、rot_angle_deg、dir_angle_deg、two_view_rig_check、model_rig_check、sequential_pairs；
     rig_profile 改成 select_rig_profile（回傳不可用的原因，由步驟寫 log）；rig 設定的組成移出成 rig_config_entries
     core/colmap_db.py（讀資料庫）、core/geometry.py（R_to_qvec）、core/colmap_model.py（Model）
  ③ 自行撰寫（原資料夾撰寫）：外參一致性檢查（兩視幾何與重建模型兩種）、sequential 配對清單規則；
     M6b（2026-12-13）：外參檢查改由呼叫端傳入影像對（照片 = 組、錄影 = 時間差很小的影格）、錄影的 time_pairs；
     M6d（2026-12-15）：time_pairs 的 sessions（多段錄影時只在同一段內配對）
     M9b（2026-12-18）：select_rig_profile 加 camera、tiles（B0397 的設定檔要和 session 同型號、4 格位置相同；
       USB 的呼叫不傳，判斷與訊息不變）。4 台時 rig_config_entries、兩種外參檢查照原本的寫法逐台處理
       （cams[0] = cam0 為參考，Pi P5c 的 cam_from_rig 是每一顆和 cam0 那一對的外參，定義相同）
     2026-12-22（PLAN.md 第 5.28 節）：session_calibration、profile_calibration（每個資料集用自己的標定）；
     第 5.30 節：rig_drift、moved_lenses（錄影中鏡頭有沒有移位）
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.core.colmap_db import db_inlier_matches, db_keypoints, db_names
from gs3d_pipeline.core.colmap_model import Image, Model
from gs3d_pipeline.core.geometry import R_to_qvec

CALIBRATED_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?")
# 鏡頭移位（rig_drift、moved_lenses）
OUTLIER_DEG = 15.0              # 離中心超過此角度的組視為算錯
DRIFT_MIN_PAIRS = 20            # 少於此組數只列數字、不判斷
DRIFT_SPREAD_RATIO = 2.0        # 偏移要大於散布的幾倍才算真的移動


# ---------------------------------------------------------------- 設定檔
def _tiles(v: Any) -> dict[int, list[int]] | None:
    """tiles（{編號: [列, 行]}，鍵可能是字串）→ 比較用的形式；不是 dict 時 None。"""
    if not isinstance(v, Mapping):
        return None
    try:
        return {int(k): [int(x) for x in p] for k, p in v.items()}
    except (TypeError, ValueError):
        return None


def session_calibration(session: Mapping[str, Any]) -> str | None:
    """拍攝當時用的標定時間；沒有紀錄時 None（照片 session、還沒標定時的錄影）。

    Pi 錄影時寫在 session.json 的 rig_state，例：「已標定（2026-12-19T16:07:19.713）」、
    「已標定，對焦一致（2026-12-14T13:52:53.589）」。
    """
    m = CALIBRATED_RE.search(str(session.get("rig_state") or ""))
    return m.group(0) if m else None


def profile_calibration(rig_cfg: Mapping[str, Any] | None, profile: str | None) -> str | None:
    """rig.yaml 設定檔的標定時間（calibrated）；沒有這個設定檔或沒有相機時 None。"""
    prof = ((rig_cfg or {}).get("profiles") or {}).get(profile) if profile else None
    if not prof or not prof.get("cameras") or not prof.get("calibrated"):
        return None
    return str(prof["calibrated"]).replace(" ", "T")         # yaml 沒有加引號時會讀成 datetime


def select_rig_profile(rig_cfg: Mapping[str, Any] | None, profile: str | None, cams: Sequence[int],
                       image_size: Sequence[int] | None, camera: str | None = None,
                       tiles: Mapping[Any, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
    """回傳（可用來固定內參的設定檔, 不可用時的原因）。可用時 cameras 的鍵轉成 int。

    camera、tiles（M9b）：session 的相機型號（B0397；None = USB）與 4 格的位置（session.json 的 quad.tiles）。
    設定檔的 camera（沒有這個鍵 = USB）要相同；B0397 時 tiles 也要和標定時相同（同 Pi 的 rig_state）。
    """
    prof = (rig_cfg or {}).get("profiles", {}).get(profile) if profile else None
    if not prof:
        return None, f"configs/rig.yaml 沒有設定檔 {profile!r} 的標定結果 → COLMAP 自行估計內參"
    prof_camera = prof.get("camera")
    if prof_camera != camera:
        prof_text = "USB 相機" if prof_camera is None else f"{prof_camera} "
        data_text = "USB 相機" if camera is None else str(camera)
        return None, (f"rig.yaml 設定檔 {profile} 是 {prof_text}的標定，"
                      f"這個 session 是 {data_text} → 標定不適用，COLMAP 自行估計內參")
    if camera is not None and _tiles(tiles) is None:
        return None, ("沒有 4 格位置（session.json quad.tiles）的紀錄（M9b 之前的 ingest / preprocess run？請重跑）"
                      " → 無法確認標定，COLMAP 自行估計內參")
    if camera is not None and _tiles(prof.get("tiles")) != _tiles(tiles):
        return None, (f"4 格的位置（session.json quad.tiles {_tiles(tiles)}）和 rig.yaml 設定檔 {profile} 標定時"
                      f"（{_tiles(prof.get('tiles'))}）不同 → 標定不適用，COLMAP 自行估計內參")
    pcams = {int(k): v for k, v in (prof.get("cameras") or {}).items()}
    missing = [c for c in cams if c not in pcams]
    if missing:
        return None, f"rig.yaml 設定檔 {profile} 缺少相機 {missing} 的標定 → COLMAP 自行估計內參"
    if image_size and list(prof.get("image_size") or []) != list(image_size):
        return None, (f"影像解析度 {list(image_size)} ≠ 標定解析度 {prof.get('image_size')} → "
                      "標定無效，COLMAP 自行估計內參")
    if not prof.get("passed", True):
        return None, f"rig.yaml 設定檔 {profile} 標記為未通過 → COLMAP 自行估計內參"
    return dict(prof, cameras=pcams), ""


def cam_from_ref(prof: Mapping[str, Any], ref: int, cam: int) -> tuple[np.ndarray, np.ndarray]:
    """rig.yaml 的 cam_from_rig → cam_from_ref（ref = 參考相機；本專題 rig 座標 = cam0，結果即 cam_from_cam0）。"""
    def T(c: int) -> tuple[np.ndarray, np.ndarray]:
        e = prof["cameras"][c]["cam_from_rig"]
        return np.asarray(e["R"], np.float64), np.asarray(e["t"], np.float64).reshape(3)

    Rr, tr = T(ref)
    Rc, tc = T(cam)
    R = Rc @ Rr.T
    return R, tc - R @ tr


def rot_angle_deg(R: np.ndarray) -> float:
    return float(np.degrees(np.arccos(np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0))))


def dir_angle_deg(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.asarray(a, np.float64).ravel(), np.asarray(b, np.float64).ravel()
    return float(np.degrees(np.arccos(np.clip(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-15), -1.0, 1.0))))


def rig_config_entries(prof: Mapping[str, Any], cams: Sequence[int]) -> list[dict[str, Any]]:
    """COLMAP rig_configurator 的設定（JSON 內容）：cams[0] 為參考相機，其他相機寫入相對外參。"""
    ref = cams[0]
    entries: list[dict[str, Any]] = [{"image_prefix": f"cam{ref}/", "ref_sensor": True}]
    for c in cams[1:]:
        R, t = cam_from_ref(prof, ref, c)
        # [引用] COLMAP rig 設定檔格式：cam_from_rig_rotation 為四元數 [w, x, y, z]、
        #        cam_from_rig_translation 為 [x, y, z]
        entries.append({"image_prefix": f"cam{c}/", "cam_from_rig_rotation": [float(v) for v in R_to_qvec(R)],
                        "cam_from_rig_translation": [float(v) for v in t]})
    return [{"cameras": entries}]


# ---------------------------------------------------------------- 外參一致性檢查
def two_view_rig_check(db: Path, prof: Mapping[str, Any], cams: Sequence[int],
                       pairs: Mapping[str, Mapping[int, str]], min_inliers: int = 30) -> list[dict[str, Any]]:
    """每一對（照片 = 同一組；錄影 = 時間差很小的影格，image_table.view_pairs）：
    以 cam0 與 cam{i} 的幾何驗證匹配估計相對位姿，和 rig.yaml 比較。輸出欄位 group = 對的鍵（照片即組名）。"""
    import cv2

    ref = cams[0]
    names = db_names(db)
    out: list[dict[str, Any]] = []

    def K_D(cam: int) -> tuple[np.ndarray, np.ndarray]:
        # FULL_OPENCV：fx fy cx cy k1 k2 p1 p2 k3 k4 k5 k6
        p = np.asarray(prof["cameras"][cam]["params"], np.float64)
        return np.array([[p[0], 0, p[2]], [0, p[1], p[3]], [0, 0, 1.0]]), p[4:12]

    with sqlite3.connect(db) as c:
        for cam in cams[1:]:
            R_exp, t_exp = cam_from_ref(prof, ref, cam)
            K0, D0 = K_D(ref)
            K1, D1 = K_D(cam)
            for g, files in pairs.items():
                row: dict[str, Any] = {"group": g, "cam": cam, "n_inliers": 0, "rot_deg": None, "rot_diff_deg": None,
                                       "dir_diff_deg": None}
                out.append(row)
                f0, f1 = files.get(ref), files.get(cam)
                i0 = names.get(f0) if f0 is not None else None
                i1 = names.get(f1) if f1 is not None else None
                m = db_inlier_matches(c, i0, i1) if i0 and i1 else None
                if m is None or len(m) < min_inliers:
                    row["n_inliers"] = 0 if m is None else len(m)
                    continue
                assert i0 is not None and i1 is not None
                x0, x1 = db_keypoints(c, i0)[m[:, 0]], db_keypoints(c, i1)[m[:, 1]]
                # [引用] OpenCV：cv2.undistortPoints 以標定內參把像素座標轉成去畸變的正規化座標
                n0 = cv2.undistortPoints(x0.reshape(-1, 1, 2), K0, D0).reshape(-1, 2)
                n1 = cv2.undistortPoints(x1.reshape(-1, 1, 2), K1, D1).reshape(-1, 2)
                # [引用] OpenCV：cv2.findEssentialMat（RANSAC，門檻約 1 px）+ cv2.recoverPose（cheirality 選出 R、t）
                E, mask = cv2.findEssentialMat(n0, n1, np.eye(3), cv2.RANSAC, 0.9999, 1.0 / K0[0, 0])
                if E is None or E.shape != (3, 3):
                    continue
                n_ok, R, t, _ = cv2.recoverPose(E, n0, n1, np.eye(3), mask=mask)
                row.update({"n_inliers": int(n_ok), "rot_deg": rot_angle_deg(R),
                            "rot_diff_deg": rot_angle_deg(R @ R_exp.T), "dir_diff_deg": dir_angle_deg(t, t_exp)})
    return out


def model_rig_check(model: Model, prof: Mapping[str, Any], cams: Sequence[int],
                    pairs: Mapping[str, Mapping[int, str]] | None = None) -> dict[str, dict[str, Any]]:
    """不加 rig 的重建中，每一對 cam_i 相對 cam0 的位姿（BA 後，比兩視估計精確），和 rig.yaml 比較。

    pairs：影像對（image_table.view_pairs）；None = 依檔名主幹分組（照片模式，同原版）。
    """
    ref = cams[0]
    by: dict[str, dict[int, Image]] = {}
    if pairs is None:
        for im in model.images.values():
            cam_dir, fname = im.name.split("/", 1)
            by.setdefault(Path(fname).stem, {})[int(cam_dir[3:])] = im
    else:
        by_name = {im.name: im for im in model.images.values()}
        for key, files in pairs.items():
            d = {c: by_name[f] for c, f in files.items() if f in by_name}
            if d:
                by[key] = d
    res: dict[str, dict[str, Any]] = {}
    for cam in cams[1:]:
        R_exp, t_exp = cam_from_ref(prof, ref, cam)
        rot, rdiff, ddiff, base = [], [], [], []
        for d in by.values():
            if ref not in d or cam not in d:
                continue
            R0, R1 = d[ref].R(), d[cam].R()
            R = R1 @ R0.T
            t = d[cam].tvec - R @ d[ref].tvec
            rot.append(rot_angle_deg(R))
            rdiff.append(rot_angle_deg(R @ R_exp.T))
            ddiff.append(dir_angle_deg(t, t_exp))
            base.append(float(np.linalg.norm(t)))
        if rot:
            res[f"cam{cam}"] = {"n_groups": len(rot), "rot_deg_median": float(np.median(rot)),
                                "rig_yaml_rot_deg": rot_angle_deg(R_exp),
                                "rot_diff_deg_median": float(np.median(rdiff)),
                                "rot_diff_deg_max": float(np.max(rdiff)),
                                "dir_diff_deg_median": float(np.median(ddiff)),
                                "baseline_spread_pct": float(np.std(base) / np.median(base) * 100)}
    return res


def rig_drift(model: Model, prof: Mapping[str, Any], cams: Sequence[int], pairs: Mapping[str, Mapping[int, str]],
              session_of: Mapping[str, str]) -> list[dict[str, Any]]:
    """不加 rig 的重建中，每一段錄影、每一顆鏡頭的角度相對 rig.yaml 偏了多少（PLAN.md 第 5.30 節）。

    - offset_deg：該段「cam_i 相對 cam0 的旋轉」的平均和 rig.yaml 的角度差；spread_deg：各組離平均的角度（中位數）。
      offset 大、spread 小 = 鏡頭真的移動了；兩者都大 = 位置算得不準，不能判斷。
    - 算錯的影像會差很多：先找「離其他組最近」的一組當中心，離中心 > OUTLIER_DEG 的不算（n_outlier）。
      不直接和 rig.yaml 比，鏡頭偏很多時才不會把正確的組當成算錯的。
    - 段的順序 = pairs 的順序（依時間）；session_of：影像名稱 → 錄影名稱。
    """
    ref = cams[0]
    by_name = {im.name: im for im in model.images.values()}
    diffs: dict[tuple[str, int], list[np.ndarray]] = {}
    expected = {c: cam_from_ref(prof, ref, c)[0] for c in cams[1:]}
    for files in pairs.values():
        f0 = files.get(ref)
        if f0 is None or f0 not in by_name:
            continue
        R0 = by_name[f0].R()
        for c in cams[1:]:
            f = files.get(c)
            if f is not None and f in by_name:
                diffs.setdefault((session_of.get(f0, ""), c), []).append(by_name[f].R() @ R0.T @ expected[c].T)
    out = []
    for (session, cam), rows in diffs.items():
        D = np.stack(rows)
        # 兩個旋轉的夾角：trace(A Bᵀ) = 逐元素相乘的和；一次算出全部兩兩的角度
        flat = D.reshape(len(D), 9)
        angles = np.degrees(np.arccos(np.clip((flat @ flat.T - 1) / 2, -1, 1)))
        center = int(np.argmin(np.median(angles, axis=1)))
        keep = angles[center] <= OUTLIER_DEG
        # 旋轉的平均：矩陣相加後投影回旋轉矩陣（Hartley et al., Rotation Averaging, IJCV 2013 的 chordal L2 平均）
        U, _, Vt = np.linalg.svd(D[keep].sum(0))
        M = U @ np.diag([1.0, 1.0, float(np.sign(np.linalg.det(U @ Vt)))]) @ Vt
        spread = [rot_angle_deg(d @ M.T) for d in D[keep]]
        out.append({"session": session, "cam": cam, "n": int(keep.sum()), "n_outlier": int((~keep).sum()),
                    "offset_deg": rot_angle_deg(M), "spread_deg": float(np.median(spread))})
    return out


def moved_lenses(rows: Sequence[Mapping[str, Any]], max_offset_deg: float) -> list[Mapping[str, Any]]:
    """rig_drift 的結果中，判斷為移動過的鏡頭：組數夠、偏移超過上限，而且明顯大於各組之間的散布。"""
    return [r for r in rows if r["n"] >= DRIFT_MIN_PAIRS and r["offset_deg"] > max_offset_deg
            and r["offset_deg"] > DRIFT_SPREAD_RATIO * r["spread_deg"]]


# ---------------------------------------------------------------- 配對清單
def sequential_pairs(groups: Sequence[str], cams: Sequence[int], overlap: int) -> list[tuple[str, str]]:
    """前後 overlap 組內、所有相機兩兩配對（含同一組的不同相機）。"""
    pairs: list[tuple[str, str]] = []
    for i, g in enumerate(groups):
        for j in range(i, min(len(groups), i + overlap + 1)):
            for ca in cams:
                for cb in cams:
                    if j == i and cb <= ca:
                        continue
                    pairs.append((f"cam{ca}/{g}.jpg", f"cam{cb}/{groups[j]}.jpg"))
    return pairs


def time_pairs(images: Sequence[tuple[str, int, float]], overlap: int,
               cross_window_s: float, sessions: Mapping[str, str | None] | None = None) -> list[tuple[str, str]]:
    """錄影的 sequential 配對清單（M6b）：images = (COLMAP 影像名稱, 相機, 秒)。

    - 同一台相機依時間排序，前後 overlap 張內兩兩配對（片段之間的空檔不斷開：空檔前後的影格照樣相鄰）；
    - 兩台之間時間差 ≤ cross_window_s 的影格配對。
    - sessions（M6d）：影像名稱 → 錄影 session；給了時上面兩種配對都只在同一段內（各段之間靠迴路偵測）。
      省略或全部同一段時，結果與 M6d 之前相同。
    結果去掉重複，依名稱排序（每對內名稱小的在前）。
    """
    sess = sessions or {}
    by_session: dict[str, list[tuple[str, int, float]]] = {}
    for name, cam, t in images:
        by_session.setdefault(sess.get(name) or "", []).append((name, cam, t))
    out: set[tuple[str, str]] = set()
    for part in by_session.values():
        out |= _time_pairs_one(part, overlap, cross_window_s)
    return sorted(out)


def _time_pairs_one(images: Sequence[tuple[str, int, float]], overlap: int,
                    cross_window_s: float) -> set[tuple[str, str]]:
    """一段錄影的配對（time_pairs 的本體）。"""
    by: dict[int, list[tuple[float, str]]] = {}
    for name, cam, t in images:
        by.setdefault(int(cam), []).append((float(t), name))
    for v in by.values():
        v.sort()
    out: set[tuple[str, str]] = set()

    def add(a: str, b: str) -> None:
        if a != b:
            out.add((a, b) if a < b else (b, a))

    for v in by.values():
        for i in range(len(v)):
            for j in range(i + 1, min(len(v), i + overlap + 1)):
                add(v[i][1], v[j][1])
    cams = sorted(by)
    for ai, ca in enumerate(cams):
        for cb in cams[ai + 1:]:
            va, vb = by[ca], by[cb]
            lo = 0
            for t, name in va:                       # 兩指標：vb 依時間排序
                while lo < len(vb) and vb[lo][0] < t - cross_window_s:
                    lo += 1
                k = lo
                while k < len(vb) and vb[k][0] <= t + cross_window_s:
                    add(name, vb[k][1])
                    k += 1
    return out
