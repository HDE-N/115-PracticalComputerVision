"""export：網頁匯出 —— cleaned.ply → .splat，讀回驗證、GPU 渲染比較，輸出到 web/assets/（說明：docs/steps/export.md）。

    gs3d run export --scene box_001 [--input-run <cleanup 的 run>]
    cd web && python -m http.server 8080      # 瀏覽器開 http://localhost:8080/?scene=box_001

- .splat 每顆 32 bytes；檢查大小並讀回驗證。
- 會超過 max_size_mb 時（trim_to_max_size: true，M6c），依重要度只保留上限內的高斯，並以只警告的檢查記錄捨棄比例；
  渲染比較仍用未裁減的 cleaned.ply，差異包含裁減的損失。
- 以 gsplat 在 GPU 上比較 cleaned.ply 與 .splat 的渲染（.splat 只有 0 階顏色）。
- 門檻通過時才更新 `params.export.web_dir`/assets/（相對於專案根目錄）與 run 內的 site/（可直接部署的靜態網站）。
- 渲染模式用 train 訓練時的光柵化模式（cleanup stats.json 的 rasterize_mode，沒有時由 train run 判斷）；
  網頁設定 json 的 antialiased 依此設定。

GPU：渲染比較用 GPU（gsplat）；沒有 GPU 時跳過比較並警告。.splat 轉換與驗證是 NumPy 向量運算（CPU，約 1 秒）。

程式來源：
  ① .splat 格式：antimatter15/splat convert.py（MIT）的欄位排列與重要度排序（經 core/splat.py，以 NumPy 重寫）；
     gsplat v1.5.3 rasterization（經 core/render.py）；NumPy；Python 標準函式庫 re
  ② 移植自原資料夾 S14/export.py（2026-12-12，流程、檢查、門檻、網頁設定與 stats 鍵不變；
     stats 的 web_assets / site 改成相對於專案根目錄）：main()、META_RE、build_site、check_site、fmt_e；
     core/splat.py（SPLAT_DTYPE、to_splat、splat_to_gaussians、unit_quats、write_splat、read_splat）、
     core/gs_ply.py、core/render.py（RENDER_MODES、GaussianRenderer、psnr）、core/views.py（pick_evenly）、
     core/gpu.py、core/plots.py（draw_render_compare）、steps/_runs.py（views_of_train：M6b、render_mode_of）、runtime
  ③ 自行撰寫（原資料夾撰寫）：.splat 讀回驗證、渲染比較、網頁設定 json、site/ 打包與檢查；
     M6c（2026-12-13）：超過大小上限時依重要度裁減（core/splat.py 的 trim_count）；
     M6e（2026-12-16）：三項讀回檢查標為必要條件（required）；
     M8d（2026-12-16）：site/ 完成後的提示改成 gs3d deploy
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.gpu import cuda_available
from gs3d_pipeline.core.gs_ply import read_ply
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.plots import EXPORT_COMPARE_LABELS, draw_render_compare
from gs3d_pipeline.core.render import RENDER_MODES
from gs3d_pipeline.core.splat import SPLAT_DTYPE, splat_to_gaussians, to_splat, trim_count, unit_quats, write_splat
from gs3d_pipeline.core.views import pick_evenly
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import link_or_copy, read_json, write_json_atomic, write_text_atomic
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.run import resolve_run
from gs3d_pipeline.steps._runs import render_mode_of, views_of_train
from gs3d_pipeline.steps.base import StepDef

META_RE = re.compile(r'(<meta name="default-scene" content=")[^"]*(">)')


def fmt_e(v: float | None) -> str:
    return "—" if v is None else f"{v:.3g}"


def build_site(index_src: Path, run_dir: Path, key: str, splat: Path, web_cfg: Mapping[str, Any]) -> Path:
    """run/site/：index.html（預設場景改成 key）、.nojekyll、assets/<key>.json、assets/<key>.splat（硬連結）。"""
    if not index_src.exists():
        raise InputError(f"找不到網頁 {index_src}（params.export.web_dir 應指向含 index.html 的資料夾）")
    site = run_dir / "site"
    (site / "assets").mkdir(parents=True, exist_ok=True)
    html = index_src.read_text(encoding="utf-8")
    html, n = META_RE.subn(rf"\g<1>{key}\g<2>", html)
    if n != 1:
        raise InputError(f"{index_src} 中找不到唯一的 <meta name=\"default-scene\">（找到 {n} 個）")
    write_text_atomic(site / "index.html", html)
    write_text_atomic(site / ".nojekyll", "")
    write_json_atomic(site / "assets" / f"{key}.json", dict(web_cfg))
    link_or_copy(splat, site / "assets" / f"{key}.splat")
    return site


def check_site(site: Path, key: str, splat: Path) -> tuple[bool, str]:
    need = [site / "index.html", site / ".nojekyll", site / "assets" / f"{key}.json", site / "assets" / f"{key}.splat"]
    missing = [p.relative_to(site).as_posix() for p in need if not p.exists()]
    if missing:
        return False, f"缺少 {missing}"
    if (site / "assets" / f"{key}.splat").stat().st_size != splat.stat().st_size:
        return False, ".splat 大小與匯出檔不同"
    m = META_RE.search((site / "index.html").read_text(encoding="utf-8"))
    if not m or f'content="{key}"' not in m.group(0):
        return False, "index.html 的預設場景沒有改成本場景"
    files = sum(1 for p in site.rglob("*") if p.is_file())
    return True, f"{files} 個檔案（index.html、.nojekyll、assets/{key}.json、assets/{key}.splat），預設場景 {key}"


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.export
    log = ctx.log
    run_dir = ctx.run_dir
    key = ctx.scene
    scene_cfg = ctx.config["scene"]

    s12 = ctx.upstream("cleanup")
    s12st = read_json(s12 / "stats.json")
    ply = s12 / s12st.get("ply", "cleaned.ply")
    with ctx.stage("讀取 PLY"):
        g = read_ply(ply)
    log.info(f"輸入：{ctx.paths.rel(ply)}，{len(g)} 顆高斯，{ply.stat().st_size / 1e6:.1f} MB")
    # 光柵化模式：cleanup stats.json 的 rasterize_mode；舊的 cleanup run 沒有時，從 train run 判斷
    rmode = s12st.get("rasterize_mode")
    if rmode not in RENDER_MODES:
        s10_run = step_dir(ctx.paths.runs_dir, "train", key) / str(s12st.get("input_run"))
        rmode = render_mode_of(s10_run)
        log.info(f"   cleanup 沒有記錄渲染模式，依 train {s10_run.name} 判斷")
    log.info(f"渲染模式：{rmode}（同 train；網頁 antialiased = {'true' if rmode == 'antialiased' else 'false'}）")

    # ---- 1. 轉成 .splat（超過大小上限時依重要度裁減，M6c）
    out = run_dir / f"{key}.splat"
    sort = P.sort_by_importance
    max_mb = P.max_size_mb
    trim: dict[str, Any] | None = None
    with ctx.stage("轉成 .splat"):
        arr, order, rgba_ref, q_ref = to_splat(g, sort)
        n_keep = trim_count(len(arr), max_mb)
        if n_keep < len(arr) and P.trim_to_max_size:
            if not sort:
                log.info(f"   .splat 會超過 {max_mb} MB，但 sort_by_importance: false，無法依重要度裁減（不裁減）")
            elif n_keep == 0:
                log.info(f"   max_size_mb = {max_mb} 連一顆高斯（32 bytes）都放不下，不裁減")
            else:
                # 依重要度排序後只留前 n_keep 顆（大且不透明的在前；antimatter15 的排序）
                trim = {"n_before": len(arr), "n_after": n_keep, "dropped": len(arr) - n_keep,
                        "dropped_ratio": (len(arr) - n_keep) / len(arr), "max_size_mb": max_mb}
                arr, order, rgba_ref, q_ref = arr[:n_keep], order[:n_keep], rgba_ref[:n_keep], q_ref[:n_keep]
        write_splat(out, arr)
    size_mb = out.stat().st_size / 1e6
    log.info(f".splat：{len(arr)} 顆、{size_mb:.1f} MB（{'依重要度排序' if sort else '原順序'}；高階 SH 捨棄）")
    if trim is not None:
        ctx.check("裁減到大小上限", False,
                  f"cleaned.ply {trim['n_before']:,} 顆 → .splat {trim['n_after']:,} 顆，"
                  f"依重要度捨棄 {trim['dropped']:,} 顆（{trim['dropped_ratio']:.1%}）以符合 {max_mb} MB；"
                  "損失見渲染比較（.splat vs cleaned.ply）",
                  warn_only=True)
    ok_size = ctx.check(".splat 大小", size_mb <= max_mb, f"{size_mb:.1f} MB（≤ {max_mb} MB）")

    # ---- 2. 讀回驗證（裁減時和保留的部分比較）
    n_out = len(arr)
    with ctx.stage("讀回驗證"):
        back = np.fromfile(out, SPLAT_DTYPE)
        ok_len = ctx.check("讀回：檔案長度", out.stat().st_size == n_out * 32 and len(back) == n_out,
                           f"{out.stat().st_size} bytes = {len(back)} 顆 × 32（應為 {n_out} 顆）", required=True)
        pos_err = col_err = None
        rot_med = rot_max = None
        if ok_len:
            pos_err = float(np.abs(back["pos"].astype(np.float64) - g.means[order].astype(np.float64)).max())
            col_err = float(np.abs(back["rgba"].astype(np.float64) - rgba_ref).max())
            qb = unit_quats((back["rot"].astype(np.float64) - 128.0) / 128.0)
            ang = np.degrees(2 * np.arccos(np.clip(np.abs((qb * q_ref).sum(1)), 0, 1)))
            rot_med, rot_max = float(np.median(ang)), float(ang.max())
        lim_p, lim_c = P.max_pos_err_m, P.max_color_err
        ok_pos = ctx.check("讀回：位置", pos_err is not None and pos_err <= lim_p,
                           f"最大差 {fmt_e(pos_err)} m（≤ {lim_p:g} m；float32 原樣寫入應為 0）", required=True)
        ok_col = ctx.check("讀回：顏色與不透明度", col_err is not None and col_err <= lim_c + 1e-6,
                           f"RGBA 最大差 {fmt_e(col_err)}（0–255，≤ {lim_c}；8 bit 量化）", required=True)
        if rot_med is not None:
            log.info(f"   （只列出）四元數 8 bit 量化的旋轉誤差：中位數 {rot_med:.2f}°、最大 {rot_max:.2f}°")

    # ---- 3. GPU 渲染比較
    cmp: dict[str, Any] = {}
    has_gpu = cuda_available()
    if not ok_len:
        ctx.warn("讀回失敗，跳過渲染比較")
    elif not has_gpu:
        ctx.check("渲染比較", False, "沒有 CUDA GPU，gsplat 無法渲染，跳過比較", warn_only=True)
    else:
        import torch

        from gs3d_pipeline.core.render import GaussianRenderer, psnr

        s9 = ctx.upstream("align", primary=False, ref=s12st.get("align_run"))
        s10 = ctx.upstream("train", primary=False, ref=s12st.get("input_run"))
        tests, _ = views_of_train(s10, s9)    # 同 cleanup：train 的測試清單（沒有清單時每 test_every 張取 1 張）
        show = set(pick_evenly(len(tests), P.render_views))
        op_a = cfg.params.cleanup.opaque_alpha
        vals, fig = [], []
        with ctx.stage("GPU 渲染比較"):
            r_ply, r_spl = GaussianRenderer(g, mode=rmode), GaussianRenderer(splat_to_gaussians(back), mode=rmode)
            for i, v_ in enumerate(tests):
                gt = v_.gt().astype(np.float32) / 255.0
                h, w = gt.shape[:2]
                a, alpha_a = r_ply.render(v_.K, v_.R, v_.t, w, h)
                b, _ = r_spl.render(v_.K, v_.R, v_.t, w, h)
                m = alpha_a > op_a                                    # 不透明區域（同 cleanup）
                vals.append((psnr(a, gt, m), psnr(b, gt, m), psnr(b, a, m), psnr(b, a), float(m.mean())))
                if i in show:
                    fig.append((v_.label(), gt, a, b))
            del r_ply, r_spl
            torch.cuda.empty_cache()
        v = np.nanmean(np.array(vals, float), 0)
        cmp = {"n_views": len(tests), "psnr_opaque_ply_vs_gt": v[0], "psnr_opaque_splat_vs_gt": v[1],
               "psnr_opaque_splat_vs_ply": v[2], "psnr_full_splat_vs_ply": v[3], "opaque_ratio": v[4],
               "opaque_alpha": op_a}
        log.info(f"   （只列出）不透明區域 PSNR（vs 實拍）：cleaned.ply {v[0]:.2f} dB → .splat {v[1]:.2f} dB"
                 f"（差 {v[1] - v[0]:+.2f} dB）；.splat vs cleaned.ply：不透明區域 {v[2]:.2f} dB、整張 {v[3]:.2f} dB"
                 f"（{len(tests)} 張測試視角，不透明區域平均佔畫面 {v[4]:.1%}；差異來自捨棄高階 SH 與 8 bit 量化）")
        if fig:
            imwrite(run_dir / "render_compare.jpg", draw_render_compare(fig, EXPORT_COMPARE_LABELS))

    # ---- 4. 輸出到網頁（只在門檻通過時）
    passed = ok_size and ok_len and ok_pos and ok_col
    web_assets = ctx.paths.in_root(P.web_dir) / "assets"
    s11_obj = None
    try:
        s11_obj = read_json(resolve_run(step_dir(ctx.paths.runs_dir, "evaluate", key)) / "metrics.json").get("object")
    except (InputError, FileNotFoundError):
        log.info("   evaluate 沒有 latest，網頁不顯示物體尺寸")
    viewer = scene_cfg.get("viewer") or {}
    web_cfg = {
        "scene": key, "description": scene_cfg.get("description", ""), "splat": f"{key}.splat",
        "n_gaussians": len(arr), "size_mb": round(size_mb, 1), "export_run": run_dir.name, "source_run": s12.name,
        "created": datetime.now().isoformat(timespec="seconds"),
        "camera_up": viewer.get("camera_up", [0, 1, 0]), "position": viewer.get("position", [0.5, 0.4, 0.5]),
        "look_at": viewer.get("look_at", [0, 0, 0]), "alpha_threshold": P.splat_alpha_threshold,
        # GaussianSplats3D 的 antialiased 選項（只對以抗鋸齒訓練的模型正確）
        "antialiased": rmode == "antialiased",
        "object_dims_mm": None if not s11_obj else [round(s11_obj["length_mm"], 1), round(s11_obj["width_mm"], 1),
                                                     round(s11_obj["height_mm"], 1)],
        "object_measured_mm": None if not s11_obj else s11_obj.get("measured_mm"),
    }
    write_json_atomic(run_dir / f"{key}.json", web_cfg)
    if passed:
        web_assets.mkdir(parents=True, exist_ok=True)
        link_or_copy(out, web_assets / f"{key}.splat")
        write_json_atomic(web_assets / f"{key}.json", web_cfg)
        log.info(f"網頁：{ctx.paths.rel(web_assets / (key + '.splat'))}、{key}.json 已更新"
                 f"（cd {ctx.paths.rel(web_assets.parent)} && python -m http.server 8080，"
                 f"開 http://localhost:8080/?scene={key}）")
    else:
        ctx.warn("門檻未通過：不更新 web/assets/")

    # ---- 5. 靜態網站 site/（可直接部署；只在門檻通過時）
    site_dir = None
    if passed and P.site:
        with ctx.stage("產生 site/"):
            site_dir = build_site(web_assets.parent / "index.html", run_dir, key, out, web_cfg)
        ok_site, detail = check_site(site_dir, key, out)
        ctx.check("site/ 輸出", ok_site, detail)
        if ok_site:
            log.info(f"靜態網站：{ctx.paths.rel(site_dir)}/（{size_mb:.1f} MB）。"
                     f"部署到 GitHub Pages：gs3d deploy --scene {key}（docs/deploy.md）")

    stats: dict[str, Any] = {
        "input_run": s12.name, "n_gaussians": len(arr), "splat": out.name, "splat_mb": size_mb,
        "sorted_by_importance": sort, "readback": {"pos_err_m": pos_err, "rgba_err": col_err,
                                                   "rot_err_deg_median": rot_med, "rot_err_deg_max": rot_max},
        "render_compare": cmp, "web_assets": ctx.paths.rel(web_assets) if passed else None, "web_config": web_cfg,
        "site": ctx.paths.rel(site_dir) if site_dir else None, "rasterize_mode": rmode,
        "gpu_used": {"render": bool(has_gpu and ok_len)}}
    if trim is not None:                                 # 有裁減才加鍵（沒有裁減時 stats 與原版相同）
        stats["trim"] = trim
    return stats


STEP = StepDef("export", run, description="網頁匯出（原 S14）")
