"""S8 SfM 設定實驗（sweep，伺服器端）—— 依序以不同的 COLMAP 設定組執行 S8 → S9，比較位姿精度

用途（HQ_PLAN.md B 階段，2026-12-12 使用者同意）：
  每個設定組（config/pipeline.yaml 的 colmap.presets）以子行程執行 S8/sfm.py（--no-latest），通過後再以該 S8 run 執行
  S9/align.py（--no-latest），最後比較兩步的指標。主要指標是 S9 的 ChArUco 角點重投影誤差（corner_reproj_mean_px）：
  ChArUco 角點是 S9 另外偵測的、和 SIFT 無關，以 SfM 位姿三角化再投影回各影像，位姿越準越小。
  比較表另列既有的 S8 / S9 latest：和本次的 default 比，就是同設定重跑的差異（雜訊底線）。
  本步驟不是門檻：各組的 S8 / S9 門檻照常記錄，選定設定由使用者決定；S8 / S9 的 latest.txt 都不變。

防崩潰：每組是獨立行程，失敗就記錄並繼續下一組；每組開始前確認硬碟剩餘 ≥ min_free_gb；每組結束就寫 sweep_state.json。

輸入：
  config/pipeline.yaml 的 colmap.presets、config/params.yaml 的 sfm_sweep
  S7 的 run（由各組 sfm.py 讀取；預設 S7 的 latest.txt，可用 --input-run 指定 S7 的 run）

輸出（output/08_sweep/<scene>/run_*/）：
  sfm_sweep_summary.md、sfm_sweep_summary.csv   各組 S8 / S9 指標比較（含與基準組的差）
  sweep_state.json                             各組狀態、對應的 S8 / S9 run、結束碼
  logs/sfm_<名稱>.log、logs/align_<名稱>.log     各組 sfm.py / align.py 的完整輸出
  stats.json、checks.json、timing.json、config_used.yaml、run.log
  各組的 S8 / S9 run 在 output/08_sfm/<scene>/、output/09_align/<scene>/（latest.txt 不變）

範例（2026-12-12 REFACTOR_PLAN P1：本檔由 S8/sweep.py 移到 tools/sfm_sweep.py；輸出資料夾 output/08_sweep/ 不變）：
  python tools/sfm_sweep.py --scene box_001                              # params.yaml 的 sfm_sweep.presets（6 組）
  python tools/sfm_sweep.py --scene box_001 --presets default,guided

結束碼：0 = 至少一組完成 S8 → S9（比較表已輸出）；2 = 沒有任何一組完成；1 = 執行錯誤。
GPU：由各組 sfm.py 使用（SIFT、配對；設定組 feature_gpu: false 時特徵擷取用 CPU）；S9 與本行程的比較不使用 GPU。

程式來源：
  ① 外部套件：Python 標準函式庫（shutil.disk_usage、sys.executable、time）；COLMAP 由各組 sfm.py 呼叫
  ② 本專題既有模組（先前階段撰寫）
     - S8/sfm.py、S9/align.py（以子行程執行）；common/core/step.py（Step、run_cmd、--no-latest）
     - common/core/io_utils.py：load_json、save_json、save_csv、rel、resolve_run、step_dir
     - 排程方式同 S10/sweep.py（每組一個子行程、新 run 以執行前後的資料夾差異找出）
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）：S8 → S9 串接、指標彙整、雜訊底線、比較表
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.core.io_utils import load_json, rel, resolve_run, save_csv, save_json, step_dir  # noqa: E402
from common.core.step import Step, main_guard  # noqa: E402

STATE = "sweep_state.json"
RUN_CMD_KEYS = ("Error", "ERROR", "error:", "Traceback", "Elapsed time", "PSNR")   # step.run_cmd 本來就會印出的行
SHOW_KEYS = ("[OK]", "[!!]", "[??]", "=====", "設定組：", "特徵：", "模型：", "GPU 使用")   # 另外要顯示的子行程輸出


def add_args(ap) -> None:
    ap.add_argument("--presets", help="逗號分隔的設定組名稱（預設 config/params.yaml 的 sfm_sweep.presets）")


def fmt(v, f: str = ".3f", signed: bool = False) -> str:
    if v is None:
        return "—"
    return format(v, ("+" if signed else "") + f)


def collect(s8: Path | None, s9: Path | None) -> dict:
    """一組的 S8 / S9 指標（沒有的欄位為 None）。"""
    def js(p: Path | None, name: str) -> dict:
        return load_json(p / name) if p is not None and (p / name).exists() else {}
    a8, c8, t8 = js(s8, "stats.json"), js(s8, "checks.json"), js(s8, "timing.json")
    a9, c9 = js(s9, "stats.json"), js(s9, "checks.json")
    feat = a8.get("features") or {}
    return {
        "s8_passed": c8.get("passed"), "s9_passed": c9.get("passed"),
        "registered": a8.get("n_registered"), "n_input": a8.get("n_input_images"), "n_models": a8.get("n_models"),
        "sfm_reproj_px": a8.get("mean_reproj_px"), "points3d": a8.get("n_points3D"), "track_len": a8.get("mean_track_length"),
        "keypoints_mean": feat.get("keypoints_mean"), "verified_pairs": feat.get("n_verified_pairs"),
        "s8_seconds": t8.get("total_s"), "feature_gpu": (a8.get("gpu_used") or {}).get("feature_extractor"),
        "mapper": a8.get("mapper"),
        "corner_reproj_px": a9.get("corner_reproj_mean_px"), "resid_rms_mm": a9.get("resid_rms_mm"),
        "board_flatness_mm": a9.get("board_flatness_mm"), "baseline_err_pct": a9.get("baseline_err_pct"),
        "square_err_pct": a9.get("square_err_pct"), "corners": a9.get("n_corners_triangulated"),
    }


# ---------------------------------------------------------------- 主程式
def main() -> int:
    step = Step("sfm_sweep", __doc__, extra_args=add_args)
    log, P_, root, run, key, a = step.log, step.params, step.root, step.run_dir, step.key, step.args
    presets_cfg = (step.cfg["pipeline"].get("colmap") or {}).get("presets") or {}

    # ---- 1. 設定組
    names = ([s.strip() for s in a.presets.split(",") if s.strip()] if a.presets
             else [str(s) for s in (P_.get("presets") or presets_cfg)])
    if not presets_cfg:
        return step.fail("config/pipeline.yaml 沒有 colmap.presets")
    unknown = [n for n in names if n not in presets_cfg]
    if unknown or not names:
        return step.fail(f"未知的設定組 {unknown or '（空）'}；可用：{', '.join(presets_cfg)}")
    if len(set(names)) != len(names):
        return step.fail(f"設定組重複：{names}")

    def describe(n: str) -> str:
        p = presets_cfg.get(n) or {}
        return json.dumps(p, ensure_ascii=False) if p else "（第 1 版設定）"

    log.info(f"設定組（{len(names)} 組）：" + "；".join(f"{n} = {describe(n)}" for n in names))
    s8_dir, s9_dir = step_dir(root, "sfm", key), step_dir(root, "align", key)
    state: dict[str, dict] = {}

    def save_state() -> None:
        save_json(run / STATE, {"order": names, "presets": state})

    def new_run(d: Path, before: set) -> str | None:
        new = sorted({p.name for p in d.glob("run_*")} - before) if d.exists() else []
        return new[-1] if new else None

    def show(line: str) -> None:
        s = line.rstrip()
        if any(k in s for k in SHOW_KEYS) and not any(k in s for k in RUN_CMD_KEYS):
            print("   │ " + s)

    # ---- 2. 依序執行（每組 S8 → S9，各一個子行程）
    min_free = float(P_.get("min_free_gb", 10))
    for i, n in enumerate(names, 1):
        free_gb = shutil.disk_usage(root).free / 1e9
        if free_gb < min_free:
            log.error(f"硬碟剩餘 {free_gb:.1f} GB < {min_free} GB（sfm_sweep.min_free_gb），停止")
            for m in names[i - 1:]:
                state.setdefault(m, {"status": "skipped", "reason": f"硬碟剩餘 {free_gb:.1f} GB"})
            save_state()
            break
        t0 = time.time()
        e: dict = {"status": "failed", "s8_run": None, "s9_run": None, "s8_exit": None, "s9_exit": None}
        state[n] = e
        # S8
        before = {p.name for p in s8_dir.glob("run_*")} if s8_dir.exists() else set()
        cmd = [sys.executable, str(root / "S8" / "sfm.py"), "--scene", key, "--root", str(root), "--no-latest"]
        if a.input_run:
            cmd += ["--input-run", a.input_run]                 # S7 的 run
        for s in a.set:                                        # 使用者的 --set 先加，設定組放最後（以本次的設定組為準）
            cmd += ["--set", s]
        cmd += ["--set", f"pipeline.colmap.preset={n}"]
        log.info(f"[{i}/{len(names)}] {n}：S8（{describe(n)}）；完整輸出 logs/sfm_{n}.log")
        try:
            with step.stage(f"S8 {n}"):
                e["s8_exit"] = step.run_cmd(cmd, f"sfm_{n}", check=False, on_line=show, env={"PYTHONUNBUFFERED": "1"},
                                            ok_codes=(0, 2))      # 2 = S8 門檻未全過，仍比較
        except Exception as ex:  # noqa: BLE001  任何錯誤都只影響這一組
            log.error(f"{n} 的 S8 執行失敗：{type(ex).__name__}: {ex}")
            e["s8_exit"] = -1
        e["s8_run"] = new_run(s8_dir, before)
        ok8 = e["s8_exit"] in (0, 2) and e["s8_run"] is not None and \
            (s8_dir / e["s8_run"] / "sparse_txt" / "images.txt").exists()
        # S9
        if ok8:
            before = {p.name for p in s9_dir.glob("run_*")} if s9_dir.exists() else set()
            cmd = [sys.executable, str(root / "S9" / "align.py"), "--scene", key, "--root", str(root), "--no-latest",
                   "--input-run", e["s8_run"]]
            for s in a.set:
                cmd += ["--set", s]
            log.info(f"[{i}/{len(names)}] {n}：S9（--input-run {e['s8_run']}）；完整輸出 logs/align_{n}.log")
            try:
                with step.stage(f"S9 {n}"):
                    e["s9_exit"] = step.run_cmd(cmd, f"align_{n}", check=False, on_line=show,
                                                env={"PYTHONUNBUFFERED": "1"}, ok_codes=(0, 2))
            except Exception as ex:  # noqa: BLE001
                log.error(f"{n} 的 S9 執行失敗：{type(ex).__name__}: {ex}")
                e["s9_exit"] = -1
            e["s9_run"] = new_run(s9_dir, before)
            if e["s9_exit"] in (0, 2) and e["s9_run"] and (s9_dir / e["s9_run"] / "stats.json").exists():
                e["status"] = "done"
        e["minutes"] = round((time.time() - t0) / 60, 1)
        save_state()
        log.info(f"[{i}/{len(names)}] {n}：" + ("完成" if e["status"] == "done" else "失敗，繼續下一組")
                 + f"（S8 {e['s8_run'] or '—'} 結束碼 {e['s8_exit']}；S9 {e['s9_run'] or '—'} 結束碼 {e['s9_exit']}），"
                 f"{e['minutes']} 分鐘")

    done = [n for n in names if state.get(n, {}).get("status") == "done"]
    not_done = [n for n in names if n not in done]
    step.check("各設定組完成", not not_done,
               f"完成 {len(done)}/{len(names)}" + (f"；未完成：{', '.join(not_done)}（見 logs/sfm_<名稱>.log、align_<名稱>.log）"
                                                   if not_done else ""), warn_only=True)
    if not step.check("有完成的設定組", bool(done), f"{len(done)} 組"):
        return step.finish({"presets": names, "state": state})

    # ---- 3. 比較
    metrics = {n: collect(s8_dir / state[n]["s8_run"], s9_dir / state[n]["s9_run"]) for n in done}
    latest_label = "latest（既有）"
    if P_.get("compare_latest", True):
        try:
            l8, l9 = resolve_run(s8_dir), resolve_run(s9_dir)
            if load_json(l9 / "stats.json").get("input_run") == l8.name:
                metrics[latest_label] = collect(l8, l9)
                state[latest_label] = {"status": "done", "s8_run": l8.name, "s9_run": l9.name}
            else:
                log.warning(f"S9 latest {l9.name} 不是由 S8 latest {l8.name} 產生，比較表不列既有 latest")
        except FileNotFoundError as ex:
            log.warning(f"沒有既有的 S8 / S9 latest，比較表不列（{ex}）")
    ref = str(P_.get("ref_preset", "default"))
    if ref not in done:
        log.warning(f"基準組 {ref} 沒有完成，改用 {done[0]} 當基準")
        ref = done[0]

    def d(n: str, k: str) -> float | None:
        v, r0 = metrics[n].get(k), metrics[ref].get(k)
        return None if v is None or r0 is None else v - r0

    order = done + ([latest_label] if latest_label in metrics else [])
    rows = []
    for n in names + ([latest_label] if latest_label in metrics else []):
        e, m = state.get(n, {}), metrics.get(n, {})
        rows.append({"preset": n, "status": e.get("status", "未執行"), "settings": describe(n) if n in presets_cfg else "既有 run",
                     "s8_run": e.get("s8_run"), "s9_run": e.get("s9_run"), "s8_exit": e.get("s8_exit"), "s9_exit": e.get("s9_exit"),
                     "minutes": e.get("minutes"), **m,
                     "d_corner_reproj_px": d(n, "corner_reproj_px") if n in metrics else None,
                     "d_resid_rms_mm": d(n, "resid_rms_mm") if n in metrics else None,
                     "d_baseline_err_pct": d(n, "baseline_err_pct") if n in metrics else None})
    save_csv(run / "sfm_sweep_summary.csv", rows)

    noise = None
    if latest_label in metrics and "default" in metrics:
        a_, b_ = metrics["default"].get("corner_reproj_px"), metrics[latest_label].get("corner_reproj_px")
        noise = None if a_ is None or b_ is None else abs(a_ - b_)
    head = ["| 設定組 | 狀態 | 註冊 | 模型 | SfM 重投影 px | 3D 點 | 軌跡長 | 特徵/張 | **角點重投影 px** | Δ | 角點殘差 mm | Δ | 板面起伏 mm | "
            "間距尺度誤差 % | Δ | 特徵 GPU | S8 秒 | S8 run | S9 run |",
            "|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|------|"]
    body = []
    for r_ in rows:
        reg = "—" if r_.get("registered") is None else f"{r_['registered']}/{r_['n_input']}"
        kp = r_.get("keypoints_mean")
        body.append(f"| {r_['preset']} | {r_['status']} | {reg} | {fmt(r_.get('n_models'), 'd')} | {fmt(r_.get('sfm_reproj_px'))} | "
                    f"{'—' if r_.get('points3d') is None else format(r_['points3d'], ',')} | {fmt(r_.get('track_len'), '.2f')} | "
                    f"{'—' if kp is None else format(kp, ',.0f')} | **{fmt(r_.get('corner_reproj_px'))}** | "
                    f"{fmt(r_['d_corner_reproj_px'], signed=True)} | {fmt(r_.get('resid_rms_mm'))} | {fmt(r_['d_resid_rms_mm'], signed=True)} | "
                    f"{fmt(r_.get('board_flatness_mm'))} | {fmt(r_.get('baseline_err_pct'), '.2f')} | "
                    f"{fmt(r_['d_baseline_err_pct'], '.2f', signed=True)} | "
                    f"{'—' if r_.get('feature_gpu') is None else ('GPU' if r_['feature_gpu'] else 'CPU')} | "
                    f"{fmt(r_.get('s8_seconds'), '.0f')} | {r_.get('s8_run') or '—'} | {r_.get('s9_run') or '—'} |")
    lines = [f"# S8 SfM 設定實驗（{key}）", "",
             f"- sweep run：{run.name}；基準組：{ref}；Δ = 與基準組的差（角點重投影、角點殘差：負 = 較好）",
             "- **角點重投影 px**（S9 `corner_reproj_mean_px`）：ChArUco 角點以 SfM 位姿三角化後投影回各影像的平均誤差，和 SIFT 無關，是主要指標",
             "- SfM 重投影 px：不同特徵設定（例：affine）的定位方式不同，不能直接比較，只當參考",
             "- 同設定重跑的差異（default vs 既有 latest）：角點重投影 "
             + (f"{noise:.3f} px" if noise is not None else "（未計算）") + "；差異小於此值的設定視為沒有改善", ""] + head + body
    lines += ["", "設定內容：", ""] + [f"- {n}：{describe(n)}" for n in names]
    (run / "sfm_sweep_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log.info("比較表（sfm_sweep_summary.md）：\n" + "\n".join(head + body))
    if noise is not None:
        log.info(f"同設定重跑的差異（default vs 既有 latest）：角點重投影 {noise:.3f} px")
    log.info(f"輸出：{rel(run, root)}（sfm_sweep_summary.md / .csv）；各組 S8 / S9 run 在 {rel(s8_dir, root)}/、{rel(s9_dir, root)}/，"
             "latest.txt 未改動")
    return step.finish({"presets": names, "ref_preset": ref, "state": state, "summary": rows, "noise_corner_reproj_px": noise,
                        "compared": order})


if __name__ == "__main__":
    main_guard(main)
