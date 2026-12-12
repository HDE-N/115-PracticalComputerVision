"""S11：評估（伺服器端）—— 彙整 S6–S12 的指標，量測桌上物體的長寬高並與實測比較

用途：
  1. 從 S12 的 run 沿 stats.json 的 input_run 往回追 S10 → S9 → S8 → S7 → S6，彙整各步的通過與否、主要指標、耗時，
     以及 CLAUDE.md 第 1 節「完成的定義」各目標是否達成，輸出 metrics.json 與 summary.md。
  2. 從 S12 的 cleaned.ply（公尺、Y 朝上）找出桌上的物體：不透明且高於桌面的高斯 → 俯視格點 → 連通區域取最大一團 →
     最小外接矩形求方向 → 長、寬、高取百分位範圍；有實測尺寸時檢查誤差。

輸入：
  output/12_cleanup/<scene>/<run>/cleaned.ply 與 stats.json（預設 latest.txt，可用 --input-run 指定）
  沿 input_run 追溯的 S10、S9、S8、S7、S6 run（stats.json、checks.json、timing.json）
  config/scenes/<scene>.yaml 的 measured.object_dims_mm；config/params.yaml 的 evaluate

輸出（output/11_eval/<scene>/run_*/）：
  metrics.json、summary.md、measure_check.jpg、components.csv、stats.json、checks.json、timing.json、config_used.yaml、run.log

範例：
  python S11/evaluate.py --scene box_001
  python S11/evaluate.py --scene box_001 --set params.evaluate.object_min_height_m=0.02

結束碼：0 = 通過（找到物體；有實測尺寸時誤差 ≤ 門檻）；2 = 未通過；1 = 執行錯誤。
GPU：不使用。量測是約數萬顆高斯的 NumPy / OpenCV 運算，彙整只讀 json；GPU 工作（訓練、渲染、kNN）在 S10 / S12，不重算。

程式來源：
  ① 外部套件 / GitHub 倉庫（呼叫函式，未複製外部原始碼）
     - OpenCV（經 common/core/measure.py）：cv2.morphologyEx（閉運算）、cv2.connectedComponentsWithStats（連通區域）、
       cv2.minAreaRect / cv2.boxPoints（最小外接矩形）、cv2.polylines / cv2.line / cv2.putText（檢查圖）
     - NumPy
  ② 本專題既有模組（先前階段撰寫）
     - common/core/gs_ply.py：read_ply（S10 新增）
     - common/core/measure.py：segment_objects、box_distance、draw_check（第 2 版自本檔移出，與 S11/dense.py 共用，做法不變）
     - common/core/step.py、common/core/io_utils.py
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - run 追溯與指標彙整、目標達成表、誤差比較、summary.md；物體分割與量測（第 1 版寫在本檔，第 2 版移到 measure.py）
     - 2026-12-12 REFACTOR_PLAN P1：未達目標的備註由該步 checks.json 與 latest.txt 判斷（adopted_note，原本寫死
       「使用者接受（小規模測試）」）；桌面高度顯示到 0.1 mm；用語「盒子」改為「物體」（JSON 欄位名稱不變）
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from common.core.gs_ply import read_ply  # noqa: E402
from common.core.io_utils import load_json, rel, resolve_run, save_csv, save_json, step_dir  # noqa: E402
from common.core.measure import box_distance, draw_check, segment_objects  # noqa: E402
from common.core.step import Step, main_guard  # noqa: E402

# S12 往回追溯的順序：(框架步驟名, 顯示名稱)
CHAIN = [("cleanup", "S12"), ("train", "S10"), ("align", "S9"), ("sfm", "S8"), ("preprocess", "S7"), ("ingest", "S6")]


def fmt(v, spec: str = ".2f", unit: str = "") -> str:
    if v is None:
        return "—"
    try:
        return f"{v:{spec}}{unit}"
    except (TypeError, ValueError):
        return f"{v}{unit}"


# ---------------------------------------------------------------- 追溯與彙整
def trace_runs(root: Path, key: str, s12: Path, log) -> list[dict]:
    """從 S12 沿 stats.json 的 input_run 往回追，回傳各步 {step, tag, run_dir, stats, checks, timing, is_latest}。"""
    out, cur = [], s12
    for i, (name, tag) in enumerate(CHAIN):
        if cur is None:
            break
        st = load_json(cur / "stats.json") if (cur / "stats.json").exists() else {}
        ck = load_json(cur / "checks.json") if (cur / "checks.json").exists() else {}
        tm = load_json(cur / "timing.json") if (cur / "timing.json").exists() else {}
        latest_file = step_dir(root, name, key) / "latest.txt"
        latest = latest_file.read_text(encoding="utf-8").strip() if latest_file.exists() else None
        out.append({"step": name, "tag": tag, "run_dir": cur, "stats": st, "checks": ck, "timing": tm,
                    "is_latest": latest == cur.name})
        nxt = None
        if i + 1 < len(CHAIN) and st.get("input_run"):
            try:
                nxt = resolve_run(step_dir(root, CHAIN[i + 1][0], key), st["input_run"])
            except FileNotFoundError as e:
                log.warning(f"追溯中斷：{tag} 的 input_run {st['input_run']} 找不到（{e}）")
        cur = nxt
    return out


def step_metrics(tag: str, s: dict) -> str:
    """各步的主要指標（一行，給 summary.md 與 log）。"""
    g = s.get
    if tag == "S6":
        return (f"{g('n_groups')} 組 / {g('n_images')} 張，損壞 {g('n_images_bad')}、缺漏 {g('n_images_missing')}，"
                f"時間差最大 {fmt((g('skew_ms') or {}).get('max'))} ms")
    if tag == "S7":
        return f"保留 {g('n_kept')}/{g('n_groups')} 組（{fmt(g('keep_ratio'), '.1%')}）"
    if tag == "S8":
        return (f"註冊 {g('n_registered')}/{g('n_input_images')}（{fmt(g('registered_ratio'), '.1%')}），"
                f"重投影 {fmt(g('mean_reproj_px'), '.3f')} px，{g('n_models')} 個模型，3D 點 {g('n_points3D')}")
    if tag == "S9":
        return (f"方格邊長誤差 {fmt(g('square_err_pct'), '.3f')}%，角點殘差 RMS {fmt(g('resid_rms_mm'), '.3f')} mm，"
                f"相機間距尺度誤差 {fmt(g('baseline_err_pct'))}%")
    if tag == "S10":
        return (f"PSNR {fmt(g('psnr'))} dB / SSIM {fmt(g('ssim'), '.3f')} / LPIPS {fmt(g('lpips'), '.3f')}，"
                f"{fmt(g('num_gaussians'), ',')} 顆，訓練 {fmt(g('train_minutes'), '.1f')} 分，GPU 峰值 {fmt(g('peak_gpu_mem_gb'), '.1f')} GB")
    if tag == "S12":
        return (f"{fmt(g('n_cleaned'), ',')} 顆（{fmt(g('keep_ratio'), '.1%')}），cleaned.ply {fmt(g('ply_mb'), '.1f')} MB，"
                f"預估 .splat {fmt(g('splat_mb_estimate'), '.1f')} MB，不透明區域 PSNR {fmt(g('psnr_opaque_before'))} → "
                f"{fmt(g('psnr_opaque_after'))} dB")
    return ""


# ---------------------------------------------------------------- 主程式
def main() -> int:
    step = Step("evaluate", __doc__)
    log, P_, root, run = step.log, step.params, step.root, step.run_dir
    scene, params = step.cfg["scene"], step.cfg["params"]

    s12 = step.upstream("cleanup")
    with step.stage("追溯各步 run"):
        chain = trace_runs(root, step.key, s12, log)
    by_tag = {c["tag"]: c for c in chain}
    steps_out = []
    for c in chain:
        passed = (c["checks"] or {}).get("passed")
        status = "通過" if passed else ("未達門檻，使用者採用" if c["is_latest"] else "未達門檻")
        if passed is None:
            status = "沒有 checks.json"
        line = step_metrics(c["tag"], c["stats"])
        log.info(f"   {c['tag']} {c['run_dir'].name}（{status}）：{line}")
        steps_out.append({"tag": c["tag"], "step": c["step"], "run": c["run_dir"].name, "passed": passed, "status": status,
                          "is_latest": c["is_latest"], "total_s": (c["timing"] or {}).get("total_s"), "metrics_line": line,
                          "stats": c["stats"]})
    missing = [t for _, t in CHAIN if t not in by_tag]
    not_passed = [s["tag"] for s in steps_out if s["passed"] is False]
    step.check("上游各步通過門檻", not not_passed and not missing,
               ("全部通過" if not not_passed else f"未通過但被採用：{not_passed}") + (f"；追溯不到：{missing}" if missing else ""),
               warn_only=True)

    # ---- 量測物體
    s12st = by_tag["S12"]["stats"]
    ply = s12 / s12st.get("ply", "cleaned.ply")
    with step.stage("讀取 PLY"):
        g = read_ply(ply)
    log.info(f"輸入：{rel(ply, root)}，{len(g)} 顆高斯")
    min_a, min_h = float(P_.get("object_min_alpha", 0.5)), float(P_.get("object_min_height_m", 0.01))
    table_y, cell = float(P_.get("table_y_m", 0.0)), float(P_.get("grid_cell_m", 0.005))
    min_cnt, n_list = int(P_.get("grid_min_count", 3)), int(P_.get("list_components", 5))
    pct = tuple(float(x) for x in P_.get("dim_percentile", [0.5, 99.5]))

    with step.stage("量測物體"):
        alpha = g.alpha()
        sel = (alpha >= min_a) & (g.means[:, 1] > table_y + min_h)
        pts, rgb = g.means[sel], g.rgb()[sel]
        log.info(f"   不透明度 ≥ {min_a}、高於桌面 {min_h * 100:.0f} cm 的高斯：{len(pts)} 顆")
        # 物體分割與量測（common/core/measure.py，第 1 版寫在本檔，做法不變）
        comps, best, chosen_mask = segment_objects(pts, table_y, cell, min_cnt, n_list, pct)
        ok_obj = step.check("找到物體", best is not None and best["n"] >= 100,
                            f"最大的一團 {best['n'] if best else 0} 顆高斯（≥ 100）；共 {len(comps)} 團列入"
                            if best else "高於桌面的不透明高斯不足 100 顆或沒有連通區域")
    rows = []
    for i, c in enumerate(comps):
        rows.append({"rank": i + 1, "n": c["n"], "center_x_m": c["center_xz_m"][0], "center_z_m": c["center_xz_m"][1],
                     "length_mm": c["length_m"] * 1000, "width_mm": c["width_m"] * 1000, "height_mm": c["height_m"] * 1000,
                     "yaw_deg": c["yaw_deg"], "measured": c is best})
        log.info(f"   #{i + 1}：{c['n']} 顆，中心 x {c['center_xz_m'][0]:+.3f}、z {c['center_xz_m'][1]:+.3f} m，"
                 f"{c['length_m'] * 1000:.1f} × {c['width_m'] * 1000:.1f} × 高 {c['height_m'] * 1000:.1f} mm"
                 + ("  ← 量測對象" if c is best else ""))
    save_csv(run / "components.csv", rows)

    dims = None
    dim_err = None
    ring = None
    ref = (scene.get("measured") or {}).get("object_dims_mm")
    lim = float(P_.get("max_dim_err_pct", 3.0))
    if ok_obj:
        dims = [best["length_m"] * 1000, best["width_m"] * 1000, best["height_m"] * 1000]
        log.info(f"物體尺寸（量測）：長 {dims[0]:.1f}、寬 {dims[1]:.1f}、高 {dims[2]:.1f} mm"
                 f"（{pct[0]}–{pct[1]} 百分位；俯視方向 {best['yaw_deg']:.1f}°；頂面 y {best['top_y_m'] * 1000:.1f} mm，桌面 y {table_y * 1000:.1f} mm）")
        # 診斷：物體周圍一圈（外擴 1–3 cm）的桌面高斯 y 中位數（只列出；S12 發現桌面有一部分被重建在 −1~−2 cm）
        dmax = box_distance(g.means[:, [0, 2]], best)
        rm = (alpha >= min_a) & (dmax > 0.01) & (dmax <= 0.03) & (g.means[:, 1] <= table_y + min_h) & (g.means[:, 1] >= table_y - 0.03)
        if rm.sum() >= 50:
            ring = {"n": int(rm.sum()), "y_median_m": float(np.median(g.means[rm, 1]))}
            log.info(f"   （只列出）物體周圍 1–3 cm 桌面高斯 {ring['n']} 顆，y 中位數 {ring['y_median_m'] * 1000:+.1f} mm"
                     f"（高度以桌面 y = {table_y * 1000:.1f} mm 為準）")
        if ref:
            r = sorted([float(x) for x in ref], reverse=True)
            mm = sorted(dims, reverse=True)
            dim_err = [abs(a - b) / b * 100 for a, b in zip(mm, r)]
            step.check("物體尺寸", max(dim_err) <= lim,
                       "量測（由大到小）" + " / ".join(f"{a:.1f}" for a in mm) + " mm vs 實測 " + " / ".join(f"{b:.1f}" for b in r)
                       + " mm，誤差 " + " / ".join(f"{e:.2f}%" for e in dim_err) + f"（最大 ≤ {lim}%）")
        else:
            step.check("物體尺寸", False, f"沒有實測值（場景檔 measured.object_dims_mm: null），跳過尺寸門檻；"
                       f"量測 {dims[0]:.1f} × {dims[1]:.1f} × {dims[2]:.1f} mm。量好後填入再執行 S11", warn_only=True)

        # 檢查圖：周圍（外擴 3 cm 內、桌面附近到頂面以上）的不透明高斯當背景
        ctx = (alpha >= min_a) & (dmax <= 0.03) & (g.means[:, 1] >= table_y - 0.03) & (g.means[:, 1] <= best["top_y_m"] + 0.04)
        chosen_full = np.zeros(len(g), bool)
        chosen_full[np.flatnonzero(sel)[chosen_mask]] = True
        ctx &= ~chosen_full
        draw_check(pts, rgb, chosen_mask, comps, best, g.means[ctx], g.rgb()[ctx], table_y, scene.get("crop"),
                   run / "measure_check.jpg")

    # ---- 目標達成表
    s8, s9, s10 = (by_tag.get(t, {}).get("stats", {}) for t in ("S8", "S9", "S10"))
    pr = params
    targets = []

    def target(name, value, ok, goal, note=""):
        targets.append({"item": name, "value": value, "goal": goal,
                        "result": "未量測" if ok is None else ("達成" if ok else "未達"), "note": note})

    def adopted_note(tag: str) -> str:
        """未達目標時的備註，由該步 run 的 checks.json 與 latest.txt 判斷（REFACTOR_PLAN P1：原本寫死「使用者接受（小規模測試）」）。"""
        c = by_tag.get(tag)
        if not c or (c["checks"] or {}).get("passed") is not False:
            return ""
        return f"{tag} 未達門檻，latest 由使用者採用" if c["is_latest"] else f"{tag} 未達門檻，此 run 不是 latest"

    v = s8.get("registered_ratio")
    target("SfM 註冊率", fmt(v, ".1%"), None if v is None else v >= pr["sfm"]["min_registered_ratio"],
           f"≥ {pr['sfm']['min_registered_ratio']:.0%}")
    v = s8.get("mean_reproj_px")
    target("平均重投影誤差", fmt(v, ".3f", " px"), None if v is None else v < pr["sfm"]["max_mean_reproj_px"],
           f"< {pr['sfm']['max_mean_reproj_px']} px")
    v = s9.get("square_err_pct")
    target("ChArUco 方格邊長誤差", fmt(v, ".3f", "%"), None if v is None else v < pr["align"]["max_square_err_pct"],
           f"< {pr['align']['max_square_err_pct']}%", "形狀檢查")
    v = s9.get("baseline_err_pct")
    target("尺度誤差（相機間距，獨立檢查）", fmt(v, ".2f", "%"),
           None if v is None else v <= pr["align"].get("baseline_check_max_err_pct", 2.0),
           f"≤ {pr['align'].get('baseline_check_max_err_pct', 2.0)}%", "模型中同組 cam0–cam1 距離 vs 捲尺實測")
    v = s10.get("psnr")
    target("測試視角 PSNR", fmt(v, ".2f", " dB"), None if v is None else v >= pr["train"]["psnr_min"],
           f"≥ {pr['train']['psnr_min']} dB", adopted_note("S10") if v is not None and v < pr["train"]["psnr_min"] else "")
    v = s10.get("ssim")
    target("測試視角 SSIM", fmt(v, ".3f"), None if v is None else v >= pr["train"]["ssim_min"], f"≥ {pr['train']['ssim_min']}")
    v = s10.get("lpips")
    target("測試視角 LPIPS", fmt(v, ".3f"), None if v is None else v <= pr["train"]["lpips_max"], f"≤ {pr['train']['lpips_max']}")
    target("物體尺寸誤差", "—" if dim_err is None else f"最大 {max(dim_err):.2f}%",
           None if dim_err is None else max(dim_err) <= lim, f"< {lim}%",
           "" if dim_err is not None else ("沒有實測值" if dims else "沒有量到物體"))
    v = s12st.get("splat_mb_estimate")
    target("網頁模型大小", fmt(v, ".1f", " MB"), None if v is None else v <= (pr.get("export") or {}).get("max_size_mb", 100),
           f"< {(pr.get('export') or {}).get('max_size_mb', 100)} MB", "S12 預估，S14 確認")
    for t in targets:
        log.info(f"   目標 {t['item']}：{t['value']}（{t['goal']}）→ {t['result']}" + (f"（{t['note']}）" if t["note"] else ""))

    total_s = sum(s["total_s"] or 0 for s in steps_out)
    metrics = {"scene": step.key, "generated": datetime.now().isoformat(timespec="seconds"), "s11_run": run.name,
               "runs": {s["tag"]: s["run"] for s in steps_out}, "steps": steps_out, "targets": targets,
               "object": None if not dims else {
                   "length_mm": dims[0], "width_mm": dims[1], "height_mm": dims[2], "n_gaussians": best["n"],
                   "center_xz_m": best["center_xz_m"], "yaw_deg": best["yaw_deg"], "top_y_m": best["top_y_m"],
                   "table_y_m": table_y, "percentile": pct, "measured_mm": ref, "err_pct": dim_err, "table_ring": ring},
               "components": rows, "pipeline_total_s": total_s}
    save_json(run / "metrics.json", metrics)
    write_summary(run / "summary.md", metrics, root)
    log.info(f"S6–S12 合計 {total_s / 60:.1f} 分鐘；輸出：metrics.json、summary.md、measure_check.jpg、components.csv")
    return step.finish({"input_run": s12.name, "runs": metrics["runs"], "object": metrics["object"],
                        "targets": targets, "pipeline_total_s": total_s})


def write_summary(path: Path, m: dict, root: Path) -> None:
    L = [f"# {m['scene']} 評估摘要", "",
         f"- 產生時間：{m['generated']}（S11 {m['s11_run']}）",
         "- 使用的 run：" + "、".join(f"{k} {v}" for k, v in m["runs"].items()), "",
         "## 目標達成", "", "| 項目 | 結果 | 目標 | 判定 | 備註 |", "|------|------|------|------|------|"]
    L += [f"| {t['item']} | {t['value']} | {t['goal']} | {t['result']} | {t['note']} |" for t in m["targets"]]
    L += ["", "## 物體尺寸", ""]
    o = m["object"]
    if o:
        ref = o["measured_mm"]
        L += ["| | 長 | 寬 | 高 |", "|---|---|---|---|",
              f"| 量測（mm） | {o['length_mm']:.1f} | {o['width_mm']:.1f} | {o['height_mm']:.1f} |"]
        if ref:
            r = sorted([float(x) for x in ref], reverse=True)
            L += [f"| 實測（mm，由大到小） | {r[0]:.1f} | {r[1]:.1f} | {r[2]:.1f} |",
                  "| 誤差 | " + " | ".join(f"{e:.2f}%" for e in o["err_pct"]) + " |"]
        else:
            L += ["| 實測（mm） | 未提供 | 未提供 | 未提供 |"]
        L += ["", f"方法：不透明度 ≥ 0.5、高於桌面的高斯 → 俯視格點連通區域取最大一團（{o['n_gaussians']} 顆）→ 最小外接矩形求方向 → "
              f"長寬高取 {o['percentile'][0]}–{o['percentile'][1]} 百分位；高度以桌面 y = {o['table_y_m'] * 1000:.1f} mm 為準（params evaluate.table_y_m）。"
              "有實測值時兩邊各自由大到小排序後比較。"]
    else:
        L += ["沒有量到物體。"]
    L += ["", "## 各步驟", "", "| 步驟 | run | 狀態 | 主要指標 | 耗時 |", "|------|-----|------|---------|------|"]
    L += [f"| {s['tag']} | {s['run']} | {s['status']} | {s['metrics_line']} | {fmt(s['total_s'], '.0f', ' s')} |"
          for s in reversed(m["steps"])]
    L += ["", f"S6–S12 合計 {m['pipeline_total_s'] / 60:.1f} 分鐘（各步 timing.json 的 total_s 相加，不含人工操作與拍攝）。", ""]
    path.write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    main_guard(main)
