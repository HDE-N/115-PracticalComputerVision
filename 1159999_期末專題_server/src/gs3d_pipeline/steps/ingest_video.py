"""ingest 錄影模式（session.json 的 mode: video，M6a；說明：docs/steps/ingest.md 第 2 節）。

    gs3d run ingest --scene <scene> --source <錄影 session 資料夾>

來源格式見 core/video.py（Pi 專案 P3）。匯入規則同照片模式（只增不刪、硬連結、衝突整批停止，steps/_import.py），
.mjpeg 不拆檔。逐片段、逐台檢查：
1. SHA256SUMS：片段有 segment.json 就要有 SHA256SUMS，而且全部相符；沒有 segment.json 的片段（沒有正常結束）只警告。
2. 索引：offset + bytes 超過 .mjpeg 長度的列不用（記錄張數）；相鄰兩列要首尾相接。
3. 影格數 = segment.json 的記錄（有 segment.json 時）。
4. 每張影格：JPEG 結構（同照片模式）、GPU 批次解碼（nvJPEG；GPU 不能解的改用 CPU 再試）、解析度。
5. 時間：時間戳遞增；每台每個片段的 fps；掉幀（同 Pi 端算法，編號不連續的片段之間是「空檔」，不算掉幀）；兩台重疊比例。

輸出：manifest.csv（每張影格一列）、segments.csv（每片段每台一列）、縮圖總覽（每 contact_every_s 秒一列）、stats.json。

程式來源：
  ① Python 標準函式庫 mmap（依索引讀 .mjpeg）、concurrent.futures.ThreadPoolExecutor（SHA-256）；NumPy；
     OpenCV cv2.imdecode、cv2.resize（縮圖總覽）
  ② core/video.py（索引、掉幀、重疊）、core/jpeg_gpu.py（GPU 解碼）、
     core/capture.py（JPEG 結構、SHA-256、SHA256SUMS）、core/plots.py（draw_contact_sheets）、
     steps/_import.py（來源、匯入、標定設定檔與比對）；照片模式也有的檢查與 stats 鍵用相同名稱（steps/ingest.py）
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節第 1 項）；
     M6e（2026-12-16）：有錄影片段、影像檔案完整、SHA-256、SHA256SUMS 四項標為必要條件（required）
"""

from __future__ import annotations

import mmap
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig, IngestParams
from gs3d_pipeline.core.capture import SUMS_NAME, check_jpeg_structure, list_files, read_sums, sha256_file
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.jpeg_gpu import check_decode, pick_device
from gs3d_pipeline.core.plots import draw_contact_sheets
from gs3d_pipeline.core.video import FrameIndex, gap_stats, overlap_ratio, read_index, seg_number
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.io import read_json, save_csv
from gs3d_pipeline.steps._import import calib_checks, calib_profile, cam_calib, do_import, plan_import

VIDEO_MANIFEST_FIELDS = ["segment", "cam", "frame", "t_ns", "t_s", "offset", "bytes", "pad_bytes", "status", "reason",
                         "width", "height"]
SEGMENT_FIELDS = ["segment", "name", "cam", "frames", "duration_s", "fps", "drops", "drop_ratio", "max_gap_ms",
                  "gap_from_prev_ms", "gap_before_s", "non_increasing", "ended", "frames_expected", "n_beyond",
                  "n_bad_rows", "holes", "n_bad_frames", "bytes"]
MIN_FPS_DURATION_S = 1.0          # 短於 1 秒的片段（例：停止前最後一小段）不判定 fps，只列出


def segment_dirs(files: Sequence[Path]) -> list[str]:
    """檔案清單中的片段資料夾，依編號排序。"""
    names = {r.parts[0] for r in files if len(r.parts) >= 2 and seg_number(r.parts[0]) is not None}
    return sorted(names, key=lambda n: seg_number(n) or 0)


def hash_files(ctx: StepContext, P: IngestParams, root: Path, files: Sequence[Path]) -> dict[str, dict[str, Any]]:
    with ctx.stage("SHA-256"), ThreadPoolExecutor(max_workers=max(1, P.workers)) as ex:  # [引用] concurrent.futures
        hashes = list(ex.map(lambda r: sha256_file(root / r), files))
    return {r.as_posix(): {"bytes": (root / r).stat().st_size, "sha256": h} for r, h in zip(files, hashes, strict=True)}


def compare_segment_sums(raw_dir: Path, segs: Sequence[str],
                         info: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """各片段的 SHA256SUMS（路徑相對於片段資料夾）與實際檔案比對。"""
    out: dict[str, Any] = {"segments_with_sums": 0, "listed": 0, "mismatch": [], "missing": [],
                           "finished_without_sums": []}
    for s in segs:
        sums_p = raw_dir / s / SUMS_NAME
        if not sums_p.exists():
            if (raw_dir / s / "segment.json").exists():
                out["finished_without_sums"].append(s)
            continue
        out["segments_with_sums"] += 1
        sums = read_sums(sums_p)
        out["listed"] += len(sums)
        for name, h in sums.items():
            key = f"{s}/{name}"
            if key not in info:
                out["missing"].append(key)
            elif info[key]["sha256"] != h:
                out["mismatch"].append(key)
    return out


def scan_frames(mj: Path, idx: FrameIndex, decode: bool, device: str, batch: int,
                want_wh: tuple[Any, Any]) -> tuple[list[dict[str, Any]], int]:
    """依索引逐張檢查 JPEG 結構與解碼（批次）→（每張的結果, 改用 CPU 再解的張數）。"""
    out: list[dict[str, Any]] = []
    cpu_retry = 0
    if not len(idx):
        return out, 0
    with open(mj, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:  # [引用] Python mmap
        for start in range(0, len(idx), batch):
            sl = slice(start, start + batch)
            datas = [bytes(mm[o:o + n]) for o, n in zip(idx.offset[sl], idx.nbytes[sl], strict=True)]
            res = [check_jpeg_structure(d) for d in datas]
            dec = check_decode(datas, device) if decode else [{} for _ in datas]
            for (ok, reason, pad), dr in zip(res, dec, strict=True):
                bad = [] if ok else [reason]
                if decode and not dr["ok"]:
                    bad.append(dr["error"])
                if decode and dr.get("width") and (dr["width"], dr["height"]) != tuple(want_wh):
                    bad.append(f"解析度 {dr['width']}x{dr['height']} ≠ session {want_wh[0]}x{want_wh[1]}")
                cpu_retry += bool(dr.get("cpu_retry"))
                out.append({"pad_bytes": pad, "ok": not bad, "reason": "；".join(bad),
                            "width": dr.get("width"), "height": dr.get("height")})
    return out, cpu_retry


def contact_thumbs(raw_dir: Path, frames: Mapping[int, Mapping[str, Any]], cam_ids: Sequence[int], every_s: float,
                   thumb_w: int) -> tuple[list[dict[str, Any]], dict[tuple[str, int], np.ndarray]]:
    """縮圖總覽：每 every_s 秒一列，各台取時間最接近的影格（CPU 解碼，張數少）。"""
    import cv2

    t_all = [t for c in cam_ids for t in frames[c]["t_s"]]
    if not t_all:
        return [], {}
    rows: list[dict[str, Any]] = []
    thumbs: dict[tuple[str, int], np.ndarray] = {}
    for t in np.arange(0.0, max(t_all) + 1e-9, every_s):
        label = f"{t:.0f}s"
        picked: dict[int, float] = {}
        for c in cam_ids:
            ts = np.asarray(frames[c]["t_s"], float)
            if not len(ts):
                continue
            k = int(np.abs(ts - t).argmin())
            if abs(ts[k] - t) > every_s / 2:
                continue                                   # 這段沒有錄影（空檔）
            src = frames[c]["src"][k]
            with open(raw_dir / src[0], "rb") as f:
                f.seek(src[1])
                img = cv2.imdecode(np.frombuffer(f.read(src[2]), np.uint8), cv2.IMREAD_COLOR)  # [引用] OpenCV
            if img is None:
                continue
            h, w = img.shape[:2]
            thumbs[(label, c)] = cv2.resize(img, (thumb_w, max(1, round(h * thumb_w / w))),
                                            interpolation=cv2.INTER_AREA)  # [引用] OpenCV
            picked[c] = float(ts[k])
        if picked:
            skew = round((max(picked.values()) - min(picked.values())) * 1000, 1) if len(picked) > 1 else None
            rows.append({"group": label, "status": "ok" if len(picked) == len(cam_ids) else "bad", "skew_ms": skew})
    return rows, thumbs


def run_video(ctx: StepContext, cfg: Gs3dConfig, src: Path, session: Mapping[str, Any],
              session_name: str) -> dict[str, Any]:
    P = cfg.params.ingest
    V = P.video
    assert cfg.scene is not None
    scene = ctx.scene
    log = ctx.log
    cam_ids = [int(c["id"]) for c in session.get("cameras", [])]
    stream = session.get("stream", {})
    want_wh = (stream.get("width"), stream.get("height"))
    fps_set = float(stream.get("fps") or 30)
    period_ns = 1e9 / fps_set
    profile = session.get("profile")
    clock = session.get("clock")
    log.info(f"來源（錄影）：{src}（場景 {scene}、session {session_name}、設定檔 {profile}、相機 {cam_ids}、"
             f"{want_wh[0]}x{want_wh[1]} @ {fps_set:g} fps、時鐘 {clock}）")

    raw_dir = ctx.paths.in_workspace(P.raw_root) / scene / session_name
    same_place = raw_dir.resolve() == src
    files = list_files(src)
    log.info(f"來源共 {len(files)} 個檔案、{len(segment_dirs(files))} 個片段")

    # ---- 1. SHA-256、匯入 ----
    info = hash_files(ctx, P, src, files)
    plan = plan_import(ctx, src, raw_dir, files, info, same_place)
    counts, verify_fail = do_import(ctx, P, src, raw_dir, plan, info, same_place)
    extra = [r for r in list_files(raw_dir) if r.as_posix() not in info] if not same_place else []
    if extra:
        ctx.warn(f"{ctx.paths.rel(raw_dir)} 有 {len(extra)} 個來源沒有的檔案（保留，一併檢查）")
        info.update(hash_files(ctx, P, raw_dir, extra))
    segs = segment_dirs(list_files(raw_dir))
    sums_result = compare_segment_sums(raw_dir, segs, info)
    sr = sums_result
    log.info(f"{SUMS_NAME}：{sr['segments_with_sums']}/{len(segs)} 個片段有，列出 {sr['listed']} 個檔案，"
             f"不符 {len(sr['mismatch'])}、缺少 {len(sr['missing'])}")

    # ---- 2. 逐片段、逐台：索引、JPEG 結構、解碼 ----
    device = pick_device(prefer_gpu=True)
    log.info(f"解碼檢查：{'GPU（nvJPEG）' if device == 'cuda' else 'CPU（OpenCV；GPU 不能用）'}"
             + ("" if P.decode_check else "（decode_check: false，只檢查 JPEG 結構）"))
    t0_ns = session.get("t0_ns")
    manifest: list[dict[str, Any]] = []
    seg_rows: list[dict[str, Any]] = []
    frames: dict[int, dict[str, list[Any]]] = {c: {"t_ns": [], "t_s": [], "src": []} for c in cam_ids}
    missing_files: list[str] = []
    structure_bad: list[str] = []
    count_mismatch: list[str] = []
    unfinished: list[str] = []
    throttled_segs: list[str] = []
    cpu_retry = 0
    indexes: dict[tuple[str, int], FrameIndex] = {}
    n_bad_by: dict[tuple[str, int], int] = {}
    seg_json = {s: read_json(raw_dir / s / "segment.json") for s in segs if (raw_dir / s / "segment.json").exists()}
    with ctx.stage("檢查影格（索引、JPEG 結構、解碼）"):
        for s in segs:
            segj = seg_json.get(s)
            if segj is None:
                unfinished.append(s)
            elif (segj.get("throttled_seen_hex") not in (None, "0x0")) or segj.get("undervoltage_checks"):
                throttled_segs.append(s)
            for c in cam_ids:
                mj, cv = raw_dir / s / f"cam{c}.mjpeg", raw_dir / s / f"cam{c}.csv"
                if not mj.exists() or not cv.exists():
                    missing_files.append(f"{s}/cam{c}")
                    continue
                try:
                    idx = read_index(cv, mj.stat().st_size)
                except ValueError as e:
                    structure_bad.append(f"{s}/cam{c}.csv：{e}")
                    continue
                indexes[(s, c)] = idx
                if idx.holes:
                    structure_bad.append(f"{s}/cam{c}：索引沒有首尾相接（影格 {idx.holes[:5]}）")
                exp = ((segj or {}).get("cameras") or {}).get(f"cam{c}", {}) or {}
                if segj is not None and exp.get("frames") is not None and exp["frames"] != len(idx):
                    count_mismatch.append(f"{s}/cam{c}：索引 {len(idx)} 張 ≠ segment.json {exp['frames']} 張")
                res, nr = scan_frames(mj, idx, P.decode_check, device, V.decode_batch, want_wh)
                cpu_retry += nr
                n_bad_by[(s, c)] = sum(not r["ok"] for r in res)
                for i, r in enumerate(res):
                    t_ns = int(idx.t_ns[i])
                    t_s = (t_ns - t0_ns) / 1e9 if t0_ns is not None else None
                    manifest.append({"segment": s, "cam": c, "frame": int(idx.frame[i]), "t_ns": t_ns, "t_s": t_s,
                                     "offset": int(idx.offset[i]), "bytes": int(idx.nbytes[i]),
                                     "pad_bytes": r["pad_bytes"], "status": "ok" if r["ok"] else "bad",
                                     "reason": r["reason"], "width": r["width"], "height": r["height"]})
                    if r["ok"]:
                        frames[c]["t_ns"].append(t_ns)
                        frames[c]["src"].append((f"{s}/cam{c}.mjpeg", int(idx.offset[i]), int(idx.nbytes[i])))
    if t0_ns is None:                                        # session.json 沒有 t0_ns：以最早的影格為 0
        t_first = min((m["t_ns"] for m in manifest), default=0)
        for m in manifest:
            m["t_s"] = (m["t_ns"] - t_first) / 1e9
        t0_ns = t_first
    for c in cam_ids:
        frames[c]["t_s"] = [(t - t0_ns) / 1e9 for t in frames[c]["t_ns"]]

    # ---- 3. 時間：每台每片段的 fps、掉幀、空檔、重疊 ----
    per_cam: dict[str, dict[str, Any]] = {}
    gaps: list[dict[str, Any]] = []
    spans: dict[int, list[tuple[float, float]]] = {c: [] for c in cam_ids}
    low_fps: list[str] = []
    short_segs: list[str] = []
    for c in cam_ids:
        prev_seg, prev_last = None, None
        tot = {"frames": 0, "drops": 0, "non_increasing": 0, "max_gap_ms": 0.0, "duration_s": 0.0}
        for s in segs:
            idx_c = indexes.get((s, c))
            if idx_c is None:
                continue
            n = seg_number(s) or 0
            adjacent = prev_seg is not None and n == prev_seg + 1
            st = gap_stats(idx_c.t_ns, period_ns, prev_last if adjacent else None)
            gap_before = None
            if prev_last is not None and not adjacent and len(idx_c):
                gap_before = (int(idx_c.t_ns[0]) - prev_last) / 1e9
                gaps.append({"cam": c, "before": s, "gap_s": round(gap_before, 3)})
            segj = seg_json.get(s)
            exp = ((segj or {}).get("cameras") or {}).get(f"cam{c}", {}) or {}
            n_bad = n_bad_by.get((s, c), 0)
            seg_rows.append({"segment": n, "name": s, "cam": c, "frames": st["frames"],
                             "duration_s": round(st["duration_s"], 3), "fps": round(st["fps"], 2),
                             "drops": st["drops"], "drop_ratio": round(st["drop_ratio"], 5),
                             "max_gap_ms": round(st["max_gap_ms"], 1),
                             "gap_from_prev_ms": None if st["gap_from_prev_ms"] is None
                             else round(st["gap_from_prev_ms"], 1),
                             "gap_before_s": None if gap_before is None else round(gap_before, 3),
                             "non_increasing": st["non_increasing"],
                             "ended": (segj or {}).get("ended", "未正常結束（沒有 segment.json）"),
                             "frames_expected": exp.get("frames"), "n_beyond": idx_c.n_beyond,
                             "n_bad_rows": idx_c.n_bad_rows, "holes": len(idx_c.holes), "n_bad_frames": n_bad,
                             "bytes": int(idx_c.nbytes.sum()) if len(idx_c) else 0})
            if st["duration_s"] >= MIN_FPS_DURATION_S:
                if st["fps"] < V.min_fps:
                    low_fps.append(f"{s}/cam{c} {st['fps']:.1f}")
            elif len(idx_c):
                short_segs.append(f"{s}/cam{c}")
            if len(idx_c):
                spans[c].append(((int(idx_c.t_ns[0]) - t0_ns) / 1e9, (int(idx_c.t_ns[-1]) - t0_ns) / 1e9))
                prev_last = int(idx_c.t_ns[-1])
                prev_seg = n
            for k in ("frames", "drops", "non_increasing", "duration_s"):
                tot[k] += st[k]
            tot["max_gap_ms"] = max(tot["max_gap_ms"], st["max_gap_ms"])
        total = tot["frames"] + tot["drops"]
        per_cam[f"cam{c}"] = {"frames": int(tot["frames"]), "drops": int(tot["drops"]),
                              "drop_ratio": tot["drops"] / total if total else 0.0,
                              "fps_mean": (tot["frames"] - len(spans[c])) / tot["duration_s"]
                              if tot["duration_s"] > 0 else 0.0,
                              "max_gap_ms": round(tot["max_gap_ms"], 1), "non_increasing": int(tot["non_increasing"]),
                              "recorded_s": round(tot["duration_s"], 3)}
    overlap = overlap_ratio(spans) if len(cam_ids) >= 2 else 1.0

    # ---- 4. 縮圖總覽 ----
    sheets: list[Path] = []
    if P.contact_sheet:
        with ctx.stage("縮圖總覽"):
            rows, thumbs = contact_thumbs(raw_dir, frames, cam_ids, V.contact_every_s, P.contact_thumb_width)
            for page, img in enumerate(draw_contact_sheets(rows, thumbs, cam_ids, P.contact_thumb_width,
                                                           P.contact_groups_per_page), 1):
                p = ctx.run_dir / f"contact_sheet_p{page:02d}.jpg"
                imwrite(p, img)
                sheets.append(p)
    save_csv(ctx.run_dir / "manifest.csv", manifest, VIDEO_MANIFEST_FIELDS)
    save_csv(ctx.run_dir / "segments.csv", seg_rows, SEGMENT_FIELDS)

    # ---- 5. 門檻 ----
    bad_frames = [m for m in manifest if m["status"] == "bad"]
    non_inc = sum(v["non_increasing"] for v in per_cam.values())
    high_drop = {k: v["drop_ratio"] for k, v in per_cam.items() if v["drop_ratio"] > V.max_drop_ratio}
    n_beyond = sum(i.n_beyond + i.n_bad_rows for i in indexes.values())
    ctx.check("有錄影片段", bool(segs) and bool(manifest), f"{len(segs)} 個片段、{len(manifest)} 張影格", required=True)
    files_ok = not bad_frames and not structure_bad and not count_mismatch
    ctx.check("影像檔案完整（索引、JPEG 結構、可解碼、解析度）", files_ok,
              f"有問題的影格 {len(bad_frames)} 張、索引問題 {len(structure_bad)}、張數不符 {len(count_mismatch)}"
              + (f"，例：{bad_frames[0]['segment']}/cam{bad_frames[0]['cam']} 影格 {bad_frames[0]['frame']}："
                 f"{bad_frames[0]['reason']}" if bad_frames else "")
              + (f"，例：{(structure_bad + count_mismatch)[0]}" if structure_bad or count_mismatch else ""),
              required=True)
    ctx.check("每個片段都有所有相機的檔案", not missing_files or not P.require_all_cams,
              f"缺少 {len(missing_files)}" + (f"：{missing_files[:5]}" if missing_files else ""),
              warn_only=not P.require_all_cams)
    if not same_place:
        ctx.check("匯入後 SHA-256 / 硬連結驗證", not verify_fail, f"不符 {len(verify_fail)}", required=True)
    ctx.check(f"與 Pi 端 {SUMS_NAME} 比對（各片段）",
              not sr["mismatch"] and not sr["missing"] and not sr["finished_without_sums"],
              f"{sr['segments_with_sums']} 個片段、列出 {sr['listed']}、不符 {len(sr['mismatch'])}、"
              f"缺少 {len(sr['missing'])}、有 segment.json 但沒有 {SUMS_NAME} {len(sr['finished_without_sums'])}"
              + (f"，例：{(sr['mismatch'] + sr['missing'] + sr['finished_without_sums'])[0]}"
                 if sr["mismatch"] or sr["missing"] or sr["finished_without_sums"] else ""), required=True)
    ctx.check("時間戳遞增", non_inc == 0, f"不遞增 {non_inc} 次")
    ctx.check(f"每台每個片段 fps ≥ {V.min_fps:g}", not low_fps,
              f"不足 {len(low_fps)}" + (f"：{low_fps[:5]}" if low_fps else "")
              + "；" + "、".join(f"{k} 平均 {v['fps_mean']:.2f}" for k, v in per_cam.items())
              + (f"（短於 {MIN_FPS_DURATION_S:g} 秒不判定：{short_segs[:3]}）" if short_segs else ""))
    ctx.check(f"每台掉幀比例 ≤ {V.max_drop_ratio:.1%}", not high_drop,
              "、".join(f"{k} {v['drop_ratio']:.2%}（{v['drops']} 張）" for k, v in per_cam.items()))
    if len(cam_ids) >= 2:
        ctx.check(f"兩台錄影時間重疊 ≥ {V.min_overlap_ratio:.0%}", overlap >= V.min_overlap_ratio, f"{overlap:.1%}")
    prof = calib_profile(ctx.config.get("rig"), profile)
    focus_mismatch: list[str] = []
    controls = session.get("controls") or {}
    for c in cam_ids:
        rb = ((controls.get(f"cam{c}") or {}).get("readback") or {}).get("focus_absolute")
        calib_f = cam_calib(prof, c).get("focus_absolute") if prof else None
        if prof and calib_f is not None and rb != calib_f:
            focus_mismatch.append(f"cam{c}（讀回 {rb} ≠ 標定 {calib_f}）")
    calib_checks(ctx, P, prof, profile, cfg.scene.profile, want_wh, focus_mismatch)
    ctx.check("每個片段都正常結束（有 segment.json）", not unfinished,
              f"沒有正常結束 {len(unfinished)}"
              + (f"：{unfinished[:5]}（只用索引在檔案長度內的影格）" if unfinished else ""),
              warn_only=True)
    ctx.check("索引超過檔案長度或不完整而不用的影格", n_beyond == 0, f"{n_beyond} 列", warn_only=True)
    ctx.check("片段之間的空檔（刪除片段或停止後再錄）", not gaps,
              f"{len(gaps)} 處" + (f"：{gaps[:3]}" if gaps else ""), warn_only=True)
    ctx.check("時鐘是 V4L2 緩衝時間", clock == "v4l2_buffer", f"clock = {clock!r}", warn_only=True)
    ctx.check("電壓 / 降頻旗標", not throttled_segs, f"{len(throttled_segs)} 個片段", warn_only=True)
    summary_path = raw_dir / "session_summary.json"
    ctx.check("session_summary.json（錄影程式正常結束）", summary_path.exists(),
              "有" if summary_path.exists() else "沒有：錄影程式可能沒有正常結束", warn_only=True)
    if extra:
        ctx.check("data/raw 中有來源沒有的檔案（保留）", False, f"{len(extra)} 個", warn_only=True)
    if cpu_retry:
        ctx.warn(f"GPU 不能解碼、改用 CPU 再試的影格 {cpu_retry} 張")

    total_bytes = sum(m["bytes"] for m in manifest)
    t_all = [t for c in cam_ids for t in frames[c]["t_s"]]
    stats: dict[str, Any] = {
        "mode": "video", "scene": scene, "session": session_name, "profile": profile,
        "source": str(src), "raw_dir": ctx.paths.ws_rel(raw_dir), "same_place": same_place,
        "cameras": cam_ids, "image_size": list(want_wh), "fps_setting": fps_set,
        "t0_ns": t0_ns, "clock": clock, "clock_check": session.get("clock_check"),
        "n_segments": len(segs), "segments": list(segs),
        "duration_s": round(max(t_all) - min(t_all), 3) if t_all else 0.0,
        "n_frames": len(manifest), "n_images": len(manifest), "n_frames_bad": len(bad_frames),
        "n_frames_unused_index": n_beyond, "per_cam": per_cam, "overlap_ratio": overlap, "gaps": gaps,
        "unfinished_segments": unfinished, "throttled_segments": throttled_segs,
        "missing_files": missing_files, "index_problems": structure_bad + count_mismatch,
        "focus_mismatch": focus_mismatch, "calibrated": bool(prof),
        "decode": {"checked": P.decode_check, "device": device, "cpu_retry": cpu_retry},
        "total_mb": round(total_bytes / 1e6, 2),
        "mean_kb_per_image": round(total_bytes / max(1, len(manifest)) / 1024, 1),
        "pad_bytes_max": max((m["pad_bytes"] for m in manifest), default=0),
        "session_summary": read_json(summary_path) if summary_path.exists() else None,
        "import": counts, "extra_files_in_raw": [r.as_posix() for r in extra],
        "sha256sums": sums_result, "contact_sheets": [p.name for p in sheets],
    }
    log.info(f"{len(segs)} 個片段 / {len(manifest)} 張影格（總長 {stats['duration_s']:.1f} 秒）："
             f"有問題 {len(bad_frames)} 張；"
             + "、".join(f"{k} {v['frames']} 張、掉幀 {v['drop_ratio']:.2%}" for k, v in per_cam.items())
             + f"；兩台重疊 {overlap:.1%}；共 {stats['total_mb']} MB")
    if sheets:
        log.info(f"縮圖總覽：{', '.join(ctx.paths.rel(p) for p in sheets)}")
    return stats
