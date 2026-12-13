"""preprocess 錄影模式：從錄影挑出清晰的影格（ingest stats.json 的 mode: video，M6a）。

說明：docs/steps/preprocess.md 第 2 節。

    gs3d run preprocess --scene <scene> [--input-run <ingest 的 run>]

1. 量測：每台每張 ingest 判定正常的影格，GPU 批次解碼（nvJPEG；GPU 不能用時 CPU），
   算清晰度（縮到寬 thumb_width 的 Laplacian 變異數）、平均亮度、過曝比例，與寬 diff_width 的灰階小圖。
2–5. 挑影格（core/video.py 的 select_frames）：每 window_s 秒的小窗取最清晰的一張；比前後 local_window_s 秒
   中位數 × local_ratio 模糊的不要；畫面幾乎相同的只留較清晰的一張；每台超過 max_per_cam 張時小窗加大重算。
6. 過曝、過暗只標記。

輸出：images/cam<i>/<t_ms 補零 9 位>.jpg（從 .mjpeg 依索引切出的原始 bytes，不重新壓縮）、images.csv（影像清單）、
frames.csv（每張有效影格一列）、timeline.jpg、stats.json。
記憶體：小圖每張約 19 KB（160×120），10 分鐘兩台約 36,000 張 ≈ 0.7 GB。

程式來源：
  ① Python 標準函式庫 mmap；NumPy
  ② core/jpeg_gpu.py（GPU 量測）、core/video.py（select_frames、longest_gap）、core/image_table.py（images.csv）、
     core/plots.py（draw_timeline）、core/images.py（imwrite）；判定用的照片模式參數（blur_abs_min、dedupe_min_diff、
     saturated_max_ratio、dark_mean_min、thumb_width）同 steps/preprocess.py
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節第 2 項）
"""

from __future__ import annotations

import mmap
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.image_table import IMAGE_TABLE, ImageRow, save_table
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.jpeg_gpu import measure_jpegs, pick_device
from gs3d_pipeline.core.plots import draw_timeline
from gs3d_pipeline.core.video import Selection, longest_gap, merge_spans, seg_number, select_frames
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.io import load_csv, save_csv

VIDEO_FRAMES_FIELDS = ["cam", "segment", "frame", "t_s", "window", "lap_var", "lap_rel_local", "mean", "sat_ratio",
                       "flags", "keep", "reason", "file"]
REASON_KINDS = (("window", "同一小窗"), ("blurry", "模糊"), ("same", "畫面與"), ("decode", "無法解碼"))


def image_name(t_s: float) -> str:
    """影像檔名：相對於錄影開始的毫秒，補零到 9 位（依檔名排序 = 依時間排序；可到約 11.5 天）。"""
    return f"{max(0, round(t_s * 1000)):09d}.jpg"


class MjpegReader:
    """依索引讀 .mjpeg 的 bytes（每個檔 mmap 一次，用完 close）。"""

    def __init__(self, raw_dir: Path) -> None:
        self.raw_dir = raw_dir
        self._files: dict[str, tuple[Any, mmap.mmap]] = {}

    def read(self, rel: str, offset: int, n: int) -> bytes:
        if rel not in self._files:
            f = open(self.raw_dir / rel, "rb")  # noqa: SIM115  # 由 close() 關閉
            self._files[rel] = (f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ))  # [引用] Python mmap
        return bytes(self._files[rel][1][offset:offset + n])

    def close(self) -> None:
        for f, mm in self._files.values():
            mm.close()
            f.close()
        self._files.clear()


def frames_by_cam(manifest: Sequence[Mapping[str, Any]], cam_ids: Sequence[int]) -> dict[int, list[dict[str, Any]]]:
    """ingest manifest.csv 中判定正常的影格，各台依時間排序（數值欄位轉型）。"""
    out: dict[int, list[dict[str, Any]]] = {c: [] for c in cam_ids}
    for m in manifest:
        if m["status"] != "ok" or int(m["cam"]) not in out:
            continue
        out[int(m["cam"])].append({"segment": m["segment"], "cam": int(m["cam"]), "frame": int(m["frame"]),
                                   "t_s": float(m["t_s"]), "offset": int(m["offset"]), "bytes": int(m["bytes"])})
    for rows in out.values():
        rows.sort(key=lambda r: r["t_s"])
    return out


def measure_cam(reader: MjpegReader, rows: Sequence[Mapping[str, Any]], thumb_w: int, diff_w: int, device: str,
                batch: int) -> tuple[list[dict[str, Any]], int]:
    """一台相機每張影格的量測（批次解碼）→（結果, 改用 CPU 再解的張數）。"""
    out: list[dict[str, Any]] = []
    for start in range(0, len(rows), batch):
        chunk = rows[start:start + batch]
        datas = [reader.read(f"{r['segment']}/cam{r['cam']}.mjpeg", r["offset"], r["bytes"]) for r in chunk]
        out += measure_jpegs(datas, thumb_w, diff_w, device)
    return out, sum(bool(m.get("cpu_retry")) for m in out)


def recorded_spans(rows: Sequence[Mapping[str, Any]]) -> list[tuple[float, float]]:
    """一台相機各片段的 [第一張, 最後一張]（秒）。"""
    by_seg: dict[str, list[float]] = {}
    for r in rows:
        by_seg.setdefault(r["segment"], []).append(r["t_s"])
    return merge_spans([(min(v), max(v)) for v in by_seg.values()])


def run_video(ctx: StepContext, cfg: Gs3dConfig, up: Path, ingest_stats: Mapping[str, Any], raw_dir: Path,
              allow_link: bool) -> dict[str, Any]:
    """allow_link：上游不是匯入的 run（同照片模式；錄影的影像一律新寫入，只影響 stats 的 raw_dir 寫法）。"""
    P = cfg.params.preprocess
    V = P.video
    log = ctx.log
    cam_ids = [int(c) for c in ingest_stats["cameras"]]
    by_cam = frames_by_cam(load_csv(up / "manifest.csv"), cam_ids)
    n_valid = {c: len(v) for c, v in by_cam.items()}
    log.info(f"影像來源（錄影）：{ctx.paths.rel(raw_dir)}（{ingest_stats.get('n_segments')} 個片段、相機 {cam_ids}、"
             f"有效影格 {sum(n_valid.values())} 張）")
    device = pick_device(prefer_gpu=True)
    log.info(f"量測：{'GPU（nvJPEG）' if device == 'cuda' else 'CPU（OpenCV；GPU 不能用）'}，每批 {V.decode_batch} 張")

    # ---- 1. 量測 ----
    meas: dict[int, list[dict[str, Any]]] = {}
    cpu_retry = 0
    reader = MjpegReader(raw_dir)
    try:
        with ctx.stage("量測清晰度與曝光（GPU）" if device == "cuda" else "量測清晰度與曝光（CPU）"):
            for c in cam_ids:
                meas[c], nr = measure_cam(reader, by_cam[c], P.thumb_width, V.diff_width, device, V.decode_batch)
                cpu_retry += nr

        # ---- 2–5. 挑影格 ----
        sel: dict[int, Selection] = {}
        rows_ok: dict[int, list[int]] = {}
        for c in cam_ids:
            ok = [i for i, m in enumerate(meas[c]) if m["ok"]]
            rows_ok[c] = ok
            sel[c] = select_frames([by_cam[c][i]["t_s"] for i in ok], [meas[c][i]["lap_var"] for i in ok],
                                   [meas[c][i]["small"] for i in ok], window_s=V.window_s, abs_min=P.blur_abs_min,
                                   local_window_s=V.local_window_s, local_ratio=V.local_ratio,
                                   dedupe_min_diff=P.dedupe_min_diff, max_keep=V.max_per_cam)
            s = sel[c]
            log.info(f"cam{c}：有效 {len(ok)} 張 → 保留 {int(s.keep.sum())} 張（小窗 {s.window_s:.3f} 秒"
                     + (f"，超過上限加大 {s.n_rounds - 1} 次" if s.n_rounds > 1 else "") + "）")

        # ---- 6. 輸出影像、清單、frames.csv ----
        table: list[ImageRow] = []
        frames_out: list[dict[str, Any]] = []
        with ctx.stage("輸出 images/cam{i}/"):
            for c in cam_ids:
                s = sel[c]
                pos = {i: k for k, i in enumerate(rows_ok[c])}
                for i, r in enumerate(by_cam[c]):
                    m = meas[c][i]
                    k = pos.get(i)
                    keep = k is not None and bool(s.keep[k])
                    flags = ""
                    if m["ok"]:
                        flags = "".join(code for code, f in (("S", m["sat_ratio"] > P.saturated_max_ratio),
                                                             ("D", m["mean"] < P.dark_mean_min)) if f)
                    name = f"cam{c}/{image_name(r['t_s'])}" if keep else ""
                    med = float(s.local_median[k]) if k is not None else float("nan")
                    frames_out.append({
                        "cam": c, "segment": r["segment"], "frame": r["frame"], "t_s": round(r["t_s"], 6),
                        "window": int(s.window[k]) if k is not None else None,
                        "lap_var": m["lap_var"], "lap_rel_local": m["lap_var"] / med if m["ok"] and med > 0 else None,
                        "mean": m["mean"], "sat_ratio": m["sat_ratio"], "flags": flags, "keep": keep,
                        "reason": s.reason[k] if k is not None else f"無法解碼：{m['error']}", "file": name})
                    if keep:
                        out = ctx.run_dir / "images" / name
                        out.parent.mkdir(parents=True, exist_ok=True)
                        out.write_bytes(reader.read(f"{r['segment']}/cam{c}.mjpeg", r["offset"], r["bytes"]))
                        table.append(ImageRow(file=name, cam=c, t_s=round(r["t_s"], 6),
                                              segment=seg_number(str(r["segment"])), frame=r["frame"]))
    finally:
        reader.close()
    save_table(ctx.run_dir / IMAGE_TABLE, table)
    save_csv(ctx.run_dir / "frames.csv", frames_out, VIDEO_FRAMES_FIELDS)

    # ---- 時間軸圖 ----
    spans_by_cam = {c: recorded_spans(by_cam[c]) for c in cam_ids}
    per_cam_plot: dict[int, dict[str, np.ndarray]] = {}
    for c in cam_ids:
        ok, s = rows_ok[c], sel[c]
        per_cam_plot[c] = {"t": np.array([by_cam[c][i]["t_s"] for i in ok], float),
                           "lap": np.array([meas[c][i]["lap_var"] for i in ok], float),
                           "keep": s.keep, "thr": s.local_median * V.local_ratio}
    img = draw_timeline(per_cam_plot, [x for c in cam_ids for x in spans_by_cam[c]], V.max_gap_warn_s)
    if img is not None:
        imwrite(ctx.run_dir / "timeline.jpg", img)

    # ---- 門檻與 stats ----
    kept = {c: int(sel[c].keep.sum()) for c in cam_ids}
    gaps = {c: longest_gap(per_cam_plot[c]["t"][sel[c].keep], spans_by_cam[c]) for c in cam_ids}
    low = [f"cam{c} {kept[c]}" for c in cam_ids if kept[c] < V.min_kept_per_cam]
    long_gap = [f"cam{c} {g:.1f} 秒（從 {at:.1f} 秒起）" for c, (g, at) in gaps.items() if g > V.max_gap_warn_s]
    n_sat = sum("S" in f["flags"] for f in frames_out)
    n_dark = sum("D" in f["flags"] for f in frames_out)
    n_dec = sum(not m["ok"] for c in cam_ids for m in meas[c])
    ctx.check(f"每台保留 ≥ {V.min_kept_per_cam} 張", not low,
              "、".join(f"cam{c} {kept[c]} / {len(rows_ok[c])}" for c in cam_ids) + (f"（不足：{low}）" if low else ""))
    ctx.check(f"時間覆蓋：連續 > {V.max_gap_warn_s:g} 秒沒有保留影格", not long_gap,
              ("；".join(long_gap) + "（那段太模糊或畫面沒變，看 timeline.jpg）") if long_gap
              else "、".join(f"cam{c} 最長 {g:.1f} 秒" for c, (g, _at) in gaps.items()), warn_only=True)
    ctx.check("量測時無法解碼的影格", n_dec == 0, f"{n_dec} 張（ingest 已判定正常，不應發生）", warn_only=True)
    ctx.check(f"過曝（≥250 的像素 > {P.saturated_max_ratio:.0%}）的影像", n_sat == 0, f"{n_sat} 張（只標記）",
              warn_only=True)
    ctx.check(f"過暗（平均亮度 < {P.dark_mean_min:g}）的影像", n_dark == 0, f"{n_dark} 張（只標記）", warn_only=True)
    if cpu_retry:
        ctx.warn(f"GPU 不能解碼、改用 CPU 再試的影格 {cpu_retry} 張")

    rejected = {k: sum(1 for f in frames_out if not f["keep"] and f["reason"].startswith(p)) for k, p in REASON_KINDS}
    n_frames, n_kept = sum(n_valid.values()), sum(kept.values())
    stats: dict[str, Any] = {
        "mode": "video", "input_run": up.name,
        # raw_dir：同照片模式，上游是匯入的 run 時記錄絕對路徑
        "raw_dir": ingest_stats["raw_dir"] if allow_link else raw_dir.as_posix(),
        "cameras": cam_ids, "image_size": ingest_stats.get("image_size"), "profile": ingest_stats.get("profile"),
        "n_frames": n_frames, "n_frames_per_cam": {f"cam{c}": n_valid[c] for c in cam_ids},
        "n_kept": n_kept, "keep_ratio": n_kept / n_frames if n_frames else 0.0,
        "n_kept_per_cam": {f"cam{c}": kept[c] for c in cam_ids}, "n_images_kept": n_kept,
        "window_s": {f"cam{c}": sel[c].window_s for c in cam_ids},
        "rejected": rejected,
        "longest_gap_s": {f"cam{c}": {"gap_s": round(g, 3), "at_s": round(at, 3)} for c, (g, at) in gaps.items()},
        "sharpness": {f"cam{c}": {"median": float(np.median(per_cam_plot[c]["lap"])) if len(rows_ok[c]) else None}
                      for c in cam_ids},
        "n_saturated": n_sat, "n_dark": n_dark,
        "measure": {"device": device, "cpu_retry": cpu_retry, "n_decode_failed": n_dec},
        "images_dir": "images", "image_table": IMAGE_TABLE, "timeline": "timeline.jpg" if img is not None else None}
    log.info(f"保留 {n_kept}/{n_frames} 張（" + "、".join(f"cam{c} {kept[c]}" for c in cam_ids)
             + f"）→ {ctx.paths.rel(ctx.run_dir / 'images')}；剔除：小窗內較模糊 {rejected['window']}、"
             f"模糊 {rejected['blurry']}、畫面相同 {rejected['same']}、無法解碼 {rejected['decode']}")
    return stats
