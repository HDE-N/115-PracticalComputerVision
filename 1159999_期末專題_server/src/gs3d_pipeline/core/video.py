"""錄影 session（Pi 專案 P3 格式）的純函式：索引、掉幀、兩台重疊、挑影格、時間覆蓋（M6a）。

錄影格式（../1159999_期末專題_pi/PLAN.md 第 8.3 節）：
  <session>/session.json（mode: video、t0_ns、segment_s、stream.fps…）
  <session>/seg_NNNN/cam<i>.mjpeg   JPEG 原始 bytes 依序相接（EOI 之後補的 0 保留）
  <session>/seg_NNNN/cam<i>.csv     frame,t_ns,t_read_ns,offset,bytes（t_ns 是採用的時間戳，兩台同一個時鐘）
  <session>/seg_NNNN/segment.json、SHA256SUMS（片段正常結束時才有）

函式都不讀寫 run 資料夾，沒有隨機；select_frames 的輸入是量測結果（不讀影像）。

程式來源：
  ① NumPy；Python 標準函式庫 csv、itertools
  ② 掉幀算法同 Pi 專案 pi_rig/recorder.py 的 gap_drops / GapStats（PLAN.md 第 8.4 節，2026-12-13 使用者決定）：
     相鄰間隔 > 1.5 T 時，掉幀數 = round(間隔 / T) − 1；比例 = 掉幀數 /（影格數 + 掉幀數）
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節）：索引檢查、兩台重疊比例、
     挑影格（小窗、局部清晰度、去重複、上限）、時間覆蓋；
     M6d（2026-12-15）：select_frames_parts（多段錄影各段各自挑、上限合計、小窗一起加大）；
     M6e（2026-12-16）：grow_window（超過上限後在最後兩個小窗長度之間二分搜尋，最多 8 次）；
     M9c（2026-12-19，PLAN.md 第 5.25 節決定 2）：quad_scores（B0397 的 4 合 1 逐格判定模糊、分數取最差的一格）、
     select_frames / select_frames_parts 的 blur（已判定的模糊原因；省略時結果不變）
"""

from __future__ import annotations

import csv
import itertools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

import numpy as np

SEG_PREFIX = "seg_"
CSV_COLUMNS = ("frame", "t_ns", "t_read_ns", "offset", "bytes")


def seg_number(name: str) -> int | None:
    """片段資料夾名稱 → 編號（seg_0003 → 3）；不是片段資料夾時 None。"""
    if not name.startswith(SEG_PREFIX):
        return None
    tail = name[len(SEG_PREFIX):]
    return int(tail) if tail.isdigit() else None


# ================================================================ 索引
@dataclass
class FrameIndex:
    """一台相機一個片段的索引（只含可用的列）。"""

    frame: np.ndarray                      # int64
    t_ns: np.ndarray                       # int64
    t_read_ns: np.ndarray                  # int64
    offset: np.ndarray                     # int64
    nbytes: np.ndarray                     # int64
    n_beyond: int = 0                      # offset + bytes 超過 .mjpeg 長度而不用的列（斷電時最後幾張）
    n_bad_rows: int = 0                    # 欄位不完整或不是整數的列（斷電時寫一半的最後一列）
    holes: list[int] = field(default_factory=list)   # 和上一張沒有首尾相接（空洞或重疊）的影格序號

    def __len__(self) -> int:
        return len(self.frame)


def read_index(csv_path: Path, mjpeg_size: int) -> FrameIndex:
    """讀 cam<i>.csv。只保留 offset + bytes ≤ mjpeg_size 的列；檢查相鄰兩列首尾相接（第一列從 0 開始）。"""
    vals: list[tuple[int, ...]] = []
    n_bad = 0
    with open(csv_path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if header is None or tuple(h.strip() for h in header) != CSV_COLUMNS:
            raise ValueError(f"{Path(csv_path).name} 的標題列不是 {','.join(CSV_COLUMNS)}：{header}")
        for row in reader:
            if len(row) != len(CSV_COLUMNS) or not all(x.strip().lstrip("-").isdigit() for x in row):
                n_bad += 1
                continue
            vals.append(tuple(int(x) for x in row))
    arr = np.array(vals, np.int64).reshape(-1, len(CSV_COLUMNS))
    ok = (arr[:, 3] >= 0) & (arr[:, 4] > 0) & (arr[:, 3] + arr[:, 4] <= mjpeg_size)
    n_beyond = int((~ok).sum())
    arr = arr[ok]
    holes: list[int] = []
    if len(arr):
        expect = np.concatenate([[0], arr[:-1, 3] + arr[:-1, 4]])
        holes = [int(x) for x in arr[arr[:, 3] != expect, 0]]
    return FrameIndex(frame=arr[:, 0], t_ns=arr[:, 1], t_read_ns=arr[:, 2], offset=arr[:, 3], nbytes=arr[:, 4],
                      n_beyond=n_beyond, n_bad_rows=n_bad, holes=holes)


# ================================================================ 時間
def gap_drops(gap_ns: float, period_ns: float) -> int:
    """一個間隔的掉幀數：間隔 > 1.5 T 時 round(間隔 / T) − 1，否則 0（同 Pi 端）。"""
    return round(gap_ns / period_ns) - 1 if gap_ns > 1.5 * period_ns else 0


def gap_stats(t_ns: Sequence[int] | np.ndarray, period_ns: float, prev_ns: int | None = None) -> dict[str, Any]:
    """一串時間戳的影格數、實際 fps、掉幀、最大間隔、不遞增次數（同 Pi 端 GapStats；不四捨五入）。

    prev_ns：上一個相鄰片段最後一張的時間戳；和這段第一張的間隔算在這段（同 Pi 端）。
    """
    t = [int(x) for x in t_ns]
    seq = ([prev_ns] if prev_ns is not None else []) + t
    drops, max_gap, non_inc = 0, 0, 0
    for a, b in itertools.pairwise(seq):
        gap = b - a
        if gap <= 0:
            non_inc += 1
        else:
            drops += gap_drops(gap, period_ns)
            max_gap = max(max_gap, gap)
    n = len(t)
    dur = (t[-1] - t[0]) / 1e9 if n >= 2 else 0.0
    return {"frames": n, "first_t_ns": t[0] if n else None, "last_t_ns": t[-1] if n else None,
            "duration_s": dur, "fps": (n - 1) / dur if dur > 0 else 0.0,
            "drops": drops, "drop_ratio": drops / (n + drops) if n + drops else 0.0,
            "max_gap_ms": max_gap / 1e6,
            "gap_from_prev_ms": None if prev_ns is None or not n else (t[0] - prev_ns) / 1e6,
            "non_increasing": non_inc}


def merge_spans(spans: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """合併重疊的時間區間，依開始時間排序。"""
    out: list[tuple[float, float]] = []
    for a, b in sorted((float(a), float(b)) for a, b in spans if b > a):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _length(spans: Sequence[tuple[float, float]]) -> float:
    return float(sum(b - a for a, b in spans))


def _intersect(a: Sequence[tuple[float, float]], b: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    i = j = 0
    while i < len(a) and j < len(b):
        lo, hi = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if hi > lo:
            out.append((lo, hi))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return out


def overlap_ratio(spans_by_cam: Mapping[int, Sequence[tuple[float, float]]]) -> float:
    """所有相機都在錄的時間 / 任一台在錄的時間（區間是各台各片段的 [第一張, 最後一張]）。只有一台時 = 1。"""
    merged = [merge_spans(s) for s in spans_by_cam.values()]
    if not merged:
        return 0.0
    union = merge_spans([x for m in merged for x in m])
    total = _length(union)
    if total <= 0:
        return 0.0
    inter = merged[0]
    for m in merged[1:]:
        inter = _intersect(inter, m)
    return _length(inter) / total


def longest_gap(t_kept: Sequence[float] | np.ndarray, spans: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """在錄影的時間區間內，最長的「沒有保留影格」的區段 →（長度秒, 開始秒）。區間之間的空檔不算。"""
    t = np.sort(np.asarray(t_kept, float))
    best, at = 0.0, 0.0
    for a, b in merge_spans(spans):
        inside = t[(t >= a) & (t <= b)]
        pts = np.concatenate([[a], inside, [b]])
        gaps = np.diff(pts)
        if len(gaps) and gaps.max() > best:
            k = int(gaps.argmax())
            best, at = float(gaps[k]), float(pts[k])
    return best, at


# ================================================================ 挑影格
@dataclass
class Selection:
    keep: np.ndarray                       # bool，每張影格是否保留
    reason: list[str]                      # 不保留的原因（保留的是 ""）
    window: np.ndarray                     # int，每張影格所在的小窗編號（以最後的小窗長度計）
    window_s: float                        # 最後的小窗長度（超過上限時會加大）
    local_median: np.ndarray               # float，局部清晰度中位數（只算候選，其他為 nan）
    n_rounds: int                          # 計算的次數（1 = 沒有超過上限；M6e 起含二分搜尋的次數）


def local_medians(t_s: np.ndarray, lap: np.ndarray, idx: Sequence[int], half_window_s: float) -> dict[int, float]:
    """idx 中每張影格前後 half_window_s 秒內所有影格清晰度的中位數（t_s 已排序）。"""
    out: dict[int, float] = {}
    for i in idx:
        lo = int(np.searchsorted(t_s, t_s[i] - half_window_s, side="left"))
        hi = int(np.searchsorted(t_s, t_s[i] + half_window_s, side="right"))
        out[int(i)] = float(np.median(lap[lo:hi]))
    return out


R = TypeVar("R")


def grow_window(run: Callable[[float], R], count: Callable[[R], int], *, window_s: float, max_keep: int,
                grow: float, max_rounds: int, bisect_rounds: int) -> tuple[R, int]:
    """小窗長度的搜尋：回傳（結果, 計算次數）。

    1. 從 window_s 開始，保留張數 > max_keep 時小窗乘 grow 倍重算（最多 max_rounds 次；到了仍超過時回傳最後一次）。
    2. M6e：曾經超過上限時，在最後兩個小窗長度（超過的、沒超過的）之間二分搜尋 bisect_rounds 次，
       取「保留張數 ≤ max_keep」中最多的那個（一樣多時取小窗較短的）。第一次就沒超過時不搜尋（結果同 M6e 之前）。
    """
    w = float(window_s)
    prev: float | None = None
    rounds = 0
    while True:
        rounds += 1
        r = run(w)
        if count(r) <= max_keep:
            break
        if rounds >= max_rounds:
            return r, rounds
        prev, w = w, w * grow
    if prev is None:
        return r, rounds
    lo, hi, best, n_best, w_best = prev, w, r, count(r), w
    for _ in range(bisect_rounds):
        mid = (lo + hi) / 2
        rounds += 1
        rm = run(mid)
        n_mid = count(rm)
        if n_mid <= max_keep:
            hi = mid
            if n_mid > n_best or (n_mid == n_best and mid < w_best):
                best, n_best, w_best = rm, n_mid, mid
        else:
            lo = mid
    return best, rounds


def quad_scores(t_s: Sequence[float] | np.ndarray, laps: np.ndarray, cams: Sequence[int], *, abs_min: float,
                local_window_s: float, local_ratio: float) -> tuple[np.ndarray, list[str], np.ndarray]:
    """B0397 的 4 合 1（M9c，PLAN.md 第 5.25 節決定 2）：laps = 每張每格的清晰度（張數 × 格數，依時間排序）。

    - 每格的局部中位數：該格前後 local_window_s 秒內所有影格清晰度的中位數（同 select_frames 的第 2 步）。
    - 模糊：任何一格 < abs_min，或 < 該格局部中位數 × local_ratio → 整張模糊（原因寫第一個不合格的格）。
    - 分數 = 4 格中最差的一格（各格清晰度 ÷ 該格局部中位數）。
    回傳（分數, 每張的模糊原因（"" = 不模糊）, 每格局部中位數（張數 × 格數））。
    """
    t = np.asarray(t_s, float)
    v = np.asarray(laps, float).reshape(len(t), len(cams))
    med = np.zeros_like(v)
    for k in range(len(cams)):
        m = local_medians(t, v[:, k], range(len(t)), local_window_s)
        med[:, k] = [m[i] for i in range(len(t))]
    with np.errstate(divide="ignore", invalid="ignore"):
        rel = np.where(med > 0, v / np.where(med > 0, med, 1.0), np.inf)
    score = rel.min(axis=1) if len(t) else np.zeros(0)
    reasons: list[str] = []
    for i in range(len(t)):
        why = ""
        for k, c in enumerate(cams):
            if v[i, k] < abs_min:
                why = f"模糊（cam{c} 清晰度 {v[i, k]:.1f} < 絕對下限 {abs_min:g}）"
            elif v[i, k] < med[i, k] * local_ratio:
                why = (f"模糊（cam{c} 清晰度 {v[i, k]:.1f} < 前後 {local_window_s:g} 秒中位數 "
                       f"{med[i, k]:.1f} × {local_ratio:g}）")
            if why:
                break
        reasons.append(why)
    return score, reasons, med


def select_frames(t_s: Sequence[float] | np.ndarray, lap: Sequence[float] | np.ndarray,
                  small: Sequence[np.ndarray] | None, *, window_s: float, abs_min: float, local_window_s: float,
                  local_ratio: float, dedupe_min_diff: float, max_keep: int, grow: float = 1.25,
                  max_rounds: int = 60, med_cache: dict[int, float] | None = None,
                  bisect_rounds: int = 8, blur: Sequence[str] | None = None) -> Selection:
    """一台相機的挑影格（PLAN.md 第 5.8 節第 2 項的第 2–5 步）。輸入依時間排序。

    1. 小窗：依 t_s 切成 window_s 的小窗，每窗取清晰度（lap）最高的一張當候選。
    2. 局部清晰度：候選的 lap < abs_min，或 < 前後 local_window_s 秒內所有影格的中位數 × local_ratio → 模糊，不要。
    3. 去重複：和上一張保留的影格比，小圖（small）的平均灰階絕對差 < dedupe_min_diff → 畫面沒變；
       兩張只留較清晰的（新的較清晰就換掉舊的）。small 為 None 或 dedupe_min_diff ≤ 0 時不做。
    4. 保留張數 > max_keep 時，小窗乘 grow 倍，從第 1 步重算；之後在最後兩個長度之間二分搜尋（grow_window，M6e）。
    med_cache：局部中位數的快取（同一組輸入重複呼叫時傳同一個 dict，M6d 的 select_frames_parts 用）；
    省略時每次呼叫各自一個（同 M6d 之前）。
    blur（M9c）：每張已判定的模糊原因（"" = 不模糊；quad_scores 的結果）。給了時第 2 步改用它，lap 是分數；
    省略時同 M9c 之前。
    """
    t = np.asarray(t_s, float)
    v = np.asarray(lap, float)
    n = len(t)
    if n and np.any(np.diff(t) < 0):
        raise ValueError("t_s 必須依時間排序")
    if blur is not None and len(blur) != n:
        raise ValueError("blur 的張數和 t_s 不同")
    cache: dict[int, float] = {} if med_cache is None else med_cache

    def run(w: float) -> Selection:
        return _select_once(t, v, small, w, abs_min=abs_min, local_window_s=local_window_s, local_ratio=local_ratio,
                            dedupe_min_diff=dedupe_min_diff, med_cache=cache, blur=blur)

    sel, rounds = grow_window(run, lambda s: int(s.keep.sum()), window_s=window_s, max_keep=max_keep, grow=grow,
                              max_rounds=max_rounds, bisect_rounds=bisect_rounds)
    sel.n_rounds = rounds
    med = np.full(n, np.nan)                     # 局部中位數：所有計算過的候選（含其他小窗長度時的）
    for i, m in cache.items():
        med[i] = m
    sel.local_median = med
    return sel


def _select_once(t: np.ndarray, v: np.ndarray, small: Sequence[np.ndarray] | None, w: float, *, abs_min: float,
                 local_window_s: float, local_ratio: float, dedupe_min_diff: float,
                 med_cache: dict[int, float], blur: Sequence[str] | None = None) -> Selection:
    """select_frames 的第 1–3 步（一個小窗長度算一次）；local_median、n_rounds 由呼叫端填。

    blur 給了時（M9c），第 2 步改用每張已判定的模糊原因。
    """
    n = len(t)
    win = np.floor(t / w).astype(np.int64) if n else np.zeros(0, np.int64)
    reason = ["同一小窗有更清晰的影格"] * n
    keep = np.zeros(n, bool)
    # 1. 每窗最清晰的一張（同分取較早的）
    cand: list[int] = []
    start = 0
    while start < n:
        end = start
        while end < n and win[end] == win[start]:
            end += 1
        cand.append(start + int(np.argmax(v[start:end])))
        start = end
    # 2. 局部清晰度
    sharp: list[int] = []
    if blur is not None:                                   # M9c：4 合 1 的模糊已逐格判定（quad_scores）
        for i in cand:
            if blur[i]:
                reason[i] = blur[i]
            else:
                sharp.append(i)
        cand = []
    need = [i for i in cand if i not in med_cache]
    med_cache.update(local_medians(t, v, need, local_window_s))
    for i in cand:
        m = med_cache[i]
        if v[i] < abs_min:
            reason[i] = f"模糊（清晰度 {v[i]:.1f} < 絕對下限 {abs_min:g}）"
        elif v[i] < m * local_ratio:
            reason[i] = f"模糊（清晰度 {v[i]:.1f} < 前後 {local_window_s:g} 秒中位數 {m:.1f} × {local_ratio:g}）"
        else:
            sharp.append(i)
    # 3. 去重複（相機停著時只留最清晰的一張）
    kept: list[int] = []
    for i in sharp:
        if kept and small is not None and dedupe_min_diff > 0:
            j = kept[-1]
            diff = float(np.abs(small[i].astype(np.float32) - small[j].astype(np.float32)).mean())
            if diff < dedupe_min_diff:
                if v[i] > v[j]:
                    reason[j] = f"畫面與 t={t[i]:.3f}s 幾乎相同（差異 {diff:.2f}），留較清晰的那張"
                    kept[-1] = i
                else:
                    reason[i] = f"畫面與 t={t[j]:.3f}s 幾乎相同（差異 {diff:.2f}），留較清晰的那張"
                continue
        kept.append(i)
    for i in kept:
        keep[i] = True
        reason[i] = ""
    return Selection(keep=keep, reason=reason, window=win, window_s=w, local_median=np.full(n, np.nan), n_rounds=1)


SelectPart = tuple[Sequence[float] | np.ndarray, Sequence[float] | np.ndarray, Sequence[np.ndarray] | None]


def select_frames_parts(parts: Sequence[SelectPart], *, window_s: float, abs_min: float, local_window_s: float,
                        local_ratio: float, dedupe_min_diff: float, max_keep: int, grow: float = 1.25,
                        max_rounds: int = 60, bisect_rounds: int = 8,
                        blurs: Sequence[Sequence[str]] | None = None) -> list[Selection]:
    """一台相機分幾段錄影時的挑影格（M6d）：parts = 每段的 (t_s, lap, small)，各段的 t_s 各自依時間排序。

    第 1–3 步（小窗、局部清晰度、去重複）各段各自做、不跨段；第 4 步的上限 max_keep 以各段合計，
    超過時各段的小窗一起乘 grow 倍重算，再二分搜尋（grow_window，M6e；各段同一個小窗長度）。
    只有一段時 = [select_frames(...)]（完全相同）。
    blurs（M9c）：每段的模糊原因（select_frames 的 blur）；省略時同 M9c 之前。
    """
    opts: dict[str, Any] = {"abs_min": abs_min, "local_window_s": local_window_s, "local_ratio": local_ratio,
                            "dedupe_min_diff": dedupe_min_diff}
    bl: list[Sequence[str] | None] = list(blurs) if blurs is not None else [None] * len(parts)
    if len(bl) != len(parts):
        raise ValueError("blurs 的段數和 parts 不同")
    if len(parts) == 1:
        t, v, s = parts[0]
        return [select_frames(t, v, s, window_s=window_s, max_keep=max_keep, grow=grow, max_rounds=max_rounds,
                              bisect_rounds=bisect_rounds, blur=bl[0], **opts)]
    caches: list[dict[int, float]] = [{} for _ in parts]

    def run(w: float) -> list[Selection]:
        return [select_frames(t, v, s, window_s=w, max_keep=len(t), max_rounds=1, med_cache=caches[k], blur=bl[k],
                              **opts)
                for k, (t, v, s) in enumerate(parts)]

    sels, rounds = grow_window(run, lambda xs: sum(int(x.keep.sum()) for x in xs), window_s=window_s,
                               max_keep=max_keep, grow=grow, max_rounds=max_rounds, bisect_rounds=bisect_rounds)
    for x in sels:
        x.n_rounds = rounds
    return sels
