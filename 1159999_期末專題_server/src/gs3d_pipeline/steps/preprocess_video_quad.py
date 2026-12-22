"""preprocess 錄影模式的 B0397 四鏡頭相機：從 4 合 1 錄影挑清晰的影格（M9c；說明：docs/steps/preprocess.md）。

ingest stats 的 mode: video、camera: B0397 時由 steps/preprocess_video.run_video_sessions 呼叫。以整張 4 合 1 為單位挑
（PLAN.md 第 5.25 節決定 2），4 格一起保留或一起不要：
1. 量測：每張 4 合 1 GPU 灰階解碼一次，依 ingest manifest 的 crop 切 4 格，每格量測（算法與參數同 USB 錄影）。
2. 模糊與分數（core/video.quad_scores）：任何一格模糊 → 整張模糊；分數 = 4 格中最差的一格（÷ 該格局部中位數）。
3–5. 小窗、去重複（4 格差異小圖接在一起）、上限 max_per_cam（= 保留的 4 合 1 張數），同 USB 錄影
   （core/video.select_frames_parts，給已判定的模糊原因）；多段錄影合併（M6d）照舊。
6. 輸出：保留的 4 合 1 彩色解碼、切格、重新壓成 JPEG（品質 100、4:4:4，同 M9a 決定 1），
   images/cam<i>/<t_ms 補零 9 位>.jpg 4 格同名；images.csv 4 格的 t_s 都是 4 合 1 的時間（決定 1）。

程式來源：
  ① Python 標準函式庫 concurrent.futures.ThreadPoolExecutor（切格與 JPEG 編碼）；NumPy
  ② core/jpeg_gpu.py（measure_jpeg_tiles：GPU 量測）、core/video.py（quad_scores、select_frames_parts、longest_gap、
     merge_spans）、core/quad.py（parse_rect、split_tiles：切格、重新壓縮與 PSNR）、core/image_table.py、
     core/plots.py（draw_timeline）、steps/preprocess_video.py（MjpegReader、VideoSource、order_sessions、
     check_no_overlap、image_name 等，USB 錄影共用）
  ③ 自行撰寫（M9c，2026-12-19，PLAN.md 第 5.25 節）
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.image_table import IMAGE_TABLE, ImageRow, save_table
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.jpeg_gpu import measure_jpeg_tiles, pick_device
from gs3d_pipeline.core.plots import draw_timeline
from gs3d_pipeline.core.quad import MODEL, TILE_JPEG_QUALITY, TILE_JPEG_SAMPLING, Rect, parse_rect, split_tiles
from gs3d_pipeline.core.video import Selection, longest_gap, merge_spans, quad_scores, seg_number, select_frames_parts
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import load_csv, save_csv
from gs3d_pipeline.steps.preprocess_video import (
    REASON_KINDS,
    VIDEO_FRAMES_FIELDS,
    MjpegReader,
    VideoSource,
    check_no_overlap,
    image_name,
    order_sessions,
    raw_dir_record,
    recorded_spans,
)

QUAD_STREAM = "quad"
WRITE_WORKERS = 8                      # 切格與 JPEG 編碼的執行緒（CPU；同照片模式的 B0397）


def quad_frames(manifest: Sequence[Mapping[str, Any]],
                cam_ids: Sequence[int]) -> tuple[list[dict[str, Any]], dict[int, Rect], int]:
    """ingest manifest.csv（每張 4 合 1 有 4 列）→（判定正常的 4 合 1，依時間排序；{相機: crop}；早於 t0 的張數）。

    早於 t0（t_s < 0：按下開始前已曝光、開始後才收到，Pi P5d 第 1 段開頭的 1–2 張）的不用：
    檔名是 t_s 的毫秒（負的會變成 0，兩張會同名）。
    """
    by_frame: dict[tuple[str, int], dict[str, Any]] = {}
    rects: dict[int, Rect] = {}
    for m in manifest:
        c = int(m["cam"])
        if c not in cam_ids:
            continue
        rects.setdefault(c, parse_rect(m["crop"]))
        key = (str(m["segment"]), int(m["frame"]))
        e = by_frame.setdefault(key, {"segment": key[0], "frame": key[1], "t_s": float(m["t_s"]),
                                      "offset": int(m["offset"]), "bytes": int(m["bytes"]), "ok": True})
        e["ok"] = e["ok"] and m["status"] == "ok"
    missing = [c for c in cam_ids if c not in rects]
    if missing:
        raise InputError(f"ingest manifest.csv 沒有 cam{missing[0]} 的 crop（B0397 錄影的 manifest 每張要有 4 列）")
    rows = sorted((e for e in by_frame.values() if e["ok"]), key=lambda r: r["t_s"])
    early = sum(r["t_s"] < 0 for r in rows)
    return [r for r in rows if r["t_s"] >= 0], rects, early


def measure_quads(reader: MjpegReader, rows: Sequence[Mapping[str, Any]], rects: Mapping[int, Rect], thumb_w: int,
                  diff_w: int, device: str, batch: int) -> tuple[list[dict[str, Any]], int]:
    """每張 4 合 1 的逐格量測（批次解碼）→（結果, 改用 CPU 再解的張數）。"""
    out: list[dict[str, Any]] = []
    for start in range(0, len(rows), batch):
        chunk = rows[start:start + batch]
        datas = [reader.read(f"{r['segment']}/{QUAD_STREAM}.mjpeg", r["offset"], r["bytes"]) for r in chunk]
        out += measure_jpeg_tiles(datas, rects, thumb_w, diff_w, device)
    return out, sum(bool(m.get("cpu_retry")) for m in out)


def run_quad_video_sessions(ctx: StepContext, cfg: Gs3dConfig, sources: Sequence[VideoSource]) -> dict[str, Any]:
    """一段或多段 B0397 錄影（多段時先 order_sessions：檢查、排序、位移，同 USB）。"""
    P = cfg.params.preprocess
    V = P.video
    log = ctx.log
    multi = len(sources) > 1
    if multi:
        sources = order_sessions(sources)
    first = sources[0]
    cam_ids = [int(c) for c in first.stats["cameras"]]
    J = range(len(sources))
    quads: list[list[dict[str, Any]]] = []
    early: list[int] = []
    rects: dict[int, Rect] = {}
    for src in sources:
        rows, r, n_early = quad_frames(load_csv(src.up / "manifest.csv"), cam_ids)
        if rects and r != rects:
            raise InputError(f"各段的 4 格位置（manifest 的 crop）不同，不能合併：{src.up.name}")
        rects = r
        quads.append(rows)
        early.append(n_early)
    if multi:
        check_no_overlap(sources, [{0: q} for q in quads])
    for src, q, ne in zip(sources, quads, early, strict=True):
        log.info(f"影像來源（{MODEL} 錄影）：{ctx.paths.rel(src.raw_dir)}（{src.stats.get('n_segments')} 個片段、"
                 f"有效 4 合 1 {len(q)} 張，每張切成 {len(cam_ids)} 格"
                 + (f"；早於錄影開始（t0）的 {ne} 張不用" if ne else "") + "）"
                 + (f"；session {src.name}，位移 {src.offset_s:.3f} 秒" if multi else ""))
    device = pick_device(prefer_gpu=True)
    log.info(f"量測：{'GPU（nvJPEG）' if device == 'cuda' else 'CPU（OpenCV；GPU 不能用）'}，每批 {V.decode_batch} 張")

    # ---- 1. 量測 ----
    meas: list[list[dict[str, Any]]] = []
    cpu_retry = 0
    readers = [MjpegReader(src.raw_dir) for src in sources]
    try:
        with ctx.stage("量測清晰度與曝光（GPU）" if device == "cuda" else "量測清晰度與曝光（CPU）"):
            for j in J:
                m, nr = measure_quads(readers[j], quads[j], rects, P.thumb_width, V.diff_width, device,
                                      V.decode_batch)
                meas.append(m)
                cpu_retry += nr

        # ---- 2–5. 模糊與分數、挑影格（整張 4 合 1；多段各自挑、上限合計）----
        ok_idx: list[list[int]] = []
        laps: list[np.ndarray] = []
        meds: list[np.ndarray] = []
        parts = []
        blurs: list[list[str]] = []
        for j in J:
            ok = [i for i, m in enumerate(meas[j]) if m["ok"]]
            ok_idx.append(ok)
            t = [quads[j][i]["t_s"] for i in ok]
            lv = np.array([[meas[j][i]["tiles"][c]["lap_var"] for c in cam_ids] for i in ok], float).reshape(
                len(ok), len(cam_ids))
            score, blur, med = quad_scores(t, lv, cam_ids, abs_min=P.blur_abs_min, local_window_s=V.local_window_s,
                                           local_ratio=V.local_ratio)
            small = [np.concatenate([meas[j][i]["tiles"][c]["small"] for c in cam_ids], axis=1) for i in ok]
            laps.append(lv)
            meds.append(med)
            parts.append((t, score, small))
            blurs.append(blur)
        sels: list[Selection] = select_frames_parts(parts, window_s=V.window_s, abs_min=P.blur_abs_min,
                                                    local_window_s=V.local_window_s, local_ratio=V.local_ratio,
                                                    dedupe_min_diff=P.dedupe_min_diff, max_keep=V.max_per_cam,
                                                    blurs=blurs)
        n_ok = sum(len(x) for x in ok_idx)
        n_keep = sum(int(x.keep.sum()) for x in sels)
        s0 = sels[0]
        log.info(f"4 合 1：有效 {n_ok} 張 → 保留 {n_keep} 張（每張 {len(cam_ids)} 格，小窗 {s0.window_s:.3f} 秒"
                 + (f"，超過上限重算 {s0.n_rounds - 1} 次（加大與二分搜尋）" if s0.n_rounds > 1 else "") + "）"
                 + ("；各段 " + "、".join(f"{sources[j].name} {int(sels[j].keep.sum())}" for j in J) if multi else ""))

        # ---- 6. 輸出影像（切格、重新壓縮）、清單、frames.csv ----
        for c in cam_ids:
            (ctx.run_dir / "images" / f"cam{c}").mkdir(parents=True, exist_ok=True)
        jobs: list[tuple[int, int, str]] = []                 # (段, 4 合 1 的序號, 檔名)
        for j in J:
            for k, i in enumerate(ok_idx[j]):
                if sels[j].keep[k]:
                    jobs.append((j, i, image_name(quads[j][i]["t_s"] + sources[j].offset_s)))
        names = [n for _j, _i, n in jobs]
        if len(set(names)) != len(names):                     # 位移後同名（時間重疊）：order_sessions 已擋，不應發生
            raise InputError("影像檔名重複（各段時間重疊）")

        def write_one(job: tuple[int, int, str]) -> list[tuple[float | None, int]]:
            j, i, name = job
            r = quads[j][i]
            res = split_tiles(readers[j].read(f"{r['segment']}/{QUAD_STREAM}.mjpeg", r["offset"], r["bytes"]), rects)
            if res is None:
                raise InputError(f"{sources[j].name} {r['segment']} 影格 {r['frame']} 無法解碼（量測時可以解碼）")
            out: list[tuple[float | None, int]] = []
            for c, (data, psnr) in res.items():
                (ctx.run_dir / "images" / f"cam{c}" / name).write_bytes(data)
                out.append((psnr, len(data)))
            return out

        with ctx.stage("輸出 images/cam{i}/（切格、重新壓成 JPEG）"), \
                ThreadPoolExecutor(max_workers=WRITE_WORKERS) as ex:  # [引用] Python concurrent.futures
            written = [x for res in ex.map(write_one, jobs) for x in res]
    finally:
        for rd in readers:
            rd.close()

    table: list[ImageRow] = []
    frames_out: list[dict[str, Any]] = []
    for c_pos, c in enumerate(cam_ids):
        for j in J:
            s, off, sname = sels[j], sources[j].offset_s, sources[j].name
            pos = {i: kp for kp, i in enumerate(ok_idx[j])}
            for i, qr in enumerate(quads[j]):
                qm = meas[j][i]
                kq = pos.get(i)
                keep = kq is not None and bool(s.keep[kq])
                tm = qm["tiles"].get(c) if qm["ok"] else None
                flags = ""
                if tm is not None:
                    flags = "".join(code for code, f in (("S", tm["sat_ratio"] > P.saturated_max_ratio),
                                                         ("D", tm["mean"] < P.dark_mean_min)) if f)
                tq = float(qr["t_s"]) + off
                name = f"cam{c}/{image_name(tq)}" if keep else ""
                med_c = float(meds[j][kq, c_pos]) if kq is not None else float("nan")
                frames_out.append({
                    "cam": c, "segment": qr["segment"], "frame": qr["frame"], "t_s": round(tq, 6),
                    "window": int(s.window[kq]) if kq is not None else None,
                    "lap_var": tm["lap_var"] if tm is not None else None,
                    "lap_rel_local": tm["lap_var"] / med_c if tm is not None and med_c > 0 else None,
                    "mean": tm["mean"] if tm is not None else None,
                    "sat_ratio": tm["sat_ratio"] if tm is not None else None, "flags": flags, "keep": keep,
                    "reason": s.reason[kq] if kq is not None else f"無法解碼：{qm['error']}", "file": name,
                    "session": sname})
                if keep:
                    table.append(ImageRow(file=name, cam=c, t_s=round(tq, 6),
                                          segment=seg_number(str(qr["segment"])), frame=int(qr["frame"]),
                                          session=sname or None))
    save_table(ctx.run_dir / IMAGE_TABLE, table)
    save_csv(ctx.run_dir / "frames.csv", frames_out, VIDEO_FRAMES_FIELDS)

    # ---- 時間軸圖（每格一列；橘點 = 該格的模糊門檻）----
    spans = merge_spans([(a + sources[j].offset_s, b + sources[j].offset_s)
                         for j in J for a, b in recorded_spans(quads[j])])
    keep_all = np.concatenate([sels[j].keep for j in J]) if len(J) else np.zeros(0, bool)
    t_all = np.array([quads[j][i]["t_s"] + sources[j].offset_s for j in J for i in ok_idx[j]], float)
    per_cam_plot: dict[int, dict[str, np.ndarray]] = {}
    for c_pos, c in enumerate(cam_ids):
        per_cam_plot[c] = {"t": t_all,
                           "lap": np.concatenate([laps[j][:, c_pos] for j in J]),
                           "keep": keep_all,
                           "thr": np.concatenate([meds[j][:, c_pos] for j in J]) * V.local_ratio}
    img = draw_timeline(per_cam_plot, spans, V.max_gap_warn_s)
    if img is not None:
        imwrite(ctx.run_dir / "timeline.jpg", img)

    # ---- 門檻與 stats（同 USB 錄影；每台保留張數 = 保留的 4 合 1 張數）----
    kept = dict.fromkeys(cam_ids, n_keep)
    gap, gap_at = longest_gap(t_all[keep_all], spans)
    low = [f"cam{c} {kept[c]}" for c in cam_ids if kept[c] < V.min_kept_per_cam]
    long_gap = [f"4 合 1 {gap:.1f} 秒（從 {gap_at:.1f} 秒起）"] if gap > V.max_gap_warn_s else []
    n_sat = sum("S" in f["flags"] for f in frames_out)
    n_dark = sum("D" in f["flags"] for f in frames_out)
    n_dec = sum(not m["ok"] for j in J for m in meas[j])
    ctx.check(f"每台保留 ≥ {V.min_kept_per_cam} 張", not low,
              "、".join(f"cam{c} {kept[c]} / {n_ok}" for c in cam_ids) + (f"（不足：{low}）" if low else ""))
    ctx.check(f"時間覆蓋：連續 > {V.max_gap_warn_s:g} 秒沒有保留影格", not long_gap,
              ("；".join(long_gap) + "（那段太模糊或畫面沒變，看 timeline.jpg）") if long_gap
              else f"4 合 1 最長 {gap:.1f} 秒", warn_only=True)
    ctx.check("量測時無法解碼的影格", n_dec == 0, f"{n_dec} 張（ingest 已判定正常，不應發生）", warn_only=True)
    ctx.check(f"過曝（≥250 的像素 > {P.saturated_max_ratio:.0%}）的影像", n_sat == 0, f"{n_sat} 張（只標記）",
              warn_only=True)
    ctx.check(f"過暗（平均亮度 < {P.dark_mean_min:g}）的影像", n_dark == 0, f"{n_dark} 張（只標記）", warn_only=True)
    if cpu_retry:
        ctx.warn(f"GPU 不能解碼、改用 CPU 再試的影格 {cpu_retry} 張")

    rejected = {k: sum(1 for f in frames_out if f["cam"] == cam_ids[0] and not f["keep"] and f["reason"].startswith(p))
                for k, p in REASON_KINDS}
    n_frames = sum(len(q) for q in quads)
    psnrs = [p for p, _n in written if p is not None]
    tile_jpeg: dict[str, Any] = {
        "quality": TILE_JPEG_QUALITY, "sampling": TILE_JPEG_SAMPLING,
        "source": f"{QUAD_STREAM}.mjpeg 的影格依 ingest manifest.csv 的 crop 切格（不轉正），重新壓成 JPEG",
        "n": len(written),
        "psnr_db": {"min": round(min(psnrs), 2) if psnrs else None,
                    "mean": round(float(np.mean(psnrs)), 2) if psnrs else None},
        "total_mb": round(sum(n for _p, n in written) / 1e6, 2)}
    stats: dict[str, Any] = {
        "mode": "video", "input_run": first.up.name, "raw_dir": raw_dir_record(first),
        "cameras": cam_ids, "image_size": first.stats.get("image_size"), "profile": first.stats.get("profile"),
        "camera": MODEL, "tiles": (first.stats.get("quad") or {}).get("tiles"), "tile_jpeg": tile_jpeg,
        "n_quads": n_frames, "n_quads_kept": n_keep, "n_quads_before_t0": sum(early),
        "n_frames": n_frames * len(cam_ids), "n_frames_per_cam": {f"cam{c}": n_frames for c in cam_ids},
        "n_kept": n_keep * len(cam_ids), "keep_ratio": n_keep / n_frames if n_frames else 0.0,
        "n_kept_per_cam": {f"cam{c}": kept[c] for c in cam_ids}, "n_images_kept": n_keep * len(cam_ids),
        "window_s": {f"cam{c}": s0.window_s for c in cam_ids},
        "rejected": rejected,
        "longest_gap_s": {f"cam{c}": {"gap_s": round(gap, 3), "at_s": round(gap_at, 3)} for c in cam_ids},
        "sharpness": {f"cam{c}": {"median": float(np.median(per_cam_plot[c]["lap"])) if n_ok else None}
                      for c in cam_ids},
        "n_saturated": n_sat, "n_dark": n_dark,
        "measure": {"device": device, "cpu_retry": cpu_retry, "n_decode_failed": n_dec},
        "images_dir": "images", "image_table": IMAGE_TABLE, "timeline": "timeline.jpg" if img is not None else None,
        "sessions": [{"session": src.name, "input_run": src.up.name, "raw_dir": raw_dir_record(src),
                      "offset_s": src.offset_s, "duration_s": src.stats.get("duration_s"),
                      "n_frames": len(quads[j]) * len(cam_ids),
                      "n_kept_per_cam": {f"cam{c}": int(sels[j].keep.sum()) for c in cam_ids}}
                     for j, src in enumerate(sources)]}
    if multi:
        stats["input_runs"] = [src.up.name for src in sources]
    log.info(f"保留 {n_keep}/{n_frames} 張 4 合 1（{n_keep * len(cam_ids)} 張影像）→ "
             f"{ctx.paths.rel(ctx.run_dir / 'images')}；剔除：小窗內較模糊 {rejected['window']}、"
             f"模糊 {rejected['blurry']}、畫面相同 {rejected['same']}、無法解碼 {rejected['decode']}；"
             f"切格 JPEG 品質 {TILE_JPEG_QUALITY}、{TILE_JPEG_SAMPLING}，共 {tile_jpeg['total_mb']} MB，"
             f"與原圖切格的 PSNR 最低 {tile_jpeg['psnr_db']['min']} dB")
    return stats
