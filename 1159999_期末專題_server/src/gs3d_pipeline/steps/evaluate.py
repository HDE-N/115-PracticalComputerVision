"""evaluate：評估 —— 彙整 ingest … cleanup 的指標，量測桌上物體的長寬高並與實測比較（說明：docs/steps/evaluate.md）。

    gs3d run evaluate --scene box_001 [--input-run <cleanup 的 run>]

1. 從 cleanup 的 run 沿 stats.json 的 input_run 往回追 train → align → sfm → preprocess → ingest，
   彙整各步的通過與否、主要指標、耗時，以及「完成的定義」各目標是否達成，輸出 metrics.json 與 summary.md。
2. 從 cleanup 的 cleaned.ply（公尺、Y 朝上）找出桌上的物體：不透明且高於桌面的高斯 → 俯視格點 →
   連通區域取最大一團 → 最小外接矩形求方向 → 長、寬、高取百分位範圍；有實測尺寸時檢查誤差。
3. 多物體（M6c，場景檔 measured.objects）：所有 ≥ 100 顆的區域都量，依尺寸與列出的物體一對一配對，
   每個物體一項檢查（誤差門檻同 max_dim_err_pct）；多出來的區域只列出。單一物體時輸出與原版相同。
4. 教室模式（M7d，場景 type: room）：不量物體，改量房間的長寬高（core/room.py），輸出 floorplan.png、
   room_check.jpg、walkable.json；目標達成表的物體一項換成「房間尺寸誤差」（只列出）。物品場景的輸出不變。

GPU：物品場景不使用（約數萬顆高斯的 NumPy / OpenCV 運算；GPU 工作在 train / cleanup，不重算）；
教室模式的平面圖格點計數用 GPU（torch.bincount），沒有 GPU 時用 NumPy（結果相同，stats 的 gpu_used 記錄）。

程式來源：
  ① OpenCV（經 core/measure.py、core/room.py）；NumPy；PyTorch（經 core/room.py）；
     scipy linear_sum_assignment（經 core/measure.py 的 match_objects）
  ② 移植自原資料夾 S11/evaluate.py（2026-12-12，追溯、彙整、量測、目標達成表、summary.md 的內容不變）：
     CHAIN、fmt、trace_runs、step_metrics、adopted_note、write_summary（拆成純函式 summary_text）、main()；
     core/gs_ply.py（read_ply）、core/measure.py（segment_objects、box_distance、draw_check、match_objects）、
     runtime（StepContext、read_latest、resolve_run、save_csv、write_json_atomic、write_text_atomic）
  ③ 自行撰寫：M6c（2026-12-13）多物體的配對、逐一檢查、各物體表；crop: auto 時檢查圖用 cleanup 記錄的框；
     M6a（2026-12-13）桌面高度改由 steps/_runs.table_y_of 取得（table_y_m: null 時由板子厚度推得），
     來源寫進 summary.md；
     M6e（2026-12-16）錄影模式的 S6 / S7 摘要、多段錄影列出每一段的 ingest run、「流程自動採用」的狀態文字；
     M7d（2026-12-16）教室模式 run_room（房間量測、平面圖、可走範圍、三項檢查）、build_targets 的 room、
     summary.md 的房間一節（物品場景的 summary 由 object_section 產生，內容不變）；
     M9a（2026-12-18）B0397 的 S6 摘要不寫時間差；
     M9b（2026-12-18）B0397 的相機間距尺度誤差是各對中最大，目標達成表的說明跟著改；
     M9c（2026-12-19）B0397 錄影的 S6 摘要寫 4 合 1 的 fps 與掉幀（沒有兩台重疊）
     （原資料夾撰寫：run 追溯與指標彙整、目標達成表、誤差比較、summary.md）
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.colmap_model import read_model
from gs3d_pipeline.core.gs_ply import Gaussians, read_ply
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.measure import box_distance, draw_check, match_objects, segment_objects
from gs3d_pipeline.core.room import (
    cells_of,
    draw_floorplan,
    draw_room_check,
    floor_grid,
    measure_room,
    room_dims_err,
    walkable_cells,
    walkable_json,
)
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import read_json, save_csv, write_json_atomic, write_text_atomic
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.run import adopted_by, read_latest, resolve_run
from gs3d_pipeline.steps._runs import board_outline_of_run, camera_centers, table_y_of
from gs3d_pipeline.steps.base import StepDef

# cleanup 往回追溯的順序：(步驟名, 顯示名稱)；顯示名稱沿用原版（metrics.json 的 runs、summary.md 用）
CHAIN = [("cleanup", "S12"), ("train", "S10"), ("align", "S9"), ("sfm", "S8"), ("preprocess", "S7"), ("ingest", "S6")]
MIN_OBJECT_N = 100          # 「找到物體」與多物體配對候選的最少高斯數（原版寫在程式中的 100）


def fmt(v: Any, spec: str = ".2f", unit: str = "") -> str:
    if v is None:
        return "—"
    try:
        return f"{v:{spec}}{unit}"
    except (TypeError, ValueError):
        return f"{v}{unit}"


def _json_or_empty(p: Path) -> dict[str, Any]:
    return dict(read_json(p)) if p.exists() else {}


# ---------------------------------------------------------------- 追溯與彙整
def trace_runs(runs_dir: Path, scene: str, s12: Path, log: logging.Logger) -> list[dict[str, Any]]:
    """從 cleanup 沿 stats.json 的 input_run 往回追。

    回傳各步 {step, tag, run_dir, stats, checks, timing, is_latest, adopted_by}。
    preprocess 合併多段錄影（stats 有 input_runs，M6d）時，每一段的 ingest run 各一筆（tag 都是 S6；
    清單中由最後一段排到第一段，summary.md 由後往前列時依時間排序；M6e）。
    """
    out: list[dict[str, Any]] = []

    def resolve(tag: str, step: str, ref: str) -> Path | None:
        try:
            return resolve_run(step_dir(runs_dir, step, scene), ref)
        except InputError as e:
            log.warning(f"追溯中斷：{tag} 的 input_run {ref} 找不到（{e}）"
                        "；原資料夾的 run 請先以 `gs3d runs import` 匯入")
            return None

    cur: Path | None = s12
    for i, (name, tag) in enumerate(CHAIN):
        if cur is None:
            break
        st = _json_or_empty(cur / "stats.json")
        latest = read_latest(step_dir(runs_dir, name, scene))
        out.append({"step": name, "tag": tag, "run_dir": cur, "stats": st,
                    "checks": _json_or_empty(cur / "checks.json"),
                    "timing": _json_or_empty(cur / "timing.json"), "is_latest": latest == cur.name,
                    "adopted_by": adopted_by(cur)})
        if i + 1 >= len(CHAIN) or not st.get("input_run"):
            break
        refs = [str(x) for x in st.get("input_runs") or []]
        if len(refs) > 1 and i + 2 == len(CHAIN):          # 多段錄影：最後一步（ingest）列出每一段
            name_n, tag_n = CHAIN[-1]
            latest_n = read_latest(step_dir(runs_dir, name_n, scene))
            for ref in reversed(refs):                     # 反序加入：summary.md 由後往前列，顯示依時間排序
                p = resolve(tag, name_n, ref)
                if p is not None:
                    out.append({"step": name_n, "tag": tag_n, "run_dir": p, "stats": _json_or_empty(p / "stats.json"),
                                "checks": _json_or_empty(p / "checks.json"),
                                "timing": _json_or_empty(p / "timing.json"),
                                "is_latest": latest_n == p.name, "adopted_by": adopted_by(p)})
            break
        cur = resolve(tag, CHAIN[i + 1][0], str(st["input_run"]))
    return out


def step_metrics(tag: str, s: Mapping[str, Any]) -> str:
    """各步的主要指標（一行，給 summary.md 與 log）。"""
    g = s.get
    video = g("mode") == "video"                 # 錄影模式（M6a）的鍵不同（M6e 起依模式顯示）
    if tag == "S6" and video and g("camera") == "B0397":     # M9c：一個 4 合 1 串流，沒有兩台重疊
        q = (g("per_cam") or {}).get("quad") or {}
        return (f"{g('session')}：{g('n_segments')} 個片段 / {g('n_frames')} 張 4 合 1"
                f"（{fmt(g('duration_s'), '.1f')} 秒），有問題 {g('n_frames_bad')}，"
                f"平均 {fmt(q.get('fps_mean'), '.2f')} fps、掉幀 {fmt(q.get('drop_ratio'), '.2%')}")
    if tag == "S6" and video:
        return (f"{g('session')}：{g('n_segments')} 個片段 / {g('n_frames')} 張影格"
                f"（{fmt(g('duration_s'), '.1f')} 秒），有問題 {g('n_frames_bad')}，"
                f"兩台重疊 {fmt(g('overlap_ratio'), '.1%')}")
    if tag == "S6" and g("camera") == "B0397":    # M9a：4 格是同一張畫面，沒有時間差
        return (f"{g('n_groups')} 組 / {g('n_images')} 張（B0397 4 合 1），"
                f"損壞 {g('n_images_bad')}、缺漏 {g('n_images_missing')}")
    if tag == "S6":
        return (f"{g('n_groups')} 組 / {g('n_images')} 張，損壞 {g('n_images_bad')}、缺漏 {g('n_images_missing')}，"
                f"時間差最大 {fmt((g('skew_ms') or {}).get('max'))} ms")
    if tag == "S7" and video:
        per_cam = "、".join(f"{k} {v}" for k, v in (g("n_kept_per_cam") or {}).items())
        n_sess = len(g("sessions") or [])
        return (f"保留 {g('n_kept')}/{g('n_frames')} 張影格（{fmt(g('keep_ratio'), '.1%')}；{per_cam}）"
                + (f"，合併 {n_sess} 段錄影" if n_sess > 1 else ""))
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
                f"{fmt(g('num_gaussians'), ',')} 顆，訓練 {fmt(g('train_minutes'), '.1f')} 分，"
                f"GPU 峰值 {fmt(g('peak_gpu_mem_gb'), '.1f')} GB")
    if tag == "S12":
        return (f"{fmt(g('n_cleaned'), ',')} 顆（{fmt(g('keep_ratio'), '.1%')}），"
                f"cleaned.ply {fmt(g('ply_mb'), '.1f')} MB，"
                f"預估 .splat {fmt(g('splat_mb_estimate'), '.1f')} MB，"
                f"不透明區域 PSNR {fmt(g('psnr_opaque_before'))} → {fmt(g('psnr_opaque_after'))} dB")
    return ""


def adopted_note(by_tag: Mapping[str, Mapping[str, Any]], tag: str) -> str:
    """未達目標時的備註，由該步 run 的 checks.json 與 latest.txt 判斷（原版 REFACTOR_PLAN P1）。"""
    c = by_tag.get(tag)
    if not c or (c["checks"] or {}).get("passed") is not False:
        return ""
    if not c["is_latest"]:
        return f"{tag} 未達門檻，此 run 不是 latest"
    return f"{tag} 未達門檻，latest 由{'流程自動' if c.get('adopted_by') == 'pipeline' else '使用者'}採用"


def build_targets(pr: Mapping[str, Any], s8: Mapping[str, Any], s9: Mapping[str, Any], s10: Mapping[str, Any],
                  s12st: Mapping[str, Any], by_tag: Mapping[str, Mapping[str, Any]], dims: Sequence[float] | None,
                  dim_err: Sequence[float] | None, lim: float,
                  objects: Sequence[Mapping[str, Any]] | None = None,
                  room: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """目標達成表（pr = 設定的 params 區段）。

    objects（M6c 多物體）：各物體的配對結果；None = 單一物體（同原版）。
    room（M7d 教室模式）：metrics 的 room（量不到房間時傳空 dict）；None = 物品場景。
    教室模式時「物體尺寸誤差」換成「房間尺寸誤差」，判定「只列出」（M7 決定 7 (a)）。
    """
    targets: list[dict[str, Any]] = []

    def target(name: str, value: str, ok: bool | None, goal: str, note: str = "", result: str | None = None) -> None:
        targets.append({"item": name, "value": value, "goal": goal,
                        "result": result or ("未量測" if ok is None else ("達成" if ok else "未達")), "note": note})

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
    b_lim = pr["align"]["baseline_check_max_err_pct"]
    target("尺度誤差（相機間距，獨立檢查）", fmt(v, ".2f", "%"), None if v is None else v <= b_lim,
           f"≤ {b_lim}%", ("模型中同組 cam0 與其他每一顆的距離 vs 實測，取各對中最大"     # M9b：B0397
                           if s9.get("baselines") else "模型中同組 cam0–cam1 距離 vs 捲尺實測"))
    v = s10.get("psnr")
    target("測試視角 PSNR", fmt(v, ".2f", " dB"), None if v is None else v >= pr["train"]["psnr_min"],
           f"≥ {pr['train']['psnr_min']} dB",
           adopted_note(by_tag, "S10") if v is not None and v < pr["train"]["psnr_min"] else "")
    v = s10.get("ssim")
    target("測試視角 SSIM", fmt(v, ".3f"), None if v is None else v >= pr["train"]["ssim_min"],
           f"≥ {pr['train']['ssim_min']}")
    v = s10.get("lpips")
    target("測試視角 LPIPS", fmt(v, ".3f"), None if v is None else v <= pr["train"]["lpips_max"],
           f"≤ {pr['train']['lpips_max']}")
    if room is not None:                                 # 教室模式（M7d）
        err = room.get("err_pct")
        target("房間尺寸誤差", f"最大 {max(err):.2f}%" if err else "—", None, "只列出（不當門檻）",
               "長寬依大小配對，高另外比" if err else ("沒有實測值" if room else "沒有量到房間"),
               result="只列出" if err else None)
    elif objects is None:
        target("物體尺寸誤差", "—" if dim_err is None else f"最大 {max(dim_err):.2f}%",
               None if dim_err is None else max(dim_err) <= lim, f"< {lim}%",
               "" if dim_err is not None else ("沒有實測值" if dims else "沒有量到物體"))
    elif dims is None:
        target("物體尺寸誤差", "—", None, f"< {lim}%", "沒有量到物體")
    else:
        errs = [max(o["err_pct"]) for o in objects if o.get("err_pct")]
        n_ok = sum(1 for o in objects if o.get("component") is not None)
        target("物體尺寸誤差", (f"最大 {max(errs):.2f}%" if errs else "—") + f"（配對 {n_ok}/{len(objects)}）",
               n_ok == len(objects) and all(e <= lim for e in errs), f"< {lim}%", f"{len(objects)} 個物體（各自配對）")
    v = s12st.get("splat_mb_estimate")
    max_mb = pr["export"]["max_size_mb"]
    # 原版直接印設定檔的值（params.yaml 寫 100 → 「100」）；本專案的 schema 一律轉成浮點數，以 :g 印出相同的文字
    target("網頁模型大小", fmt(v, ".1f", " MB"), None if v is None else v <= max_mb, f"< {max_mb:g} MB",
           "S12 預估，S14 確認")
    return targets


def summary_text(m: Mapping[str, Any], table_y_source: str = "params evaluate.table_y_m") -> str:
    """summary.md 的內容（metrics.json 的資料 → Markdown）。

    table_y_source：桌面高度的來源（steps/_runs.table_y_of）。
    """
    L = [f"# {m['scene']} 評估摘要", "",
         f"- 產生時間：{m['generated']}（S11 {m['s11_run']}）",
         "- 使用的 run：" + "、".join(f"{k} {v}" for k, v in m["runs"].items()), "",
         "## 目標達成", "", "| 項目 | 結果 | 目標 | 判定 | 備註 |", "|------|------|------|------|------|"]
    L += [f"| {t['item']} | {t['value']} | {t['goal']} | {t['result']} | {t['note']} |" for t in m["targets"]]
    L += room_section(m["room"], table_y_source) if "room" in m else object_section(m, table_y_source)
    L += ["", "## 各步驟", "", "| 步驟 | run | 狀態 | 主要指標 | 耗時 |", "|------|-----|------|---------|------|"]
    L += [f"| {s['tag']} | {s['run']} | {s['status']} | {s['metrics_line']} | {fmt(s['total_s'], '.0f', ' s')} |"
          for s in reversed(m["steps"])]
    L += ["", f"S6–S12 合計 {m['pipeline_total_s'] / 60:.1f} 分鐘"
              "（各步 timing.json 的 total_s 相加，不含人工操作與拍攝）。", ""]
    return "\n".join(L)


def object_section(m: Mapping[str, Any], table_y_source: str) -> list[str]:
    """summary.md 的物體尺寸一節（多物體時另有「各物體」表；M7d 從 summary_text 拆出，內容不變）。"""
    L = ["", "## 物體尺寸", ""]
    o = m["object"]
    if o:
        ref = o["measured_mm"]
        L += ["| | 長 | 寬 | 高 |", "|---|---|---|---|",
              f"| 量測（mm） | {o['length_mm']:.1f} | {o['width_mm']:.1f} | {o['height_mm']:.1f} |"]
        if ref:
            r = sorted([float(x) for x in ref], reverse=True)
            L += [f"| 實測（mm，由大到小） | {r[0]:.1f} | {r[1]:.1f} | {r[2]:.1f} |",
                  "| 誤差 | " + " | ".join(f"{e:.2f}%" for e in o["err_pct"]) + " |"]
        elif not m.get("objects"):
            L += ["| 實測（mm） | 未提供 | 未提供 | 未提供 |"]
        L += ["", "方法：不透明度 ≥ 0.5、高於桌面的高斯 → 俯視格點連通區域取最大一團"
              f"（{o['n_gaussians']} 顆）→ 最小外接矩形求方向 → "
              f"長寬高取 {o['percentile'][0]}–{o['percentile'][1]} 百分位；"
              f"高度以桌面 y = {o['table_y_m'] * 1000:.1f} mm 為準（{table_y_source}）。"
              "有實測值時兩邊各自由大到小排序後比較。"]
    else:
        L += ["沒有量到物體。"]
    if m.get("objects"):                                 # M6c 多物體（場景檔 measured.objects）
        L += ["", "## 各物體", "", "| 名稱 | 編號 | 量測（mm，由大到小） | 實測（mm，由大到小） | 誤差 | 判定 |",
              "|------|------|------|------|------|------|"]
        for x in m["objects"]:
            ref = " × ".join(f"{v:.1f}" for v in sorted(x["dims_mm"], reverse=True))
            if x["component"] is None:
                L.append(f"| {x['name']} | — | — | {ref} | — | 沒有配對到 |")
                continue
            got = " × ".join(f"{v:.1f}" for v in sorted(x["measured_mm"], reverse=True))
            err = " / ".join(f"{e:.2f}%" for e in x["err_pct"])
            L.append(f"| {x['name']} | #{x['component']} | {got} | {ref} | {err} | {'達成' if x['ok'] else '未達'} |")
        L += ["", "配對：量到的區域（≥ 100 顆高斯）與場景檔列出的物體，"
              "以「排序後三邊誤差的最大值」為成本求一對一配對；編號同 measure_check.jpg 與 components.csv。"]
    return L


def room_section(r: Mapping[str, Any] | None, floor_y_source: str) -> list[str]:
    """summary.md 的房間一節（教室模式，M7d）：長寬高、與實測比較、做法、可走範圍。"""
    L = ["", "## 房間尺寸", ""]
    if not r:
        return [*L, "沒有量到房間（地板以上牆的高度範圍內的不透明高斯不足）。"]
    L += ["| | 長 | 寬 | 高 |", "|---|---|---|---|",
          f"| 量測（m） | {r['length_m']:.2f} | {r['width_m']:.2f} | {r['height_m']:.2f} |"]
    ref = r.get("measured_m")
    if ref:
        lw = sorted((float(ref[0]), float(ref[1])), reverse=True)
        L += [f"| 實測（m，長寬由大到小） | {lw[0]:.2f} | {lw[1]:.2f} | {float(ref[2]):.2f} |",
              "| 誤差（只列出） | " + " | ".join(f"{e:.2f}%" for e in r["err_pct"]) + " |"]
    else:
        L += ["| 實測（m） | 未提供 | 未提供 | 未提供 |"]
    p = r["percentile"]
    L += ["", f"方法：不透明高斯（{r['n_gaussians']:,} 顆）中，地板以上牆的高度範圍內的 {r['n_wall']:,} 顆找牆的方向"
          f"（{r['yaw_deg']:+.1f}°：旋轉後百分位方框面積最小）→ 轉正後長、寬取 {p[0]:g}–{p[1]:g} 百分位；"
          f"高 = y 的 {p[1]:g} 百分位（天花板 y = {r['ceiling_y_m']:.3f} m）− 地板"
          f"（y = {r['floor_y_m'] * 1000:.1f} mm，{floor_y_source}）。"
          "窗外或牆外的點會把尺寸拉大，請對照 room_check.jpg；房間尺寸只列出，不當門檻。"]
    w = r.get("walkable")
    if w:
        ratio = w.get("camera_free_ratio")
        L += ["", "## 可走範圍", "",
              f"- 平面圖格點 {w['nx']} × {w['nz']}（每格 {w['cell_m'] * 100:g} cm），障礙 {w['n_obstacle']:,} 格；"
              f"可走 {w['n_cells']:,} 格（{w['area_m2']:.1f} m²；離障礙 ≥ {w['clearance_m']:g} m、和相機路線連通）",
              f"- 相機位置在空地上：{fmt(ratio, '.1%')}（格點內的相機位置 {w['n_cameras']} 個）",
              "- 平面圖：floorplan.png；可走範圍：walkable.json（M7e 網頁走動時擋牆用）"]
    return L


def runs_of(steps_out: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """metrics.json 的 runs：{tag: run}；多段錄影的 S6（M6e）各段 run 以逗號連接，依時間排序。"""
    runs: dict[str, str] = {}
    for s in steps_out:
        runs[s["tag"]] = f"{s['run']},{runs[s['tag']]}" if s["tag"] in runs else s["run"]
    return runs


# ---------------------------------------------------------------- 主程式
def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.evaluate
    log = ctx.log
    run_dir = ctx.run_dir
    scene_cfg = ctx.config["scene"]

    s12 = ctx.upstream("cleanup")
    with ctx.stage("追溯各步 run"):
        chain = trace_runs(ctx.paths.runs_dir, ctx.scene, s12, log)
    by_tag = {c["tag"]: c for c in chain}
    steps_out: list[dict[str, Any]] = []
    for c in chain:
        passed = (c["checks"] or {}).get("passed")
        status = "通過" if passed else ("未達門檻，流程自動採用" if c.get("adopted_by") == "pipeline"
                                       else "未達門檻，使用者採用" if c["is_latest"] else "未達門檻")
        if passed is None:
            status = "沒有 checks.json"
        line = step_metrics(c["tag"], c["stats"])
        log.info(f"   {c['tag']} {c['run_dir'].name}（{status}）：{line}")
        steps_out.append({"tag": c["tag"], "step": c["step"], "run": c["run_dir"].name, "passed": passed,
                          "status": status, "is_latest": c["is_latest"], "total_s": (c["timing"] or {}).get("total_s"),
                          "metrics_line": line, "stats": c["stats"]})
    missing = [t for _, t in CHAIN if t not in by_tag]
    not_passed = [s["tag"] for s in steps_out if s["passed"] is False]
    ctx.check("上游各步通過門檻", not not_passed and not missing,
              ("全部通過" if not not_passed else f"未通過但被採用：{not_passed}")
              + (f"；追溯不到：{missing}" if missing else ""), warn_only=True)

    # ---- 量測物體
    s12st = by_tag["S12"]["stats"]
    ply = s12 / s12st.get("ply", "cleaned.ply")
    with ctx.stage("讀取 PLY"):
        g = read_ply(ply)
    log.info(f"輸入：{ctx.paths.rel(ply)}，{len(g)} 顆高斯")
    if str(scene_cfg.get("type", "object")) == "room":     # 教室模式（M7d）：量房間，不量物體
        return run_room(ctx, cfg, g, s12, by_tag, steps_out)
    min_a, min_h = P.object_min_alpha, P.object_min_height_m
    (table_y, table_y_src), cell = table_y_of(cfg), P.grid_cell_m
    log.info(f"桌面高度 y = {table_y * 1000:.1f} mm（{table_y_src}）")
    min_cnt, n_list = P.grid_min_count, P.list_components
    pct = (float(P.dim_percentile[0]), float(P.dim_percentile[1]))
    measured = scene_cfg.get("measured") or {}
    objs: list[dict[str, Any]] | None = measured.get("objects")   # M6c 多物體；None = 單一物體（同原版）
    lim = P.max_dim_err_pct

    with ctx.stage("量測物體"):
        alpha = g.alpha()
        sel = (alpha >= min_a) & (g.means[:, 1] > table_y + min_h)
        pts, rgb = g.means[sel], g.rgb()[sel]
        log.info(f"   不透明度 ≥ {min_a}、高於桌面 {min_h * 100:.0f} cm 的高斯：{len(pts)} 顆")
        # 多物體：所有連通區域都量（不受 list_components 限制），只留 ≥ MIN_OBJECT_N 顆的當配對候選
        n_seg = max(len(pts), 1) if objs else n_list
        comps, best, chosen_mask = segment_objects(pts, table_y, cell, min_cnt, n_seg, pct)
        if objs:
            comps = [c for c in comps if c["n"] >= MIN_OBJECT_N]
        ok_obj = ctx.check("找到物體", best is not None and best["n"] >= MIN_OBJECT_N,
                           f"最大的一團 {best['n'] if best else 0} 顆高斯（≥ {MIN_OBJECT_N}）；共 {len(comps)} 團列入"
                           if best else f"高於桌面的不透明高斯不足 {MIN_OBJECT_N} 顆或沒有連通區域")

    # ---- 多物體配對（M6c）：排序後三邊誤差的最大值為成本，一對一配對
    objects_out: list[dict[str, Any]] | None = None
    if objs:
        comp_mm = [[c["length_m"] * 1000, c["width_m"] * 1000, c["height_m"] * 1000] for c in comps]
        pairs: list[tuple[int | None, list[float] | None]] = (
            match_objects([o["dims_mm"] for o in objs], comp_mm) if ok_obj else [(None, None)] * len(objs))
        objects_out = [{"name": o["name"], "dims_mm": list(o["dims_mm"]),
                        "component": None if j is None else j + 1,
                        "measured_mm": None if j is None else comp_mm[j], "err_pct": e,
                        "ok": e is not None and max(e) <= lim} for o, (j, e) in zip(objs, pairs, strict=True)]
    name_of = {x["component"] - 1: x for x in objects_out or [] if x["component"] is not None}

    rows: list[dict[str, Any]] = []
    for i, c in enumerate(comps):
        row = {"rank": i + 1, "n": c["n"], "center_x_m": c["center_xz_m"][0], "center_z_m": c["center_xz_m"][1],
               "length_mm": c["length_m"] * 1000, "width_mm": c["width_m"] * 1000,
               "height_mm": c["height_m"] * 1000, "yaw_deg": c["yaw_deg"], "measured": c is best}
        if objs:                                         # 多物體才加這兩欄（單一物體時 components.csv 同原版）
            x = name_of.get(i)
            row.update({"name": x["name"] if x else "", "err_pct_max": max(x["err_pct"]) if x else None})
        rows.append(row)
        log.info(f"   #{i + 1}：{c['n']} 顆，中心 x {c['center_xz_m'][0]:+.3f}、z {c['center_xz_m'][1]:+.3f} m，"
                 f"{c['length_m'] * 1000:.1f} × {c['width_m'] * 1000:.1f} × 高 {c['height_m'] * 1000:.1f} mm"
                 + ("  ← 量測對象" if c is best else "") + (f"  ← {name_of[i]['name']}" if i in name_of else ""))
    save_csv(run_dir / "components.csv", rows)

    dims: list[float] | None = None
    dim_err: list[float] | None = None
    ring = None
    ref = measured.get("object_dims_mm")
    if ok_obj and best is not None:
        dims = [best["length_m"] * 1000, best["width_m"] * 1000, best["height_m"] * 1000]
        log.info(f"物體尺寸（量測）：長 {dims[0]:.1f}、寬 {dims[1]:.1f}、高 {dims[2]:.1f} mm"
                 f"（{pct[0]}–{pct[1]} 百分位；俯視方向 {best['yaw_deg']:.1f}°；"
                 f"頂面 y {best['top_y_m'] * 1000:.1f} mm，"
                 f"桌面 y {table_y * 1000:.1f} mm）")
        # 診斷：物體周圍一圈（外擴 1–3 cm）的桌面高斯 y 中位數（只列出）
        dmax = box_distance(g.means[:, [0, 2]], best)
        rm = ((alpha >= min_a) & (dmax > 0.01) & (dmax <= 0.03) & (g.means[:, 1] <= table_y + min_h)
              & (g.means[:, 1] >= table_y - 0.03))
        if rm.sum() >= 50:
            ring = {"n": int(rm.sum()), "y_median_m": float(np.median(g.means[rm, 1]))}
            log.info(f"   （只列出）物體周圍 1–3 cm 桌面高斯 {ring['n']} 顆，"
                     f"y 中位數 {ring['y_median_m'] * 1000:+.1f} mm"
                     f"（高度以桌面 y = {table_y * 1000:.1f} mm 為準）")
        if objects_out is not None:                      # 多物體：每個物體一項檢查（M6c，決定 7）
            for x in objects_out:
                ref_s = " / ".join(f"{v:.1f}" for v in sorted(x["dims_mm"], reverse=True))
                if x["component"] is None:
                    ctx.check(f"物體尺寸：{x['name']}", False,
                              f"沒有配對到量測區域（實測 {ref_s} mm；≥ {MIN_OBJECT_N} 顆的區域只有 {len(comps)} 個，"
                              "物體之間要隔開約 2 cm，否則會連成一團）")
                    continue
                got = " / ".join(f"{v:.1f}" for v in sorted(x["measured_mm"], reverse=True))
                ctx.check(f"物體尺寸：{x['name']}", x["ok"],
                          f"#{x['component']}：量測（由大到小）{got} mm vs 實測 {ref_s} mm，誤差 "
                          + " / ".join(f"{e:.2f}%" for e in x["err_pct"]) + f"（最大 ≤ {lim}%）")
            extra = len(comps) - len(name_of)
            if extra > 0:
                log.info(f"   （只列出）沒有配對到物體的區域 {extra} 個（雜物、碎片或場景檔沒列的物體）")
        elif ref:
            r = sorted([float(x) for x in ref], reverse=True)
            mm = sorted(dims, reverse=True)
            dim_err = [abs(a - b) / b * 100 for a, b in zip(mm, r, strict=True)]
            ctx.check("物體尺寸", max(dim_err) <= lim,
                      "量測（由大到小）" + " / ".join(f"{a:.1f}" for a in mm) + " mm vs 實測 "
                      + " / ".join(f"{b:.1f}" for b in r)
                      + " mm，誤差 " + " / ".join(f"{e:.2f}%" for e in dim_err) + f"（最大 ≤ {lim}%）")
        else:
            ctx.check("物體尺寸", False, "沒有實測值（場景檔 measured.object_dims_mm: null），跳過尺寸門檻；"
                      f"量測 {dims[0]:.1f} × {dims[1]:.1f} × {dims[2]:.1f} mm。量好後填入再執行 evaluate",
                      warn_only=True)

        # 檢查圖：周圍（外擴 3 cm 內、桌面附近到頂面以上）的不透明高斯當背景
        near = ((alpha >= min_a) & (dmax <= 0.03) & (g.means[:, 1] >= table_y - 0.03)
                & (g.means[:, 1] <= best["top_y_m"] + 0.04))
        chosen_full = np.zeros(len(g), bool)
        chosen_full[np.flatnonzero(sel)[chosen_mask]] = True
        near &= ~chosen_full
        # 裁切框：場景檔的方框；crop: auto 時用 cleanup 記錄的框（M6c）
        crop_draw = scene_cfg.get("crop")
        if not isinstance(crop_draw, Mapping):
            crop_draw = s12st.get("crop") if isinstance(s12st.get("crop"), Mapping) else None
        imwrite(run_dir / "measure_check.jpg",
                draw_check(pts, rgb, chosen_mask, comps, best, g.means[near], g.rgb()[near], table_y, crop_draw,
                           matched=sorted(name_of) if objs else None))

    # ---- 目標達成表
    s8, s9, s10 = (by_tag.get(t, {}).get("stats", {}) for t in ("S8", "S9", "S10"))
    targets = build_targets(ctx.config["params"], s8, s9, s10, s12st, by_tag, dims, dim_err, lim, objects_out)
    for t in targets:
        note = f"（{t['note']}）" if t["note"] else ""
        log.info(f"   目標 {t['item']}：{t['value']}（{t['goal']}）→ {t['result']}{note}")

    total_s = sum(s["total_s"] or 0 for s in steps_out)
    runs = runs_of(steps_out)
    metrics = {"scene": ctx.scene, "generated": datetime.now().isoformat(timespec="seconds"), "s11_run": run_dir.name,
               "runs": runs, "steps": steps_out, "targets": targets,
               "object": None if not dims or best is None else {
                   "length_mm": dims[0], "width_mm": dims[1], "height_mm": dims[2], "n_gaussians": best["n"],
                   "center_xz_m": best["center_xz_m"], "yaw_deg": best["yaw_deg"], "top_y_m": best["top_y_m"],
                   "table_y_m": table_y, "percentile": pct, "measured_mm": ref, "err_pct": dim_err, "table_ring": ring},
               "components": rows, "pipeline_total_s": total_s}
    if objects_out is not None:                          # 多物體才加鍵（單一物體時 metrics.json 同原版）
        metrics["objects"] = objects_out
    write_json_atomic(run_dir / "metrics.json", metrics)
    write_text_atomic(run_dir / "summary.md", summary_text(metrics, table_y_src))
    log.info(f"S6–S12 合計 {total_s / 60:.1f} 分鐘；輸出：metrics.json、summary.md、measure_check.jpg、components.csv")
    out = {"input_run": s12.name, "runs": metrics["runs"], "object": metrics["object"],
           "targets": targets, "pipeline_total_s": total_s}
    if objects_out is not None:
        out["objects"] = objects_out
    return out


# ---------------------------------------------------------------- 教室模式（M7d）
ROOM_KEYS = ("length_m", "width_m", "height_m", "yaw_deg", "floor_y_m", "ceiling_y_m", "center_xz_m", "corners_xz_m",
             "percentile", "n_gaussians", "n_wall")       # metrics 的 room 鍵（docs/data_contracts.md 第 20 節）


def run_room(ctx: StepContext, cfg: Gs3dConfig, g: Gaussians, s12: Path, by_tag: Mapping[str, Mapping[str, Any]],
             steps_out: list[dict[str, Any]]) -> dict[str, Any]:
    """教室模式（場景 type: room）：量房間的長寬高、平面圖與可走範圍（docs/steps/evaluate.md 教室模式一節）。"""
    P = cfg.params.evaluate
    log, run_dir, scene_cfg = ctx.log, ctx.run_dir, ctx.config["scene"]
    s12st = by_tag["S12"]["stats"]
    floor_y, floor_src = table_y_of(cfg)
    log.info(f"教室模式（場景 type: room）：量房間，不量物體；地板高度 y = {floor_y * 1000:.1f} mm（{floor_src}）")
    min_a = P.object_min_alpha
    alpha = g.alpha()
    opaque = alpha >= min_a
    n_op = int(opaque.sum())
    pct = (float(P.room_dim_percentile[0]), float(P.room_dim_percentile[1]))
    ref = (scene_cfg.get("measured") or {}).get("room_dims_m")
    ref_m = None if ref is None else [float(x) for x in ref]

    # ---- 房間的長寬高（決定 1、2）
    room: dict[str, Any] | None = None
    why = ""
    with ctx.stage("量測房間"):
        try:
            room = measure_room(g.means, alpha, floor_y, min_alpha=min_a, wall_y=P.room_wall_y_m, pct=pct,
                                yaw_step_deg=P.room_yaw_step_deg, sample=P.room_sample)
        except ValueError as e:
            why = str(e)
    if room is not None:
        ok_room = (n_op >= P.room_min_gaussians and room["width_m"] >= P.room_min_side_m
                   and room["height_m"] >= P.room_min_height_m)
        ctx.check("找到房間", ok_room,
                  f"不透明高斯 {n_op:,} 顆（≥ {P.room_min_gaussians:,}）；長 {room['length_m']:.2f}、"
                  f"寬 {room['width_m']:.2f} m（≥ {P.room_min_side_m:g}）、高 {room['height_m']:.2f} m"
                  f"（≥ {P.room_min_height_m:g}）")
        log.info(f"房間尺寸（量測）：長 {room['length_m']:.3f}、寬 {room['width_m']:.3f}、高 {room['height_m']:.3f} m"
                 f"（{pct[0]:g}–{pct[1]:g} 百分位；牆的方向 {room['yaw_deg']:+.1f}°；"
                 f"天花板 y {room['ceiling_y_m']:.3f} m；牆的高度範圍的高斯 {room['n_wall']:,} 顆）")
    else:
        ctx.check("找到房間", False, f"不透明高斯 {n_op:,} 顆；{why}")

    dim_err: list[float] | None = None
    if room is None:
        ctx.check("房間尺寸", False, "沒有量到房間", warn_only=True)
    elif ref_m is not None:
        dim_err = room_dims_err(ref_m, room)
        lw = sorted(ref_m[:2], reverse=True)
        ctx.check("房間尺寸", True,
                  f"量測 {room['length_m']:.2f} / {room['width_m']:.2f} / 高 {room['height_m']:.2f} m vs 實測 "
                  f"{lw[0]:.2f} / {lw[1]:.2f} / 高 {ref_m[2]:.2f} m，誤差 "
                  + " / ".join(f"{e:.2f}%" for e in dim_err) + "（只列出，不當門檻）", warn_only=True)
    else:
        ctx.check("房間尺寸", False, "沒有實測值（場景檔 measured.room_dims_m: null），只列出量測值；"
                  f"量測 {room['length_m']:.2f} × {room['width_m']:.2f} × 高 {room['height_m']:.2f} m。"
                  "量好後填入再執行 evaluate", warn_only=True)

    # ---- 平面圖格點與可走範圍（決定 3）：格點範圍 = 裁切框（crop: auto 時用 cleanup 記錄的框）
    crop = scene_cfg.get("crop")
    if not isinstance(crop, Mapping):
        crop = s12st.get("crop") if isinstance(s12st.get("crop"), Mapping) else None
    if crop is not None:
        box_lo = [float(crop["min"][0]), float(crop["min"][2])]
        box_hi = [float(crop["max"][0]), float(crop["max"][2])]
        box_src = "裁切框"
    else:
        src = g.means[opaque] if n_op else g.means
        xz = src[:, [0, 2]] if len(src) else np.zeros((1, 2))
        box_lo, box_hi = xz.min(0).tolist(), xz.max(0).tolist()
        box_src = "沒有裁切框，用不透明高斯的範圍"
    cams = np.zeros((0, 3))
    board_xz: np.ndarray | None = None
    s9 = by_tag.get("S9")
    if s9 is not None:
        model_dir = s9["run_dir"] / s9["stats"].get("sparse_aligned", "sparse_aligned")
        if model_dir.exists():
            cams = camera_centers(read_model(model_dir))
        else:
            log.warning(f"找不到 align 的模型 {ctx.paths.rel(model_dir)}：沒有相機位置，可走範圍會是空的")
        outline = board_outline_of_run(ctx.config["board"], s9["run_dir"])
        board_xz = None if outline is None else outline[:, [0, 2]]
    else:
        log.warning("追溯不到 align run：沒有相機位置，可走範圍會是空的")

    with ctx.stage("平面圖與可走範圍"):
        counts, info = floor_grid(g.means, alpha, floor_y, box_lo, box_hi, cell=P.floor_cell_m,
                                  obstacle_y=P.obstacle_y_m, min_alpha=min_a)
        obstacle = counts >= P.obstacle_min_count
        ij, inside = cells_of(cams[:, [0, 2]], info)
        walk = walkable_cells(obstacle, info["cell_m"], P.walk_clearance_m, ij[inside])
        n_in = int(inside.sum())
        n_free = int((~obstacle[ij[inside, 0], ij[inside, 1]]).sum())
    ratio = n_free / n_in if n_in else None
    n_walk, n_obs = int(walk.sum()), int(obstacle.sum())
    area = n_walk * info["cell_m"] ** 2
    log.info(f"平面圖格點 {info['nx']} × {info['nz']}（每格 {info['cell_m'] * 100:g} cm；{box_src}；"
             f"計數用 {'GPU' if info['gpu'] else 'CPU（NumPy）'}）：障礙 {n_obs:,} 格，"
             f"可走 {n_walk:,} 格（{area:.1f} m²）")
    if n_in < len(cams):
        log.info(f"   （只列出）格點範圍外的相機位置 {len(cams) - n_in} 個")
    ctx.check("相機位置在空地上", ratio is not None and ratio >= P.camera_free_min_ratio,
              f"{n_free}/{n_in} 個相機位置（{ratio:.1%}）所在的格子不是障礙（≥ {P.camera_free_min_ratio:.0%}）"
              if ratio is not None else "格點範圍內沒有相機位置", warn_only=True)

    walk_info: dict[str, Any] = {
        "cell_m": info["cell_m"], "nx": info["nx"], "nz": info["nz"], "n_cells": n_walk, "area_m2": area,
        "n_obstacle": n_obs, "n_cameras": n_in, "camera_free_ratio": ratio, "clearance_m": P.walk_clearance_m}
    room_out = None if room is None else {
        **{k: room[k] for k in ROOM_KEYS}, "measured_m": ref_m, "err_pct": dim_err, "walkable": walk_info}

    # ---- 輸出
    imwrite(run_dir / "floorplan.png", draw_floorplan(obstacle, walk, info, room, cams[:, [0, 2]], board_xz))
    outputs = ["floorplan.png", "walkable.json"]
    if room is not None:
        imwrite(run_dir / "room_check.jpg", draw_room_check(g.means, alpha, room, min_alpha=min_a))
        outputs.insert(1, "room_check.jpg")
    write_json_atomic(run_dir / "walkable.json",
                      walkable_json(walk, info, floor_y=floor_y, clearance_m=P.walk_clearance_m, scene=ctx.scene,
                                    evaluate_run=run_dir.name, cleanup_run=s12.name))

    # ---- 目標達成表、metrics.json、summary.md（追溯各步照舊）
    s8, s9st, s10 = (by_tag.get(t, {}).get("stats", {}) for t in ("S8", "S9", "S10"))
    targets = build_targets(ctx.config["params"], s8, s9st, s10, s12st, by_tag, None, None, P.max_dim_err_pct,
                            room=room_out or {})
    for t in targets:
        note = f"（{t['note']}）" if t["note"] else ""
        log.info(f"   目標 {t['item']}：{t['value']}（{t['goal']}）→ {t['result']}{note}")
    total_s = sum(s["total_s"] or 0 for s in steps_out)
    metrics = {"scene": ctx.scene, "generated": datetime.now().isoformat(timespec="seconds"), "s11_run": run_dir.name,
               "runs": runs_of(steps_out), "steps": steps_out, "targets": targets, "object": None, "room": room_out,
               "components": [], "pipeline_total_s": total_s}
    write_json_atomic(run_dir / "metrics.json", metrics)
    write_text_atomic(run_dir / "summary.md", summary_text(metrics, floor_src))
    log.info(f"S6–S12 合計 {total_s / 60:.1f} 分鐘；輸出：metrics.json、summary.md、" + "、".join(outputs))
    return {"input_run": s12.name, "runs": metrics["runs"], "object": None, "room": room_out, "targets": targets,
            "pipeline_total_s": total_s, "gpu_used": {"floor_grid": bool(info["gpu"])}}


STEP = StepDef("evaluate", run, description="評估與物體量測（原 S11 evaluate）")
