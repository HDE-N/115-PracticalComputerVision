"""cleanup：模型清理 —— 裁切 → 不透明度 → 尺度 → 統計式離群點，輸出 cleaned.ply（說明：docs/steps/cleanup.md）。

    gs3d run cleanup --scene box_001 [--input-run <train 的 run>]

- train 的 3DGS 含整個房間的背景與漂浮雜點。依場景檔的 crop 只留物體周圍，再刪掉幾乎透明、過大、孤立的高斯。
- 以 gsplat 在 GPU 上渲染 train 的測試視角，比較清理前後「不透明區域」（清理後 alpha > opaque_alpha）的 PSNR，
  確認清理沒有傷到物體（物體區域 alpha > 0.5 只列出；2026-12-03 使用者同意改用不透明區域）。
- 渲染模式依 train run（classic / antialiased），記在 stats.json 的 rasterize_mode，export 沿用。

GPU：統計式離群點的 kNN 與清理前後渲染用 GPU；kNN 在 GPU 失敗時才改用 CPU（KD-tree），
渲染沒有 CPU 版（沒有 GPU 時跳過比較並警告）。

程式來源：
  ① gsplat v1.5.3 rasterization（經 core/render.py）；PyTorch（經 core/knn.py）；NumPy
     方法：統計式離群點濾除 Rusu et al., RAS 2008（PCL StatisticalOutlierRemoval 的定義）
  ② 移植自原資料夾 S12/cleanup.py 的 main()（2026-12-12，流程、檢查、門檻、CSV 欄位與 stats 鍵不變）；
     core/gs_ply.py、core/render.py（GaussianRenderer、psnr）、core/knn.py（knn_mean_dist）、
     core/views.py（pick_evenly）、core/gpu.py（cuda_available）、core/plots.py（draw_views、draw_render_compare）、
     steps/_runs.py（views_of_train：train 的測試清單，M6b；render_mode_of、board_outline_of_run；
     crop_of、describe_crop：crop: auto，M6c）、
     runtime（StepContext、save_csv）
  ③ 自行撰寫（原資料夾撰寫）：過濾流程、SOR 尺寸保護、物體區域 / 不透明區域 PSNR、逐步渲染診斷、
     裁切邊界檢查、裁切框下方診斷；M6c（2026-12-13）：crop: auto 由 train 使用的 align run 計算，stats 記 crop_auto；
     M6e（2026-12-16）：「清理後高斯數」標為必要條件（required）；
     M7b（2026-12-16）：crop_of 傳入場景 type（room 用教室的自動裁切框）
"""

from __future__ import annotations

import argparse
import warnings
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.gpu import cuda_available
from gs3d_pipeline.core.gs_ply import Gaussians, read_ply, write_ply
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.knn import knn_mean_dist
from gs3d_pipeline.core.plots import CLEANUP_COMPARE_LABELS, draw_render_compare, draw_views
from gs3d_pipeline.core.views import pick_evenly
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.io import read_json, save_csv
from gs3d_pipeline.steps._runs import board_outline_of_run, crop_of, describe_crop, render_mode_of, views_of_train
from gs3d_pipeline.steps.base import StepDef

FACES = ("x_min", "x_max", "z_min", "z_max", "y_max")


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.cleanup
    log = ctx.log
    run_dir = ctx.run_dir

    up = ctx.upstream("train")
    s10 = read_json(up / "stats.json")
    ply_in = up / s10.get("ply", "point_cloud.ply")
    s9 = ctx.upstream("align", primary=False, ref=s10.get("input_run"))   # train 使用的 align run
    rmode = render_mode_of(up)                        # 與 train 相同的光柵化模式（classic / antialiased）
    log.info(f"train 使用的 align：{ctx.paths.rel(s9)}；渲染模式 {rmode}（同 train）")
    scene_cfg = ctx.config["scene"]
    crop, crop_info = crop_of(scene_cfg["crop"], s9, cfg.params.crop_auto,   # crop: auto 由 s9 計算（M6c）
                              str(scene_cfg.get("type", "object")))           # 教室另一種做法（M7b）
    if crop_info["source"] == "auto":
        log.info(describe_crop(crop, crop_info))
    with ctx.stage("讀取 PLY"):
        g = read_ply(ply_in)
    log.info(f"輸入：{ctx.paths.rel(ply_in)}，{len(g)} 顆高斯，{ply_in.stat().st_size / 1e6:.1f} MB")

    # ---- 1–3. 裁切、不透明度、尺度
    rows: list[dict[str, Any]] = [{"step": "輸入", "removed": 0, "remaining": len(g), "rule": ""}]
    keep = np.ones(len(g), bool)
    stage_keeps: list[tuple[str, np.ndarray]] = []    # 每一步之後保留的遮罩（逐步渲染診斷用）

    def apply(name: str, mask: np.ndarray, detail: str) -> None:
        nonlocal keep
        before = int(keep.sum())
        keep &= mask
        stage_keeps.append((name, keep.copy()))
        rows.append({"step": name, "removed": before - int(keep.sum()), "remaining": int(keep.sum()), "rule": detail})
        log.info(f"   {name}：刪 {before - int(keep.sum())}，剩 {int(keep.sum())}（{detail}）")

    with ctx.stage("裁切與過濾"):
        lo, hi = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
        apply("裁切", np.all((g.means >= lo) & (g.means <= hi), 1), f"中心在 crop {lo.tolist()}–{hi.tolist()} m 內")
        # 診斷：x、z 在框內、y 在底面下方的高斯（桌面若被重建得比實際低，會在這裡被裁掉）
        bb = P.below_crop_band_m
        m_xz = ((g.means[:, 0] >= lo[0]) & (g.means[:, 0] <= hi[0])
                & (g.means[:, 2] >= lo[2]) & (g.means[:, 2] <= hi[2]))
        y = g.means[:, 1]
        a_in = g.alpha()
        bins, parts = [], []
        for j in range(round(bb / 0.01)):
            top, bot = lo[1] - 0.01 * j, lo[1] - 0.01 * (j + 1)
            m = m_xz & (y < top) & (y >= bot)
            bins.append({"y_from_m": bot, "y_to_m": top, "n": int(m.sum()),
                         "n_alpha_gt_0.5": int((m & (a_in > 0.5)).sum())})
            parts.append(f"{bot * 100:+.0f}~{top * 100:+.0f} cm：{int(m.sum())}"
                         f"（alpha > 0.5：{int((m & (a_in > 0.5)).sum())}）")
        n_in = int((m_xz & (y >= lo[1]) & (y <= hi[1])).sum())
        below_diag = {"band_m": bb, "bins": bins, "n_inside_crop": n_in}
        log.info("   診斷（不是門檻）：框正下方被裁掉的高斯，依 y 分格 " + "、".join(parts)
                 + f"；框內共 {n_in}。若某一格很多，代表桌面被重建在比 y = 0 低的位置")
        min_op, max_sc = P.min_opacity, P.max_scale_m
        apply("不透明度", g.alpha() >= min_op, f"sigmoid(opacity) ≥ {min_op}")
        apply("尺度", g.axis_lengths().max(1) <= max_sc, f"最大軸長 ≤ {max_sc} m")

    # ---- 4. 統計式離群點（GPU kNN）
    k, ratio = P.sor_neighbors, P.sor_std_ratio
    knn_device: str | None = None
    knn_info: dict[str, Any] = {}
    idx = np.flatnonzero(keep)
    if len(idx) > k + 1:
        with ctx.stage("統計式離群點（kNN）"):
            md, knn_device, knn_info = knn_mean_dist(g.means[idx], k, P.knn_chunk, P.knn_radius_m,
                                                     P.knn_verify_samples, log)
        if knn_info.get("verify_max_diff_m") is not None:
            dmax = knn_info["verify_max_diff_m"]
            ctx.check("kNN 抽樣驗證", dmax < 1e-6,
                      f"{knn_info['verify_samples']} 點與全體暴力法的最大差 {dmax * 1e6:.3f} µm"
                      "（< 1 µm 代表分塊結果與暴力法相同）", warn_only=True)
        thr = float(md.mean() + ratio * md.std())
        cand = md > thr                                       # SOR 候選（中心孤立）
        prot_sigma = float(P.sor_protect_sigma or 0.0)
        smax = g.axis_lengths()[idx].max(1)                   # 自身最大軸長（σ）
        protect = cand & (md <= prot_sigma * smax) if prot_sigma > 0 else np.zeros_like(cand)
        drop_sor = cand & ~protect
        a_sub = g.alpha()[idx]

        def desc(m: np.ndarray) -> str:
            if not m.any():
                return "0 顆"
            return (f"{int(m.sum())} 顆（最大軸長中位數 {np.median(smax[m]) * 1000:.2f} mm、"
                    f"不透明度中位數 {np.median(a_sub[m]):.2f}）")

        log.info(f"   SOR 候選 {int(cand.sum())} 顆；尺寸保護（鄰居平均距離 ≤ {prot_sigma} × 最大軸長）："
                 f"保留 {desc(protect)}；刪除 {desc(drop_sor)}")
        knn_info["sor"] = {"threshold_m": thr, "candidates": int(cand.sum()), "protected": int(protect.sum()),
                           "removed": int(drop_sor.sum()), "protect_sigma": prot_sigma}
        sor = np.ones(len(g), bool)
        sor[idx] = ~drop_sor
        apply("統計式離群點", sor,
              f"{k} 個鄰居平均距離 ≤ {thr * 1000:.2f} mm（平均 {md.mean() * 1000:.2f} + {ratio}σ；kNN {knn_device}）"
              + (f"，或 ≤ {prot_sigma} × 自身最大軸長（尺寸保護 {int(protect.sum())} 顆）" if prot_sigma > 0 else ""))
    gc = g.subset(keep)
    ok_n = ctx.check("清理後高斯數", len(gc) > 0, f"{len(gc)} 顆（原 {len(g)}，保留 {len(gc) / max(len(g), 1):.1%}）",
                     required=True)
    save_csv(run_dir / "filter_steps.csv", rows)
    if not ok_n:
        return {"input_run": up.name, "n_input": len(g), "n_cleaned": 0, "filter_steps": rows}
    write_ply(run_dir / "cleaned.ply", gc)
    ply_mb = (run_dir / "cleaned.ply").stat().st_size / 1e6

    # ---- 5. 裁切邊界
    alpha_c = gc.alpha()
    band, min_h = P.crop_edge_band_m, P.crop_edge_min_height_m
    cut = np.zeros(len(gc), bool)
    edge: dict[str, float] = {}
    above = (alpha_c > 0.5) & (gc.means[:, 1] > min_h)
    n_above = int(above.sum())
    near = {"x_min": gc.means[:, 0] < lo[0] + band, "x_max": gc.means[:, 0] > hi[0] - band,
            "z_min": gc.means[:, 2] < lo[2] + band, "z_max": gc.means[:, 2] > hi[2] - band,
            "y_max": gc.means[:, 1] > hi[1] - band}
    for f in FACES:
        m = above & near[f]
        cut |= m
        edge[f] = float(m.sum() / max(n_above, 1))
    worst = max(edge, key=lambda f: edge[f])
    lim_edge = P.crop_edge_max_ratio
    ctx.check("裁切框邊界", edge[worst] <= lim_edge,
              f"桌面以上（y > {min_h} m）的 {n_above} 顆高斯中，貼在各面 {band * 100:.0f} cm 內的比例："
              + "、".join(f"{f} {edge[f]:.2%}" for f in FACES)
              + f"（≤ {lim_edge:.0%}；超過代表物體可能被切掉，放大 crop）", warn_only=True)

    max_mb = cfg.params.export.max_size_mb
    splat_mb = len(gc) * 32 / 1e6
    ctx.check("預估網頁模型大小", splat_mb <= max_mb,
              f".splat 約 {splat_mb:.1f} MB（每顆 32 bytes；≤ {max_mb} MB，正式門檻在 S14）", warn_only=True)

    # ---- 6. GPU 渲染比較（含逐步診斷）
    psnr_full = psnr_obj_before = psnr_obj_after = psnr_opq_before = psnr_opq_after = None
    by_step: list[dict[str, Any]] = []
    n_test = 0
    has_gpu = cuda_available()
    if not has_gpu:
        ctx.check("清理前後渲染比較", False, "沒有 CUDA GPU，gsplat 無法渲染，跳過比較", warn_only=True)
    else:
        import torch

        from gs3d_pipeline.core.render import GaussianRenderer, psnr

        tests, _ = views_of_train(up, s9)       # train 的測試清單（M6b）；沒有清單時同 gsplat：每 test_every 張取 1 張
        show = set(pick_evenly(len(tests), P.render_views))
        op_a = P.opaque_alpha
        cams = [(v.K, v.R, v.t) for v in tests]
        gts = [v.gt() for v in tests]                        # RGB uint8（各階段重複渲染，先讀進記憶體）
        masks: list[np.ndarray] = []
        opaque: list[np.ndarray] = []

        def score(gm: Gaussians, keep_show: bool) -> tuple[np.ndarray, dict[int, np.ndarray]]:
            """渲染 gm 的所有測試視角 → 平均（整張、物體區域、不透明區域）PSNR 與要顯示的影像。"""
            r = GaussianRenderer(gm, mode=rmode)
            vals, shown = [], {}
            for i, (K, R, t) in enumerate(cams):
                gt = gts[i].astype(np.float32) / 255.0
                rgb, _ = r.render(K, R, t, gt.shape[1], gt.shape[0])
                vals.append((psnr(rgb, gt), psnr(rgb, gt, masks[i]), psnr(rgb, gt, opaque[i])))
                if keep_show and i in show:
                    shown[i] = rgb
            del r
            torch.cuda.empty_cache()
            with warnings.catch_warnings():               # 某一欄全部是 NaN（沒有不透明像素）時不印警告
                warnings.simplefilter("ignore", RuntimeWarning)
                return np.nanmean(np.array(vals, float), 0), shown

        with ctx.stage("GPU 渲染比較"):
            # 物體區域 / 不透明區域遮罩 = 清理後模型的 alpha
            r = GaussianRenderer(gc, mode=rmode)
            for i, (K, R, t) in enumerate(cams):
                _, alpha = r.render(K, R, t, gts[i].shape[1], gts[i].shape[0])
                masks.append(alpha > 0.5)
                opaque.append(alpha > op_a)
            del r
            # 清理前、每一步之後（最後一步 = cleaned.ply）各渲染一次
            plan: list[tuple[str, np.ndarray | None]] = [("清理前", None), *stage_keeps]
            shown_before: dict[int, np.ndarray] = {}
            shown_after: dict[int, np.ndarray] = {}
            prev = None
            for j, (nm, km) in enumerate(plan):
                last = j == len(plan) - 1
                gm = g if km is None else (gc if last else g.subset(km))   # 中間步驟用到才建立，減少記憶體
                m, shown = score(gm, j == 0 or last)
                if j == 0:
                    shown_before = shown
                if last:
                    shown_after = shown
                by_step.append({"step": "輸入" if j == 0 else nm, "n": len(gm), "psnr_full_db": m[0],
                                "psnr_object_db": m[1], "psnr_opaque_db": m[2]})
                d = "" if prev is None else (f"（較前一步：物體區域 {m[1] - prev[1]:+.2f}、"
                                             f"不透明區域 {m[2] - prev[2]:+.2f} dB）")
                log.info(f"   診斷 {nm}{'' if j == 0 else '後'}（{len(gm)} 顆）：整張 {m[0]:.2f}、物體區域 {m[1]:.2f}、"
                         f"不透明區域 {m[2]:.2f} dB{d}")
                prev = m
                if gm is not g and gm is not gc:
                    del gm
        n_test = len(tests)
        log.info(f"   （物體區域 = 清理後 alpha > 0.5，平均佔畫面 {np.mean([x.mean() for x in masks]):.1%}；"
                 f"不透明區域 = alpha > {op_a}，平均佔畫面 {np.mean([x.mean() for x in opaque]):.1%}）")
        fig_rows = [(tests[i].label(), gts[i].astype(np.float32) / 255.0, shown_before[i], shown_after[i])
                    for i in sorted(show)]
        for row in rows:                                 # filter_steps.csv 加上各步之後的 PSNR
            row.update({kk: vv for kk, vv in next(b for b in by_step if b["step"] == row["step"]).items()
                        if kk.startswith("psnr")})
        save_csv(run_dir / "filter_steps.csv", rows)
        psnr_full = float(by_step[0]["psnr_full_db"])
        psnr_obj_before, psnr_obj_after = float(by_step[0]["psnr_object_db"]), float(by_step[-1]["psnr_object_db"])
        mask_ratio = float(np.mean([x.mean() for x in masks]))
        s10_psnr = s10.get("psnr")
        if s10_psnr is not None:
            ctx.check("渲染一致性", abs(psnr_full - s10_psnr) < 0.1,
                      f"原始模型測試視角 PSNR {psnr_full:.2f} dB vs S10 {s10_psnr:.2f} dB"
                      "（差 < 0.1 dB 代表相機與渲染設定一致）", warn_only=True)
        opaque_ratio = float(np.mean([x.mean() for x in opaque]))
        psnr_opq_before, psnr_opq_after = float(by_step[0]["psnr_opaque_db"]), float(by_step[-1]["psnr_opaque_db"])
        drop = psnr_opq_before - psnr_opq_after
        lim = P.max_psnr_drop_db
        # 2026-12-03 使用者同意：改用不透明區域
        # （半透明處的顏色有一部分來自被裁掉的背景，清理後必然變暗，量不到物體受損）
        ctx.check("不透明區域 PSNR", drop <= lim,
                  f"清理前 {psnr_opq_before:.2f} dB → 清理後 {psnr_opq_after:.2f} dB（下降 {drop:+.2f} dB，≤ {lim} dB；"
                  f"不透明區域 = 清理後 alpha > {op_a}，平均佔畫面 {opaque_ratio:.1%}；{n_test} 張測試視角）",
                  warn_only=True)
        log.info(f"   （只列出）物體區域 PSNR：清理前 {psnr_obj_before:.2f} dB → 清理後 {psnr_obj_after:.2f} dB"
                 f"（下降 {psnr_obj_before - psnr_obj_after:+.2f} dB；物體區域 = 清理後 alpha > 0.5，"
                 f"平均佔畫面 {mask_ratio:.1%}；含半透明處，顏色有一部分來自被裁掉的背景，所以不判定）")
        if fig_rows:
            imwrite(run_dir / "render_compare.jpg", draw_render_compare(fig_rows, CLEANUP_COMPARE_LABELS))

    # ---- 7. 檢查圖與統計
    outline_w = board_outline_of_run(ctx.config["board"], s9)
    vis = alpha_c > 0.5
    if vis.any():
        imwrite(run_dir / "cleanup_check.jpg",
                draw_views(gc.means[vis], gc.rgb()[vis], cut[vis], outline_w, crop))
    p1, p99 = np.percentile(gc.means, 1, axis=0), np.percentile(gc.means, 99, axis=0)
    log.info(f"cleaned.ply：{len(gc)} 顆、{ply_mb:.1f} MB；範圍（1–99 百分位）x {p1[0]:.3f}–{p99[0]:.3f}、"
             f"y {p1[1]:.3f}–{p99[1]:.3f}、z {p1[2]:.3f}–{p99[2]:.3f} m")
    log.info(f"GPU 使用：kNN {knn_device or '未執行'}、渲染 {'GPU' if has_gpu else '跳過（沒有 GPU）'}")
    stats: dict[str, Any] = {
        "input_run": up.name, "align_run": s9.name, "n_input": len(g), "n_cleaned": len(gc),
        "keep_ratio": len(gc) / max(len(g), 1), "filter_steps": rows, "ply": "cleaned.ply", "ply_mb": ply_mb,
        "splat_mb_estimate": splat_mb, "crop": crop, "crop_edge_ratio": edge,
        "bounds_p1_m": p1, "bounds_p99_m": p99, "psnr_full_before": psnr_full,
        "psnr_object_before": psnr_obj_before, "psnr_object_after": psnr_obj_after,
        "psnr_opaque_before": psnr_opq_before, "psnr_opaque_after": psnr_opq_after, "n_test_views": n_test,
        "psnr_by_step": by_step, "below_crop": below_diag, "knn": knn_info, "rasterize_mode": rmode,
        "gpu_used": {"knn": knn_device, "render": bool(has_gpu)}}
    if crop_info["source"] == "auto":                    # 手填方框時不加鍵（stats 與原版相同）
        stats["crop_auto"] = crop_info
    log.info(f"輸出：{ctx.paths.rel(run_dir / 'cleaned.ply')}（evaluate / export）、"
             "cleanup_check.jpg、render_compare.jpg")
    return stats


STEP = StepDef("cleanup", run, description="模型清理（原 S12）")
