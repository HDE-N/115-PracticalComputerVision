"""preprocess：模糊、重複、曝光檢查，挑出給 sfm 的影像（說明：docs/steps/preprocess.md）。

    gs3d run preprocess --scene box_001 [--input-run <ingest 的 run>]

依 ingest stats.json 的 mode 分成兩種：
- 照片模式（mode 沒有或為 scene，本檔）：以組為單位判定，規則如下（params.preprocess）。
  1. ingest 判定有問題的組一律剔除；Pi 標記「待重拍」的組在 reject_flagged = true 時剔除。
  2. 模糊：縮圖的 Laplacian 變異數 < blur_abs_min，或 < 該相機中位數 × blur_rel_ratio。
  3. 同一組中模糊影像數 ≥ group_reject_bad 時整組剔除。
  4. 重複：與「上一個保留組」各相機縮圖的平均灰階絕對差 < dedupe_min_diff 時剔除。
  5. 曝光：過曝比例 > saturated_max_ratio、平均亮度 < dark_mean_min 只標記、不剔除。
- 錄影模式（mode: video，M6a）：從錄影挑清晰的影格，見 steps/preprocess_video.py。

兩種模式都輸出影像清單 images.csv（core/image_table.py，M6a）：下游依清單辨認影像，不從檔名推斷。

程式來源：
  ① NumPy（中位數、平均絕對差）；Python concurrent.futures.ThreadPoolExecutor（平行量測）
  ② 移植自原資料夾 S7/preprocess.py 的 main()（2026-12-12，判定、門檻、CSV 欄位與 stats 鍵不變）；
     core/capture.py（measure_image）、core/plots.py（draw_rejected_sheets）、core/images.py（imwrite）、
     core/image_table.py（images.csv）、runtime（StepContext、load_csv、save_csv、link_or_copy、recorded_path）
  ③ 自行撰寫（原資料夾撰寫）：以組為單位的判定流程、去重複、曝光旗標、輸出結構；
     M6a（2026-12-13）：拆成小函式（行為不變）、輸出 images.csv、依 mode 分到錄影模式；
     M6d（2026-12-15）：多個 --input-run（多段錄影）交給 preprocess_video.run_video_sessions 合併
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig, PreprocessParams
from gs3d_pipeline.core.capture import measure_image
from gs3d_pipeline.core.image_table import IMAGE_TABLE, ImageRow, save_table
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.plots import draw_rejected_sheets
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import link_or_copy, load_csv, read_json, save_csv
from gs3d_pipeline.runtime.run import is_imported, recorded_path
from gs3d_pipeline.steps.base import StepDef
from gs3d_pipeline.steps.preprocess_video import VideoSource, run_video, run_video_sessions

FRAMES_FIELDS = ["group", "cam", "file", "keep", "reason", "flags", "lap_var", "lap_rel", "mean", "sat_ratio",
                 "blurry", "saturated", "dark", "note"]
MEASURE_WORKERS = 8                    # 同原版（固定 8）

Rows = dict[tuple[str, int], dict[str, Any]]


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    ups = ctx.upstreams()                  # --input-run 多個（M6d：合併多段錄影）時每個 ingest run 一個
    if len(ups) > 1:
        sources = []
        for u in ups:
            st = read_json(u / "stats.json")
            if st.get("mode") != "video":
                raise InputError(f"照片模式的 ingest run 不能合併（{u.name}）；多個 --input-run 只用於錄影")
            sources.append(VideoSource(u, st, recorded_path(ctx.paths, u, st["raw_dir"]), not is_imported(u),
                                       name=str(st.get("session") or u.name)))
        return run_video_sessions(ctx, cfg, sources)
    up = ups[0]
    ingest_stats = read_json(up / "stats.json")
    raw_dir = recorded_path(ctx.paths, up, ingest_stats["raw_dir"])
    allow_link = not is_imported(up)       # 上游是原資料夾的 run 時不建立指向原資料夾的硬連結（data_contracts 第 8 節）
    if ingest_stats.get("mode") == "video":
        return run_video(ctx, cfg, up, ingest_stats, raw_dir, allow_link)
    return run_photo(ctx, cfg.params.preprocess, up, ingest_stats, raw_dir, allow_link)


# ================================================================ 照片模式
def group_manifest(manifest: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """依組整理 ingest 的 manifest.csv：{組名: {group, status, frames: {相機: 列}}}。"""
    groups: dict[str, dict[str, Any]] = {}
    for m in manifest:
        entry = groups.setdefault(m["group"], {"group": m["group"], "status": m["group_status"], "frames": {}})
        entry["frames"][int(m["cam"])] = m
    return groups


def measure_groups(raw_dir: Path, groups: Mapping[str, Mapping[str, Any]], names: Sequence[str],
                   cam_ids: Sequence[int], thumb_w: int) -> Rows:
    """逐張量測 ingest 判定正常的影像（清晰度、曝光、縮圖）。"""
    jobs = [(g, c) for g in names for c in cam_ids
            if c in groups[g]["frames"] and groups[g]["frames"][c]["status"] == "ok"]
    rows: Rows = {}
    with ThreadPoolExecutor(max_workers=MEASURE_WORKERS) as ex:  # [引用] Python concurrent.futures
        results = ex.map(lambda gc: measure_image(raw_dir / groups[gc[0]]["frames"][gc[1]]["file"], thumb_w), jobs)
        for (g, c), r in zip(jobs, results, strict=True):
            rows[(g, c)] = r
    return rows


def camera_medians(rows: Rows, cam_ids: Sequence[int]) -> dict[int, float]:
    """各相機清晰度中位數（只用 ingest 判定正常的影像）。"""
    med: dict[int, float] = {}
    for c in cam_ids:
        vals = [r["lap_var"] for (_g, cc), r in rows.items() if cc == c and "lap_var" in r]
        med[c] = float(np.median(vals)) if vals else float("nan")
    return med


def judge_groups(P: PreprocessParams, groups: Mapping[str, Mapping[str, Any]], names: Sequence[str],
                 cam_ids: Sequence[int], rows: Rows, med: Mapping[int, float],
                 ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """逐組判定（檔案狀態、待重拍、模糊、與上一個保留組重複）→ frames、groups、剔除 / 標記的縮圖。"""
    abs_min, rel_ratio, group_bad, dedupe = P.blur_abs_min, P.blur_rel_ratio, P.group_reject_bad, P.dedupe_min_diff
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
        elif info["status"] == "retake" and P.reject_flagged:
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
                f["saturated"] = r["sat_ratio"] > P.saturated_max_ratio
                f["dark"] = r["mean"] < P.dark_mean_min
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
    return frames_out, groups_out, sheet_items


def photo_image_table(groups: Mapping[str, Mapping[str, Any]], kept: Sequence[str],
                      cam_ids: Sequence[int]) -> list[ImageRow]:
    """照片模式的影像清單：t_s = manifest 的 t_wall − 全部影像中最早的 t_wall（沒有 t_wall 時空白）。"""
    def t_wall(m: Mapping[str, Any]) -> float | None:
        v = m.get("t_wall")
        try:
            return float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None

    walls = [t for g in groups.values() for m in g["frames"].values() if (t := t_wall(m)) is not None]
    t0 = min(walls) if walls else None
    rows: list[ImageRow] = []
    for g in kept:
        for c in cam_ids:
            t = t_wall(groups[g]["frames"].get(c, {}))
            rows.append(ImageRow(file=f"cam{c}/{g}.jpg", cam=c, group=g,
                                 t_s=None if t is None or t0 is None else t - t0))
    return rows


def run_photo(ctx: StepContext, P: PreprocessParams, up: Path, ingest_stats: Mapping[str, Any], raw_dir: Path,
              allow_link: bool) -> dict[str, Any]:
    log = ctx.log
    manifest = load_csv(up / "manifest.csv")
    cam_ids = [int(c) for c in ingest_stats["cameras"]]
    log.info(f"影像來源：{ctx.paths.rel(raw_dir)}（{ingest_stats['n_groups']} 組、相機 {cam_ids}）")
    groups = group_manifest(manifest)
    names = sorted(groups)

    # ---- 1. 逐張量測 ----
    with ctx.stage("量測清晰度與曝光"):
        rows = measure_groups(raw_dir, groups, names, cam_ids, P.thumb_width)
    med = camera_medians(rows, cam_ids)
    for c in cam_ids:
        log.info(f"cam{c} 清晰度中位數 {med[c]:.1f}（模糊門檻 {max(P.blur_abs_min, med[c] * P.blur_rel_ratio):.1f}）")

    # ---- 2. 逐組判定 ----
    frames_out, groups_out, sheet_items = judge_groups(P, groups, names, cam_ids, rows, med)

    # ---- 3. 輸出保留的影像（硬連結）與影像清單 ----
    kept = [x["group"] for x in groups_out if x["keep"]]
    with ctx.stage("輸出 images/cam{i}/"):
        for g in kept:
            for c in cam_ids:
                link_or_copy(raw_dir / groups[g]["frames"][c]["file"], ctx.run_dir / "images" / f"cam{c}" / f"{g}.jpg",
                             allow_link=allow_link)
    save_table(ctx.run_dir / IMAGE_TABLE, photo_image_table(groups, kept, cam_ids))
    save_csv(ctx.run_dir / "frames.csv", frames_out, FRAMES_FIELDS)
    save_csv(ctx.run_dir / "groups.csv", groups_out)
    sheets: list[Path] = []
    for page, img in enumerate(draw_rejected_sheets(sheet_items), 1):
        p = ctx.run_dir / f"rejected_p{page:02d}.jpg"
        imwrite(p, img)
        sheets.append(p)

    # ---- 4. 門檻與 stats ----
    stats = photo_checks_and_stats(ctx, P, up, ingest_stats, raw_dir, allow_link, cam_ids, med, frames_out,
                                   groups_out, kept, sheets)
    n, out_dir = len(groups_out), ctx.paths.rel(ctx.run_dir / "images")
    log.info(f"保留 {len(kept)}/{n} 組（{len(kept) * len(cam_ids)} 張）→ {out_dir}"
             + ("（上游是匯入的 run：影像以複製方式輸出）" if not allow_link else ""))
    if sheets:
        log.info(f"剔除 / 標記的影像：{', '.join(p.name for p in sheets)}")
    return stats


def photo_checks_and_stats(ctx: StepContext, P: PreprocessParams, up: Path, ingest_stats: Mapping[str, Any],
                           raw_dir: Path, allow_link: bool, cam_ids: Sequence[int], med: Mapping[int, float],
                           frames_out: Sequence[Mapping[str, Any]], groups_out: Sequence[Mapping[str, Any]],
                           kept: Sequence[str], sheets: Sequence[Path]) -> dict[str, Any]:
    """照片模式的門檻與 stats.json（鍵與原版相同）。"""
    sat_max, dark_min = P.saturated_max_ratio, P.dark_mean_min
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
    return {
        # raw_dir：沿用 ingest 記錄的值（相對於工作區）；上游是匯入的 run 時記錄絕對路徑，避免基準不同
        "input_run": up.name, "raw_dir": raw_dir.as_posix() if not allow_link else ingest_stats["raw_dir"],
        "cameras": list(cam_ids),
        "image_size": ingest_stats.get("image_size"), "profile": ingest_stats.get("profile"),
        "n_groups": n, "n_kept": len(kept), "keep_ratio": keep_ratio, "rejected": rej,
        "kept_groups": list(kept), "n_images_kept": len(kept) * len(cam_ids),
        "sharpness": lap, "diff_prev_kept_min": min(diffs) if diffs else None,
        "n_saturated": n_sat, "n_dark": n_dark,
        "sat_ratio_max": max((f["sat_ratio"] for f in frames_out if f["sat_ratio"] is not None), default=None),
        "images_dir": "images", "sheets": [p.name for p in sheets]}


STEP = StepDef("preprocess", run, description="模糊、重複、曝光檢查；錄影模式挑清晰的影格（原 S7）")
