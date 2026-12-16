"""core/video.py：錄影索引、掉幀（同 Pi 端的例子）、兩台重疊、時間覆蓋、挑影格（M6a）。

程式來源：
  ① pytest；NumPy
  ② 掉幀的例子沿用 Pi 專案 tests/test_recorder.py 的 test_segment_index_and_gap_drops、test_count_drops
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節）；M6d（2026-12-15）：select_frames_parts；
     M6e（2026-12-16）：grow_window 的二分搜尋
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from gs3d_pipeline.core.video import (
    Selection,
    gap_drops,
    gap_stats,
    grow_window,
    longest_gap,
    merge_spans,
    overlap_ratio,
    read_index,
    seg_number,
    select_frames,
    select_frames_parts,
)

T = 1e9 / 30


def test_seg_number() -> None:
    assert seg_number("seg_0003") == 3 and seg_number("seg_12") == 12
    assert seg_number("group_00001") is None and seg_number("seg_x") is None and seg_number("seg_") is None


# ---------------------------------------------------------------- 索引
def _csv(path: Path, rows: list[str], header: str = "frame,t_ns,t_read_ns,offset,bytes") -> Path:
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


def test_read_index_ok_and_beyond(tmp_path: Path) -> None:
    p = _csv(tmp_path / "cam0.csv", ["0,100,110,0,10", "1,200,210,10,20", "2,300,310,30,5"])
    ix = read_index(p, 35)
    assert len(ix) == 3 and ix.holes == [] and ix.n_beyond == 0 and ix.n_bad_rows == 0
    assert ix.frame.tolist() == [0, 1, 2] and ix.offset.tolist() == [0, 10, 30] and ix.nbytes.tolist() == [10, 20, 5]
    ix = read_index(p, 34)                                    # 斷電：最後一張沒寫完
    assert len(ix) == 2 and ix.n_beyond == 1


def test_read_index_bad_rows_and_holes(tmp_path: Path) -> None:
    p = _csv(tmp_path / "cam0.csv", ["0,100,110,0,10", "1,200,210,12,8", "2,300", "3,400,410,20,x"])
    ix = read_index(p, 100)
    assert len(ix) == 2 and ix.n_bad_rows == 2               # 寫一半的列、不是整數的列不用
    assert ix.holes == [1]                                     # 第 1 張不是接在第 0 張後面（10 ≠ 12）
    p = _csv(tmp_path / "cam1.csv", ["0,100,110,4,10"])
    assert read_index(p, 100).holes == [0]                    # 第一張不是從 0 開始


def test_read_index_header_and_empty(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="標題列"):
        read_index(_csv(tmp_path / "a.csv", ["0,1,2,0,10"], header="frame,t,offset,bytes"), 100)
    ix = read_index(_csv(tmp_path / "b.csv", []), 0)
    assert len(ix) == 0 and ix.holes == []


# ---------------------------------------------------------------- 掉幀（同 Pi 端）
def test_gap_drops_same_as_pi() -> None:
    assert gap_drops(T, T) == 0
    assert gap_drops(1.5 * T, T) == 0                         # 等於 1.5 T 不算
    assert gap_drops(1.51 * T, T) == 1
    assert gap_drops(3 * T, T) == 2
    assert gap_drops(10 * T, T) == 9


def test_gap_stats_same_as_pi() -> None:
    ts = [round(k * T) for k in (0, 1, 2, 5, 6, 8)]           # 拿掉 3、4、7
    r = gap_stats(ts, T)
    assert r["frames"] == 6 and r["drops"] == 3
    assert r["drop_ratio"] == pytest.approx(3 / 9)            # 伺服器端不四捨五入
    assert r["max_gap_ms"] == pytest.approx(100.0, abs=0.1)
    assert r["fps"] == pytest.approx(5 / (8 * T / 1e9), rel=1e-3)
    assert r["gap_from_prev_ms"] is None and r["first_t_ns"] == 0
    r = gap_stats([round(10 * T)], T, prev_ns=round(7 * T))   # 和上一段之間掉 2 張
    assert r["drops"] == 2 and r["gap_from_prev_ms"] == pytest.approx(100.0, abs=0.1)
    assert r["fps"] == 0.0 and r["duration_s"] == 0.0
    r = gap_stats([5, 5, 4], T)
    assert r["non_increasing"] == 2 and r["drops"] == 0
    r = gap_stats([], T)
    assert r["frames"] == 0 and r["drop_ratio"] == 0.0 and r["first_t_ns"] is None


# ---------------------------------------------------------------- 區間
def test_merge_spans_and_overlap() -> None:
    assert merge_spans([(5, 6), (0, 2), (1, 3), (4, 4)]) == [(0.0, 3.0), (5.0, 6.0)]   # 長度 0 的不算
    assert overlap_ratio({0: [(0, 10)], 1: [(0, 10)]}) == pytest.approx(1.0)
    assert overlap_ratio({0: [(0, 10)], 1: [(1, 10)]}) == pytest.approx(0.9)
    assert overlap_ratio({0: [(0, 4), (6, 10)], 1: [(0, 10)]}) == pytest.approx(0.8)
    assert overlap_ratio({0: [(0, 5)], 1: [(5, 10)]}) == 0.0
    assert overlap_ratio({0: [(0, 10)]}) == 1.0 and overlap_ratio({}) == 0.0


def test_longest_gap() -> None:
    assert longest_gap([1, 2, 8], [(0, 10)]) == (pytest.approx(6.0), pytest.approx(2.0))
    assert longest_gap([], [(0, 3), (10, 12)]) == (pytest.approx(3.0), pytest.approx(0.0))
    # 片段之間的空檔不算：兩段各自都有影格
    g, _at = longest_gap([0, 1, 2, 20, 21, 22], [(0, 2), (20, 22)])
    assert g == pytest.approx(1.0)


# ---------------------------------------------------------------- 挑影格
def _sel(t: np.ndarray, lap: np.ndarray, small: list[np.ndarray] | None = None, **kw: float) -> Selection:
    opts = {"window_s": 0.25, "abs_min": 0.0, "local_window_s": 10.0, "local_ratio": 0.5, "dedupe_min_diff": 0.0,
            "max_keep": 10_000, **kw}
    return select_frames(t, lap, small, **opts)


def test_select_best_per_window() -> None:
    t = np.arange(30) / 30.0                                   # 1 秒 30 張 → 4 個 0.25 秒的小窗
    lap = np.full(30, 100.0)
    lap[[3, 10, 20, 29]] = 200.0
    s = _sel(t, lap)
    assert np.flatnonzero(s.keep).tolist() == [3, 10, 20, 29]
    assert s.reason[0].startswith("同一小窗") and s.reason[3] == "" and s.n_rounds == 1


def test_select_blurry_by_local_median_and_abs_min() -> None:
    t = np.arange(120) / 30.0                                  # 4 秒
    lap = np.full(120, 100.0)
    lap[60:68] = 30.0                                          # 2.00–2.25 秒整窗模糊（< 中位數 100 × 0.5）
    s = _sel(t, lap)
    kept_t = t[s.keep]
    assert not np.any((kept_t >= 2.0) & (kept_t < 2.25))
    assert s.reason[60].startswith("模糊") and "中位數" in s.reason[60]
    assert np.nanmax(s.local_median) == pytest.approx(100.0)
    s = _sel(t, lap, abs_min=150.0)                            # 絕對下限
    assert not s.keep.any() and "絕對下限" in s.reason[0]


def test_select_dedupe_keeps_sharper() -> None:
    t = np.arange(16) / 4.0                                    # 每 0.25 秒一張 → 每張自己一個小窗
    lap = np.full(16, 100.0)
    lap[5] = 120.0                                             # 相機停著：畫面都一樣，留最清晰的一張
    small = [np.full((12, 16), 50, np.uint8) for _ in range(16)]
    s = _sel(t, lap, small, dedupe_min_diff=2.0)
    assert np.flatnonzero(s.keep).tolist() == [5]
    assert s.reason[0].startswith("畫面與") and s.reason[6].startswith("畫面與")
    for k in range(8, 16):                                     # 後半畫面改變 → 每張都不同
        small[k] = np.full((12, 16), 50 + 10 * k, np.uint8)
    s = _sel(t, lap, small, dedupe_min_diff=2.0)
    assert s.keep[5] and s.keep[8:].all() and s.keep.sum() == 9


def test_select_grows_window_over_cap() -> None:
    t = np.arange(300) / 30.0                                  # 10 秒 → 小窗 0.25 秒時 40 張
    rng = np.random.default_rng(0)
    lap = 100.0 + rng.random(300)
    s = _sel(t, lap, max_keep=20)
    assert s.keep.sum() <= 20 and s.n_rounds > 1 and s.window_s > 0.25
    assert _sel(t, lap, max_keep=40).n_rounds == 1


def test_grow_window_bisects_between_last_two() -> None:
    """M6e：保留張數 = floor(10 / w)；上限 18 → 只乘 1.25 倍時 0.25（40）→ 0.3125（32）→ 0.3906（25）
    → 0.4883（20）→ 0.6104（16 張），二分搜尋後在 (0.4883, 0.6104] 之間取到 18 張（w 約 0.53–0.55）。"""
    calls: list[float] = []

    def run(w: float) -> int:
        calls.append(w)
        return int(10.0 // w)

    r0, n0 = grow_window(run, lambda x: x, window_s=0.25, max_keep=18, grow=1.25, max_rounds=60, bisect_rounds=0)
    assert (r0, n0) == (16, 5) and calls[-1] == pytest.approx(0.25 * 1.25 ** 4)
    calls.clear()
    r, n = grow_window(run, lambda x: x, window_s=0.25, max_keep=18, grow=1.25, max_rounds=60, bisect_rounds=8)
    assert r == 18 and n == 5 + 8
    assert all(0.25 * 1.25 ** 3 < w <= 0.25 * 1.25 ** 4 for w in calls[5:])     # 只在最後兩個長度之間
    # 沒超過上限：只算一次，不搜尋
    calls.clear()
    assert grow_window(run, lambda x: x, window_s=0.25, max_keep=40, grow=1.25, max_rounds=60,
                       bisect_rounds=8) == (40, 1) and calls == [0.25]
    # 到 max_rounds 仍超過：回傳最後一次（同 M6e 之前）
    assert grow_window(run, lambda x: x, window_s=0.25, max_keep=1, grow=1.25, max_rounds=3,
                       bisect_rounds=8) == (int(10 // (0.25 * 1.25 ** 2)), 3)


def test_select_bisect_keeps_more_frames_under_cap() -> None:
    """M6e：二分搜尋後仍 ≤ 上限，保留張數不少於只乘 1.25 倍的結果；沒超過上限時結果與不搜尋相同。"""
    t = np.arange(600) / 30.0                                  # 20 秒
    lap = 100.0 + np.random.default_rng(3).random(600)
    old = _sel(t, lap, max_keep=50, bisect_rounds=0)
    new = _sel(t, lap, max_keep=50)
    assert int(old.keep.sum()) <= int(new.keep.sum()) <= 50 and new.n_rounds == old.n_rounds + 8
    assert old.window_s / 1.25 < new.window_s <= old.window_s
    assert np.array_equal(new.keep, _sel(t, lap, window_s=new.window_s).keep)   # = 以該長度直接挑
    a, b = _sel(t, lap, max_keep=10_000), _sel(t, lap, max_keep=10_000, bisect_rounds=0)
    assert np.array_equal(a.keep, b.keep) and a.n_rounds == b.n_rounds == 1


def test_select_parts_one_part_is_select_frames() -> None:
    """多段錄影（M6d）：只有一段時與 select_frames 完全相同（含加大小窗的次數）。"""
    t = np.arange(300) / 30.0
    lap = 100.0 + np.random.default_rng(1).random(300)
    opts = {"window_s": 0.25, "abs_min": 0.0, "local_window_s": 10.0, "local_ratio": 0.5, "dedupe_min_diff": 0.0}
    for cap in (20, 10_000):
        one = select_frames_parts([(t, lap, None)], max_keep=cap, **opts)
        ref = _sel(t, lap, max_keep=cap)
        assert len(one) == 1 and np.array_equal(one[0].keep, ref.keep) and one[0].reason == ref.reason
        assert (one[0].window_s, one[0].n_rounds) == (ref.window_s, ref.n_rounds)
        assert np.array_equal(one[0].window, ref.window)


def test_select_parts_shared_cap_and_window() -> None:
    """各段各自挑、上限合計、各段同一個小窗長度一起加大（M6d）。"""
    rng = np.random.default_rng(2)
    ta, tb = np.arange(300) / 30.0, np.arange(150) / 30.0      # 10 秒、5 秒（各段自己的時間，都從 0 起）
    la, lb = 100.0 + rng.random(300), 100.0 + rng.random(150)
    opts = {"window_s": 0.25, "abs_min": 0.0, "local_window_s": 10.0, "local_ratio": 0.5, "dedupe_min_diff": 0.0}
    a, b = select_frames_parts([(ta, la, None), (tb, lb, None)], max_keep=10_000, **opts)
    assert (int(a.keep.sum()), int(b.keep.sum())) == (40, 20) and a.n_rounds == b.n_rounds == 1
    assert np.array_equal(a.keep, _sel(ta, la).keep) and np.array_equal(b.keep, _sel(tb, lb).keep)   # 不跨段
    a, b = select_frames_parts([(ta, la, None), (tb, lb, None)], max_keep=30, **opts)
    assert int(a.keep.sum()) + int(b.keep.sum()) <= 30 and a.n_rounds > 1
    assert a.window_s == b.window_s > 0.25 and a.n_rounds == b.n_rounds
    # 同一個小窗長度時，各段的結果 = 各段單獨以該長度挑
    assert np.array_equal(a.keep, _sel(ta, la, window_s=a.window_s).keep)
    assert np.array_equal(b.keep, _sel(tb, lb, window_s=b.window_s).keep)


def test_select_empty_and_unsorted() -> None:
    s = _sel(np.zeros(0), np.zeros(0))
    assert s.keep.size == 0 and s.reason == []
    with pytest.raises(ValueError, match="排序"):
        _sel(np.array([1.0, 0.0]), np.array([1.0, 1.0]))
