"""preprocess：模糊、重複、曝光檢查，以組為單位挑出給 sfm 的影像（說明：docs/steps/preprocess.md）。

    gs3d run preprocess --scene box_001 [--input-run <ingest 的 run>]

判定規則（params.preprocess）：
  1. ingest 判定有問題的組一律剔除；Pi 標記「待重拍」的組在 reject_flagged = true 時剔除。
  2. 模糊：縮圖的 Laplacian 變異數 < blur_abs_min，或 < 該相機中位數 × blur_rel_ratio。
  3. 同一組中模糊影像數 ≥ group_reject_bad 時整組剔除。
  4. 重複：與「上一個保留組」各相機縮圖的平均灰階絕對差 < dedupe_min_diff 時剔除。
  5. 曝光：過曝比例 > saturated_max_ratio、平均亮度 < dark_mean_min 只標記、不剔除。

程式來源：
  ① NumPy（中位數、平均絕對差）；Python concurrent.futures.ThreadPoolExecutor（平行量測）
  ② 移植自原資料夾 S7/preprocess.py 的 main()（2026-12-12，判定、門檻、CSV 欄位與 stats 鍵不變）；
     core/capture.py（measure_image）、core/plots.py（draw_rejected_sheets）、core/images.py（imwrite）、
     runtime（StepContext、load_csv、save_csv、link_or_copy、recorded_path）
  ③ 自行撰寫（原資料夾撰寫）：以組為單位的判定流程、去重複、曝光旗標、輸出結構
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.capture import measure_image
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.plots import draw_rejected_sheets
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.io import link_or_copy, load_csv, read_json, save_csv
from gs3d_pipeline.runtime.run import is_imported, recorded_path
from gs3d_pipeline.steps.base import StepDef

FRAMES_FIELDS = ["group", "cam", "file", "keep", "reason", "flags", "lap_var", "lap_rel", "mean", "sat_ratio",
                 "blurry", "saturated", "dark", "note"]
MEASURE_WORKERS = 8                    # 同原版（固定 8）


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.preprocess
    log = ctx.log
    up = ctx.upstream("ingest")
    ingest_stats = read_json(up / "stats.json")
    raw_dir = recorded_path(ctx.paths, up, ingest_stats["raw_dir"])
    allow_link = not is_imported(up)       # 上游是原資料夾的 run 時不建立指向原資料夾的硬連結（data_contracts 第 8 節）
    manifest = load_csv(up / "manifest.csv")
    cam_ids = [int(c) for c in ingest_stats["cameras"]]
    log.info(f"影像來源：{ctx.paths.rel(raw_dir)}（{ingest_stats['n_groups']} 組、相機 {cam_ids}）")

    thumb_w = P.thumb_width
    abs_min = P.blur_abs_min
    rel_ratio = P.blur_rel_ratio
    group_bad = P.group_reject_bad
    dedupe = P.dedupe_min_diff
    sat_max = P.saturated_max_ratio
    dark_min = P.dark_mean_min
    reject_flagged = P.reject_flagged

    # 依組整理 manifest（ingest 已確認的檔案狀態）
    groups: dict[str, dict[str, Any]] = {}
    for m in manifest:
        entry = groups.setdefault(m["group"], {"group": m["group"], "status": m["group_status"], "frames": {}})
        entry["frames"][int(m["cam"])] = m
    names = sorted(groups)

    # ---- 1. 逐張量測 ----
    rows: dict[tuple[str, int], dict[str, Any]] = {}
    with ctx.stage("量測清晰度與曝光"):
        jobs = [(g, c) for g in names for c in cam_ids
                if c in groups[g]["frames"] and groups[g]["frames"][c]["status"] == "ok"]
        with ThreadPoolExecutor(max_workers=MEASURE_WORKERS) as ex:  # [引用] Python concurrent.futures
            results = ex.map(lambda gc: measure_image(raw_dir / groups[gc[0]]["frames"][gc[1]]["file"], thumb_w), jobs)
            for (g, c), r in zip(jobs, results, strict=True):
                rows[(g, c)] = r

    # 各相機清晰度中位數（只用 ingest 判定正常的影像）
    med: dict[int, float] = {}
    for c in cam_ids:
        vals = [r["lap_var"] for (_g, cc), r in rows.items() if cc == c and "lap_var" in r]
        med[c] = float(np.median(vals)) if vals else float("nan")
        log.info(f"cam{c} 清晰度中位數 {med[c]:.1f}（模糊門檻 {max(abs_min, med[c] * rel_ratio):.1f}）")

    # ---- 2. 逐組判定 ----
    frames_out: list[dict[str, Any]] = []
    groups_out: list[dict[str, Any]] = []
    sheet_items: list[dict[str, Any]] = []
    last_kept: str | None = None
    for g in names:
        info = groups[g]
        reasons: list[str] = []
        n_blur = 0
        if info["status"] == "bad":
            reasons.append("S6 判定檔案有問題")
        elif info["status"] == "retake" and reject_flagged:
            reasons.append("Pi 標記待重拍")
        per_cam: dict[int, dict[str, Any]] = {}
        for c in cam_ids:
            r = rows.get((g, c), {})
            f: dict[str, Any] = {"group": g, "cam": c, "file": info["frames"].get(c, {}).get("file", ""),
                                 "lap_var": r.get("lap_var"), "lap_rel": None, "mean": r.get("mean"),
                                 "sat_ratio": r.get("sat_ratio"), "blurry": False, "saturated": False, "dark": False}
            if "error" in r or not r:
                f["note"] = r.get("error", "S6 判定有問題，未量測")
            else:
                f["lap_rel"] = r["lap_var"] / med[c] if med[c] > 0 else None
                f["blurry"] = r["lap_var"] < abs_min or r["lap_var"] < med[c] * rel_ratio
                f["saturated"] = r["sat_ratio"] > sat_max
                f["dark"] = r["mean"] < dark_min
                n_blur += f["blurry"]
            per_cam[c] = f
        if n_blur >= group_bad:
            reasons.append(f"模糊 {n_blur} 張")

        # 去重複：與上一個保留組比較
        diff = None
        if not reasons and last_kept is not None and dedupe > 0:
            prev = last_kept
            ds = [np.abs(rows[(g, c)]["thumb"].astype(np.float32) - rows[(prev, c)]["thumb"].astype(np.float32)).mean()
                  for c in cam_ids if "thumb" in rows.get((g, c), {}) and "thumb" in rows.get((prev, c), {})]
            diff = float(np.mean(ds)) if ds else None
            if diff is not None and diff < dedupe:
                reasons.append(f"與 {last_kept} 幾乎相同（差異 {diff:.2f}）")
        keep = not reasons
        if keep:
            last_kept = g
        for c, f in per_cam.items():
            codes = "".join(k for k, flag in (("B", f["blurry"]), ("S", f["saturated"]), ("D", f["dark"])) if flag)
            f.update(keep=keep, reason="；".join(reasons), flags=codes)
            frames_out.append(f)
            r = rows.get((g, c), {})
            if "thumb" in r and (not keep or codes):
                sheet_items.append({"group": g, "cam": c, "keep": keep, "thumb": r["thumb"],
                                    "codes": codes or ("X" if not keep else "")})
        groups_out.append({"group": g, "keep": keep, "reason": "；".join(reasons), "s6_status": info["status"],
                           "n_blurry": n_blur, "diff_prev_kept": None if diff is None else round(diff, 2)})

    # ---- 3. 輸出保留的影像（硬連結）----
    kept = [x["group"] for x in groups_out if x["keep"]]
    with ctx.stage("輸出 images/cam{i}/"):
        for g in kept:
            for c in cam_ids:
                link_or_copy(raw_dir / groups[g]["frames"][c]["file"], ctx.run_dir / "images" / f"cam{c}" / f"{g}.jpg",
                             allow_link=allow_link)
    save_csv(ctx.run_dir / "frames.csv", frames_out, FRAMES_FIELDS)
    save_csv(ctx.run_dir / "groups.csv", groups_out)
    sheets: list[Path] = []
    for page, img in enumerate(draw_rejected_sheets(sheet_items), 1):
        p = ctx.run_dir / f"rejected_p{page:02d}.jpg"
        imwrite(p, img)
        sheets.append(p)

    # ---- 4. 門檻 ----
    n = len(groups_out)
    keep_ratio = len(kept) / n if n else 0.0
    rej = {k: sum(1 for x in groups_out if k in x["reason"]) for k in ("S6", "待重拍", "模糊", "幾乎相同")}
    n_sat = sum(f["saturated"] for f in frames_out)
    n_dark = sum(f["dark"] for f in frames_out)
    ctx.check("保留比例", keep_ratio >= P.min_keep_ratio,
              f"{len(kept)}/{n} 組 = {keep_ratio:.1%}（剔除：S6 有問題 {rej['S6']}、待重拍 {rej['待重拍']}、"
              f"模糊 {rej['模糊']}、重複 {rej['幾乎相同']}）")
    ctx.check(f"過曝（≥250 的像素 > {sat_max:.0%}）的影像", n_sat == 0, f"{n_sat} 張（只標記）", warn_only=True)
    ctx.check(f"過暗（平均亮度 < {dark_min:g}）的影像", n_dark == 0, f"{n_dark} 張（只標記）", warn_only=True)

    lap = {f"cam{c}": {"median": med[c],
                       "min": min((f["lap_var"] for f in frames_out if f["cam"] == c and f["lap_var"] is not None),
                                  default=None),
                       "min_rel": min((f["lap_rel"] for f in frames_out if f["cam"] == c and f["lap_rel"] is not None),
                                      default=None)} for c in cam_ids}
    diffs = [x["diff_prev_kept"] for x in groups_out if x["diff_prev_kept"] is not None]
    stats: dict[str, Any] = {
        # raw_dir：沿用 ingest 記錄的值（相對於工作區）；上游是匯入的 run 時記錄絕對路徑，避免基準不同
        "input_run": up.name, "raw_dir": raw_dir.as_posix() if not allow_link else ingest_stats["raw_dir"],
        "cameras": cam_ids,
        "image_size": ingest_stats.get("image_size"), "profile": ingest_stats.get("profile"),
        "n_groups": n, "n_kept": len(kept), "keep_ratio": keep_ratio, "rejected": rej,
        "kept_groups": kept, "n_images_kept": len(kept) * len(cam_ids),
        "sharpness": lap, "diff_prev_kept_min": min(diffs) if diffs else None,
        "n_saturated": n_sat, "n_dark": n_dark,
        "sat_ratio_max": max((f["sat_ratio"] for f in frames_out if f["sat_ratio"] is not None), default=None),
        "images_dir": "images", "sheets": [p.name for p in sheets]}
    log.info(f"保留 {len(kept)}/{n} 組（{len(kept) * len(cam_ids)} 張）→ {ctx.paths.rel(ctx.run_dir / 'images')}"
             + ("（上游是匯入的 run：影像以複製方式輸出）" if not allow_link else ""))
    if sheets:
        log.info(f"剔除 / 標記的影像：{', '.join(p.name for p in sheets)}")
    return stats


STEP = StepDef("preprocess", run, description="模糊、重複、曝光檢查（原 S7）")
