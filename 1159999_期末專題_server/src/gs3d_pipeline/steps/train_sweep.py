"""train_sweep：訓練設定實驗（實驗步驟，GPU）—— 依序以不同的 gsplat 設定組訓練，再以各組共同的物體區域比較
（說明：docs/steps/train_sweep.md）。

    gs3d run train_sweep --scene box_001 [--presets a,b] [--resume <sweep run>] [--reuse 名稱=<train run>]

- 每組以子行程執行 train（--no-latest，不更新 train 的 latest.txt）。全部訓練完後，以同一組測試視角比較：
  gsplat 的整張指標，以及「物體區域 PSNR」與「不透明覆蓋率」。
- 物體區域 = 各組 PLY 以場景 crop 裁切後、alpha > opaque_alpha 的像素交集（mask_mode: intersect）。
  mask_mode: ref 只用基準組的不透明區域：基準組自己的破洞被排除、其他組的破洞被算進去，基準組必勝，只保留供對照。
- 每組以自己訓練時的光柵化模式渲染（classic / antialiased）。
- 多尺度（params.sweep.eval_scales）：K 等比例縮放、實拍以 INTER_AREA 縮小，各尺度另取共同遮罩。
- 不是門檻：各組的 train 檢查照常記錄（PSNR 未達門檻的結束碼 2 屬預期），選定設定由使用者決定。

防崩潰：每組是獨立行程，失敗就記錄並繼續；每組開始前確認硬碟剩餘 ≥ min_free_gb；每組結束就寫 sweep_state.json，
中斷後以 --resume 接續；比較階段某一組出錯也只略過該組。

結束碼：0 = 至少一組完成（比較結果已輸出）；2 = 沒有任何一組完成；1 = 執行錯誤；130 = 中斷。
GPU：訓練由各組子行程的 gsplat 執行；比較階段以 gsplat 在 GPU 上渲染。本行程在訓練期間不佔用 GPU。

程式來源：
  ① gsplat v1.5.3 gsplat.rasterization（經 core/render.py，rasterize_mode classic / antialiased，Apache-2.0）；
     NumPy；Python 標準函式庫 time
     多尺度測試的做法參考 Mip-Splatting（Yu et al., CVPR 2024）：以縮小的影像測試（只參考做法，未複製程式）
  ② 移植自原資料夾 tools/train_sweep.py（2026-12-13，比較方法、比較表欄位、stats 鍵、sweep_state.json 格式不變）；
     core/compare.py（nanmean、crop_gaussians、color_fit、scale_K、downscale）、core/plots.py（draw_sweep_compare）、
     core/render.py（GaussianRenderer、psnr）、core/gs_ply.py（read_ply）、core/views.py（pick_evenly）、
     core/gpu.py（cuda_available、release_cuda_cache）、
     steps/_runs.py（views_of_train、read_test_list：M6b、render_mode_of；crop_of、describe_crop：crop: auto，M6c）、
     steps/_sweep.py（設定組、子行程、以 pid 找 run、接續）
  ③ 自行撰寫（原資料夾撰寫）：設定組排程、接續 / 沿用、共同遮罩（交集）的物體區域 PSNR 與覆蓋率、
     顏色校正比較、多尺度比較、比較表與對照圖；M6c（2026-12-13）：crop: auto 由基準組的 align run 計算；
     M7b（2026-12-16）：crop_of 傳入場景 type（room 用教室的自動裁切框）
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig, TrainSweepParams
from gs3d_pipeline.core.compare import color_fit, crop_gaussians, downscale, nanmean, scale_K
from gs3d_pipeline.core.gpu import cuda_available, release_cuda_cache
from gs3d_pipeline.core.gs_ply import read_ply
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.plots import draw_sweep_compare
from gs3d_pipeline.core.render import GaussianRenderer, psnr
from gs3d_pipeline.core.views import pick_evenly
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import read_json, save_csv, write_text_atomic
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.steps import _sweep
from gs3d_pipeline.steps._runs import crop_of, describe_crop, read_test_list, render_mode_of, views_of_train
from gs3d_pipeline.steps._sweep import fmt
from gs3d_pipeline.steps.base import StepDef

SHOW_KEYS = ("訓練 ", "開始訓練", "[OK]", "[!!]", "[??]", "=====")      # 要顯示的子行程輸出（train 的進度與檢查結果）


def describe(cfg: Gs3dConfig, name: str) -> str:
    """設定組的內容（同原版）：策略、gsplat 參數、步數倍率。"""
    p = cfg.pipeline.trainer.presets.get(name)
    if p is None:
        return "（第 1 版設定）"
    parts = [f"策略 {p.strategy}"] if p.strategy else []
    parts += [" ".join(str(x) for x in p.args)] if p.args else []
    parts += [f"步數 ×{p.steps_scaler:g}"] if p.steps_scaler else []
    return "、".join(parts) or "（第 1 版設定）"


# ---------------------------------------------------------------- 物體區域比較（GPU）
def compare_roi(ctx: StepContext, P: TrainSweepParams, crop: Mapping[str, Any] | None, runs: dict[str, Path],
                comparable: list[str], ref: str, ref_s9: str,
                scales: list[float]) -> tuple[dict[str, dict[str, Any]], float | None, dict[str, str]]:
    """各組的物體區域 PSNR、顏色校正後 PSNR、覆蓋率（各尺度）；回傳 (roi, 原尺度的遮罩比例, 各組渲染模式)。"""
    log = ctx.log
    mask_mode = P.mask_mode
    sub_scales = [s for s in scales if s != 1.0]
    roi: dict[str, dict[str, Any]] = {}
    mask_ratio: float | None = None
    modes = {n: render_mode_of(runs[n]) for n in comparable}
    with ctx.stage("物體區域比較（GPU）"):
        s9 = ctx.upstream("align", primary=False, ref=ref_s9)
        tests, _ = views_of_train(runs[ref], s9)               # 同 cleanup：基準組 train 的測試清單（M6b）
        cams = [(v.K, v.R, v.t) for v in tests]
        gts = [v.gt() for v in tests]                          # RGB uint8
        # 各尺度的相機與實拍：K 等比例縮放，實拍以面積平均縮小
        views: dict[float, tuple[list[Any], list[np.ndarray]]] = {1.0: (cams, gts)}
        for s in sub_scales:
            views[s] = ([(scale_K(K, s), R, t) for K, R, t in cams], [downscale(g8, s) for g8 in gts])
        op_a = P.opaque_alpha
        show_ids = pick_evenly(len(tests), P.compare_views)
        log.info(f"測試視角 {len(tests)} 張（align {s9.name}），尺度 {scales}；物體區域 = "
                 + (f"各組以 crop 裁切後 alpha > {op_a} 的交集（每個尺度各自計算）" if mask_mode == "intersect"
                    else f"基準組 {ref} 以 crop 裁切後 alpha > {op_a}（ref 模式，基準組有利，只供對照）")
                 + "；渲染模式：" + "、".join(f"{n} {m}" for n, m in modes.items()))

        def cropped_renderer(n: str) -> tuple[GaussianRenderer, int]:
            g = crop_gaussians(read_ply(runs[n] / "point_cloud.ply"), crop)
            return GaussianRenderer(g, mode=modes[n]), len(g)       # 每組用自己訓練時的光柵化模式

        def opaque_masks(n: str) -> tuple[dict[float, list[np.ndarray]], int]:
            """第 1 次渲染：本組自己的不透明區域（{尺度: 每張測試視角的布林遮罩}）與裁切後顆數。"""
            r, n_g = cropped_renderer(n)
            own: dict[float, list[np.ndarray]] = {}
            for s in scales:
                own[s] = []
                for (K, R, t), gt8 in zip(*views[s], strict=True):
                    _, alpha = r.render(K, R, t, gt8.shape[1], gt8.shape[0])
                    own[s].append(alpha > op_a)
            del r
            release_cuda_cache()
            return own, n_g

        def evaluate(n: str, masks: dict[float, list[np.ndarray]]
                     ) -> tuple[dict[float, tuple[float | None, float | None]], dict[int, np.ndarray]]:
            """第 2 次渲染：各尺度共用遮罩內的 PSNR、顏色校正後 PSNR，以及對照圖要顯示的影像（原尺度）。"""
            r, _ = cropped_renderer(n)
            res: dict[float, tuple[float | None, float | None]] = {}
            shown: dict[int, np.ndarray] = {}
            for s in scales:
                vals, ccs = [], []
                for j, ((K, R, t), gt8) in enumerate(zip(*views[s], strict=True)):
                    gt = gt8.astype(np.float32) / 255.0
                    rgb, _ = r.render(K, R, t, gt.shape[1], gt.shape[0])
                    vals.append(psnr(rgb, gt, masks[s][j]))
                    ccs.append(psnr(color_fit(rgb, gt, masks[s][j]), gt, masks[s][j]))
                    if s == 1.0 and j in show_ids:
                        shown[j] = (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
                res[s] = (nanmean(vals), nanmean(ccs))
            del r
            release_cuda_cache()
            return res, shown

        # 第 1 次渲染：各組自己的不透明區域
        order = [ref] + [n for n in comparable if n != ref]
        own_masks: dict[str, dict[float, list[np.ndarray]]] = {}
        n_crop: dict[str, int] = {}
        for n in order:
            try:
                own_masks[n], n_crop[n] = opaque_masks(n)
            except Exception as e:  # 某一組出錯只略過該組（同原版）
                log.error(f"   {n}：渲染失敗（{type(e).__name__}: {e}），略過")
        if ref not in own_masks:
            ctx.check("物體區域比較", False, f"基準組 {ref} 渲染失敗，無法比較", warn_only=True)
            return roi, mask_ratio, modes

        # 共用遮罩：intersect = 所有組都不透明的像素（交集）；ref = 只用基準組（有偏差，只供對照）
        members = list(own_masks) if mask_mode == "intersect" else [ref]
        masks = {s: [np.logical_and.reduce([own_masks[m][s][j] for m in members]) for j in range(len(tests))]
                 for s in scales}
        mask_ratio = float(np.mean([m.mean() for m in masks[1.0]]))
        cover = {n: float(np.mean([m.mean() for m in own_masks[n][1.0]])) for n in own_masks}
        del own_masks
        log.info(f"   遮罩（{mask_mode}，{len(members)} 組）平均佔畫面 {mask_ratio:.1%}；各組不透明覆蓋率："
                 + "、".join(f"{n} {v:.1%}" for n, v in cover.items()))
        if mask_mode == "intersect" and mask_ratio < 0.5 * cover[ref]:
            low = min(cover, key=lambda k: cover[k])
            log.warning(f"共同遮罩不到基準組覆蓋率的一半（覆蓋率最低：{low} {cover[low]:.1%}），"
                        "物體區域 PSNR 只代表很小的範圍")

        # 第 2 次渲染：共用遮罩內的 PSNR
        shown_ref: dict[int, np.ndarray] | None = None
        for n in order:
            if n not in cover:
                continue
            try:
                res, shown = evaluate(n, masks)
            except Exception as e:  # 某一組出錯只略過該組（同原版）
                log.error(f"   {n}：渲染失敗（{type(e).__name__}: {e}），略過")
                continue
            p, cc = res[1.0]
            roi[n] = {"psnr": p, "cc_psnr": cc, "coverage": cover[n], "n_cropped": n_crop[n],
                      "rasterize_mode": modes[n],
                      "scales": {s: {"psnr": res[s][0], "cc_psnr": res[s][1]} for s in scales}}
            sc_txt = "；".join(f"×{s:g} 校正後 {fmt(res[s][1], '.2f')} dB" for s in sub_scales)
            if n == ref:
                shown_ref = shown
                log.info(f"   {ref}（基準，{modes[n]}）：物體區域 {fmt(p, '.2f')} dB、校正後 {fmt(cc, '.2f')} dB、"
                         f"覆蓋率 {cover[n]:.1%}" + (f"；{sc_txt}" if sc_txt else ""))
                continue
            rr = roi.get(ref) or {}

            def dd(v: float | None, k_: str, s_: float = 1.0, _rr: dict[str, Any] = rr) -> str:
                r0 = (_rr.get("scales") or {}).get(s_, {}).get(k_)
                return fmt(None if v is None or r0 is None else v - r0, ".2f", signed=True)

            log.info(f"   {n}（{modes[n]}）：物體區域 {fmt(p, '.2f')} dB（{dd(p, 'psnr')}）、"
                     f"校正後 {fmt(cc, '.2f')} dB（{dd(cc, 'cc_psnr')}）、覆蓋率 {cover[n]:.1%}"
                     + "".join(f"；×{s:g} 校正後 {fmt(res[s][1], '.2f')} dB（{dd(res[s][1], 'cc_psnr', s)}）"
                               for s in sub_scales))
            if shown_ref is not None:
                img = draw_sweep_compare([(tests[j].label(), gts[j], shown_ref[j], shown[j], masks[1.0][j])
                                          for j in show_ids], (f"{ref} (ref)", n))
                if img is not None:
                    imwrite(ctx.run_dir / f"compare_{n}.jpg", img)
        ctx.check("物體區域比較", bool(roi),
                  f"{len(roi)} 組（遮罩 {mask_mode}，平均佔畫面 {mask_ratio:.1%}；尺度 {scales}）", warn_only=True)
    return roi, mask_ratio, modes


# ---------------------------------------------------------------- 比較表
def summary_rows(names: list[str], state: _sweep.State, st10: dict[str, dict[str, Any]],
                 passed10: dict[str, Any], roi: dict[str, dict[str, Any]], modes: dict[str, str], ref: str,
                 sub_scales: list[float], settings: dict[str, str]) -> list[dict[str, Any]]:
    """sweep_summary.csv 的各列（欄位與原版相同）。"""
    def d(n: str, k: str, src: Mapping[str, Mapping[str, Any]]) -> float | None:
        v, r0 = (src.get(n) or {}).get(k), (src.get(ref) or {}).get(k)
        return None if v is None or r0 is None else v - r0

    def d_sc(n: str, s: float) -> float | None:
        v = ((roi.get(n) or {}).get("scales") or {}).get(s, {}).get("cc_psnr")
        r0 = ((roi.get(ref) or {}).get("scales") or {}).get(s, {}).get("cc_psnr")
        return None if v is None or r0 is None else v - r0

    rows = []
    for n in names:
        e, s, r_ = state.get(n, {}), st10.get(n, {}), roi.get(n, {})
        row = {
            "preset": n, "status": e.get("status", "未執行"), "settings": settings[n], "s10_run": e.get("s10_run"),
            "rasterize_mode": modes.get(n) or s.get("rasterize_mode"),
            "exit_code": e.get("exit_code"), "s10_passed": passed10.get(n), "minutes": e.get("minutes"),
            "psnr": s.get("psnr"), "ssim": s.get("ssim"), "lpips": s.get("lpips"), "cc_psnr": s.get("cc_psnr"),
            "roi_psnr": r_.get("psnr"), "roi_cc_psnr": r_.get("cc_psnr"), "coverage": r_.get("coverage"),
            "d_psnr": d(n, "psnr", st10), "d_roi_psnr": d(n, "psnr", roi), "d_roi_cc_psnr": d(n, "cc_psnr", roi),
        }
        for sc in sub_scales:                                  # 縮小檢視的物體區域（校正後）PSNR 與基準組的差
            row[f"roi_cc_psnr_x{sc:g}"] = ((r_.get("scales") or {}).get(sc) or {}).get("cc_psnr")
            row[f"d_roi_cc_psnr_x{sc:g}"] = d_sc(n, sc)
        row.update({"num_gaussians": s.get("num_gaussians"), "n_cropped": r_.get("n_cropped"),
                    "ply_mb": s.get("ply_mb"), "train_minutes": s.get("train_minutes"),
                    "peak_gpu_mem_gb": s.get("peak_gpu_mem_gb")})
        rows.append(row)
    return rows


def summary_md(scene: str, run_name: str, ref: str, ref_s9: str | None, ref_te: int, P: TrainSweepParams,
               mask_ratio: float | None, sub_scales: list[float], names: list[str], rows: list[dict[str, Any]],
               settings: dict[str, str]) -> list[str]:
    """比較表（Markdown）的各行。資料列與原版相同；用語「盒子區域」改成「物體區域」，欄名 S10 run 改成 train run。"""
    a = P.opaque_alpha
    lines = [f"# 訓練設定實驗（{scene}）", "",
             f"- sweep run：{run_name}；align：{ref_s9}；測試視角每 {ref_te} 張取 1 張；基準組：{ref}",
             "- 物體區域 = "
             + (f"各組以場景 crop 裁切後 alpha > {a} 的像素交集（所有組共用）" if P.mask_mode == "intersect"
                else f"基準組以場景 crop 裁切後 alpha > {a} 的像素（ref 模式：基準組有利，只供對照）")
             + (f"，平均佔畫面 {mask_ratio:.1%}" if mask_ratio is not None else "（未計算）"),
             "- 覆蓋率 = 各組自己裁切後 alpha > opaque_alpha 的像素佔畫面比例（低 = 有破洞）",
             "- 整張 PSNR / SSIM / LPIPS = gsplat 的測試視角指標（同 train 門檻）；Δ = 與基準組的差；"
             "校正 = 每張先做顏色仿射校正",
             "- 模式 = 渲染時的光柵化模式（classic / antialiased，依各組訓練設定）"
             + ("；×s = 測試視角縮小為 s 倍（K 等比例縮放、實拍以面積平均縮小）的物體區域（校正）PSNR，"
                "遮罩在該尺度另取交集" if sub_scales else ""), "",
             "| 設定組 | 狀態 | 模式 | 整張 PSNR | Δ | SSIM | LPIPS | 物體區域 PSNR | Δ | 物體區域（校正） | Δ | "
             + "".join(f"×{sc:g}（校正） | Δ | " for sc in sub_scales)
             + "覆蓋率 | 高斯數 | 訓練分鐘 | GPU GB | train run |",
             "|" + "------|" * (16 + 2 * len(sub_scales))]
    for r_ in rows:
        ng = r_["num_gaussians"]
        cov = r_["coverage"]
        lines.append(
            f"| {r_['preset']} | {r_['status']} | {r_['rasterize_mode'] or '—'} | {fmt(r_['psnr'], '.2f')} | "
            f"{fmt(r_['d_psnr'], '.2f', signed=True)} | "
            f"{fmt(r_['ssim'], '.4f')} | {fmt(r_['lpips'], '.4f')} | {fmt(r_['roi_psnr'], '.2f')} | "
            f"{fmt(r_['d_roi_psnr'], '.2f', signed=True)} | "
            f"{fmt(r_['roi_cc_psnr'], '.2f')} | {fmt(r_['d_roi_cc_psnr'], '.2f', signed=True)} | "
            + "".join(f"{fmt(r_[f'roi_cc_psnr_x{sc:g}'], '.2f')} | "
                      f"{fmt(r_[f'd_roi_cc_psnr_x{sc:g}'], '.2f', signed=True)} | "
                      for sc in sub_scales)
            + f"{'—' if cov is None else format(cov, '.1%')} | "
            f"{'—' if ng is None else f'{ng:,}'} | {fmt(r_['train_minutes'], '.1f')} | "
            f"{fmt(r_['peak_gpu_mem_gb'], '.1f')} | {r_['s10_run'] or '—'} |")
    lines += ["", "設定內容：", "", *[f"- {n}：{settings[n]}" for n in names]]
    cc_g = [r_ for r_ in rows if r_["cc_psnr"] is not None]
    if cc_g:
        lines += ["", "gsplat 的顏色校正指標（只有雙邊網格會輸出）："
                  + "；".join(f"{r_['preset']} cc_psnr {fmt(r_['cc_psnr'], '.2f')}" for r_ in cc_g)]
    return lines


# ---------------------------------------------------------------- 主程式
def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.sweep
    log, scene, run_dir = ctx.log, ctx.scene, ctx.run_dir
    crop = ctx.config["scene"].get("crop")

    # ---- 1. 設定組
    presets_cfg = cfg.pipeline.trainer.presets
    names = _sweep.preset_names(getattr(args, "presets", None), P.presets)
    _sweep.check_presets(names, presets_cfg, "trainer.presets")
    settings = {n: describe(cfg, n) for n in names}
    log.info(f"設定組（{len(names)} 組）：" + "；".join(f"{n} = {settings[n]}" for n in names))
    s10_dir = step_dir(ctx.paths.runs_dir, "train", scene)

    # ---- 2. 接續 / 沿用
    def usable(e: Any) -> bool:
        return bool(e.get("s10_run") and (s10_dir / e["s10_run"] / "point_cloud.ply").exists())

    resume = getattr(args, "resume", None)
    state = _sweep.load_resume(ctx, resume, usable) if resume else {}
    for item in getattr(args, "reuse", None) or []:
        pname, _, prun = item.partition("=")
        pname, prun = pname.strip(), prun.strip()
        if not prun or not (s10_dir / prun / "point_cloud.ply").exists():
            raise InputError(f"--reuse {item}：找不到 {ctx.paths.rel(s10_dir / prun / 'point_cloud.ply')}")
        if pname not in names:
            log.warning(f"--reuse {item}：{pname} 不在本次的設定組中，忽略")
            continue
        state[pname] = {"status": "done", "s10_run": prun, "exit_code": None, "minutes": None, "source": "reuse"}
        log.info(f"沿用 {pname} = {prun}")
    _sweep.save_state(run_dir, names, state)

    # ---- 3. 依序訓練（每組一個子行程）
    upstream = _sweep.PrimaryUpstream(ctx)
    min_free = P.min_free_gb
    for i, n in enumerate(names, 1):
        tag = f"[{i}/{len(names)}] {n}"
        if state.get(n, {}).get("status") == "done":
            log.info(f"{tag}：沿用 {state[n]['s10_run']}（{state[n].get('source')}）")
            continue
        free_gb = _sweep.free_space_gb(ctx.paths.workspace)
        if free_gb < min_free:
            log.error(f"硬碟剩餘 {free_gb:.1f} GB < {min_free} GB（params.sweep.min_free_gb），停止；"
                      f"之後以 --resume {run_dir.name} 接續")
            for m in names[i - 1:]:
                state.setdefault(m, {"status": "skipped", "reason": f"硬碟剩餘 {free_gb:.1f} GB"})
            _sweep.save_state(run_dir, names, state)
            break
        cmd = _sweep.child_command(ctx, "train", input_run=upstream.name(), overrides=ctx.options.overrides,
                                   preset=("pipeline.trainer.preset", n))
        log.info(f"{tag}：開始（{settings[n]}）；硬碟剩餘 {free_gb:.0f} GB；完整輸出 logs/train_{n}.log")
        ctx.progress((i - 1) / len(names), tag)
        t0 = time.time()
        with ctx.stage(f"訓練 {n}"):
            r = _sweep.run_child(ctx, "train", cmd, f"train_{n}", SHOW_KEYS)   # 2 = train 門檻未全過，屬預期
        ok = r.code in _sweep.CHILD_OK_CODES and r.run is not None and (s10_dir / r.run / "point_cloud.ply").exists()
        state[n] = {"status": "done" if ok else "failed", "s10_run": r.run, "exit_code": r.code,
                    "minutes": round((time.time() - t0) / 60, 1), "source": "this sweep", "pid": r.pid}
        _sweep.save_state(run_dir, names, state)
        log.info(f"{tag}：" + (f"完成（結束碼 {r.code}{'，train 門檻未全過，屬預期' if r.code == 2 else ''}）"
                               if ok else f"失敗（結束碼 {r.code}），繼續下一組")
                 + f"，{state[n]['minutes']} 分鐘，train run {r.run or '（無）'}")
    ctx.progress(1.0, "比較")

    done = [n for n in names if state.get(n, {}).get("status") == "done"]
    not_done = [n for n in names if n not in done]
    undone_txt = ", ".join(f"{n}（{state.get(n, {}).get('status', '未執行')}）" for n in not_done)
    ctx.check("各設定組完成", not not_done,
              f"完成 {len(done)}/{len(names)}" + (f"；未完成：{undone_txt}" if not_done else ""), warn_only=True)
    if not ctx.check("有完成的設定組", bool(done), f"{len(done)} 組"):
        return {"presets": names, "state": state}

    # ---- 4. 比較
    runs = {n: s10_dir / state[n]["s10_run"] for n in done}
    st10 = {n: (dict(read_json(runs[n] / "stats.json")) if (runs[n] / "stats.json").exists() else {}) for n in done}
    passed10 = {n: (read_json(runs[n] / "checks.json").get("passed") if (runs[n] / "checks.json").exists() else None)
                for n in done}
    ref = P.ref_preset
    if ref not in done:
        log.warning(f"基準組 {ref} 沒有完成，改用 {done[0]} 當基準")
        ref = done[0]
    ref_s9, ref_te = st10[ref].get("input_run"), int(st10[ref].get("test_every", 8))
    # 同一個 align run、同樣的測試視角：test_every 相同，且兩邊都有測試清單（M6b）時清單也要相同
    ref_list = read_test_list(runs[ref])

    def same_tests(n: str) -> bool:
        lst = read_test_list(runs[n])
        return int(st10[n].get("test_every", 8)) == ref_te and (lst is None or ref_list is None or lst == ref_list)

    comparable = [n for n in done if st10[n].get("input_run") == ref_s9 and same_tests(n)]
    diff = [n for n in done if n not in comparable]
    ctx.check("各組使用相同的資料", not diff,
              f"align {ref_s9}、每 {ref_te} 張取 1 張測試" + (f"；不同而不比較物體區域：{diff}" if diff else ""),
              warn_only=True)

    # 多尺度：1.0 = 原解析度；0.5、0.25 = 縮小檢視（看鋸齒 / 抗鋸齒的差別）
    scales = sorted({1.0, *[float(s) for s in P.eval_scales]}, reverse=True)
    sub_scales = [s for s in scales if s != 1.0]
    roi: dict[str, dict[str, Any]] = {}
    mask_ratio: float | None = None
    modes: dict[str, str] = {}
    crop_auto: dict[str, Any] | None = None
    if not cuda_available():
        ctx.check("物體區域比較", False, "沒有 CUDA GPU，gsplat 無法渲染，只列 gsplat 指標", warn_only=True)
    elif not ref_s9:
        ctx.check("物體區域比較", False, f"基準組 {ref} 的 stats.json 沒有 input_run（align run）", warn_only=True)
    else:
        if crop == "auto":                               # M6c：由基準組使用的 align run 計算
            crop, crop_auto = crop_of(crop, ctx.upstream("align", primary=False, ref=ref_s9), cfg.params.crop_auto,
                                      str(ctx.config["scene"].get("type", "object")))   # 教室另一種做法（M7b）
            log.info(describe_crop(crop, crop_auto))
        roi, mask_ratio, modes = compare_roi(ctx, P, crop, runs, comparable, ref, ref_s9, scales)

    # ---- 5. 比較表
    rows = summary_rows(names, state, st10, passed10, roi, modes, ref, sub_scales, settings)
    save_csv(run_dir / "sweep_summary.csv", rows)
    lines = summary_md(scene, run_dir.name, ref, ref_s9, ref_te, P, mask_ratio, sub_scales, names, rows, settings)
    write_text_atomic(run_dir / "sweep_summary.md", "\n".join(lines) + "\n")
    h0 = next(i for i, x in enumerate(lines) if x.startswith("| 設定組"))
    log.info("比較表（sweep_summary.md）：\n" + "\n".join(lines[h0:h0 + 2 + len(rows)]))
    log.info(f"輸出：{ctx.paths.rel(run_dir)}（sweep_summary.md、compare_<名稱>.jpg）；各組 train run 在 "
             f"{ctx.paths.rel(s10_dir)}/，latest.txt 未改動")
    log.info(f"選定設定後，正式執行：gs3d run train --scene {scene} --set pipeline.trainer.preset=<名稱>")
    out: dict[str, Any] = {
        "presets": names, "ref_preset": ref, "s9_run": ref_s9, "test_every": ref_te,
        "mask_mode": P.mask_mode, "mask_ratio": mask_ratio, "eval_scales": scales, "rasterize_modes": modes,
        "state": state, "summary": rows,
        "gpu_used": {"train": "各組 train 步驟（gsplat GPU）", "compare": bool(roi)}}
    if crop_auto is not None:                            # 手填方框時不加鍵（stats 與原版相同）
        out.update({"crop": crop, "crop_auto": crop_auto})
    return out


STEP = StepDef("train_sweep", run, add_arguments=_sweep.add_arguments,
               description="訓練設定實驗（原 tools/train_sweep.py；各組訓練後以共同的物體區域比較，latest 不變）")
