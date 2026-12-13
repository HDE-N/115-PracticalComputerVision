"""sfm_sweep：SfM 設定實驗（實驗步驟）—— 依序以不同的 COLMAP 設定組執行 sfm → align，比較位姿精度
（說明：docs/steps/sfm_sweep.md）。

    gs3d run sfm_sweep --scene box_001 [--presets default,guided] [--resume <sweep run>] [--input-run <preprocess run>]

- 每組以子行程執行 sfm（--no-latest），結束碼 0 / 2 且有模型時，再以該 sfm run 執行 align（--no-latest）。
- 主要指標：align 的 ChArUco 角點重投影誤差（corner_reproj_mean_px）。ChArUco 角點是 align 另外偵測的、和 SIFT 無關，
  以 SfM 位姿三角化再投影回各影像，位姿越準越小。
- 比較表另列既有的 sfm / align latest：和本次的 default 比，就是同設定重跑的差異（雜訊底線）。
- 不是門檻：各組的 sfm / align 檢查照常記錄，選定設定由使用者決定；sfm / align 的 latest.txt 都不變。

結束碼：0 = 至少一組完成 sfm → align（比較表已輸出）；2 = 沒有任何一組完成；1 = 執行錯誤；130 = 中斷（之後 --resume）。
GPU：由各組的 sfm 使用（SIFT、配對；設定組 feature_gpu: false 時特徵擷取用 CPU）；align 與本行程的比較不使用 GPU。

程式來源：
  ① Python 標準函式庫 json、time；COLMAP 由各組的 sfm 步驟呼叫
  ② 移植自原資料夾 tools/sfm_sweep.py（2026-12-13，比較方法、比較表欄位、stats 鍵、sweep_state.json 格式不變）；
     steps/_sweep.py（設定組、子行程、以 pid 找 run、接續）；runtime（StepContext、save_csv、resolve_run）
  ③ 自行撰寫（原資料夾撰寫）：sfm → align 串接、指標彙整、雜訊底線、比較表；M5：--resume
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from gs3d_pipeline.config.schema import Gs3dConfig, SfmPreset
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import Gs3dError, InputError
from gs3d_pipeline.runtime.io import read_json, save_csv, write_text_atomic
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.run import resolve_run
from gs3d_pipeline.steps import _sweep
from gs3d_pipeline.steps._sweep import fmt
from gs3d_pipeline.steps.base import StepDef

# 要顯示的子行程輸出（同原版）
SHOW_KEYS = ("[OK]", "[!!]", "[??]", "=====", "設定組：", "特徵：", "模型：", "GPU 使用")
LATEST_LABEL = "latest（既有）"


def _js(run: Path | None, name: str) -> dict[str, Any]:
    p = None if run is None else run / name
    return dict(read_json(p)) if p is not None and p.exists() else {}


def collect(s8: Path | None, s9: Path | None) -> dict[str, Any]:
    """一組的 sfm / align 指標（沒有的欄位為 None；欄位與原版相同）。"""
    a8, c8, t8 = _js(s8, "stats.json"), _js(s8, "checks.json"), _js(s8, "timing.json")
    a9, c9 = _js(s9, "stats.json"), _js(s9, "checks.json")
    feat = a8.get("features") or {}
    return {
        "s8_passed": c8.get("passed"), "s9_passed": c9.get("passed"),
        "registered": a8.get("n_registered"), "n_input": a8.get("n_input_images"), "n_models": a8.get("n_models"),
        "sfm_reproj_px": a8.get("mean_reproj_px"), "points3d": a8.get("n_points3D"),
        "track_len": a8.get("mean_track_length"),
        "keypoints_mean": feat.get("keypoints_mean"), "verified_pairs": feat.get("n_verified_pairs"),
        "s8_seconds": t8.get("total_s"), "feature_gpu": (a8.get("gpu_used") or {}).get("feature_extractor"),
        "mapper": a8.get("mapper"),
        "corner_reproj_px": a9.get("corner_reproj_mean_px"), "resid_rms_mm": a9.get("resid_rms_mm"),
        "board_flatness_mm": a9.get("board_flatness_mm"), "baseline_err_pct": a9.get("baseline_err_pct"),
        "square_err_pct": a9.get("square_err_pct"), "corners": a9.get("n_corners_triangulated"),
    }


def describe(cfg: Gs3dConfig, name: str) -> str:
    """設定組的內容（比較表的 settings 欄）：和 schema 預設值不同的欄位（依欄位順序），都相同時是「第 1 版設定」。

    原版直接輸出設定檔的 dict；驗證後的設定組補上了預設值，這裡去掉與預設相同的欄位，結果與原版相同。
    """
    p = cfg.pipeline.colmap.presets.get(name)
    d: dict[str, Any] = {}
    if p is not None:
        base = SfmPreset().model_dump()
        d = {k: v for k, v in p.model_dump().items() if v != base.get(k)}
    return json.dumps(d, ensure_ascii=False) if d else "（第 1 版設定）"


def summary_md(scene: str, run_name: str, ref: str, noise: float | None, names: list[str], rows: list[dict[str, Any]],
               settings: dict[str, str]) -> tuple[list[str], list[str]]:
    """比較表（Markdown）：回傳 (全文各行, 表格各行)。資料列與原版相同。"""
    head = ["| 設定組 | 狀態 | 註冊 | 模型 | SfM 重投影 px | 3D 點 | 軌跡長 | 特徵/張 | **角點重投影 px** | Δ | "
            "角點殘差 mm | Δ | 板面起伏 mm | 間距尺度誤差 % | Δ | 特徵 GPU | sfm 秒 | sfm run | align run |",
            "|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|"
            "------|------|------|------|"]
    body = []
    for r in rows:
        reg = "—" if r.get("registered") is None else f"{r['registered']}/{r['n_input']}"
        kp = r.get("keypoints_mean")
        fg = r.get("feature_gpu")
        body.append(
            f"| {r['preset']} | {r['status']} | {reg} | {fmt(r.get('n_models'), 'd')} | "
            f"{fmt(r.get('sfm_reproj_px'), '.3f')} | "
            f"{'—' if r.get('points3d') is None else format(r['points3d'], ',')} | {fmt(r.get('track_len'), '.2f')} | "
            f"{'—' if kp is None else format(kp, ',.0f')} | **{fmt(r.get('corner_reproj_px'), '.3f')}** | "
            f"{fmt(r['d_corner_reproj_px'], '.3f', signed=True)} | {fmt(r.get('resid_rms_mm'), '.3f')} | "
            f"{fmt(r['d_resid_rms_mm'], '.3f', signed=True)} | "
            f"{fmt(r.get('board_flatness_mm'), '.3f')} | {fmt(r.get('baseline_err_pct'), '.2f')} | "
            f"{fmt(r['d_baseline_err_pct'], '.2f', signed=True)} | "
            f"{'—' if fg is None else ('GPU' if fg else 'CPU')} | "
            f"{fmt(r.get('s8_seconds'), '.0f')} | {r.get('s8_run') or '—'} | {r.get('s9_run') or '—'} |")
    lines = [f"# SfM 設定實驗（{scene}）", "",
             f"- sweep run：{run_name}；基準組：{ref}；Δ = 與基準組的差（角點重投影、角點殘差：負 = 較好）",
             "- **角點重投影 px**（align `corner_reproj_mean_px`）："
             "ChArUco 角點以 SfM 位姿三角化後投影回各影像的平均誤差，和 SIFT 無關，是主要指標",
             "- SfM 重投影 px：不同特徵設定（例：affine）的定位方式不同，不能直接比較，只當參考",
             "- 同設定重跑的差異（default vs 既有 latest）：角點重投影 "
             + (f"{noise:.3f} px" if noise is not None else "（未計算）") + "；差異小於此值的設定視為沒有改善", "",
             *head, *body, "", "設定內容：", "", *[f"- {n}：{settings[n]}" for n in names]]
    return lines, head + body


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.sfm_sweep
    log, scene, run_dir = ctx.log, ctx.scene, ctx.run_dir
    if getattr(args, "reuse", None):
        raise InputError("--reuse 只有 train_sweep 支援")

    # ---- 1. 設定組
    presets_cfg = cfg.pipeline.colmap.presets
    names = _sweep.preset_names(getattr(args, "presets", None), P.presets)
    _sweep.check_presets(names, presets_cfg, "colmap.presets")
    settings = {n: describe(cfg, n) for n in names}
    log.info(f"設定組（{len(names)} 組）：" + "；".join(f"{n} = {settings[n]}" for n in names))
    s8_dir, s9_dir = step_dir(ctx.paths.runs_dir, "sfm", scene), step_dir(ctx.paths.runs_dir, "align", scene)

    # ---- 2. 接續（M5 新增）
    def usable(e: Any) -> bool:
        return bool(e.get("s8_run") and e.get("s9_run")
                    and (s8_dir / e["s8_run"] / "sparse_txt" / "images.txt").exists()
                    and (s9_dir / e["s9_run"] / "stats.json").exists())

    resume = getattr(args, "resume", None)
    state = _sweep.load_resume(ctx, resume, usable) if resume else {}
    _sweep.save_state(run_dir, names, state)

    # ---- 3. 依序執行（每組 sfm → align，各一個子行程）
    upstream = _sweep.PrimaryUpstream(ctx)
    min_free = P.min_free_gb
    for i, n in enumerate(names, 1):
        tag = f"[{i}/{len(names)}] {n}"
        if state.get(n, {}).get("status") == "done":
            e = state[n]
            log.info(f"{tag}：沿用 sfm {e['s8_run']}、align {e['s9_run']}（{e.get('source')}）")
            continue
        free_gb = _sweep.free_space_gb(ctx.paths.workspace)
        if free_gb < min_free:
            log.error(f"硬碟剩餘 {free_gb:.1f} GB < {min_free} GB（params.sfm_sweep.min_free_gb），停止；"
                      f"之後以 --resume {run_dir.name} 接續")
            for m in names[i - 1:]:
                state.setdefault(m, {"status": "skipped", "reason": f"硬碟剩餘 {free_gb:.1f} GB"})
            _sweep.save_state(run_dir, names, state)
            break
        ctx.progress((i - 1) / len(names), tag)
        t0 = time.time()
        e = {"status": "failed", "s8_run": None, "s9_run": None, "s8_exit": None, "s9_exit": None}
        state[n] = e
        # sfm
        cmd = _sweep.child_command(ctx, "sfm", input_run=upstream.name(), overrides=ctx.options.overrides,
                                   preset=("pipeline.colmap.preset", n))
        log.info(f"{tag}：sfm（{settings[n]}）；完整輸出 logs/sfm_{n}.log")
        with ctx.stage(f"sfm {n}"):
            r8 = _sweep.run_child(ctx, "sfm", cmd, f"sfm_{n}", SHOW_KEYS)   # 2 = sfm 門檻未全過，仍比較
        e.update(s8_exit=r8.code, s8_run=r8.run, s8_pid=r8.pid)
        ok8 = (r8.code in _sweep.CHILD_OK_CODES and r8.run is not None
               and (s8_dir / r8.run / "sparse_txt" / "images.txt").exists())
        # align
        if ok8 and r8.run is not None:
            cmd = _sweep.child_command(ctx, "align", input_run=r8.run, overrides=ctx.options.overrides)
            log.info(f"{tag}：align（--input-run {r8.run}）；完整輸出 logs/align_{n}.log")
            with ctx.stage(f"align {n}"):
                r9 = _sweep.run_child(ctx, "align", cmd, f"align_{n}", SHOW_KEYS)
            e.update(s9_exit=r9.code, s9_run=r9.run, s9_pid=r9.pid)
            if r9.code in _sweep.CHILD_OK_CODES and r9.run and (s9_dir / r9.run / "stats.json").exists():
                e["status"] = "done"
        e["minutes"] = round((time.time() - t0) / 60, 1)
        _sweep.save_state(run_dir, names, state)
        log.info(f"{tag}：" + ("完成" if e["status"] == "done" else "失敗，繼續下一組")
                 + f"（sfm {e['s8_run'] or '—'} 結束碼 {e['s8_exit']}；"
                 f"align {e['s9_run'] or '—'} 結束碼 {e['s9_exit']}），{e['minutes']} 分鐘")
    ctx.progress(1.0, "比較")

    done = [n for n in names if state.get(n, {}).get("status") == "done"]
    not_done = [n for n in names if n not in done]
    ctx.check("各設定組完成", not not_done,
              f"完成 {len(done)}/{len(names)}"
              + (f"；未完成：{', '.join(not_done)}（見 logs/sfm_<名稱>.log、align_<名稱>.log）" if not_done else ""),
              warn_only=True)
    if not ctx.check("有完成的設定組", bool(done), f"{len(done)} 組"):
        return {"presets": names, "state": state}

    # ---- 4. 比較
    metrics = {n: collect(s8_dir / state[n]["s8_run"], s9_dir / state[n]["s9_run"]) for n in done}
    if P.compare_latest:
        try:
            l8, l9 = resolve_run(s8_dir), resolve_run(s9_dir)
            if read_json(l9 / "stats.json").get("input_run") == l8.name:
                metrics[LATEST_LABEL] = collect(l8, l9)
                state[LATEST_LABEL] = {"status": "done", "s8_run": l8.name, "s9_run": l9.name}
            else:
                log.warning(f"align latest {l9.name} 不是由 sfm latest {l8.name} 產生，比較表不列既有 latest")
        except (Gs3dError, OSError) as ex:
            log.warning(f"沒有既有的 sfm / align latest，比較表不列（{ex}）")
    ref = P.ref_preset
    if ref not in done:
        log.warning(f"基準組 {ref} 沒有完成，改用 {done[0]} 當基準")
        ref = done[0]

    def d(n: str, k: str) -> float | None:
        v, r0 = metrics[n].get(k), metrics[ref].get(k)
        return None if v is None or r0 is None else v - r0

    extra = [LATEST_LABEL] if LATEST_LABEL in metrics else []
    order = done + extra
    rows: list[dict[str, Any]] = []
    for n in names + extra:
        e, mt = state.get(n, {}), metrics.get(n, {})
        rows.append({"preset": n, "status": e.get("status", "未執行"),
                     "settings": settings.get(n, "既有 run"),
                     "s8_run": e.get("s8_run"), "s9_run": e.get("s9_run"), "s8_exit": e.get("s8_exit"),
                     "s9_exit": e.get("s9_exit"), "minutes": e.get("minutes"), **mt,
                     "d_corner_reproj_px": d(n, "corner_reproj_px") if n in metrics else None,
                     "d_resid_rms_mm": d(n, "resid_rms_mm") if n in metrics else None,
                     "d_baseline_err_pct": d(n, "baseline_err_pct") if n in metrics else None})
    save_csv(run_dir / "sfm_sweep_summary.csv", rows)

    noise = None
    if LATEST_LABEL in metrics and "default" in metrics:
        a_, b_ = metrics["default"].get("corner_reproj_px"), metrics[LATEST_LABEL].get("corner_reproj_px")
        noise = None if a_ is None or b_ is None else abs(a_ - b_)
    lines, table = summary_md(scene, run_dir.name, ref, noise, names, rows, settings)
    write_text_atomic(run_dir / "sfm_sweep_summary.md", "\n".join(lines) + "\n")
    log.info("比較表（sfm_sweep_summary.md）：\n" + "\n".join(table))
    if noise is not None:
        log.info(f"同設定重跑的差異（default vs 既有 latest）：角點重投影 {noise:.3f} px")
    log.info(f"輸出：{ctx.paths.rel(run_dir)}（sfm_sweep_summary.md / .csv）；各組 sfm / align run 在 "
             f"{ctx.paths.rel(s8_dir)}/、{ctx.paths.rel(s9_dir)}/，latest.txt 未改動")
    return {"presets": names, "ref_preset": ref, "state": state, "summary": rows, "noise_corner_reproj_px": noise,
            "compared": order}


STEP = StepDef("sfm_sweep", run, add_arguments=_sweep.add_arguments,
               description="SfM 設定實驗（原 tools/sfm_sweep.py；各組 sfm → align，latest 不變）")
