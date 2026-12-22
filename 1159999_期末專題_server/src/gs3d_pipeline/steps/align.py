"""align：以桌上的 ChArUco 板把 SfM 模型轉成公尺、Y 軸朝上、原點在板子中心（說明：docs/steps/align.md）。

    gs3d run align --scene box_001 [--input-run <sfm 的 run>]

在 sfm 的去畸變影像上偵測 ChArUco 角點 → 用 sfm 的位姿三角化 → Umeyama 相似轉換（s、R、t）→
套用到相機位姿與稀疏點，並產生 gsplat 直接使用的 dataset/（影像 + 二進位模型）。
座標：世界 = BOARD_TO_YUP ·（板子座標 − 原點）/ 1000；原點 = 板子中心（align.origin: board_center）或第一個角點。
GPU：運算量很小（角點偵測 + 數百個角點三角化），全部在 CPU 上執行（同原版）。

程式來源：
  ① OpenCV（opencv-python 4.11）cv2.circle、cv2.putText、cv2.resize（偵測示意圖）；NumPy；
     Python concurrent.futures.ThreadPoolExecutor（平行偵測）
     方法：Umeyama, TPAMI 1991（相似轉換）；多視角 DLT 三角化（Hartley & Zisserman）——實作在 core/geometry.py
  ② 移植自原資料夾 S9/align.py 的 main()（2026-12-12，流程、檢查、門檻、CSV 欄位與 stats 鍵不變）；
     core/alignment.py、core/charuco.py、core/geometry.py、core/colmap_model.py、core/plots.py、core/images.py、
     core/views.py（flat_name：攤平的檔名，與測試視角共用）、
     runtime（StepContext、save_csv、link_or_copy、write_json_atomic）、
     steps/_runs.py（auto_crop_of_points、describe_crop：crop: auto，M6c）
  ③ 自行撰寫（原資料夾撰寫）：偵測流程與像素座標慣例換算、目標座標、各項檢查、dataset 改名；
     M6c（2026-12-13）：crop: auto 時計算自動裁切框並畫在 align_check.jpg；
     M6b（2026-12-13）：相機間距改用 core/image_table.py 的 view_pairs（照片依組、錄影依時間差），
     影像清單存為 input_images.csv 給 train；
     M6d（2026-12-15）：多段錄影時 stats 列出各段在模型中的張數；
     M6e（2026-12-16）：自動裁切框的 x、z 用相機位置（steps/_runs.py 的 camera_centers）；
     「三角化角點數」標為必要條件（required，流程中未過時停止）；
     M7b（2026-12-16）：自動裁切框依場景 type（room 用教室的做法）；align_check 圖的範圍包含教室的框
     M9b（2026-12-18）：B0397 的相機間距（rig.yaml 的實測值是 {另一顆: mm}）：cam0 和每一顆各一項檢查
     （quad_baselines，只警告、門檻不變）；USB（實測值是數字）的檢查、訊息與 stats 不變；
     2026-12-22（PLAN.md 第 5.30 節）：抽樣中看到板子的影像太少時，其餘影像也找（min_board_images）
"""

from __future__ import annotations

import argparse
import dataclasses
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Crop, Gs3dConfig
from gs3d_pipeline.core.alignment import intrinsics, transform_model, triangulate_corner
from gs3d_pipeline.core.charuco import CharucoBoard
from gs3d_pipeline.core.colmap_model import Image, model_stats, read_model, write_model, write_model_bin
from gs3d_pipeline.core.geometry import BOARD_TO_YUP, umeyama
from gs3d_pipeline.core.image_table import (
    INPUT_TABLE,
    cams_of,
    is_video,
    pair_dt_s,
    save_table,
    sessions_of,
    view_pairs,
)
from gs3d_pipeline.core.images import imread, imwrite
from gs3d_pipeline.core.plots import board_outline_world, draw_align_check
from gs3d_pipeline.core.views import flat_name
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import link_or_copy, read_json, save_csv, write_json_atomic
from gs3d_pipeline.runtime.run import is_imported
from gs3d_pipeline.steps._runs import auto_crop_of_points, camera_centers, describe_crop, image_table_of
from gs3d_pipeline.steps.base import StepDef

BOARD_STAT_KEYS = ("name", "dictionary", "squares_x", "squares_y", "square_length_mm", "marker_length_mm")


def quad_baselines(ctx: StepContext, lim: float, C: Mapping[str, np.ndarray],
                   cam_pairs: Mapping[str, Mapping[int, str]], cams: list[str], meas: Mapping[Any, Any],
                   stats: dict[str, Any]) -> None:
    """B0397（M9b）：cam0 和其他每一顆各比一次「模型中同組距離的中位數 vs 實測」（只警告，門檻同 USB）。

    rig.yaml 的 baseline_measured_mm = {另一顆: mm}（Pi P5c，rig 原點 = cam0，不串接）。
    stats：baselines = {"cam<b>": {model_mm, n_groups, measured_mm, err_pct}}；
    baseline_err_pct = 有實測值的各對中最大的誤差（evaluate、sfm_sweep 照舊讀這個鍵）。
    """
    log = ctx.log
    measured = {int(k): v for k, v in meas.items()}
    if "cam0" not in cams:
        log.info("模型中沒有 cam0 的影像：B0397 的相機間距以 cam0 為準，不比較")
        return
    rows: dict[str, dict[str, Any]] = {}
    for name in cams:
        b = int(name[3:])
        if b == 0:
            continue
        used = [v for v in cam_pairs.values() if v.get(0) in C and v.get(b) in C]
        d = [float(np.linalg.norm(C[v[0]] - C[v[b]])) * 1000 for v in used]
        base = float(np.median(d)) if d else float("nan")
        row: dict[str, Any] = {"model_mm": base, "n_groups": len(d)}
        mv = measured.get(b)
        if mv:
            err = abs(base - float(mv)) / float(mv) * 100
            row.update(measured_mm=float(mv), err_pct=err)
            ctx.check(f"相機間距尺度 cam0–cam{b}（獨立檢查）", err <= lim,
                      f"模型中 cam0–cam{b} 距離中位數 {base:.1f} mm（{len(d)} 組）vs 實測 {float(mv):.1f} mm，"
                      f"誤差 {err:.2f}%（≤ {lim}%）", warn_only=True)
        else:
            log.info(f"模型中 cam0–cam{b} 距離中位數 {base:.1f} mm（{len(d)} 組；"
                     "rig.yaml 沒有這一對的實測值，不比較）")
        rows[name] = row
    stats["baselines"] = rows
    errs = [r["err_pct"] for r in rows.values() if "err_pct" in r]
    if errs:
        stats["baseline_err_pct"] = max(errs)


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    import cv2

    P = cfg.params.align
    assert cfg.scene is not None
    scene = cfg.scene
    mode = scene.align.mode
    origin_mode = scene.align.origin
    log = ctx.log
    run_dir = ctx.run_dir
    board_cfg: dict[str, Any] = dict(ctx.config["board"])

    up = ctx.upstream("sfm")
    sfm_stats = read_json(up / "stats.json")
    und_img = up / sfm_stats.get("undistorted_dir", "undistorted") / "images"
    model = read_model(up / sfm_stats.get("sparse_txt", "sparse_txt"))
    allow_link = not is_imported(up)       # 上游是原資料夾的 run 時不建立指向原資料夾的硬連結（data_contracts 第 8 節）
    log.info(f"sfm 模型：{len(model.images)} 張影像、{len(model.points)} 個 3D 點（{ctx.paths.rel(und_img)}）")
    # 影像清單（M6b）：sfm 的 input_images.csv；匯入的原版 run 沒有時依去畸變影像重建（同原版依檔名分組）。
    # 存一份到本 run，給 train 讀（錄影的整段留出依 t_s）
    table = image_table_of(up, f"{sfm_stats.get('undistorted_dir', 'undistorted')}/images", INPUT_TABLE)
    save_table(run_dir / INPUT_TABLE, table)
    try:
        K = {cid: intrinsics(c) for cid, c in model.cameras.items()}
    except ValueError as e:
        raise InputError(str(e)) from e
    Rt = {iid: (im.R(), im.tvec) for iid, im in model.images.items()}
    Pm = {iid: K[im.camera_id] @ np.hstack([im.R(), im.tvec.reshape(3, 1)]) for iid, im in model.images.items()}

    board = CharucoBoard(board_cfg)
    stats: dict[str, Any] = {"input_run": up.name, "mode": mode, "n_images": len(model.images),
                             "board": {k: board_cfg.get(k) for k in BOARD_STAT_KEYS}}
    s, R, t = 1.0, np.eye(3), np.zeros(3)
    corners_w = np.zeros((0, 3))

    if mode == "charuco":
        # ---- 1. 偵測
        ims = sorted(model.images.values(), key=lambda im: im.name)
        max_n = P.max_images
        rest: list[Image] = []                       # 抽樣沒選到的影像；看到板子的太少時再找
        if len(ims) > max_n:
            picked = set(np.linspace(0, len(ims) - 1, max_n).round().astype(int).tolist())
            rest = [im for i, im in enumerate(ims) if i not in picked]
            ims = [ims[i] for i in sorted(picked)]

        def detect(im: Image) -> tuple[int, np.ndarray | None, np.ndarray | None]:
            gray = imread(und_img / im.name, cv2.IMREAD_GRAYSCALE)
            if gray is None:
                return im.id, None, None
            c, ids = board.detect(gray)
            return im.id, c + 0.5, ids        # OpenCV 以像素中心為整數座標；COLMAP 以左上角為 (0, 0) → +0.5

        with ctx.stage("偵測 ChArUco"), ThreadPoolExecutor(P.detect_workers) as ex:
            det = list(ex.map(detect, ims))
            n_sampled = sum(1 for _, _, ids in det if ids is not None and len(ids))
            if rest and n_sampled < P.min_board_images:
                log.info(f"抽樣的 {len(ims)} 張只有 {n_sampled} 張看到板子（< {P.min_board_images}）："
                         f"改找其餘 {len(rest)} 張")
                det += list(ex.map(detect, rest))
                stats["board_search_expanded"] = {"sampled": len(ims), "found_in_sample": n_sampled}
        missing = [model.images[i].name for i, c, _ in det if c is None]
        if missing:
            raise InputError(f"讀不到去畸變影像 {len(missing)} 張，例：{missing[:3]}")
        found: list[tuple[int, np.ndarray, np.ndarray]] = []
        for i, c, ids in det:
            if c is not None and ids is not None:
                found.append((i, c, ids))
        det_rows: list[dict[str, Any]] = [{"image": model.images[i].name, "n_corners": len(ids)} for i, _, ids in found]
        save_csv(run_dir / "detections.csv", det_rows)
        obs: dict[int, list[tuple[int, np.ndarray]]] = {}
        for iid, c, ids in found:
            for xy, cid in zip(c, ids, strict=True):
                obs.setdefault(int(cid), []).append((iid, xy))
        n_with = sum(1 for r in det_rows if r["n_corners"] > 0)
        log.info(f"偵測：{n_with}/{len(det)} 張影像看到板子，共 {sum(r['n_corners'] for r in det_rows)} 個角點觀測、"
                 f"{len(obs)}/{board.n_corners} 個不同角點")
        best = max(found, key=lambda d: len(d[2]))
        if len(best[2]):
            img = imread(und_img / model.images[best[0]].name)
            if img is not None:
                for xy in best[1] - 0.5:
                    cv2.circle(img, (int(np.rint(xy[0])), int(np.rint(xy[1]))), 6, (0, 0, 255), 2)
                cv2.putText(img, f"{model.images[best[0]].name}: {len(best[2])} corners", (20, 50),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 255), 3)
                imwrite(run_dir / "detect_sample.jpg", cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2)))

        # ---- 2. 三角化
        min_views, max_err = P.min_views, P.max_corner_reproj_px
        tri: dict[int, tuple[np.ndarray, np.ndarray, list[tuple[int, np.ndarray]]]] = {}
        with ctx.stage("三角化角點"):
            for cid, o in sorted(obs.items()):
                if len(o) >= min_views:
                    r = triangulate_corner(o, Pm, Rt, min_views, max_err)
                    if r is not None:
                        tri[cid] = r
        ids_tri = sorted(tri)
        min_corners = P.min_corners
        ok_n = ctx.check("三角化角點數", len(ids_tri) >= min_corners,
                         f"{len(ids_tri)} 個（≥ {min_corners}；被 ≥ {min_views} 張看到且重投影 ≤ {max_err} px）",
                         required=True)
        stats.update({"n_images_with_board": n_with, "n_corner_ids_detected": len(obs),
                      "n_corners_triangulated": len(ids_tri)})
        if not ok_n:
            return stats

        # ---- 3. 相似轉換
        src = np.array([tri[i][0] for i in ids_tri])
        origin = board.center_mm if origin_mode == "board_center" else board.obj_all[0]

        def to_world(q_mm: np.ndarray) -> np.ndarray:
            out: np.ndarray = (BOARD_TO_YUP @ ((np.atleast_2d(q_mm) - origin) / 1000.0).T).T
            return out

        dst = to_world(board.obj_all[ids_tri])
        s, R, t = umeyama(src, dst)
        corners_w = s * (R @ src.T).T + t
        resid_mm = np.linalg.norm(corners_w - dst, axis=1) * 1000
        rms = float(np.sqrt(np.mean(resid_mm ** 2)))
        pairs = board.neighbor_pairs(ids_tri)
        idx = {cid: k for k, cid in enumerate(ids_tri)}
        sq = np.array([np.linalg.norm(corners_w[idx[a]] - corners_w[idx[b]]) * 1000 for a, b in pairs])
        sq_med = float(np.median(sq)) if len(sq) else float("nan")
        sq_err = abs(sq_med - board.square_mm) / board.square_mm * 100 if len(sq) else float("nan")
        flat_mm = float(np.std(corners_w[:, 1]) * 1000)
        log.info(f"相似轉換：尺度 s = {s:.6f}（SfM 單位 → 公尺），"
                 f"旋轉 {np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1))):.1f}°")

        max_sq, max_rms = P.max_square_err_pct, P.max_rms_mm
        ctx.check("方格邊長", len(sq) > 0 and sq_err < max_sq,
                  f"相鄰角點距離中位數 {sq_med:.3f} mm（實際 {board.square_mm} mm，"
                  f"誤差 {sq_err:.2f}% < {max_sq}%；{len(sq)} 對）")
        ctx.check("角點對齊殘差", rms < max_rms,
                  f"RMS {rms:.3f} mm（< {max_rms} mm），最大 {resid_mm.max():.3f} mm；"
                  f"板面起伏（y 標準差）{flat_mm:.3f} mm")
        save_csv(run_dir / "corners.csv", [
            {"id": cid, "n_views": len(tri[cid][2]), "reproj_mean_px": float(tri[cid][1].mean()),
             "reproj_max_px": float(tri[cid][1].max()), "x_sfm": src[k][0], "y_sfm": src[k][1], "z_sfm": src[k][2],
             "x_m": corners_w[k][0], "y_m": corners_w[k][1], "z_m": corners_w[k][2],
             "x_board_mm": board.obj_all[cid][0], "y_board_mm": board.obj_all[cid][1], "resid_mm": resid_mm[k]}
            for k, cid in enumerate(ids_tri)])
        stats.update({"scale": s, "square_median_mm": sq_med, "square_err_pct": sq_err, "n_square_pairs": len(sq),
                      "resid_rms_mm": rms, "resid_max_mm": float(resid_mm.max()), "board_flatness_mm": flat_mm,
                      "corner_views_median": float(np.median([len(tri[c][2]) for c in ids_tri])),
                      "corner_reproj_mean_px": float(np.mean([tri[c][1].mean() for c in ids_tri]))})
    else:
        ctx.warn("align.mode: none → 不對齊，模型原樣輸出（尺度與方向仍是 SfM 的任意值）")
        ctx.check("對齊", False, "align.mode: none，未對齊", warn_only=True)

    # ---- 4. 套用轉換
    with ctx.stage("套用轉換與輸出"):
        aligned = transform_model(model, s, R, t)
        write_model(aligned, run_dir / "sparse_aligned")
        ds = run_dir / "dataset"
        for im in aligned.images.values():
            link_or_copy(und_img / im.name, ds / "images" / flat_name(im.name), allow_link=allow_link)
        write_model_bin(dataclasses.replace(aligned, images={i: dataclasses.replace(im, name=flat_name(im.name))
                                                             for i, im in aligned.images.items()}),
                        ds / "sparse" / "0")
    if not allow_link:
        log.info("上游是匯入的 run：dataset/images 以複製方式輸出（不建立指向原資料夾的硬連結）")

    # ---- 5. 相機高度、相機間距尺度檢查
    C = {im.name: im.center() for im in aligned.images.values()}
    heights = np.array([c[1] for c in C.values()])
    min_h = P.min_camera_height_m
    if mode == "charuco":
        ctx.check("相機在桌面上方", float(np.median(heights)) > min_h,
                  f"相機高度中位數 {np.median(heights):.3f} m"
                  f"（範圍 {heights.min():.3f}–{heights.max():.3f} m，需 > {min_h} m）")
    # 跨相機的影像對（M6b，image_table.view_pairs）：照片 = 同一組；錄影 = 兩台時間差 ≤ baseline_pair_max_dt_ms
    video = is_video(table)
    cam_pairs = view_pairs(table, P.baseline_pair_max_dt_ms / 1000.0)
    cams = [f"cam{c}" for c in cams_of(table) if any(n.startswith(f"cam{c}/") for n in C)]
    prof = (ctx.config.get("rig") or {}).get("profiles", {}).get(scene.profile or "", {})
    meas = prof.get("baseline_measured_mm")             # configs/rig.yaml（標定時捲尺實測）
    if isinstance(meas, Mapping):                       # B0397（M9b）：每一顆和 cam0 各一個實測值
        if len(cams) >= 2 and mode == "charuco":
            quad_baselines(ctx, P.baseline_check_max_err_pct, C, cam_pairs, cams, meas, stats)
    elif len(cams) >= 2 and mode == "charuco":
        c0, c1 = int(cams[0][3:]), int(cams[1][3:])
        used = [v for v in cam_pairs.values() if v.get(c0) in C and v.get(c1) in C]
        d = [np.linalg.norm(C[v[c0]] - C[v[c1]]) * 1000 for v in used]
        base = float(np.median(d)) if d else float("nan")
        stats["baseline_from_model_mm"] = base
        how = ""
        if video:                                       # 錄影模式才加的鍵（照片模式 stats 與原版相同）
            dts = pair_dt_s(table, {str(i): {c0: v[c0], c1: v[c1]} for i, v in enumerate(used)})
            dt_med = float(np.median(dts)) * 1000 if dts else float("nan")
            stats.update({"baseline_pairs": len(d), "baseline_pair_dt_ms_median": dt_med})
            how = (f"（錄影：兩台時間差 ≤ {P.baseline_pair_max_dt_ms:g} ms 的影格 {len(d)} 對，"
                   f"時間差中位數 {dt_med:.1f} ms；相機移動時時間差會造成誤差）")
        if meas:
            err = abs(base - float(meas)) / float(meas) * 100
            lim = P.baseline_check_max_err_pct
            stats.update({"baseline_measured_mm": float(meas), "baseline_err_pct": err})
            ctx.check("相機間距尺度（獨立檢查）", err <= lim,
                      f"模型中 {cams[0]}–{cams[1]} 距離中位數 {base:.1f} mm vs 實測 {float(meas):.1f} mm，"
                      f"誤差 {err:.2f}%（≤ {lim}%）{how}", warn_only=True)
        else:
            log.info(f"模型中 {cams[0]}–{cams[1]} 距離中位數 {base:.1f} mm（沒有實測相機間距，不比較）{how}")
    if video:                                           # 錄影各段（M6d）：模型中的張數，offset_s 從 sfm 帶給 train
        offset = {str(e.get("session") or ""): e["offset_s"] for e in sfm_stats.get("sessions") or []
                  if isinstance(e, dict) and e.get("offset_s") is not None}
        sess: list[dict[str, Any]] = []
        for n in sessions_of(table):
            row: dict[str, Any] = {"session": n,
                                   "n_images": sum(1 for r in table if (r.session or "") == n and r.file in C)}
            if n in offset:
                row["offset_s"] = float(offset[n])
            sess.append(row)
        stats["sessions"] = sess
        if len(sess) > 1:
            log.info("各段在模型中的影像：" + "、".join(f"{x['session']} {x['n_images']} 張" for x in sess))

    # ---- 6. 裁切框（crop: auto 時由本次對齊後的稀疏點計算，M6c；畫在檢查圖上給使用者確認）
    crop_box: dict[str, Any] | None
    if isinstance(scene.crop, Crop):
        crop_box = scene.crop.model_dump()
    else:
        pts_w = np.array([p.xyz for p in aligned.points.values()], float).reshape(-1, 3)
        try:
            crop_box, crop_info = auto_crop_of_points(pts_w, cfg.params.crop_auto, "本次 align",
                                                      camera_centers(aligned), scene.type)   # 教室：M7b
        except InputError as e:
            crop_box = None
            ctx.warn(f"{e}（align 照常輸出；之後用到 crop 的步驟會停止）")
        else:
            log.info(describe_crop(crop_box, crop_info))
            stats.update({"crop": crop_box, "crop_auto": crop_info})

    outline_w = board_outline_world(board_cfg, origin_mode)        # 與上面 to_world 同一個原點
    imwrite(run_dir / "align_check.jpg", draw_align_check(aligned, corners_w, outline_w, crop_box))

    M = np.eye(4)
    M[:3, :3], M[:3, 3] = s * R, t
    alignment = {"mode": mode, "origin": origin_mode, "units": "meter",
                 "axes": "x = 板子 x、y = 朝上（垂直板面）、z = 板子 y", "s": s, "R": R, "t": t,
                 "matrix_world_from_sfm": M, "board_to_yup": BOARD_TO_YUP, "input_run": up.name,
                 **{k: stats.get(k) for k in ("square_err_pct", "resid_rms_mm", "baseline_err_pct",
                                              "n_corners_triangulated")}}
    write_json_atomic(run_dir / "alignment.json", alignment)
    ms = model_stats(aligned)
    stats.update({"camera_height_median_m": float(np.median(heights)),
                  "camera_height_range_m": [float(heights.min()), float(heights.max())],
                  "n_points3D": ms["n_points"], "mean_reproj_px": ms["mean_reproj_px"],
                  "dataset_dir": "dataset", "sparse_aligned": "sparse_aligned"})
    log.info(f"輸出：{ctx.paths.rel(ds)}（train --data-dir）、{ctx.paths.rel(run_dir / 'sparse_aligned')}、"
             "align_check.jpg")
    return stats


STEP = StepDef("align", run, description="尺度與座標對齊（原 S9）")
