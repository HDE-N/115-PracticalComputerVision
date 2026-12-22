"""ingest：把 Pi 下載的拍攝 session 匯入工作區，逐張檢查影像，產生 manifest.csv（說明：docs/steps/ingest.md）。

    gs3d run ingest --scene box_001 --source <session 資料夾> [--set params.ingest.link_mode=copy]

原始資料只增不刪：已匯入的檔案不覆寫；同名但內容不同視為衝突，整批停止、不做任何變更；
session 層級的 json（接續拍攝時 Pi 會改寫）的舊版移到 _history/。

依 session.json 的 mode 分成兩種：
- scene（拍照，本檔）：group_xxxxx/{cam0.jpg, cam1.jpg, group.json}，逐組整理。
  - B0397 四鏡頭相機（session.json 的 format_version: 2，M9a）：group_xxxxx/{quad.jpg, group.json}，
    cam0–cam3 是 quad.jpg 中 cameras[].rect 的那一格（docs/steps/ingest.md 第 1 節「B0397」）。
- video（錄影，M6a）：seg_NNNN/{cam<i>.mjpeg, cam<i>.csv, segment.json, SHA256SUMS}，見 steps/ingest_video.py。

程式來源：
  ① Python 標準函式庫 concurrent.futures.ThreadPoolExecutor（平行檢查）；NumPy
  ② 移植自原資料夾 S6/ingest.py 的 main()（2026-12-12，檢查、門檻、CSV 欄位與 stats 鍵不變）；
     core/capture.py（檔案檢查）、core/plots.py（縮圖總覽）、core/images.py（imwrite）、
     core/quad.py（B0397 的版面與縮圖轉正）、core/rig.py（select_rig_profile：B0397 的標定判斷同 sfm）、
     steps/_import.py（來源、匯入規劃與執行、標定設定檔）、runtime（StepContext、save_csv、read_json）
  ③ 自行撰寫（原資料夾撰寫）：session / group 結構檢查、與標定的比對、時間差與旗標統計；
     M6a（2026-12-13）：拆成小函式（行為不變）、依 mode 分到錄影模式；
     M6e（2026-12-16）：有影像組、影像檔案完整、SHA-256、SHA256SUMS 四項標為必要條件（required）；
     M9a（2026-12-18）：B0397 的照片 session（collect_quad_groups、4 格位置的檢查；USB 的輸出與檢查不變）
     M9b（2026-12-18）：B0397 的標定比對多比相機型號與 4 格位置（quad.tiles，也記在 stats 的 quad.tiles）
     M9c（2026-12-19）：B0397 的錄影（format_version: 2 + mode: video）交給 steps/ingest_video.py
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig, IngestParams
from gs3d_pipeline.core.capture import JPEG_SUFFIXES, SUMS_NAME, analyze_image, list_files, read_sums, sha256_file
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.plots import draw_contact_sheets
from gs3d_pipeline.core.quad import (
    MODEL,
    QUAD_FILE,
    QUAD_FORMAT,
    QuadLayout,
    format_rect,
    is_quad_session,
    layout_problems,
    parse_layout,
    quad_tiles,
    tile_thumbs,
)
from gs3d_pipeline.core.rig import select_rig_profile
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import read_json, save_csv
from gs3d_pipeline.steps._import import (
    calib_checks,
    calib_profile,
    calib_time_check,
    cam_calib,
    do_import,
    load_session,
    plan_import,
    resolve_source,
)
from gs3d_pipeline.steps.base import StepDef
from gs3d_pipeline.steps.ingest_video import run_video

__all__ = ["MANIFEST_FIELDS", "QUAD_MANIFEST_FIELDS", "STEP", "resolve_source"]

MANIFEST_FIELDS = ["group", "cam", "file", "status", "reason", "bytes", "bytes_expected", "pad_bytes", "sha256",
                   "jpeg_ok", "width", "height", "raw_mjpeg", "t_wall", "skew_ms", "retake", "throttled",
                   "group_status", "focus_readback", "focus_calib"]
QUAD_MANIFEST_FIELDS = [*MANIFEST_FIELDS, "crop"]   # B0397（M9a）：最後多一欄 crop（x,y,寬,高）

Info = dict[str, dict[str, Any]]


def add_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--source", help="（ingest）從 Pi 下載的 session 資料夾，例：data/box_001/20261202_175718")


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    src, session, session_name = load_session(ctx, args)
    fv = session.get("format_version")
    if fv is not None and fv != QUAD_FORMAT:
        raise InputError(f"session.json 的 format_version {fv!r}（mode {session.get('mode')!r}）目前不支援："
                         f"USB 相機沒有這個欄位；B0397 = {QUAD_FORMAT}（照片 M9a、錄影 M9c）")
    if session.get("mode") == "video":
        return run_video(ctx, cfg, src, session, session_name)
    return run_photo(ctx, cfg, src, session, session_name)


# ================================================================ 照片模式
def analyze_files(ctx: StepContext, P: IngestParams, src: Path, files: Sequence[Path],
                  thumb_w: int | None = None) -> Info:
    """逐檔檢查：JPEG 做 SHA-256、結構、（選用）解碼與縮圖；其他檔只算 SHA-256。

    thumb_w：縮圖寬度（省略時 = contact_thumb_width；B0397 是 4 合 1，用 2 倍讓每格有這個寬度）。
    """
    decode = P.decode_check
    if thumb_w is None:
        thumb_w = P.contact_thumb_width if P.contact_sheet else 0
    info: Info = {}
    with ctx.stage("檢查影像（SHA-256、JPEG 結構、解碼）"):
        jpgs = [r for r in files if r.suffix.lower() in JPEG_SUFFIXES]
        jpg_set = set(jpgs)
        others = [r for r in files if r not in jpg_set]
        with ThreadPoolExecutor(max_workers=max(1, P.workers)) as ex:  # [引用] Python concurrent.futures
            for r, res in zip(jpgs, ex.map(lambda r: analyze_image(src / r, decode, thumb_w), jpgs), strict=True):
                info[r.as_posix()] = res
            for r, h in zip(others, ex.map(lambda r: sha256_file(src / r), others), strict=True):
                info[r.as_posix()] = {"bytes": (src / r).stat().st_size, "sha256": h}
    return info


def compare_sums(ctx: StepContext, src: Path, info: Mapping[str, Mapping[str, Any]]) -> dict[str, Any] | None:
    """選用：Pi 端產生的 SHA256SUMS（傳輸前後端到端比對）。"""
    if not (src / SUMS_NAME).exists():
        return None
    sums = read_sums(src / SUMS_NAME)
    mism = [n for n, h in sums.items() if n in info and info[n]["sha256"] != h]
    missing = [n for n in sums if n not in info]
    ctx.log.info(f"{SUMS_NAME}：列出 {len(sums)} 個檔案，不符 {len(mism)}、缺少 {len(missing)}")
    return {"listed": len(sums), "mismatch": mism, "missing": missing,
            "not_listed": [k for k in info if k not in sums and k != SUMS_NAME]}


def group_dirs_of(files: Sequence[Path]) -> list[str]:
    return sorted({r.parts[0] for r in files if len(r.parts) == 2 and r.parts[0].startswith("group_")})


def check_extra(ctx: StepContext, P: IngestParams, raw_dir: Path, info: Info,
                thumb_w: int | None = None) -> list[Path]:
    """raw 中有、來源沒有的檔案（例如之前匯入過、後來來源被清掉的組）：保留不刪，一併檢查（加進 info）。"""
    extra = [r for r in list_files(raw_dir) if r.as_posix() not in info]
    if extra:
        decode = P.decode_check
        if thumb_w is None:
            thumb_w = P.contact_thumb_width if P.contact_sheet else 0
        ctx.warn(f"{ctx.paths.rel(raw_dir)} 有 {len(extra)} 個來源沒有的檔案（保留，一併檢查）")
        for r in extra:
            if r.suffix.lower() in JPEG_SUFFIXES:
                info[r.as_posix()] = analyze_image(raw_dir / r, decode, thumb_w)
            else:
                info[r.as_posix()] = {"bytes": (raw_dir / r).stat().st_size, "sha256": sha256_file(raw_dir / r)}
    return extra


def collect_groups(P: IngestParams, raw_dir: Path, group_dirs: Sequence[str], cam_ids: Sequence[int],
                   want_wh: tuple[Any, Any], info: Mapping[str, Mapping[str, Any]],
                   prof: Mapping[str, Any] | None) -> dict[str, Any]:
    """逐組整理：manifest 每張一列、groups 每組一列、縮圖、對焦 / 解析度不符、完全相同的影像。"""
    decode = P.decode_check
    max_skew = P.max_skew_ms
    manifest: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []
    thumbs: dict[tuple[str, int], np.ndarray] = {}
    focus_mismatch: list[str] = []
    size_mismatch: list[str] = []
    sha_seen: dict[str, str] = {}
    duplicates: list[tuple[str, str]] = []
    for gname in group_dirs:
        gj_path = raw_dir / gname / "group.json"
        gj = read_json(gj_path) if gj_path.exists() else None
        reasons: list[str] = []
        if gj is None:
            reasons.append("缺少 group.json")
        frames = {int(f["cam"]): f for f in (gj or {}).get("frames", [])}
        focus_rb = (gj or {}).get("focus_readback", {}) or {}
        n_ok = 0
        files_present = gj is not None
        for cid in cam_ids:
            fname = frames.get(cid, {}).get("file", f"cam{cid}.jpg")
            key = f"{gname}/{fname}"
            row: dict[str, Any] = {"group": gname, "cam": cid, "file": key, "status": "ok", "reason": ""}
            fi = info.get(key)
            if fi is None:
                row.update(status="missing", reason="檔案不存在")
                reasons.append(f"cam{cid} 缺少影像")
                files_present = False
            else:
                exp = frames.get(cid, {}).get("bytes")
                row.update(bytes=fi["bytes"], bytes_expected=exp, sha256=fi["sha256"], jpeg_ok=fi.get("jpeg_ok"),
                           pad_bytes=fi.get("pad_bytes"), width=fi.get("width"), height=fi.get("height"),
                           raw_mjpeg=frames.get(cid, {}).get("raw_mjpeg"), t_wall=frames.get(cid, {}).get("t_wall"))
                bad: list[str] = []
                if exp is not None and exp != fi["bytes"]:
                    bad.append(f"大小 {fi['bytes']} ≠ group.json 記錄 {exp}（傳輸不完整？）")
                if not fi.get("jpeg_ok", True):
                    bad.append(fi.get("jpeg_reason", "JPEG 損壞"))
                if decode and fi.get("width") and (fi["width"], fi["height"]) != tuple(want_wh):
                    bad.append(f"解析度 {fi['width']}x{fi['height']} ≠ session {want_wh[0]}x{want_wh[1]}")
                    size_mismatch.append(key)
                if bad:
                    row.update(status="bad", reason="；".join(bad))
                    reasons.append(f"cam{cid}：" + "；".join(bad))
                else:
                    n_ok += 1
                if fi["sha256"] in sha_seen:
                    duplicates.append((key, sha_seen[fi["sha256"]]))
                    row["reason"] = ((row["reason"] + "；" if row["reason"] else "")
                                     + f"與 {sha_seen[fi['sha256']]} 完全相同")
                sha_seen.setdefault(fi["sha256"], key)
                if fi.get("thumb") is not None:
                    thumbs[(gname, cid)] = fi["thumb"]
            # 對焦讀回 vs 標定值
            rb = focus_rb.get(f"cam{cid}")
            calib_f = cam_calib(prof, cid).get("focus_absolute") if prof else None
            row.update(focus_readback=rb, focus_calib=calib_f)
            if prof and calib_f is not None and rb != calib_f:
                focus_mismatch.append(key)
                reasons.append(f"cam{cid} 對焦讀回 {rb} ≠ 標定 {calib_f}")
            manifest.append(row)

        retake = bool((gj or {}).get("retake"))
        throttled = int((gj or {}).get("throttled") or 0)
        skew = (gj or {}).get("skew_ms")
        complete = n_ok == len(cam_ids) and gj is not None
        status = "bad" if not complete else ("retake" if retake else "ok")
        for row in manifest[-len(cam_ids):]:
            row.update(skew_ms=skew, retake=retake, throttled=throttled, group_status=status)
        groups.append({"group": gname, "time": (gj or {}).get("time"), "n_images_ok": n_ok, "skew_ms": skew,
                       "skew_ok": skew is not None and skew <= max_skew, "retake": retake,
                       "retake_reasons": "；".join((gj or {}).get("retake_reasons", [])),
                       "throttled": hex(throttled), "temp_c": (gj or {}).get("temp_c"),
                       "files_present": files_present, "status": status, "reasons": "；".join(reasons)})
    return {"manifest": manifest, "groups": groups, "thumbs": thumbs, "focus_mismatch": focus_mismatch,
            "size_mismatch": size_mismatch, "duplicates": duplicates}


def _colour_gains(v: Any) -> str | None:
    """Pi 讀回的 ColourGains（[紅, 藍]）→ groups.csv 的文字（空白分隔）。"""
    if isinstance(v, (list, tuple)):
        return " ".join(f"{float(x):.4g}" for x in v)
    return None if v is None else str(v)


def collect_quad_groups(P: IngestParams, raw_dir: Path, group_dirs: Sequence[str], layout: QuadLayout,
                        info: Mapping[str, Mapping[str, Any]], thumb_w: int) -> dict[str, Any]:
    """B0397（M9a）的逐組整理：每組檢查 quad.jpg 一次，manifest 每格一列（同一個檔案、crop 不同）。

    - 檔案的問題（缺少、大小、JPEG 結構、解碼、解析度 = quad.size）4 格相同。
    - 完全相同的影像以 quad.jpg 計；縮圖總覽的 4 格依 display_rotation 轉正（thumb_w 見方）。
    - groups 沒有 skew_ms、skew_ok；多 Pi 讀回的 exposure_us、analogue_gain、colour_gains（只記錄）。
    """
    decode = P.decode_check
    cams = layout.cams
    W, H = layout.size
    manifest: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []
    thumbs: dict[tuple[str, int], np.ndarray] = {}
    size_mismatch: list[str] = []
    sha_seen: dict[str, str] = {}
    duplicates: list[tuple[str, str]] = []
    for gname in group_dirs:
        gj_path = raw_dir / gname / "group.json"
        gj = read_json(gj_path) if gj_path.exists() else None
        reasons: list[str] = []
        if gj is None:
            reasons.append("缺少 group.json")
        frame: dict[str, Any] = next((f for f in (gj or {}).get("frames", []) if f.get("cam") == "quad"), {})
        key = f"{gname}/{frame.get('file', QUAD_FILE)}"
        base: dict[str, Any] = {"file": key, "status": "ok", "reason": ""}
        fi = info.get(key)
        ok = False
        files_present = gj is not None
        if fi is None:
            base.update(status="missing", reason="檔案不存在")
            reasons.append(f"缺少 {QUAD_FILE}")
            files_present = False
        else:
            exp = frame.get("bytes")
            base.update(bytes=fi["bytes"], bytes_expected=exp, sha256=fi["sha256"], jpeg_ok=fi.get("jpeg_ok"),
                        pad_bytes=fi.get("pad_bytes"), width=fi.get("width"), height=fi.get("height"),
                        raw_mjpeg=frame.get("raw_mjpeg"), t_wall=frame.get("t_wall"))
            bad: list[str] = []
            if exp is not None and exp != fi["bytes"]:
                bad.append(f"大小 {fi['bytes']} ≠ group.json 記錄 {exp}（傳輸不完整？）")
            if not fi.get("jpeg_ok", True):
                bad.append(fi.get("jpeg_reason", "JPEG 損壞"))
            if decode and fi.get("width") and (fi["width"], fi["height"]) != (W, H):
                bad.append(f"解析度 {fi['width']}x{fi['height']} ≠ session quad.size {W}x{H}")
                size_mismatch.append(key)
            if bad:
                base.update(status="bad", reason="；".join(bad))
                reasons.append(f"{QUAD_FILE}：" + "；".join(bad))
            else:
                ok = True
            if fi["sha256"] in sha_seen:
                duplicates.append((key, sha_seen[fi["sha256"]]))
                base["reason"] = ((base["reason"] + "；" if base["reason"] else "")
                                  + f"與 {sha_seen[fi['sha256']]} 完全相同")
            sha_seen.setdefault(fi["sha256"], key)
            if fi.get("thumb") is not None and thumb_w:
                for c, t in tile_thumbs(fi["thumb"], layout, thumb_w).items():
                    thumbs[(gname, c)] = t

        retake = bool((gj or {}).get("retake"))
        throttled = int((gj or {}).get("throttled") or 0)
        complete = ok and gj is not None
        status = "bad" if not complete else ("retake" if retake else "ok")
        for c in cams:
            manifest.append({"group": gname, "cam": c, **base, "retake": retake, "throttled": throttled,
                             "group_status": status, "crop": format_rect(layout.rects[c])})
        rb = (gj or {}).get("controls_readback") or {}
        groups.append({"group": gname, "time": (gj or {}).get("time"), "n_images_ok": len(cams) if ok else 0,
                       "retake": retake, "retake_reasons": "；".join((gj or {}).get("retake_reasons", [])),
                       "throttled": hex(throttled), "temp_c": (gj or {}).get("temp_c"),
                       "files_present": files_present, "status": status, "reasons": "；".join(reasons),
                       "exposure_us": rb.get("ExposureTime"), "analogue_gain": rb.get("AnalogueGain"),
                       "colour_gains": _colour_gains(rb.get("ColourGains"))})
    return {"manifest": manifest, "groups": groups, "thumbs": thumbs, "focus_mismatch": [],
            "size_mismatch": size_mismatch, "duplicates": duplicates}


def run_photo(ctx: StepContext, cfg: Gs3dConfig, src: Path, session: Mapping[str, Any],
              session_name: str) -> dict[str, Any]:
    P = cfg.params.ingest
    assert cfg.scene is not None
    scene = ctx.scene
    log = ctx.log
    layout: QuadLayout | None = None
    if is_quad_session(session):                     # B0397（M9a）
        try:
            layout = parse_layout(session)
        except ValueError as e:
            raise InputError(str(e)) from e
        cam_ids = layout.cams
        want_wh: tuple[Any, Any] = layout.tile      # 每台相機（每格）的解析度
    else:
        cam_ids = [int(c["id"]) for c in session.get("cameras", [])]
        stream = session.get("stream", {})
        want_wh = (stream.get("width"), stream.get("height"))
    profile = session.get("profile")
    log.info(f"來源：{src}（場景 {scene}、session {session_name}、設定檔 {profile}、相機 {cam_ids}、"
             f"{want_wh[0]}x{want_wh[1]}"
             + (f"；{MODEL} 4 合 1 {layout.size[0]}x{layout.size[1]}" if layout else "") + "）")

    raw_dir = ctx.paths.in_workspace(P.raw_root) / scene / session_name
    same_place = raw_dir.resolve() == src
    files = list_files(src)
    group_dirs = group_dirs_of(files)
    log.info(f"來源共 {len(files)} 個檔案、{len(group_dirs)} 組")

    # ---- 1. 逐檔檢查、SHA256SUMS ----
    thumb_w = P.contact_thumb_width if P.contact_sheet else 0
    file_thumb_w = 2 * thumb_w if layout else thumb_w       # B0397：4 合 1 的縮圖寬 2 倍，每格才有 thumb_w
    info = analyze_files(ctx, P, src, files, file_thumb_w)
    sums_result = compare_sums(ctx, src, info)

    # ---- 2. 匯入（只增不刪；有衝突就整批停止）----
    plan = plan_import(ctx, src, raw_dir, files, info, same_place)
    counts, verify_fail = do_import(ctx, P, src, raw_dir, plan, info, same_place)
    extra = check_extra(ctx, P, raw_dir, info, file_thumb_w) if not same_place else []
    if extra:
        group_dirs = sorted(set(group_dirs) | set(group_dirs_of(extra)))

    # ---- 3. 逐組整理、縮圖總覽 ----
    no_calib: str | None = None
    if layout:
        # B0397：設定檔要是 B0397、有這 4 台、解析度 = 格的大小、4 格位置相同才算已標定（同 sfm 的判斷，M9b）
        prof, no_calib = select_rig_profile(ctx.config.get("rig"), profile, cam_ids, list(want_wh),
                                            camera=MODEL, tiles=quad_tiles(session))
        G = collect_quad_groups(P, raw_dir, group_dirs, layout, info, thumb_w)
    else:
        prof = calib_profile(ctx.config.get("rig"), profile)
        G = collect_groups(P, raw_dir, group_dirs, cam_ids, want_wh, info, prof)
    manifest, groups = G["manifest"], G["groups"]
    sheets: list[Path] = []
    if thumb_w and G["thumbs"]:
        with ctx.stage("縮圖總覽"):
            for page, img in enumerate(draw_contact_sheets(groups, G["thumbs"], cam_ids, thumb_w,
                                                           P.contact_groups_per_page), 1):
                p = ctx.run_dir / f"contact_sheet_p{page:02d}.jpg"
                imwrite(p, img)
                sheets.append(p)
    save_csv(ctx.run_dir / "manifest.csv", manifest, QUAD_MANIFEST_FIELDS if layout else MANIFEST_FIELDS)
    save_csv(ctx.run_dir / "groups.csv", groups)

    # ---- 4. 門檻 ----
    max_skew = P.max_skew_ms
    n_groups = len(groups)
    bad_imgs = [m for m in manifest if m["status"] == "bad"]
    missing_imgs = [m for m in manifest if m["status"] == "missing"]
    incomplete = [g["group"] for g in groups if g["status"] == "bad"]           # 缺檔或有壞檔的組
    missing_groups = [g["group"] for g in groups if not g["files_present"]]     # 缺影像或缺 group.json 的組
    retakes = [g["group"] for g in groups if g["retake"]]
    throttled_g = [g["group"] for g in groups if g["throttled"] != "0x0"]
    skews = [g["skew_ms"] for g in groups if g.get("skew_ms") is not None]          # B0397 的組沒有 skew_ms
    skew_ok_ratio = (sum(g.get("skew_ok", False) for g in groups) / n_groups) if n_groups else 0.0

    ctx.check("有影像組", n_groups > 0, f"{n_groups} 組", required=True)
    if layout:
        problems = layout_problems(layout)
        ctx.check("4 格的位置（session.json 的 rect）", not problems,
                  "；".join(problems) if problems else f"{len(cam_ids)} 格，各 {want_wh[0]}x{want_wh[1]}",
                  required=True)
    ctx.check("影像檔案完整（大小 = group.json、JPEG 結構、可解碼、解析度）", not bad_imgs,
              f"有問題 {len(bad_imgs)} 張"
              + (f"，例：{bad_imgs[0]['file']}：{bad_imgs[0]['reason']}" if bad_imgs else ""), required=True)
    ctx.check("每組都有所有相機的影像與 group.json", not missing_groups or not P.require_all_cams,
              f"缺少影像 {len(missing_imgs)} 張、不完整的組 {len(missing_groups)}"
              + (f"：{missing_groups[:5]}" if missing_groups else ""),
              warn_only=not P.require_all_cams)
    if not same_place:
        ctx.check("匯入後 SHA-256 / 硬連結驗證", not verify_fail, f"不符 {len(verify_fail)}", required=True)
    if sums_result is not None:
        ctx.check(f"與 Pi 端 {SUMS_NAME} 比對", not sums_result["mismatch"] and not sums_result["missing"],
                  f"列出 {sums_result['listed']}、不符 {len(sums_result['mismatch'])}、"
                  f"缺少 {len(sums_result['missing'])}", required=True)
    if not layout:      # B0397 不做時間差與對焦的檢查（4 格是同一張畫面、讀不到對焦；M9a 決定 3）
        ctx.check(f"時間差 ≤ {max_skew:g} ms 的組比例", skew_ok_ratio >= P.min_skew_ok_ratio,
                  f"{skew_ok_ratio:.1%}（最大 {max(skews) if skews else '-'} ms）")
    calib_checks(ctx, P, prof, profile, cfg.scene.profile, want_wh, None if layout else G["focus_mismatch"],
                 no_calib=no_calib)
    calib_time_check(ctx, P, session, profile)
    ctx.check("Pi 標記待重拍的組（S7 會剔除）", not retakes,
              f"{len(retakes)} 組" + (f"：{retakes[:5]}" if retakes else ""), warn_only=True)
    ctx.check("電壓 / 降頻旗標", not throttled_g, f"{len(throttled_g)} 組", warn_only=True)
    ctx.check("完全相同的影像（相機卡住？）", not G["duplicates"], f"{len(G['duplicates'])} 張", warn_only=True)
    summary_path = raw_dir / "session_summary.json"
    ctx.check("session_summary.json（拍攝程式正常結束）", summary_path.exists(),
              "有" if summary_path.exists() else "沒有：拍攝程式可能沒有正常結束", warn_only=True)
    if extra:
        ctx.check("data/raw 中有來源沒有的檔案（保留）", False, f"{len(extra)} 個", warn_only=True)

    times = [g["time"] for g in groups if g["time"]]
    total_bytes = sum(m.get("bytes") or 0 for m in manifest)
    n_files = len(manifest)
    if layout:          # B0397：4 列是同一個 quad.jpg，大小以檔案計（mean_kb_per_image = 每個 quad.jpg）
        file_bytes = {m["file"]: m.get("bytes") or 0 for m in manifest}
        total_bytes, n_files = sum(file_bytes.values()), len(file_bytes)
    stats: dict[str, Any] = {
        "scene": scene, "session": session_name, "profile": profile,
        "source": str(src), "raw_dir": ctx.paths.ws_rel(raw_dir), "same_place": same_place,
        "cameras": cam_ids, "image_size": list(want_wh),
        "n_groups": n_groups, "n_images": len(manifest),
        "n_groups_ok": sum(g["status"] == "ok" for g in groups), "n_groups_retake": len(retakes),
        "n_groups_bad": len(incomplete), "n_images_bad": len(bad_imgs), "n_images_missing": len(missing_imgs),
        "skew_ms": {"mean": float(np.mean(skews)) if skews else None, "max": max(skews) if skews else None,
                    "ok_ratio": skew_ok_ratio},
        "throttled_groups": throttled_g, "duplicates": G["duplicates"],
        "focus_mismatch": G["focus_mismatch"], "calibrated": bool(prof),
        "total_mb": round(total_bytes / 1e6, 2),
        "mean_kb_per_image": round(total_bytes / max(1, n_files) / 1024, 1),
        "pad_bytes_max": max((m.get("pad_bytes") or 0 for m in manifest), default=0),
        "capture_first": min(times) if times else None, "capture_last": max(times) if times else None,
        "session_summary": read_json(summary_path) if summary_path.exists() else None,
        "import": counts, "extra_files_in_raw": [r.as_posix() for r in extra],
        "sha256sums": sums_result, "contact_sheets": [p.name for p in sheets],
    }
    if layout:
        del stats["skew_ms"]
        stats.update(camera=MODEL, quad={
            "size": list(layout.size), "tile": list(layout.tile),
            "rects": {f"cam{c}": list(layout.rects[c]) for c in cam_ids},
            "display_rotation": {f"cam{c}": layout.rotation.get(c, 0) for c in cam_ids},
            "tiles": quad_tiles(session)})                                  # M9b：sfm 比對標定時的 4 格位置
        skew_text = ""
    else:
        skew_text = (f"；時間差平均 {stats['skew_ms']['mean'] or 0:.1f} ms、"
                     f"最大 {stats['skew_ms']['max']} ms")
    log.info(f"{n_groups} 組 / {len(manifest)} 張：正常 {stats['n_groups_ok']} 組、待重拍 {len(retakes)}、"
             f"有問題 {len(incomplete)}{skew_text}；共 {stats['total_mb']} MB")
    if sheets:
        log.info(f"縮圖總覽：{', '.join(ctx.paths.rel(p) for p in sheets)}")
    return stats


STEP = StepDef("ingest", run, add_arguments=add_arguments, description="匯入與完整性檢查（照片 / 錄影；原 S6）")
