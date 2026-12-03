"""S9：尺度與座標對齊（伺服器端）—— 以桌上的 ChArUco 板把 SfM 模型轉成公尺、Y 軸朝上、原點在板子中心

用途：
  在 S8 的去畸變影像上偵測 ChArUco 角點，用 S8 的相機位姿三角化，再以 Umeyama 求相似轉換（尺度 s、旋轉 R、平移 t），
  把相機位姿與稀疏點全部轉到板子座標（公尺、Y 朝上），並產生 gsplat 直接使用的 dataset/（影像 + 二進位模型）。

輸入：
  output/08_sfm/<scene>/<run>/（預設 latest.txt，可用 --input-run 指定）：undistorted/images/、sparse_txt/
  config/board.yaml、config/params.yaml 的 align、config/scenes/<scene>.yaml 的 align、config/rig.yaml（實測相機間距）

輸出（output/09_align/<scene>/run_*/）：
  dataset/images/cam0__group_00001.jpg、dataset/sparse/0/*.bin   S10 gsplat 的 --data-dir（影像為硬連結）
  sparse_aligned/                                               對齊後的模型（COLMAP txt，公尺、Y 朝上）
  alignment.json、corners.csv、detections.csv、align_check.jpg、detect_sample.jpg
  stats.json、checks.json、timing.json、config_used.yaml、run.log

範例：
  python S9/align.py --scene box_001
  python S9/align.py --scene box_001 --input-run run_20261203_084228

結束碼：0 = 通過（角點數、方格邊長誤差、對齊殘差、相機高度，更新 latest.txt）；2 = 未通過；1 = 執行錯誤。
GPU：本步驟運算量很小（角點偵測 + 數百個角點三角化），全部在 CPU 上執行。

座標定義（CLAUDE.md 第 3 節）：
  板子座標（OpenCV：x 右、y 下、z 指向板子背面 = 桌面下方，單位 mm）→ 世界座標 = BOARD_TO_YUP ·（板子座標 − 原點）/ 1000
  即 世界 x = 板子 x、世界 y = −板子 z（朝上）、世界 z = 板子 y；原點 = 板子中心（align.origin: board_center）或第一個角點（board_corner）。

程式來源：
  ① 外部套件 / GitHub 倉庫（只呼叫函式，未複製外部原始碼）
     - OpenCV（opencv-python 4.11）：cv2.aruco 的 ChArUco 偵測（經 common/core/charuco.py）、cv2.imdecode、
       cv2.circle / cv2.line / cv2.polylines / cv2.rectangle / cv2.putText（檢查圖）
     - NumPy；Python concurrent.futures.ThreadPoolExecutor（平行偵測）
     - 方法：相似轉換 Umeyama, "Least-squares estimation of transformation parameters between two point patterns,"
       TPAMI 1991；多視角 DLT 三角化（Hartley & Zisserman, Multiple View Geometry）—— 兩者實作在 common/core/geometry.py
  ② 本專題既有模組（先前階段撰寫）
     - common/core/step.py：Step、main_guard；common/core/io_utils.py：imread、imwrite、link_or_copy、load_json、save_csv、save_json、rel
     - common/core/geometry.py：umeyama、triangulate_dlt、project、transform_pose、R_to_qvec、BOARD_TO_YUP
     - common/core/colmap_txt.py：read_model、write_model、write_model_bin（本階段新增）、model_stats
     - common/core/charuco.py（本階段新增）：CharucoBoard（同 common/pi_calib.py CalibBoard 的做法）
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - 偵測流程與像素座標慣例換算、逐一剔除最大誤差觀測的三角化、目標座標建立、
       各項檢查（方格邊長、對齊殘差、相機高度、相機間距尺度）、模型轉換與 dataset 改名、檢查圖
"""
from __future__ import annotations

import dataclasses
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.core.charuco import CharucoBoard  # noqa: E402
from common.core.colmap_txt import Model, model_stats, read_model, write_model, write_model_bin  # noqa: E402
from common.core.geometry import BOARD_TO_YUP, R_to_qvec, project, transform_pose, triangulate_dlt, umeyama  # noqa: E402
from common.core.io_utils import imread, imwrite, link_or_copy, load_json, rel, save_csv, save_json  # noqa: E402
from common.core.step import Step, main_guard  # noqa: E402

CAM_COLORS = [(200, 110, 30), (30, 140, 255), (60, 170, 60), (170, 60, 170)]   # BGR：cam0 藍、cam1 橘


# ---------------------------------------------------------------- 三角化
def intrinsics(cam) -> np.ndarray:
    if cam.model not in ("PINHOLE", "SIMPLE_PINHOLE"):
        raise ValueError(f"S9 需要去畸變後的 PINHOLE 模型，收到 {cam.model}（請用 S8 的 sparse_txt/）")
    return cam.K()


def triangulate_corner(obs: list[tuple[int, np.ndarray]], P: dict, Rt: dict, min_views: int, max_err: float):
    """多視角 DLT；每次剔除重投影誤差最大的觀測，直到全部 ≤ max_err 或剩不到 min_views 張。"""
    use = list(obs)
    while len(use) >= min_views:
        X = triangulate_dlt([P[i] for i, _ in use], [xy for _, xy in use])
        errs = np.array([np.linalg.norm(project(P[i], X) - xy) for i, xy in use])
        depth_ok = all((Rt[i][0] @ X + Rt[i][1])[2] > 0 for i, _ in use)      # 點要在每台相機前方
        w = int(np.argmax(errs))
        if depth_ok and errs[w] <= max_err:
            return X, errs, use
        use.pop(w)
    return None


# ---------------------------------------------------------------- 模型轉換
def transform_model(model: Model, s: float, R: np.ndarray, t: np.ndarray, rename=None) -> Model:
    """X' = s·R·X + t 套用到相機位姿與 3D 點；rename(name) 可同時改影像名稱。"""
    images = {}
    for iid, im in model.images.items():
        R_new, t_new = transform_pose(im.R(), im.tvec, s, R, t)
        images[iid] = dataclasses.replace(im, qvec=R_to_qvec(R_new), tvec=np.asarray(t_new, np.float64),
                                          name=rename(im.name) if rename else im.name)
    points = {pid: dataclasses.replace(p, xyz=s * (R @ p.xyz) + t) for pid, p in model.points.items()}
    return Model(dict(model.cameras), images, points)


# ---------------------------------------------------------------- 檢查圖
def draw_check(model: Model, corners_w: np.ndarray, outline_w: np.ndarray, crop: dict | None, path: Path,
               panel: int = 700) -> None:
    """左：俯視圖（x 向右、z 向下）；右：側視圖（x 向右、y 向上）。單位公尺。"""
    ims = sorted(model.images.values(), key=lambda im: im.name)
    C = np.array([im.center() for im in ims]) if ims else np.zeros((0, 3))
    pts = np.array([p.xyz for p in model.points.values()]) if model.points else np.zeros((0, 3))
    ref = np.vstack([C, outline_w]) if len(C) else outline_w
    lo, hi = ref.min(0), ref.max(0)
    pad = 0.15 * float((hi - lo).max())
    lo, hi = lo - pad, hi + pad
    if len(pts):
        pts = pts[np.all((pts >= lo) & (pts <= hi), 1)]
        if len(pts) > 40000:
            pts = pts[np.random.default_rng(0).choice(len(pts), 40000, replace=False)]

    def make(axes: tuple[int, int], flip_v: bool, title: str) -> np.ndarray:
        a, b = axes
        span = max(hi[a] - lo[a], hi[b] - lo[b])
        sc = (panel - 60) / max(span, 1e-9)

        def px(q):
            u = 30 + (q[a] - lo[a]) * sc
            v = (q[b] - lo[b]) * sc
            v = panel - 30 - v if flip_v else 30 + v
            return int(round(u)), int(round(v))

        img = np.full((panel, panel, 3), 255, np.uint8)
        for q in pts:
            cv2.circle(img, px(q), 1, (180, 180, 180), -1)
        if crop:
            q0, q1 = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
            cv2.rectangle(img, px(q0), px(q1), (220, 120, 0), 1)
        poly = np.array([px(q) for q in np.vstack([outline_w, outline_w[:1]])], np.int32)
        cv2.polylines(img, [poly], False, (0, 170, 0), 2)
        for q in corners_w:
            cv2.circle(img, px(q), 2, (0, 0, 230), -1)
        for im, c in zip(ims, C):
            cam = int(im.name.split("/")[0].split("__")[0].replace("cam", "") or 0)
            cv2.circle(img, px(c), 4, CAM_COLORS[cam % len(CAM_COLORS)], -1, cv2.LINE_AA)
        origin = px(np.zeros(3))
        cv2.drawMarker(img, origin, (0, 0, 0), cv2.MARKER_CROSS, 14, 1)
        bar = int(round(0.1 * sc))                                 # 10 cm 比例尺
        cv2.line(img, (30, panel - 12), (30 + bar, panel - 12), (0, 0, 0), 2)
        cv2.putText(img, "10 cm", (36 + bar, panel - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        cv2.putText(img, title, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
        return img

    top = make((0, 2), False, "top view: x right, z down (green = board, blue box = crop, red = corners)")
    side = make((0, 1), True, "side view: x right, y up (table = y 0)")
    imwrite(path, np.hstack([top, np.full((panel, 6, 3), 90, np.uint8), side]))


# ---------------------------------------------------------------- 主程式
def main() -> int:
    step = Step("align", __doc__)
    log, P_, root, run = step.log, step.params, step.root, step.run_dir
    scene = step.cfg["scene"]
    acfg = scene.get("align") or {}
    mode = acfg.get("mode", "charuco")
    if mode == "floor":
        return step.fail("align.mode: floor（教室地面對齊）是下一階段的功能，本階段尚未實作")
    if mode not in ("charuco", "none"):
        return step.fail(f"align.mode 只支援 charuco / none（floor 為下一階段）：{mode}")

    up = step.upstream("sfm")
    sfm_stats = load_json(up / "stats.json")
    und_img = up / sfm_stats.get("undistorted_dir", "undistorted") / "images"
    model = read_model(up / sfm_stats.get("sparse_txt", "sparse_txt"))
    log.info(f"S8 模型：{len(model.images)} 張影像、{len(model.points)} 個 3D 點（{rel(und_img, root)}）")
    K = {cid: intrinsics(c) for cid, c in model.cameras.items()}
    Rt = {iid: (im.R(), im.tvec) for iid, im in model.images.items()}
    Pm = {iid: K[im.camera_id] @ np.hstack([im.R(), im.tvec.reshape(3, 1)]) for iid, im in model.images.items()}

    board = CharucoBoard(step.cfg["board"])
    stats: dict = {"input_run": up.name, "mode": mode, "n_images": len(model.images),
                   "board": {k: step.cfg["board"].get(k) for k in ("name", "dictionary", "squares_x", "squares_y",
                                                                   "square_length_mm", "marker_length_mm")}}
    s, R, t = 1.0, np.eye(3), np.zeros(3)
    corners_w = np.zeros((0, 3))

    if mode == "charuco":
        # ---- 1. 偵測
        ims = sorted(model.images.values(), key=lambda im: im.name)
        max_n = int(P_.get("max_images", 300))
        if len(ims) > max_n:
            ims = [ims[i] for i in np.linspace(0, len(ims) - 1, max_n).round().astype(int)]

        def detect(im):
            gray = imread(und_img / im.name, cv2.IMREAD_GRAYSCALE)
            if gray is None:
                return im.id, None, None
            c, ids = board.detect(gray)
            return im.id, c + 0.5, ids        # OpenCV 以像素中心為整數座標；COLMAP 以左上角為 (0, 0) → +0.5

        with step.stage("偵測 ChArUco"):
            with ThreadPoolExecutor(int(P_.get("detect_workers", 8))) as ex:
                det = list(ex.map(detect, ims))
        missing = [model.images[i].name for i, c, _ in det if c is None]
        if missing:
            return step.fail(f"讀不到去畸變影像 {len(missing)} 張，例：{missing[:3]}")
        det_rows = [{"image": model.images[i].name, "n_corners": len(ids)} for i, _, ids in det]
        save_csv(run / "detections.csv", det_rows)
        obs: dict[int, list] = {}
        for iid, c, ids in det:
            for xy, cid in zip(c, ids):
                obs.setdefault(int(cid), []).append((iid, xy))
        n_with = sum(1 for r in det_rows if r["n_corners"] > 0)
        log.info(f"偵測：{n_with}/{len(det)} 張影像看到板子，共 {sum(r['n_corners'] for r in det_rows)} 個角點觀測、"
                 f"{len(obs)}/{board.n_corners} 個不同角點")
        best = max(det, key=lambda d: len(d[2]))
        if len(best[2]):
            img = imread(und_img / model.images[best[0]].name)
            for xy in best[1] - 0.5:
                cv2.circle(img, (int(round(xy[0])), int(round(xy[1]))), 6, (0, 0, 255), 2)
            cv2.putText(img, f"{model.images[best[0]].name}: {len(best[2])} corners", (20, 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 255), 3)
            imwrite(run / "detect_sample.jpg", cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2)))

        # ---- 2. 三角化
        min_views, max_err = int(P_.get("min_views", 3)), float(P_.get("max_corner_reproj_px", 2.0))
        tri: dict[int, tuple] = {}
        with step.stage("三角化角點"):
            for cid, o in sorted(obs.items()):
                if len(o) >= min_views:
                    r = triangulate_corner(o, Pm, Rt, min_views, max_err)
                    if r is not None:
                        tri[cid] = r
        ids = sorted(tri)
        min_corners = int(P_.get("min_corners", 8))
        ok_n = step.check("三角化角點數", len(ids) >= min_corners,
                          f"{len(ids)} 個（≥ {min_corners}；被 ≥ {min_views} 張看到且重投影 ≤ {max_err} px）")
        stats.update({"n_images_with_board": n_with, "n_corner_ids_detected": len(obs), "n_corners_triangulated": len(ids)})
        if not ok_n:
            return step.finish(stats)

        # ---- 3. 相似轉換
        src = np.array([tri[i][0] for i in ids])
        origin_mode = acfg.get("origin", "board_center")
        origin = board.center_mm if origin_mode == "board_center" else board.obj_all[0]
        to_world = lambda q_mm: ((BOARD_TO_YUP @ ((np.atleast_2d(q_mm) - origin) / 1000.0).T).T)  # noqa: E731
        dst = to_world(board.obj_all[ids])
        s, R, t = umeyama(src, dst)
        corners_w = s * (R @ src.T).T + t
        resid_mm = np.linalg.norm(corners_w - dst, axis=1) * 1000
        rms = float(np.sqrt(np.mean(resid_mm ** 2)))
        pairs = board.neighbor_pairs(ids)
        idx = {cid: k for k, cid in enumerate(ids)}
        sq = np.array([np.linalg.norm(corners_w[idx[a]] - corners_w[idx[b]]) * 1000 for a, b in pairs])
        sq_med = float(np.median(sq)) if len(sq) else float("nan")
        sq_err = abs(sq_med - board.square_mm) / board.square_mm * 100 if len(sq) else float("nan")
        flat_mm = float(np.std(corners_w[:, 1]) * 1000)
        log.info(f"相似轉換：尺度 s = {s:.6f}（SfM 單位 → 公尺），旋轉 {np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1))):.1f}°")

        max_sq, max_rms = float(P_.get("max_square_err_pct", 1.0)), float(P_.get("max_rms_mm", 1.5))
        step.check("方格邊長", len(sq) > 0 and sq_err < max_sq,
                   f"相鄰角點距離中位數 {sq_med:.3f} mm（實際 {board.square_mm} mm，誤差 {sq_err:.2f}% < {max_sq}%；{len(sq)} 對）")
        step.check("角點對齊殘差", rms < max_rms,
                   f"RMS {rms:.3f} mm（< {max_rms} mm），最大 {resid_mm.max():.3f} mm；板面起伏（y 標準差）{flat_mm:.3f} mm")
        save_csv(run / "corners.csv", [
            {"id": cid, "n_views": len(tri[cid][2]), "reproj_mean_px": float(tri[cid][1].mean()),
             "reproj_max_px": float(tri[cid][1].max()), "x_sfm": src[k][0], "y_sfm": src[k][1], "z_sfm": src[k][2],
             "x_m": corners_w[k][0], "y_m": corners_w[k][1], "z_m": corners_w[k][2],
             "x_board_mm": board.obj_all[cid][0], "y_board_mm": board.obj_all[cid][1], "resid_mm": resid_mm[k]}
            for k, cid in enumerate(ids)])
        stats.update({"scale": s, "square_median_mm": sq_med, "square_err_pct": sq_err, "n_square_pairs": len(sq),
                      "resid_rms_mm": rms, "resid_max_mm": float(resid_mm.max()), "board_flatness_mm": flat_mm,
                      "corner_views_median": float(np.median([len(tri[c][2]) for c in ids])),
                      "corner_reproj_mean_px": float(np.mean([tri[c][1].mean() for c in ids]))})
    else:
        log.warning("align.mode: none → 不對齊，模型原樣輸出（尺度與方向仍是 SfM 的任意值）")
        step.check("對齊", False, "align.mode: none，未對齊", warn_only=True)

    # ---- 4. 套用轉換
    with step.stage("套用轉換與輸出"):
        aligned = transform_model(model, s, R, t)
        write_model(aligned, run / "sparse_aligned")
        flat = lambda n: n.replace("/", "__")  # noqa: E731
        ds = run / "dataset"
        for im in aligned.images.values():
            link_or_copy(und_img / im.name, ds / "images" / flat(im.name))
        write_model_bin(dataclasses.replace(aligned, images={i: dataclasses.replace(im, name=flat(im.name))
                                                             for i, im in aligned.images.items()}),
                        ds / "sparse" / "0")

    # ---- 5. 相機高度、相機間距尺度檢查
    C = {im.name: im.center() for im in aligned.images.values()}
    heights = np.array([c[1] for c in C.values()])
    min_h = float(P_.get("min_camera_height_m", 0.0))
    if mode == "charuco":
        step.check("相機在桌面上方", float(np.median(heights)) > min_h,
                   f"相機高度中位數 {np.median(heights):.3f} m（範圍 {heights.min():.3f}–{heights.max():.3f} m，需 > {min_h} m）")
    by: dict[str, dict[str, np.ndarray]] = {}
    for name, c in C.items():
        cam, g = name.split("/", 1)
        by.setdefault(g, {})[cam] = c
    cams = sorted({name.split("/", 1)[0] for name in C})
    prof = (step.cfg.get("rig") or {}).get("profiles", {}).get(scene.get("profile") or "", {})
    meas = prof.get("baseline_measured_mm")             # config/rig.yaml（S3 標定時捲尺實測）
    if len(cams) >= 2 and mode == "charuco":
        d = [np.linalg.norm(v[cams[0]] - v[cams[1]]) * 1000 for v in by.values() if cams[0] in v and cams[1] in v]
        base = float(np.median(d)) if d else float("nan")
        stats["baseline_from_model_mm"] = base
        if meas:
            err = abs(base - float(meas)) / float(meas) * 100
            lim = float(P_.get("baseline_check_max_err_pct", 2.0))
            stats.update({"baseline_measured_mm": float(meas), "baseline_err_pct": err})
            step.check("相機間距尺度（獨立檢查）", err <= lim,
                       f"模型中 {cams[0]}–{cams[1]} 距離中位數 {base:.1f} mm vs 實測 {float(meas):.1f} mm，誤差 {err:.2f}%（≤ {lim}%）",
                       warn_only=True)
        else:
            log.info(f"模型中 {cams[0]}–{cams[1]} 距離中位數 {base:.1f} mm（沒有實測相機間距，不比較）")

    outline_w = (BOARD_TO_YUP @ ((board.outline_mm() - (board.center_mm if acfg.get("origin", "board_center") == "board_center"
                                                          else board.obj_all[0])) / 1000.0).T).T
    draw_check(aligned, corners_w, outline_w, scene.get("crop"), run / "align_check.jpg")

    M = np.eye(4)
    M[:3, :3], M[:3, 3] = s * R, t
    alignment = {"mode": mode, "origin": acfg.get("origin", "board_center"), "units": "meter",
                 "axes": "x = 板子 x、y = 朝上（垂直板面）、z = 板子 y", "s": s, "R": R, "t": t,
                 "matrix_world_from_sfm": M, "board_to_yup": BOARD_TO_YUP, "input_run": up.name,
                 **{k: stats.get(k) for k in ("square_err_pct", "resid_rms_mm", "baseline_err_pct", "n_corners_triangulated")}}
    save_json(run / "alignment.json", alignment)
    ms = model_stats(aligned)
    stats.update({"camera_height_median_m": float(np.median(heights)), "camera_height_range_m": [float(heights.min()),
                                                                                                 float(heights.max())],
                  "n_points3D": ms["n_points"], "mean_reproj_px": ms["mean_reproj_px"],
                  "dataset_dir": "dataset", "sparse_aligned": "sparse_aligned"})
    log.info(f"輸出：{rel(ds, root)}（S10 --data-dir）、{rel(run / 'sparse_aligned', root)}、align_check.jpg")
    return step.finish(stats)


if __name__ == "__main__":
    main_guard(main)
