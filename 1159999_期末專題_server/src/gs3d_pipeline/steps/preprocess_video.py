"""preprocess 錄影模式：從錄影挑出清晰的影格（ingest stats.json 的 mode: video，M6a）。

說明：docs/steps/preprocess.md 第 2 節。

    gs3d run preprocess --scene <scene> [--input-run <ingest 的 run>]
    gs3d run preprocess --scene <scene> --input-run <第 1 段> --input-run <第 2 段>     （多段錄影合併，M6d）

1. 量測：每台每張 ingest 判定正常的影格，GPU 批次解碼（nvJPEG；GPU 不能用時 CPU），
   算清晰度（縮到寬 thumb_width 的 Laplacian 變異數）、平均亮度、過曝比例，與寬 diff_width 的灰階小圖。
2–5. 挑影格（core/video.py 的 select_frames）：每 window_s 秒的小窗取最清晰的一張；比前後 local_window_s 秒
   中位數 × local_ratio 模糊的不要；畫面幾乎相同的只留較清晰的一張；每台超過 max_per_cam 張時小窗加大重算，
   再在最後兩個小窗長度之間二分搜尋（M6e）。
6. 過曝、過暗只標記。

輸出：images/cam<i>/<t_ms 補零 9 位>.jpg（從 .mjpeg 依索引切出的原始 bytes，不重新壓縮）、images.csv（影像清單）、
frames.csv（每張有效影格一列）、timeline.jpg、stats.json。
記憶體：小圖每張約 19 KB（160×120），10 分鐘兩台約 36,000 張 ≈ 0.7 GB。

程式來源：
  ① Python 標準函式庫 mmap；NumPy
  ② core/jpeg_gpu.py（GPU 量測）、core/video.py（select_frames、longest_gap）、core/image_table.py（images.csv）、
     core/plots.py（draw_timeline）、core/images.py（imwrite）；判定用的照片模式參數（blur_abs_min、dedupe_min_diff、
     saturated_max_ratio、dark_mean_min、thumb_width）同 steps/preprocess.py
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節第 2 項）；
     M6d（2026-12-15，PLAN.md 第 5.10 節）：多段錄影合併（order_sessions 的檢查與位移、各段各自挑影格、
     images.csv / frames.csv 的 session 欄、stats 的 sessions）；
     M6e（2026-12-16）：超過上限時的二分搜尋在 core/video.py（本檔只改 log 文字）；
     M9c（2026-12-19）：B0397 的錄影交給 steps/preprocess_video_quad.py（USB 的判定與輸出不變）
"""

from __future__ import annotations

import itertools
import mmap
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.image_table import IMAGE_TABLE, ImageRow, save_table
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.jpeg_gpu import measure_jpegs, pick_device
from gs3d_pipeline.core.plots import draw_timeline
from gs3d_pipeline.core.quad import MODEL
from gs3d_pipeline.core.video import Selection, longest_gap, merge_spans, seg_number, select_frames_parts
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import load_csv, read_json_or, save_csv

VIDEO_FRAMES_FIELDS = ["cam", "segment", "frame", "t_s", "window", "lap_var", "lap_rel_local", "mean", "sat_ratio",
                       "flags", "keep", "reason", "file", "session"]          # session：M6d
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


@dataclass(frozen=True)
class VideoSource:
    """一段錄影（一個 ingest run）。offset_s：合併多段時加到 t_s 的位移（M6d；單段為 0）。"""
    up: Path
    stats: Mapping[str, Any]
    raw_dir: Path
    allow_link: bool
    name: str
    offset_s: float = 0.0


def raw_dir_record(src: VideoSource) -> str:
    """stats 記錄的 raw_dir：同照片模式，上游是匯入的 run 時記錄絕對路徑。"""
    return str(src.stats["raw_dir"]) if src.allow_link else src.raw_dir.as_posix()


def session_started(src: VideoSource) -> datetime | None:
    """錄影開始的時間：ingest stats 的 session_summary.started；沒有時 raw 資料夾 session.json 的 created。"""
    summary = src.stats.get("session_summary")
    value = summary.get("started") if isinstance(summary, Mapping) else None
    if not value:
        sj = read_json_or(src.raw_dir / "session.json", {})
        value = sj.get("created") if isinstance(sj, Mapping) else None
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def focus_readback(src: VideoSource) -> dict[str, Any]:
    """各台對焦的讀回值（raw 資料夾 session.json 的 controls.cam<i>.readback.focus_absolute）。"""
    sj = read_json_or(src.raw_dir / "session.json", {})
    ctl = sj.get("controls") if isinstance(sj, Mapping) else None
    out: dict[str, Any] = {}
    for c in src.stats.get("cameras") or []:
        d = ctl.get(f"cam{c}") if isinstance(ctl, Mapping) else None
        rb = d.get("readback") if isinstance(d, Mapping) else None
        out[f"cam{c}"] = rb.get("focus_absolute") if isinstance(rb, Mapping) else None
    return out


def rig_sha(up: Path) -> str | None:
    """ingest run 用的 rig.yaml 的 SHA-256（manifest.json 的 config.sources.rig.sha256）。"""
    man = read_json_or(up / "manifest.json", {})
    try:
        return str(man["config"]["sources"]["rig"]["sha256"])
    except (KeyError, TypeError):
        return None


def order_sessions(sources: Sequence[VideoSource]) -> list[VideoSource]:
    """多段錄影（M6d）：合併前檢查（不符 → InputError）、依開始時間排序、算位移（第一段為 0）。"""
    bad = [s.up.name for s in sources if s.stats.get("mode") != "video"]
    if bad:
        raise InputError(f"只有錄影模式的 ingest run 可以合併；不是錄影的：{', '.join(bad)}")
    first = sources[0]
    for key, label in (("scene", "場景"), ("profile", "profile"), ("cameras", "相機"), ("image_size", "影像尺寸"),
                       ("fps_setting", "fps 設定")):
        vals = {s.up.name: s.stats.get(key) for s in sources}
        if any(v != first.stats.get(key) for v in vals.values()):
            raise InputError(f"各段的{label}不同，不能合併：" + "、".join(f"{k} {v}" for k, v in vals.items()))
    focus = {s.up.name: focus_readback(s) for s in sources}
    if any(f != focus[first.up.name] for f in focus.values()):
        raise InputError("各段的對焦讀回值不同（內參不同），不能合併："
                         + "、".join(f"{k} {v}" for k, v in focus.items()))
    shas = {s.up.name: rig_sha(s.up) for s in sources}
    if any(v != shas[first.up.name] for v in shas.values()):
        raise InputError("各段 ingest 用的 rig.yaml 不同（SHA-256），不能合併："
                         + "、".join(f"{k} {(v or '—')[:12]}" for k, v in shas.items()))
    names = [s.name for s in sources]
    if len(set(names)) != len(names):
        raise InputError(f"同一段錄影指定了兩次（session 名稱重複）：{', '.join(names)}")
    started: dict[str, datetime] = {}
    for s in sources:
        st = session_started(s)
        if st is None:
            raise InputError(f"{s.up.name}：找不到錄影開始的時間（ingest stats 的 session_summary.started、"
                             "raw 資料夾 session.json 的 created）")
        started[s.up.name] = st
    srt = sorted(sources, key=lambda s: (started[s.up.name], s.name))
    t0 = started[srt[0].up.name]
    return [replace(s, offset_s=round((started[s.up.name] - t0).total_seconds(), 3)) for s in srt]


def check_no_overlap(sources: Sequence[VideoSource],
                     by_cam: Sequence[Mapping[int, Sequence[Mapping[str, Any]]]]) -> None:
    """位移後各段的 [最早, 最晚] 影格不可重疊（M6d）；重疊 → InputError。"""
    spans = []
    for src, bc in zip(sources, by_cam, strict=True):
        ts = [r["t_s"] for rows in bc.values() for r in rows]
        if ts:
            spans.append((src.name, src.offset_s + min(ts), src.offset_s + max(ts)))
    for (na, _a0, a1), (nb, b0, _b1) in itertools.pairwise(spans):
        if b0 <= a1:
            raise InputError(f"錄影 {na} 與 {nb} 的時間重疊（{na} 到 {a1:.1f} 秒、{nb} 從 {b0:.1f} 秒開始）；"
                             "同一段錄影 ingest 了兩次，或開始時間不對")


def run_video(ctx: StepContext, cfg: Gs3dConfig, up: Path, ingest_stats: Mapping[str, Any], raw_dir: Path,
              allow_link: bool) -> dict[str, Any]:
    """單段錄影（M6a）。

    allow_link：上游不是匯入的 run（同照片模式；錄影的影像一律新寫入，只影響 stats 的 raw_dir 寫法）。
    """
    src = VideoSource(up, ingest_stats, raw_dir, allow_link, name=str(ingest_stats.get("session") or ""))
    return run_video_sessions(ctx, cfg, [src])


def run_video_sessions(ctx: StepContext, cfg: Gs3dConfig, sources: Sequence[VideoSource]) -> dict[str, Any]:
    """一段或多段錄影（M6d）。多段時先 order_sessions（檢查、排序、位移）；單段時與 M6d 之前的 run_video 相同。

    B0397（ingest stats 的 camera: B0397，M9c）交給 steps/preprocess_video_quad.py（整張 4 合 1 一起挑）。
    """
    if any(s.stats.get("camera") == MODEL for s in sources):
        if not all(s.stats.get("camera") == MODEL for s in sources):
            raise InputError("B0397 的錄影不能和 USB 相機的錄影合併：" + "、".join(
                f"{s.up.name} {s.stats.get('camera') or 'USB'}" for s in sources))
        from gs3d_pipeline.steps.preprocess_video_quad import run_quad_video_sessions  # 避免循環 import

        return run_quad_video_sessions(ctx, cfg, sources)
    P = cfg.params.preprocess
    V = P.video
    log = ctx.log
    multi = len(sources) > 1
    if multi:
        sources = order_sessions(sources)
    first = sources[0]
    cam_ids = [int(c) for c in first.stats["cameras"]]
    # by_cam[j][c]：第 j 段 c 台的有效影格（t_s 是該段自己的時間；輸出時加上位移）
    by_cam = [frames_by_cam(load_csv(s.up / "manifest.csv"), cam_ids) for s in sources]
    if multi:
        check_no_overlap(sources, by_cam)
    n_valid = {c: sum(len(bc[c]) for bc in by_cam) for c in cam_ids}
    for src, bc in zip(sources, by_cam, strict=True):
        log.info(f"影像來源（錄影）：{ctx.paths.rel(src.raw_dir)}（{src.stats.get('n_segments')} 個片段、"
                 f"相機 {cam_ids}、有效影格 {sum(len(v) for v in bc.values())} 張）"
                 + (f"；session {src.name}，位移 {src.offset_s:.3f} 秒" if multi else ""))
    device = pick_device(prefer_gpu=True)
    log.info(f"量測：{'GPU（nvJPEG）' if device == 'cuda' else 'CPU（OpenCV；GPU 不能用）'}，每批 {V.decode_batch} 張")
    J = range(len(sources))

    # ---- 1. 量測 ----
    meas: list[dict[int, list[dict[str, Any]]]] = [{} for _ in J]
    cpu_retry = 0
    readers = [MjpegReader(src.raw_dir) for src in sources]
    try:
        with ctx.stage("量測清晰度與曝光（GPU）" if device == "cuda" else "量測清晰度與曝光（CPU）"):
            for c in cam_ids:
                for j in J:
                    meas[j][c], nr = measure_cam(readers[j], by_cam[j][c], P.thumb_width, V.diff_width, device,
                                                 V.decode_batch)
                    cpu_retry += nr

        # ---- 2–5. 挑影格（多段：各段各自挑，上限合計、小窗一起加大；core/video.select_frames_parts）----
        sel: list[dict[int, Selection]] = [{} for _ in J]
        rows_ok: list[dict[int, list[int]]] = [{} for _ in J]
        for c in cam_ids:
            parts = []
            for j in J:
                ok = [i for i, m in enumerate(meas[j][c]) if m["ok"]]
                rows_ok[j][c] = ok
                parts.append(([by_cam[j][c][i]["t_s"] for i in ok], [meas[j][c][i]["lap_var"] for i in ok],
                              [meas[j][c][i]["small"] for i in ok]))
            sels = select_frames_parts(parts, window_s=V.window_s, abs_min=P.blur_abs_min,
                                       local_window_s=V.local_window_s, local_ratio=V.local_ratio,
                                       dedupe_min_diff=P.dedupe_min_diff, max_keep=V.max_per_cam)
            for j in J:
                sel[j][c] = sels[j]
            s0 = sels[0]
            n_ok_c = sum(len(rows_ok[j][c]) for j in J)
            n_keep = sum(int(x.keep.sum()) for x in sels)
            log.info(f"cam{c}：有效 {n_ok_c} 張 → 保留 {n_keep} 張（小窗 {s0.window_s:.3f} 秒"
                     + (f"，超過上限重算 {s0.n_rounds - 1} 次（加大與二分搜尋）" if s0.n_rounds > 1 else "") + "）"
                     + ("；各段 " + "、".join(f"{sources[j].name} {int(sels[j].keep.sum())}" for j in J)
                        if multi else ""))

        # ---- 6. 輸出影像、清單、frames.csv ----
        table: list[ImageRow] = []
        frames_out: list[dict[str, Any]] = []
        with ctx.stage("輸出 images/cam{i}/"):
            for c in cam_ids:
                for j in J:
                    s, off, sname = sel[j][c], sources[j].offset_s, sources[j].name
                    pos = {i: k for k, i in enumerate(rows_ok[j][c])}
                    for i, r in enumerate(by_cam[j][c]):
                        m = meas[j][c][i]
                        k = pos.get(i)
                        keep = k is not None and bool(s.keep[k])
                        flags = ""
                        if m["ok"]:
                            flags = "".join(code for code, f in (("S", m["sat_ratio"] > P.saturated_max_ratio),
                                                                 ("D", m["mean"] < P.dark_mean_min)) if f)
                        t = r["t_s"] + off                    # 合併後的時間（單段 off = 0，值不變）
                        name = f"cam{c}/{image_name(t)}" if keep else ""
                        med = float(s.local_median[k]) if k is not None else float("nan")
                        frames_out.append({
                            "cam": c, "segment": r["segment"], "frame": r["frame"], "t_s": round(t, 6),
                            "window": int(s.window[k]) if k is not None else None,
                            "lap_var": m["lap_var"],
                            "lap_rel_local": m["lap_var"] / med if m["ok"] and med > 0 else None,
                            "mean": m["mean"], "sat_ratio": m["sat_ratio"], "flags": flags, "keep": keep,
                            "reason": s.reason[k] if k is not None else f"無法解碼：{m['error']}", "file": name,
                            "session": sname})
                        if keep:
                            out = ctx.run_dir / "images" / name
                            if out.exists():                  # 位移後同名（時間重疊）：order_sessions 已擋，不應發生
                                raise InputError(f"影像檔名重複：{name}（各段時間重疊）")
                            out.parent.mkdir(parents=True, exist_ok=True)
                            out.write_bytes(readers[j].read(f"{r['segment']}/cam{c}.mjpeg", r["offset"], r["bytes"]))
                            table.append(ImageRow(file=name, cam=c, t_s=round(t, 6),
                                                  segment=seg_number(str(r["segment"])), frame=r["frame"],
                                                  session=sname or None))
    finally:
        for rd in readers:
            rd.close()
    save_table(ctx.run_dir / IMAGE_TABLE, table)
    save_csv(ctx.run_dir / "frames.csv", frames_out, VIDEO_FRAMES_FIELDS)

    # ---- 時間軸圖（多段：位移後接在一起；段與段之間沒有錄影，畫深灰底）----
    spans_by_cam = {c: merge_spans([(a + sources[j].offset_s, b + sources[j].offset_s)
                                    for j in J for a, b in recorded_spans(by_cam[j][c])]) for c in cam_ids}
    per_cam_plot: dict[int, dict[str, np.ndarray]] = {}
    keep_by_cam: dict[int, np.ndarray] = {}
    for c in cam_ids:
        keep_by_cam[c] = np.concatenate([sel[j][c].keep for j in J])
        per_cam_plot[c] = {
            "t": np.array([by_cam[j][c][i]["t_s"] + sources[j].offset_s for j in J for i in rows_ok[j][c]], float),
            "lap": np.array([meas[j][c][i]["lap_var"] for j in J for i in rows_ok[j][c]], float),
            "keep": keep_by_cam[c],
            "thr": np.concatenate([sel[j][c].local_median for j in J]) * V.local_ratio}
    img = draw_timeline(per_cam_plot, [x for c in cam_ids for x in spans_by_cam[c]], V.max_gap_warn_s)
    if img is not None:
        imwrite(ctx.run_dir / "timeline.jpg", img)

    # ---- 門檻與 stats ----
    kept = {c: int(keep_by_cam[c].sum()) for c in cam_ids}
    gaps = {c: longest_gap(per_cam_plot[c]["t"][keep_by_cam[c]], spans_by_cam[c]) for c in cam_ids}
    low = [f"cam{c} {kept[c]}" for c in cam_ids if kept[c] < V.min_kept_per_cam]
    long_gap = [f"cam{c} {g:.1f} 秒（從 {at:.1f} 秒起）" for c, (g, at) in gaps.items() if g > V.max_gap_warn_s]
    n_sat = sum("S" in f["flags"] for f in frames_out)
    n_dark = sum("D" in f["flags"] for f in frames_out)
    n_dec = sum(not m["ok"] for j in J for c in cam_ids for m in meas[j][c])
    n_ok = {c: sum(len(rows_ok[j][c]) for j in J) for c in cam_ids}
    ctx.check(f"每台保留 ≥ {V.min_kept_per_cam} 張", not low,
              "、".join(f"cam{c} {kept[c]} / {n_ok[c]}" for c in cam_ids) + (f"（不足：{low}）" if low else ""))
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
        "mode": "video", "input_run": first.up.name,
        # raw_dir：同照片模式，上游是匯入的 run 時記錄絕對路徑（多段時是第一段的；各段的見 sessions）
        "raw_dir": raw_dir_record(first),
        "cameras": cam_ids, "image_size": first.stats.get("image_size"), "profile": first.stats.get("profile"),
        "n_frames": n_frames, "n_frames_per_cam": {f"cam{c}": n_valid[c] for c in cam_ids},
        "n_kept": n_kept, "keep_ratio": n_kept / n_frames if n_frames else 0.0,
        "n_kept_per_cam": {f"cam{c}": kept[c] for c in cam_ids}, "n_images_kept": n_kept,
        "window_s": {f"cam{c}": sel[0][c].window_s for c in cam_ids},
        "rejected": rejected,
        "longest_gap_s": {f"cam{c}": {"gap_s": round(g, 3), "at_s": round(at, 3)} for c, (g, at) in gaps.items()},
        "sharpness": {f"cam{c}": {"median": float(np.median(per_cam_plot[c]["lap"])) if n_ok[c] else None}
                      for c in cam_ids},
        "n_saturated": n_sat, "n_dark": n_dark,
        "measure": {"device": device, "cpu_retry": cpu_retry, "n_decode_failed": n_dec},
        "images_dir": "images", "image_table": IMAGE_TABLE, "timeline": "timeline.jpg" if img is not None else None,
        # 各段（M6d；單段也有一筆，offset_s 為 0）：sfm → align → train 依 offset_s 切各段的整段留出
        "sessions": [{"session": src.name, "input_run": src.up.name, "raw_dir": raw_dir_record(src),
                      "offset_s": src.offset_s, "duration_s": src.stats.get("duration_s"),
                      "n_frames": sum(len(v) for v in by_cam[j].values()),
                      "n_kept_per_cam": {f"cam{c}": int(sel[j][c].keep.sum()) for c in cam_ids}}
                     for j, src in enumerate(sources)]}
    if multi:
        stats["input_runs"] = [src.up.name for src in sources]
    log.info(f"保留 {n_kept}/{n_frames} 張（" + "、".join(f"cam{c} {kept[c]}" for c in cam_ids)
             + f"）→ {ctx.paths.rel(ctx.run_dir / 'images')}；剔除：小窗內較模糊 {rejected['window']}、"
             f"模糊 {rejected['blurry']}、畫面相同 {rejected['same']}、無法解碼 {rejected['decode']}")
    return stats
