"""export：網頁匯出 —— cleaned.ply → .splat，讀回驗證、GPU 渲染比較，輸出到 web/assets/（說明：docs/steps/export.md）。

    gs3d run export --scene box_001 [--input-run <cleanup 的 run>]
    cd web && python -m http.server 8080      # 瀏覽器開 http://localhost:8080/?scene=box_001

- .splat 每顆 32 bytes；檢查大小並讀回驗證。
- 會超過 max_size_mb 時（trim_to_max_size: true，M6c），依重要度只保留上限內的高斯，並以只警告的檢查記錄捨棄比例；
  渲染比較仍用未裁減的 cleaned.ply，差異包含裁減的損失。
- 以 gsplat 在 GPU 上比較 cleaned.ply 與 .splat 的渲染（.splat 只有 0 階顏色）。
- 門檻通過時才更新 `params.export.web_dir`/assets/（相對於專案根目錄）與 run 內的 site/（可直接部署的靜態網站）；
  `--no-latest` 時不更新 web/assets/，只產生 site/（M7e）。
- 渲染模式用 train 訓練時的光柵化模式（cleanup stats.json 的 rasterize_mode，沒有時由 train run 判斷）；
  網頁設定 json 的 antialiased 依此設定。
- 教室場景（type: room，M7e）：網頁設定另加 type、room、walk、tour，evaluate 的 walkable.json 複製成
  `<scene>_walkable.json` 放進 web/assets/ 與 site/assets/（網頁的走動模式擋牆用）；物品場景的輸出不變。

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
     M8d（2026-12-16）：site/ 完成後的提示改成 gs3d deploy；
     M7e（2026-12-16）：教室場景的網頁設定與可走範圍（room_web）、site/ 的檔案清單（site_files）、
     params.export.evaluate_run、--no-latest 不更新 web/assets/；格子的換算用 core/room.py 的 cells_of
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig, Viewer
from gs3d_pipeline.core.gpu import cuda_available
from gs3d_pipeline.core.gs_ply import read_ply
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.plots import EXPORT_COMPARE_LABELS, draw_render_compare
from gs3d_pipeline.core.render import RENDER_MODES
from gs3d_pipeline.core.room import cells_of
from gs3d_pipeline.core.splat import SPLAT_DTYPE, splat_to_gaussians, to_splat, trim_count, unit_quats, write_splat
from gs3d_pipeline.core.views import pick_evenly
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import link_or_copy, read_json, read_json_or, write_json_atomic, write_text_atomic
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.run import resolve_run
from gs3d_pipeline.steps._runs import render_mode_of, table_y_of, views_of_train
from gs3d_pipeline.steps.base import StepDef

META_RE = re.compile(r'(<meta name="default-scene" content=")[^"]*(">)')
ROOM_WEB_KEYS = ("length_m", "width_m", "height_m", "yaw_deg", "floor_y_m", "measured_m")   # 網頁顯示的房間鍵（M7e）


def fmt_e(v: float | None) -> str:
    return "—" if v is None else f"{v:.3g}"


def walk_file(key: str) -> str:
    """教室場景的可走範圍在 assets/ 的檔名（M7e）。"""
    return f"{key}_walkable.json"


def site_files(key: str, web_cfg: Mapping[str, Any]) -> list[str]:
    """site/ 應有的檔案（相對路徑）；網頁設定有 walk.file 時多一個可走範圍（M7e）。"""
    files = ["index.html", ".nojekyll", f"assets/{key}.json", f"assets/{key}.splat"]
    walk = web_cfg.get("walk")
    if isinstance(walk, Mapping) and walk.get("file"):
        files.append(f"assets/{walk['file']}")
    return files


def build_site(index_src: Path, run_dir: Path, key: str, splat: Path, web_cfg: Mapping[str, Any],
               extra: Mapping[str, Path] | None = None) -> Path:
    """run/site/：index.html（預設場景改成 key）、.nojekyll、assets/<key>.json、assets/<key>.splat（硬連結）；
    extra：另外放進 assets/ 的檔案（檔名 → 來源，M7e 的可走範圍）。"""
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
    for name, src in (extra or {}).items():
        link_or_copy(src, site / "assets" / name)
    return site


def check_site(site: Path, key: str, splat: Path) -> tuple[bool, str]:
    web_cfg = read_json_or(site / "assets" / f"{key}.json", {})
    if not isinstance(web_cfg, Mapping):
        web_cfg = {}
    walk = web_cfg.get("walk")
    if isinstance(walk, Mapping) and walk.get("file") not in (None, walk_file(key)):
        return False, f"網頁設定的 walk.file 應為 {walk_file(key)}（實際 {walk.get('file')}）"
    need = site_files(key, web_cfg)
    missing = [n for n in need if not (site / n).exists()]
    if missing:
        return False, f"缺少 {missing}"
    if (site / "assets" / f"{key}.splat").stat().st_size != splat.stat().st_size:
        return False, ".splat 大小與匯出檔不同"
    m = META_RE.search((site / "index.html").read_text(encoding="utf-8"))
    if not m or f'content="{key}"' not in m.group(0):
        return False, "index.html 的預設場景沒有改成本場景"
    files = sum(1 for p in site.rglob("*") if p.is_file())
    return True, f"{files} 個檔案（{'、'.join(need)}），預設場景 {key}"


def evaluate_dir(ctx: StepContext, ref: str | None) -> Path | None:
    """網頁用的 evaluate run：ref（params.export.evaluate_run）指定時一定要找到；None = latest，沒有時回傳 None。"""
    sdir = step_dir(ctx.paths.runs_dir, "evaluate", ctx.scene)
    try:
        return resolve_run(sdir, ref)
    except InputError as e:
        if ref is not None:
            raise InputError(f"params.export.evaluate_run：{e}") from e
        return None


def crop_xz_of(scene_cfg: Mapping[str, Any], s12st: Mapping[str, Any]) -> list[list[float]] | None:
    """場景裁切框的 x、z 範圍 [[x_min, z_min], [x_max, z_max]]；crop: auto 時用 cleanup 記錄的框（同 evaluate）。"""
    crop = scene_cfg.get("crop")
    if not isinstance(crop, Mapping):
        crop = s12st.get("crop") if isinstance(s12st.get("crop"), Mapping) else None
    if crop is None:
        return None
    return [[float(crop["min"][0]), float(crop["min"][2])], [float(crop["max"][0]), float(crop["max"][2])]]


def room_web(ctx: StepContext, cfg: Gs3dConfig, ev_dir: Path | None, cleanup_run: str,
             s12st: Mapping[str, Any]) -> tuple[dict[str, Any], Path | None, dict[str, Any]]:
    """教室場景（M7e）：網頁設定的 type、room、walk、tour；可走範圍的來源檔（沒有時 None）；stats 的 room_web。"""
    log = ctx.log
    key = ctx.scene
    scene_cfg = ctx.config["scene"]
    viewer = scene_cfg.get("viewer") or {}
    defaults = Viewer.model_fields

    def vw(name: str) -> float:
        return float(viewer.get(name, defaults[name].default))

    metrics = read_json_or(ev_dir / "metrics.json", {}) if ev_dir is not None else {}
    room = metrics.get("room") if isinstance(metrics, Mapping) else None
    src = ev_dir / "walkable.json" if ev_dir is not None else None
    walk_any = read_json_or(src, None) if src is not None else None
    walk: dict[str, Any] = walk_any if isinstance(walk_any, dict) else {}
    n_walk = sum(r.count("1") for r in walk["rows"]) if walk else 0
    use_walk = bool(walk) and n_walk > 0
    if ev_dir is None:
        log.info("   evaluate 沒有 latest：網頁沒有房間尺寸與可走範圍")
    if use_walk:
        cell = float(walk["cell_m"])
        detail = (f"{ev_dir.name if ev_dir else ''} 的 walkable.json：可走 {n_walk:,} 格"
                  f"（{n_walk * cell * cell:.1f} m²，每格 {cell * 100:g} cm）")
    elif walk:
        detail = "walkable.json 沒有可走的格子：網頁的走動只限制在裁切框內，不擋牆"
    else:
        detail = "沒有 walkable.json（evaluate 沒有教室模式的結果）：網頁的走動只限制在裁切框內，不擋牆"
    ctx.check("可走範圍", use_walk, detail, warn_only=True)
    if use_walk:
        wrun = walk.get("cleanup_run")
        same = wrun == cleanup_run
        ctx.check("可走範圍與模型一致", same,
                  f"walkable.json 由 cleanup {wrun} 算出，本次 cleanup {cleanup_run}"
                  + ("" if same else "（照樣使用：同一座標系；要一致請重跑 evaluate 再 export）"), warn_only=True)

    tour: list[dict[str, Any]] = [
        {"name": str(t["name"]), "position": [float(t["position"][0]), float(t["position"][1])],
         "look_at": [float(v) for v in t["look_at"]]} for t in viewer.get("tour") or []]
    bad: list[str] = []
    if tour and use_walk:
        ij, inside = cells_of([t["position"] for t in tour], walk)
        rows = walk["rows"]
        bad = [t["name"] for t, (i, j), ok in zip(tour, ij, inside, strict=True) if not (ok and rows[i][j] == "1")]
        ctx.check("導覽點在可走範圍內", not bad,
                  f"{len(tour) - len(bad)}/{len(tour)} 個導覽點可走"
                  + (f"；不可走：{bad}（網頁移到最近的可走格子）" if bad else ""), warn_only=True)

    if use_walk:
        floor_y = float(walk["floor_y"])
    elif isinstance(room, Mapping):
        floor_y = float(room["floor_y_m"])
    else:
        floor_y = table_y_of(cfg)[0]
    web: dict[str, Any] = {
        "type": "room",
        "room": {k: room.get(k) for k in ROOM_WEB_KEYS} if isinstance(room, Mapping) else None,
        "walk": {"file": walk_file(key) if use_walk else None, "floor_y": floor_y,
                 "eye_height_m": vw("eye_height_m"), "speed_mps": vw("walk_speed_mps"), "fov_deg": vw("fov_deg"),
                 "evaluate_run": ev_dir.name if ev_dir is not None else None,
                 "crop_xz": crop_xz_of(scene_cfg, s12st)},
        "tour": tour,
    }
    st: dict[str, Any] = {"evaluate_run": ev_dir.name if ev_dir is not None else None,
                          "walkable": walk_file(key) if use_walk else None,
                          "walkable_cleanup_run": walk.get("cleanup_run") if walk else None, "n_walkable": n_walk,
                          "tour_not_walkable": bad}
    log.info(f"教室場景：網頁加走動模式（眼睛高度 {web['walk']['eye_height_m']:g} m、地板 y = {floor_y * 1000:.1f} mm、"
             f"導覽點 {len(tour)} 個、可走範圍 {'有' if use_walk else '沒有'}）")
    return web, (src if use_walk else None), st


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

    # ---- 4. 輸出到網頁（只在門檻通過、沒有 --no-latest 時）
    passed = ok_size and ok_len and ok_pos and ok_col
    web_assets = ctx.paths.in_root(P.web_dir) / "assets"
    ev_dir = evaluate_dir(ctx, P.evaluate_run)
    s11_metrics = read_json_or(ev_dir / "metrics.json", None) if ev_dir is not None else None
    s11_obj = s11_metrics.get("object") if isinstance(s11_metrics, Mapping) else None
    if s11_metrics is None:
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
    # 教室場景（M7e）：走動模式的設定與可走範圍；物品場景不加鍵
    room_st: dict[str, Any] | None = None
    extra: dict[str, Path] = {}
    if str(scene_cfg.get("type", "object")) == "room":
        room_keys, walk_src, room_st = room_web(ctx, cfg, ev_dir, s12.name, s12st)
        web_cfg.update(room_keys)
        if walk_src is not None:
            walk_out = run_dir / walk_file(key)
            write_text_atomic(walk_out, walk_src.read_text(encoding="utf-8"))
            extra[walk_out.name] = walk_out
    write_json_atomic(run_dir / f"{key}.json", web_cfg)
    update_web = passed and not ctx.options.no_latest
    if update_web:
        web_assets.mkdir(parents=True, exist_ok=True)
        link_or_copy(out, web_assets / f"{key}.splat")
        for name, src in extra.items():
            link_or_copy(src, web_assets / name)
        write_json_atomic(web_assets / f"{key}.json", web_cfg)
        log.info(f"網頁：{ctx.paths.rel(web_assets / (key + '.splat'))}、{key}.json"
                 + "".join(f"、{n}" for n in extra) + " 已更新"
                 f"（cd {ctx.paths.rel(web_assets.parent)} && python -m http.server 8080，"
                 f"開 http://localhost:8080/?scene={key}）")
    elif passed:
        log.info("--no-latest：不更新 web/assets/（只產生 run 內的 site/；M7e）")
    else:
        ctx.warn("門檻未通過：不更新 web/assets/")

    # ---- 5. 靜態網站 site/（可直接部署；只在門檻通過時）
    site_dir = None
    if passed and P.site:
        with ctx.stage("產生 site/"):
            site_dir = build_site(web_assets.parent / "index.html", run_dir, key, out, web_cfg, extra)
        ok_site, detail = check_site(site_dir, key, out)
        ctx.check("site/ 輸出", ok_site, detail)
        if ok_site:
            log.info(f"靜態網站：{ctx.paths.rel(site_dir)}/（{size_mb:.1f} MB）。"
                     f"部署到 GitHub Pages：gs3d deploy --scene {key}（docs/deploy.md）")

    stats: dict[str, Any] = {
        "input_run": s12.name, "n_gaussians": len(arr), "splat": out.name, "splat_mb": size_mb,
        "sorted_by_importance": sort, "readback": {"pos_err_m": pos_err, "rgba_err": col_err,
                                                   "rot_err_deg_median": rot_med, "rot_err_deg_max": rot_max},
        "render_compare": cmp, "web_assets": ctx.paths.rel(web_assets) if update_web else None, "web_config": web_cfg,
        "site": ctx.paths.rel(site_dir) if site_dir else None, "rasterize_mode": rmode,
        "gpu_used": {"render": bool(has_gpu and ok_len)}}
    if trim is not None:                                 # 有裁減才加鍵（沒有裁減時 stats 與原版相同）
        stats["trim"] = trim
    if room_st is not None:                              # 教室場景才加鍵（M7e）
        stats["room_web"] = room_st
    return stats


STEP = StepDef("export", run, description="網頁匯出（原 S14）")
