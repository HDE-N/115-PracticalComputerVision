"""dense：稠密重建 —— COLMAP MVS 稠密點雲與網格，作為 3DGS 之外的獨立幾何參考（說明：docs/steps/dense.md）。

    gs3d run dense --scene box_001 [--input-run <align 的 run>] [--dry-run]
    gs3d run dense --scene box_001 --reuse-dense <dense 的 run>
        # 沿用之前的 dense/（不重跑 COLMAP），只重做裁切與分析

用途（原資料夾 HQ_PLAN.md E 階段）：
  1. 第二個物體尺寸量測來源（和 evaluate 的 3DGS 量測互相驗證）；
  2. 獨立驗證 align 的對齊（板子範圍的稠密點應在 y = 0）；
  3. 網格（之後碰撞網格的基礎）。
  不在正式流程中（PIPELINE_ORDER 不含 dense），不影響 cleanup / export。

GPU：patch_match_stereo（COLMAP CUDA，沒有 CPU 版）、3DGS ↔ 稠密點最近鄰、點投影檢查圖（PyTorch）。
     image_undistorter、stereo_fusion、poisson_mesher、delaunay_mesher 是 COLMAP 的 CPU 實作（沒有 GPU 版）。
--dry-run：組出全部 COLMAP 指令寫到 commands.txt，並以 `colmap <指令> -h` 檢查參數名稱；不執行、不更新 latest。

程式來源：
  ① COLMAP 4.2.1（子行程，經 adapters/colmap.py）；PyTorch（經 core/knn.py、core/pointcloud.py）；NumPy；
     Python 標準函式庫 shutil、time
     方法：PatchMatch MVS（Schönberger et al., ECCV 2016）；Screened Poisson（Kazhdan & Hoppe, ACM TOG 2013）
  ② 移植自原資料夾 S11/dense.py（2026-12-12，流程、檢查、門檻與 stats 鍵不變；
     stats 的 dataset / workspace 改成相對於工作區；進度原本用 print，改成 log 與 status.json）：
     main()、test_every_for、add_args；
     adapters/colmap.py（DenseCommands、check_plan、find_colmap、進度格式）、core/pointcloud.py（PLY 讀寫、裁切、
     點投影、網格取樣、dist_summary、fmt_dist）、core/knn.py（nn_dist_gpu）、core/measure.py、core/gs_ply.py、
     core/views.py（pick_evenly）、core/gpu.py、core/plots.py（compose_rows、to_bgr8）、
     steps/_runs.py（test_views；crop_of、describe_crop：crop: auto，M6c；table_y_of：桌面高度，M6a）、
     runtime（StepContext、save_csv、format_cmd）
  ③ 自行撰寫（原資料夾撰寫）：流程與進度、裁切、板子平面與桌面高度檢查、3DGS ↔ 稠密點距離統計、檢查圖；
     本專案：--dry-run（commands.txt）；M6c（2026-12-13）：crop: auto 由 align run 計算；
     M6b（2026-12-13）：train_run_for，同一個 align run 的 train run 有測試清單時依清單取測試視角；
     M7b（2026-12-16）：crop_of 傳入場景 type（room 用教室的自動裁切框）
"""

from __future__ import annotations

import argparse
import re
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.adapters.colmap import (
    FUSION_PROGRESS_RE,
    MESHERS,
    PATCH_MATCH_PROGRESS_RE,
    DenseCommands,
    check_plan,
    find_colmap,
    parse_count,
)
from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.gpu import cuda_available
from gs3d_pipeline.core.gs_ply import read_ply
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.knn import nn_dist_gpu
from gs3d_pipeline.core.measure import box_distance, draw_check, segment_objects
from gs3d_pipeline.core.plots import compose_rows, to_bgr8
from gs3d_pipeline.core.pointcloud import (
    colors01,
    crop_mesh,
    dist_summary,
    fmt_dist,
    headlight_shade,
    in_box,
    read_ply_any,
    render_points,
    sample_mesh,
    write_ply_any,
    xyz,
)
from gs3d_pipeline.core.views import pick_evenly
from gs3d_pipeline.runtime.commands import format_cmd
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import ExternalToolError, InputError
from gs3d_pipeline.runtime.io import read_json, save_csv, write_text_atomic
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.run import resolve_run
from gs3d_pipeline.steps._runs import crop_of, describe_crop, read_test_list, table_y_of, views_of_train
from gs3d_pipeline.steps._runs import test_views as align_test_views
from gs3d_pipeline.steps.base import StepDef


def add_arguments(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--reuse-dense", metavar="RUN",
                    help="dense：沿用 runs/11_dense/<scene>/RUN/dense/（不重跑 COLMAP 與網格），只重做裁切與分析")


def train_run_for(paths_runs: Path, scene: str, s9_name: str) -> Path | None:
    """train latest run，且它的 input_run 是同一個 align run（M6b：讀它的測試清單）；否則 None。"""
    try:
        s10 = resolve_run(step_dir(paths_runs, "train", scene), None)
        return s10 if read_json(s10 / "stats.json").get("input_run") == s9_name else None
    except (InputError, FileNotFoundError, ValueError, KeyError):
        return None


def test_every_for(paths_runs: Path, scene: str, s9_name: str, default: int) -> tuple[int, str]:
    """測試視角的 test_every（原版 REFACTOR_PLAN P1 修正）：
    以 train latest run 實際用的值為準（它的 input_run 必須是同一個 align run）；
    找不到時才用 pipeline.trainer.test_every。
    """
    try:
        s10 = resolve_run(step_dir(paths_runs, "train", scene), None)
        st = read_json(s10 / "stats.json")
        if st.get("input_run") == s9_name and st.get("test_every"):
            return int(st["test_every"]), f"S10 {s10.name}"
    except (InputError, FileNotFoundError, ValueError, KeyError):
        pass
    return default, "pipeline.yaml trainer.test_every（S10 latest 不是用本次 S9）"


def progress_logger(ctx: StepContext, label: str, rx: re.Pattern[str], every: int) -> Callable[[str], None]:
    """COLMAP 進度行每 every 個記一次（log 與 status.json）；編號變小時視為下一輪（patch match 的幾何一致性輪）。"""
    st = {"round": 1, "last": 0}
    t0 = time.monotonic()

    def on_line(line: str) -> None:
        p = parse_count(rx, line)
        if p is None:
            return
        i, n = p
        if i < st["last"]:
            st["round"] += 1
        st["last"] = i
        if i == 1 or i % every == 0 or i == n:
            msg = f"{label} 第 {st['round']} 輪 {i}/{n}（已 {(time.monotonic() - t0) / 60:.1f} 分鐘）"
            ctx.log.info(f"   │ {msg}")
            ctx.progress(i / max(n, 1), msg)

    return on_line


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.dense
    ev = cfg.params.evaluate
    dp = cfg.pipeline.dense
    log = ctx.log
    run_dir = ctx.run_dir
    scene_cfg = ctx.config["scene"]
    meshers = list(dp.meshers)
    reuse = getattr(args, "reuse_dense", None)
    dry = ctx.options.dry_run
    if dry and reuse:
        raise InputError("--dry-run 與 --reuse-dense 不能同時使用（沿用工作區時不執行 COLMAP）")

    s9 = ctx.upstream("align")
    s9st = read_json(s9 / "stats.json")
    ds = s9 / s9st.get("dataset_dir", "dataset")
    if not (ds / "images").is_dir() or not (ds / "sparse" / "0").is_dir():
        raise InputError(f"{ctx.paths.rel(ds)} 沒有 images/ 或 sparse/0/（align 的 dataset/）")
    crop, crop_info = crop_of(scene_cfg["crop"], s9, cfg.params.crop_auto,   # crop: auto 由 s9 計算（M6c）
                              str(scene_cfg.get("type", "object")))           # 教室另一種做法（M7b）
    if crop_info["source"] == "auto":
        log.info(describe_crop(crop, crop_info))
    has_gpu = cuda_available()
    gpu_used: dict[str, Any] = {"patch_match_stereo": None, "nn": False, "render": False,
                                "cpu_only_colmap": ["image_undistorter", "stereo_fusion"]
                                + [f"{m}_mesher" for m in meshers]}

    # ---- 1–4. COLMAP（或沿用之前的工作區）
    ws = run_dir / "dense"
    reused = None
    cmds: DenseCommands | None = None
    if reuse:
        prev = resolve_run(ctx.sdir, reuse)
        ws = prev / "dense"
        if not (ws / "fused.ply").exists():
            raise InputError(f"{ctx.paths.rel(ws / 'fused.ply')} 不存在，無法沿用")
        pst = read_json(prev / "stats.json") if (prev / "stats.json").exists() else {}
        if pst.get("input_run") and pst["input_run"] != s9.name:
            ctx.warn(f"沿用的 {prev.name} 是用 S9 {pst['input_run']} 做的，本次 S9 是 {s9.name}；"
                     "稠密點以沿用的工作區為準")
        gpu_used["patch_match_stereo"] = (pst.get("gpu_used") or {}).get("patch_match_stereo")
        reused = prev.name
        log.info(f"沿用 {ctx.paths.rel(ws)}：不重跑 COLMAP 與網格，只重做裁切與分析")
    else:
        cc = cfg.pipeline.colmap
        colmap = find_colmap(cc.bin, ctx.paths.in_root(cc.bin))
        if colmap is None:
            raise ExternalToolError(f"找不到 COLMAP：{cc.bin}（configs/pipeline.yaml 的 colmap.bin）")
        cmds = DenseCommands(colmap, dp, ds, ws, run_dir / "fused_crop.ply", meshers)

        # 0. 參數名稱檢查（CLAUDE.md：COLMAP 參數名稱要以 -h 確認）
        with ctx.stage("COLMAP 參數檢查（-h）"):
            plan = cmds.plan()
            bad_map = check_plan(colmap, plan, run_dir / "logs")
            if "delaunay_mesher" in bad_map:                # 選用的網格：只警告並略過
                ctx.warn(f"delaunay_mesher 參數不符，略過 Delaunay 網格：{bad_map.pop('delaunay_mesher')}"
                         "（logs/help_delaunay_mesher.log）")
                cmds.drop_mesher("delaunay")
                meshers.remove("delaunay")
                plan.pop("delaunay_mesher")
            bad = [f"{sub}：{hint}" for sub, hint in bad_map.items()]
            if not ctx.check("COLMAP 參數名稱", not bad,
                             "全部存在（" + "、".join(plan) + "）" if not bad else "不存在：" + "｜".join(bad)):
                raise ExternalToolError("COLMAP 參數名稱不符（見上方；-h 輸出在 logs/help_<指令>.log），"
                                        "請修改 configs/pipeline.yaml 的 dense")

        if dry:
            planned = cmds.planned()
            write_text_atomic(run_dir / "commands.txt", "".join(format_cmd(cmd) + "\n" for _, cmd in planned))
            for name, cmd in planned:
                log.info(f"[dry-run] {name}：{format_cmd(cmd)}")
            log.info(f"dry-run：{len(planned)} 個指令寫在 commands.txt")
            return {"input_run": s9.name, "dry_run": True, "commands": [cmd for _, cmd in planned], "meshers": meshers,
                    "colmap": str(colmap)}

        # 1. 工作區
        with ctx.stage("工作區（image_undistorter，CPU）"):
            if ctx.run_command(cmds.command("image_undistorter"), "image_undistorter", check=False).code != 0:
                raise ExternalToolError("image_undistorter 失敗，詳見 logs/image_undistorter.log")
        n_img = len([p for p in (ws / "images").iterdir() if p.is_file()]) if (ws / "images").is_dir() else 0
        log.info(f"工作區：{ctx.paths.rel(ws)}，{n_img} 張影像")

        # 2. 深度圖（GPU）
        with ctx.stage("深度圖（patch_match_stereo，GPU）"):
            code = ctx.run_command(cmds.command("patch_match_stereo"), "patch_match_stereo", check=False,
                                   on_line=progress_logger(ctx, "patch match", PATCH_MATCH_PROGRESS_RE, 10)).code
            if code != 0:
                raise ExternalToolError("patch_match_stereo 失敗（沒有 CPU 版）。常見原因：COLMAP 沒有編入 CUDA、"
                                        "GPU 記憶體不足（可改 PatchMatchStereo.max_image_size 1024）；"
                                        "詳見 logs/patch_match_stereo.log")
            gpu_used["patch_match_stereo"] = True
        dm = ws / "stereo" / "depth_maps"
        n_depth = len(list(dm.glob("*.bin"))) if dm.is_dir() else 0
        log.info(f"深度圖檔案：{n_depth} 個（{ctx.paths.rel(dm)}）")

        # 3. 融合
        with ctx.stage("融合（stereo_fusion，CPU）"):
            code = ctx.run_command(cmds.command("stereo_fusion"), "stereo_fusion", check=False,
                                   on_line=progress_logger(ctx, "fusion", FUSION_PROGRESS_RE, 20)).code
            if code != 0 or not cmds.fused.exists():
                raise ExternalToolError("stereo_fusion 失敗或沒有輸出 fused.ply，詳見 logs/stereo_fusion.log")

    # ---- 5. 讀取與裁切稠密點
    with ctx.stage("讀取與裁切稠密點"):
        fv = read_ply_any(ws / "fused.ply")["vertex"]
        keep = in_box(xyz(fv), crop)
        cv_ = fv[keep]
        write_ply_any(run_dir / "fused_crop.ply", cv_)
    n_fused, n_crop = len(fv), int(keep.sum())
    del fv, keep
    min_pts = P.min_points_in_crop
    ctx.check("crop 內稠密點數", n_crop >= min_pts,
              f"{n_crop:,}（≥ {min_pts:,}）；fused.ply 全部 {n_fused:,} 點；欄位 {list(cv_.dtype.names or ())}")
    Pc = xyz(cv_)
    c01 = colors01(cv_)
    Cc = c01 if c01 is not None else np.full((len(Pc), 3), 0.7, np.float32)

    # ---- 6. 網格
    meshes: dict[str, dict[str, Any]] = {}
    if cmds is not None:
        for m in meshers:
            with ctx.stage(f"網格（{m}_mesher，CPU）"):
                code = ctx.run_command(cmds.command(f"{m}_mesher"), f"{m}_mesher", check=False).code
            if code != 0:
                ctx.warn(f"{m}_mesher 失敗（結束碼 {code}），略過；詳見 logs/{m}_mesher.log"
                         + ("（Delaunay 需要 COLMAP 編入 CGAL）" if m == "delaunay" else ""))
                meshes[m] = {"ok": False, "exit_code": code}
    with ctx.stage("裁切網格"):
        for m in meshers:
            src = ws / f"meshed-{m}.ply"
            if not src.exists():
                meshes.setdefault(m, {"ok": False, "reason": "沒有輸出檔"})
                continue
            mp = read_ply_any(src)
            if mp["faces"] is None or mp["vertex"] is None:
                meshes[m] = {"ok": False, "reason": "PLY 沒有 vertex / face"}
                continue
            kv = in_box(xyz(mp["vertex"]), crop)
            cvtx, cf = crop_mesh(mp["vertex"], mp["faces"], kv)
            out = run_dir / f"mesh_{m}_crop.ply"
            write_ply_any(out, cvtx, cf)
            meshes[m] = {"ok": True, "vertices": len(mp["vertex"]), "faces": len(mp["faces"]),
                         "crop_vertices": len(cvtx), "crop_faces": len(cf), "file": out.name,
                         "mb": round(out.stat().st_size / 1e6, 1)}
            log.info(f"   {m}：{len(mp['faces']):,} 面 → crop 內 {len(cf):,} 面、{len(cvtx):,} 頂點"
                     f"（{out.name}，{meshes[m]['mb']} MB）")
    ok_mesh = [m for m in meshers if meshes.get(m, {}).get("crop_faces", 0) > 0]
    ctx.check("網格", bool(ok_mesh),
              (f"成功：{ok_mesh}" if ok_mesh else "沒有可用的網格")
              + (f"；失敗：{[m for m in meshers if m not in ok_mesh]}" if len(ok_mesh) < len(meshers) else ""),
              warn_only=not meshers)
    if cmds is not None and not P.keep_depth_maps:
        for sub in ("depth_maps", "normal_maps", "consistency_graphs"):
            shutil.rmtree(ws / "stereo" / sub, ignore_errors=True)
        log.info("keep_depth_maps: false → 已刪除 dense/stereo/ 的深度圖、法向量圖、一致性圖")

    # ---- 7. 物體量測（同 evaluate 的做法）
    min_h, (table_y, table_y_src) = ev.object_min_height_m, table_y_of(cfg)
    log.info(f"桌面高度 y = {table_y * 1000:.1f} mm（{table_y_src}）")
    cell, min_cnt, n_list = ev.grid_cell_m, ev.grid_min_count, ev.list_components
    pct = (float(ev.dim_percentile[0]), float(ev.dim_percentile[1]))
    with ctx.stage("量測物體（稠密點）"):
        sel = Pc[:, 1] > table_y + min_h
        pts, rgb = Pc[sel], Cc[sel]
        log.info(f"   高於桌面 {min_h * 100:.0f} cm 的稠密點：{len(pts):,}")
        comps, best, chosen = segment_objects(pts, table_y, cell, min_cnt, n_list, pct)
        ok_obj = ctx.check("找到物體", best is not None and best["n"] >= 100,
                           f"最大的一團 {best['n']:,} 點（≥ 100）；共 {len(comps)} 團列入" if best
                           else "高於桌面的稠密點不足 100 或沒有連通區域")
    rows: list[dict[str, Any]] = []
    for i, c in enumerate(comps):
        rows.append({"rank": i + 1, "n": c["n"], "center_x_m": c["center_xz_m"][0], "center_z_m": c["center_xz_m"][1],
                     "length_mm": c["length_m"] * 1000, "width_mm": c["width_m"] * 1000,
                     "height_mm": c["height_m"] * 1000, "yaw_deg": c["yaw_deg"], "measured": c is best})
        log.info(f"   #{i + 1}：{c['n']:,} 點，中心 x {c['center_xz_m'][0]:+.3f}、z {c['center_xz_m'][1]:+.3f} m，"
                 f"{c['length_m'] * 1000:.1f} × {c['width_m'] * 1000:.1f} × 高 {c['height_m'] * 1000:.1f} mm"
                 + ("  ← 量測對象" if c is best else ""))
    save_csv(run_dir / "components.csv", rows)

    obj: dict[str, Any] | None = None
    vs_gs: dict[str, Any] | None = None
    ring: dict[str, Any] | None = None
    board: dict[str, Any] | None = None
    dmax: np.ndarray | None = None
    if ok_obj and best is not None:
        dims = [best["length_m"] * 1000, best["width_m"] * 1000, best["height_m"] * 1000]
        obj = {"length_mm": dims[0], "width_mm": dims[1], "height_mm": dims[2], "n_points": best["n"],
               "center_xz_m": best["center_xz_m"], "yaw_deg": best["yaw_deg"], "top_y_m": best["top_y_m"]}
        log.info(f"物體尺寸（稠密點）：長 {dims[0]:.1f}、寬 {dims[1]:.1f}、高 {dims[2]:.1f} mm"
                 f"（俯視方向 {best['yaw_deg']:.1f}°）")
        # 和 evaluate（3DGS）的量測比較
        s11: Path | None
        try:
            s11 = resolve_run(step_dir(ctx.paths.runs_dir, "evaluate", ctx.scene), None)
            s11o = read_json(s11 / "metrics.json").get("object")
        except (InputError, FileNotFoundError, ValueError):     # 沒有 evaluate 結果時只略過比較
            s11, s11o = None, None
        if s11 is not None and s11o:
            gs = [s11o["length_mm"], s11o["width_mm"], s11o["height_mm"]]
            diff = [d - g for d, g in zip(dims, gs, strict=True)]
            dpct = [abs(x) / g * 100 for x, g in zip(diff, gs, strict=True)]
            vs_gs = {"s11_run": s11.name, "gs_mm": gs, "diff_mm": diff, "diff_pct": dpct}
            lim = P.max_dim_diff_pct
            ctx.check("物體尺寸 vs S11（3DGS）", max(dpct) <= lim,
                      f"稠密點 {dims[0]:.1f} × {dims[1]:.1f} × {dims[2]:.1f} vs 3DGS {gs[0]:.1f} × {gs[1]:.1f} × "
                      f"{gs[2]:.1f} mm（S11 {s11.name}），差 " + " / ".join(f"{x:+.1f} mm" for x in diff)
                      + f"，最大 {max(dpct):.2f}%（≤ {lim}%；兩者都不是真值）", warn_only=True)
        else:
            log.info("   （沒有 evaluate 的量測結果，略過與 3DGS 的比較）")
        ref = (scene_cfg.get("measured") or {}).get("object_dims_mm")
        if ref:
            r = sorted([float(x) for x in ref], reverse=True)
            mm = sorted(dims, reverse=True)
            obj["err_vs_measured_pct"] = [abs(x - y) / y * 100 for x, y in zip(mm, r, strict=True)]
            log.info("   （只列出）與實測尺寸的誤差：" + " / ".join(f"{e:.2f}%" for e in obj["err_vs_measured_pct"]))
        # 物體周圍 1–3 cm 的桌面高度（同 evaluate 的定義）
        dmax = box_distance(Pc[:, [0, 2]], best)
        rm = (dmax > 0.01) & (dmax <= 0.03) & (Pc[:, 1] <= table_y + min_h) & (Pc[:, 1] >= table_y - 0.03)
        if rm.sum() >= 50:
            ring = {"n": int(rm.sum()), "y_median_mm": float(np.median(Pc[rm, 1]) * 1000)}
            log.info(f"   （只列出）物體周圍 1–3 cm 桌面稠密點 {ring['n']:,} 點，"
                     f"y 中位數 {ring['y_median_mm']:+.2f} mm")

    # ---- 8. 板子平面（獨立於 align 的對齊驗證）
    b = s9st.get("board") or {}
    origin = (scene_cfg.get("align") or {}).get("origin", "board_center")
    if b and origin == "board_center":
        margin, band = P.board_margin_m, P.board_band_m
        hx = b["squares_x"] * b["square_length_mm"] / 2000 - margin      # 世界 x = 板子 x（squares_x 方向）
        hz = b["squares_y"] * b["square_length_mm"] / 2000 - margin      # 世界 z = 板子 y（squares_y 方向）
        bm = (np.abs(Pc[:, 0]) <= hx) & (np.abs(Pc[:, 2]) <= hz) & (np.abs(Pc[:, 1]) < band)
        if bm.sum() >= 1000:
            yb = Pc[bm, 1]
            med = float(np.median(yb))
            mad = float(1.4826 * np.median(np.abs(yb - med)))
            A = np.c_[Pc[bm, 0], Pc[bm, 2], np.ones(int(bm.sum()))]
            coef, *_ = np.linalg.lstsq(A, yb, rcond=None)                 # 平面 y = a·x + b·z + c
            tilt = float(np.degrees(np.arctan(np.hypot(coef[0], coef[1]))))
            board = {"n": int(bm.sum()), "y_median_mm": med * 1000, "y_robust_std_mm": mad * 1000, "tilt_deg": tilt,
                     "region_m": [2 * hx, 2 * hz]}
            # 板子外圍 1–3 cm 的桌面（只列出）：分辨「板子有厚度」（外圍桌面也低）與「桌面不平」（外圍桌面 ≈ 板面）
            fx, fz = hx + margin, hz + margin                                  # 板子實際外框的半寬
            ox = np.maximum(np.abs(Pc[:, 0]) - fx, np.abs(Pc[:, 2]) - fz)      # 到板子外框的距離（外為正）
            om = (ox > 0.01) & (ox <= 0.03) & (Pc[:, 1] > -0.03) & (Pc[:, 1] < 0.01)
            if dmax is not None:
                om &= dmax > 0.03                                              # 排除物體周圍
            if om.sum() >= 1000:
                board["outside_ring"] = {"n": int(om.sum()), "y_median_mm": float(np.median(Pc[om, 1]) * 1000)}
                log.info(f"   （只列出）板子外圍 1–3 cm 桌面稠密點 {int(om.sum()):,} 點，y 中位數 "
                         f"{board['outside_ring']['y_median_mm']:+.2f} mm（板面 {med * 1000:+.2f} mm；"
                         "兩者差 ≈ 板子厚度，若接近 0 則是桌面本身不平）")
            lim_b = P.board_plane_max_offset_mm
            ctx.check("板子平面高度（S9 對齊驗證）", abs(med) * 1000 <= lim_b,
                      f"板子範圍 {2 * hx * 1000:.0f} × {2 * hz * 1000:.0f} mm 內 {bm.sum():,} 點："
                      f"y 中位數 {med * 1000:+.2f} mm（|·| ≤ {lim_b} mm）、離散（1.4826·MAD）{mad * 1000:.2f} mm、"
                      f"平面傾斜 {tilt:.3f}°", warn_only=True)
        else:
            log.info(f"   （板子範圍內稠密點只有 {int(bm.sum())} 點，略過板子平面檢查）")
    else:
        log.info("   （align 沒有板子資訊或原點不是板子中心，略過板子平面檢查）")

    # 量測檢查圖
    if ok_obj and best is not None and dmax is not None:
        near = (dmax <= 0.03) & (Pc[:, 1] >= table_y - 0.03) & (Pc[:, 1] <= best["top_y_m"] + 0.04)
        chosen_full = np.zeros(len(Pc), bool)
        chosen_full[np.flatnonzero(sel)[chosen]] = True
        near &= ~chosen_full
        imwrite(run_dir / "dense_measure.jpg",
                draw_check(pts, rgb, chosen, comps, best, Pc[near], Cc[near], table_y, crop, unit="dense points"))

    # ---- 9. 3DGS ↔ 稠密點距離（GPU）
    nn: dict[str, Any] | None = None
    if has_gpu and ok_obj and best is not None and dmax is not None:
        s12: Path | None
        try:
            s12 = resolve_run(step_dir(ctx.paths.runs_dir, "cleanup", ctx.scene), None)
            s12st = read_json(s12 / "stats.json")
        except (InputError, FileNotFoundError, ValueError):
            s12, s12st = None, {}
        if s12 is not None:
            try:
                with ctx.stage("3DGS ↔ 稠密點距離（GPU）"):
                    if s12st.get("align_run") and s12st["align_run"] != s9.name:
                        ctx.warn(f"S12 {s12.name} 的 S9 是 {s12st['align_run']}，本次 S9 是 {s9.name}（座標可能不同）")
                    g = read_ply(s12 / s12st.get("ply", "cleaned.ply"))
                    m = (g.alpha() >= ev.object_min_alpha) & in_box(g.means, crop)
                    Q = np.asarray(g.means[m], np.float64)
                    rad = P.nn_radius_m
                    d_gs = nn_dist_gpu(Q, Pc, rad)              # 3DGS 高斯中心 → 最近稠密點
                    d_mvs = nn_dist_gpu(Pc, Q, rad)             # 稠密點 → 最近高斯中心
                    q_box = (box_distance(Q[:, [0, 2]], best) <= 0.02) & (Q[:, 1] > table_y + min_h)
                    p_box = (dmax <= 0.02) & (Pc[:, 1] > table_y + min_h)
                    nn = {"s12_run": s12.name, "n_gaussians": len(Q),
                          "gs_to_dense": {"all": dist_summary(d_gs), "box": dist_summary(d_gs[q_box])},
                          "dense_to_gs": {"all": dist_summary(d_mvs), "box": dist_summary(d_mvs[p_box])}}
                    gpu_used["nn"] = True
                    log.info(f"   S12 {s12.name}：alpha ≥ 0.5、crop 內的高斯 {len(Q):,} 顆")
                    log.info(f"   （只列出）3DGS → 稠密點：全部 {fmt_dist(nn['gs_to_dense']['all'])}；"
                             f"物體 {fmt_dist(nn['gs_to_dense']['box'])}")
                    log.info(f"   （只列出）稠密點 → 3DGS：全部 {fmt_dist(nn['dense_to_gs']['all'])}；"
                             f"物體 {fmt_dist(nn['dense_to_gs']['box'])}")
            except Exception as e:  # 分析圖表性質，失敗只警告（同原版）
                ctx.warn(f"3DGS ↔ 稠密點距離失敗（{type(e).__name__}: {e}），略過")
    elif not has_gpu:
        ctx.warn("沒有 CUDA GPU：略過 3DGS ↔ 稠密點距離與投影檢查圖")

    # ---- 10. 測試視角檢查圖（GPU 點投影）
    if has_gpu:
        try:
            with ctx.stage("檢查圖（GPU 點投影）"):
                s10 = train_run_for(ctx.paths.runs_dir, ctx.scene, s9.name)
                if s10 is not None and read_test_list(s10) is not None:      # train 的測試清單（M6b）
                    tests, te_src = views_of_train(s10, s9)
                    ids = pick_evenly(len(tests), P.compare_views)
                    log.info(f"   測試視角 {len(tests)} 張（來源：{te_src}），檢查圖取 {len(ids)} 張")
                else:
                    te, te_src = test_every_for(ctx.paths.runs_dir, ctx.scene, s9.name,
                                                cfg.pipeline.trainer.test_every)
                    tests = align_test_views(s9, te)
                    ids = pick_evenly(len(tests), P.compare_views)
                    log.info(f"   測試視角 {len(tests)} 張（test_every {te}，來源：{te_src}），檢查圖取 {len(ids)} 張")
                mk = next((m for m in MESHERS if meshes.get(m, {}).get("crop_faces", 0) > 0), None)
                mesh_pts = mesh_n = None
                if mk:
                    mp = read_ply_any(run_dir / f"mesh_{mk}_crop.ply")
                    mesh_pts, mesh_n = sample_mesh(xyz(mp["vertex"]), mp["faces"], P.mesh_sample_mm / 1000)
                rows_img = []
                for j in ids:
                    v_ = tests[j]
                    K, R, t = v_.K, v_.R, v_.t
                    gt = v_.gt_bgr()
                    H, W = gt.shape[:2]
                    rgb_d, _ = render_points(Pc, Cc, K, R, t, W, H, 1)
                    row = [(gt, f"GT {v_.name}"), (to_bgr8(rgb_d), "dense points (crop)")]
                    if mesh_pts is not None and mesh_n is not None and len(mesh_pts):
                        rgb_m, _ = render_points(mesh_pts, headlight_shade(mesh_pts, mesh_n, R, t), K, R, t, W, H, 1)
                        row.append((to_bgr8(rgb_m), f"{mk} mesh (crop, shaded)"))
                    rows_img.append(row)
                if rows_img:
                    imwrite(run_dir / "dense_compare.jpg", compose_rows(rows_img))
                gpu_used["render"] = True
        except Exception as e:  # 檢查圖失敗只警告（同原版）
            ctx.warn(f"檢查圖失敗（{type(e).__name__}: {e}），略過")

    ws_gb = sum(f.stat().st_size for f in ws.rglob("*") if f.is_file()) / 1e9 if ws.exists() else None
    log.info(f"GPU 使用：patch match {'GPU' if gpu_used['patch_match_stereo'] else '—'}、"
             f"最近鄰 {'GPU' if gpu_used['nn'] else '—'}、檢查圖 {'GPU' if gpu_used['render'] else '—'}；"
             "COLMAP 的融合與網格為 CPU 實作")
    if ws_gb is not None:
        log.info(f"輸出：{ctx.paths.rel(run_dir)}"
                 "（fused_crop.ply、mesh_*_crop.ply、dense_measure.jpg、dense_compare.jpg）；"
                 f"工作區 {ctx.paths.rel(ws)} {ws_gb:.1f} GB")
    result: dict[str, Any] = {
        "input_run": s9.name, "dataset": ctx.paths.ws_rel(ds), "reuse_dense": reused,
        "workspace": ctx.paths.ws_rel(ws), "workspace_gb": ws_gb, "n_fused": n_fused, "n_crop": n_crop,
        "meshes": meshes, "object": obj, "vs_3dgs": vs_gs, "table_ring": ring, "board_plane": board, "nn": nn,
        "components": rows, "gpu_used": gpu_used, "keep_depth_maps": P.keep_depth_maps}
    if crop_info["source"] == "auto":                    # 手填方框時不加鍵（stats 與原版相同）
        result.update({"crop": crop, "crop_auto": crop_info})
    return result


STEP = StepDef("dense", run, add_arguments=add_arguments, description="稠密重建（COLMAP MVS，原 S11 dense）",
               supports_dry_run=True)
