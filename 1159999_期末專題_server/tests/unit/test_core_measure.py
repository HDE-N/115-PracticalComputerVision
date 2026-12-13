"""core/measure.py：物體分割與尺寸量測（合成盒子）。

程式來源：
  ① pytest；NumPy；OpenCV（經 core/measure.py）
  ③ 自行撰寫
"""

from __future__ import annotations

import numpy as np
import pytest

from gs3d_pipeline.core import measure


def _box(rng: np.random.Generator, n: int, size: tuple[float, float, float], center_xz: tuple[float, float],
         yaw_deg: float) -> np.ndarray:
    """桌面（y = 0）上的實心盒子：長 size[0]（沿 yaw 方向）、寬 size[1]、高 size[2]，點均勻分布在體積內。"""
    L, W, H = size
    th = np.radians(yaw_deg)
    e1, e2 = np.array([np.cos(th), np.sin(th)]), np.array([-np.sin(th), np.cos(th)])
    u, v, y = rng.uniform(-L / 2, L / 2, n), rng.uniform(-W / 2, W / 2, n), rng.uniform(0, H, n)
    xz = np.asarray(center_xz) + u[:, None] * e1 + v[:, None] * e2
    return np.stack([xz[:, 0], y, xz[:, 1]], 1)


def _scene(yaw: float = 30.0) -> tuple[np.ndarray, int]:
    """大盒子 200 × 120 × 80 mm + 小盒子 60 × 40 × 50 mm；回傳（高於桌面 1 cm 的點, 其中大盒子的點數）。"""
    rng = np.random.default_rng(0)
    big = _box(rng, 60000, (0.20, 0.12, 0.08), (0.10, -0.05), yaw)
    small = _box(rng, 5000, (0.06, 0.04, 0.05), (0.45, 0.25), 0.0)
    big, small = big[big[:, 1] > 0.01], small[small[:, 1] > 0.01]
    return np.vstack([big, small]), len(big)


@pytest.mark.parametrize("yaw", [0.0, 30.0, 75.0, 120.0])
def test_segment_objects_measures_box(yaw: float) -> None:
    pts, n_big = _scene(yaw)
    comps, best, chosen = measure.segment_objects(pts, 0.0, 0.005, 3, 5, (0.0, 100.0))
    assert best is not None
    assert len(comps) == 2
    assert comps[0] is best
    # 方向由 5 mm 格點的最小外接矩形求得，旋轉的盒子有約 1° 內的方向誤差，0–100 百分位的範圍因此略大
    assert best["length_m"] == pytest.approx(0.20, abs=0.006)
    assert best["width_m"] == pytest.approx(0.12, abs=0.006)
    assert best["height_m"] == pytest.approx(0.08, abs=0.001)
    assert best["length_m"] >= best["width_m"]
    assert abs(np.cos(np.radians(best["yaw_deg"] - yaw))) > 0.999          # 長邊方向（正反皆可）
    np.testing.assert_allclose(best["center_xz_m"], [0.10, -0.05], atol=0.002)
    assert best["n"] == int(chosen.sum())
    assert not chosen[n_big:].any()                                         # 小盒子的點不在量測對象內
    assert chosen[:n_big].mean() > 0.99                                     # 邊緣格點數不足的點可能不在
    small = comps[1]
    assert small["length_m"] == pytest.approx(0.06, abs=0.004)
    assert small["height_m"] == pytest.approx(0.05, abs=0.001)
    assert best["corners_xz_m"].shape == (4, 2)


def test_segment_objects_uses_table_height() -> None:
    pts, _ = _scene()
    _, best, _ = measure.segment_objects(pts, -0.0024, 0.005, 3, 5, (0.0, 100.0))
    assert best is not None
    assert best["height_m"] == pytest.approx(0.08 + 0.0024, abs=0.001)
    assert best["top_y_m"] == pytest.approx(0.08, abs=0.001)


def test_segment_objects_lists_at_most_n() -> None:
    pts, _ = _scene()
    comps, best, _ = measure.segment_objects(pts, 0.0, 0.005, 3, 1, (0.0, 100.0))
    assert len(comps) == 1
    assert comps[0] is best


def test_segment_objects_too_few_points() -> None:
    comps, best, chosen = measure.segment_objects(np.zeros((99, 3)), 0.0, 0.005, 3, 5, (0.5, 99.5))
    assert comps == []
    assert best is None
    assert chosen.shape == (99,)
    assert not chosen.any()


def test_percentile_shrinks_extent() -> None:
    pts, _ = _scene()
    _, full, _ = measure.segment_objects(pts, 0.0, 0.005, 3, 5, (0.0, 100.0))
    _, trimmed, _ = measure.segment_objects(pts, 0.0, 0.005, 3, 5, (0.5, 99.5))
    assert full is not None
    assert trimmed is not None
    assert trimmed["length_m"] < full["length_m"]
    assert trimmed["length_m"] == pytest.approx(0.20 * 0.99, abs=0.004)    # 均勻分布：去掉兩端各 0.5%


def test_box_distance() -> None:
    pts, _ = _scene()
    _, best, _ = measure.segment_objects(pts, 0.0, 0.005, 3, 5, (0.0, 100.0))
    assert best is not None
    c, e1 = best["center_xz_m"], best["axis_long_xz"]
    d = measure.box_distance(np.array([c, c + (best["length_m"] / 2 + 0.05) * e1]), best)
    assert d[0] == pytest.approx(-best["width_m"] / 2, abs=1e-9)
    assert d[1] == pytest.approx(0.05, abs=1e-9)


@pytest.mark.parametrize("crop", [None, {"min": [-0.3, -0.1, -0.3], "max": [0.6, 0.3, 0.4]}])
def test_draw_check_returns_image(crop: dict | None) -> None:
    pts, _ = _scene()
    comps, best, chosen = measure.segment_objects(pts, 0.0, 0.005, 3, 5, (0.5, 99.5))
    assert best is not None
    rgb = np.random.default_rng(1).uniform(size=pts.shape)
    table = np.c_[np.random.default_rng(2).uniform(-0.1, 0.3, 500), np.zeros(500), np.zeros(500)]
    img = measure.draw_check(pts, rgb, chosen, comps, best, table, np.full((500, 3), 0.5), 0.0, crop, panel=400)
    assert img.dtype == np.uint8
    assert img.shape == (400, 806, 3)
    img2 = measure.draw_check(pts, rgb, chosen, comps, best, table, np.full((500, 3), 0.5), 0.0, crop, panel=400,
                              matched=[1])
    assert img2.shape == img.shape and not np.array_equal(img2, img)          # 配對到的 #2 改畫綠框


# ---------------------------------------------------------------- 多物體配對（M6c）
def test_dims_err_pct_sorts_both_sides() -> None:
    assert measure.dims_err_pct([100, 200, 50], [50, 100, 200]) == [0.0, 0.0, 0.0]
    np.testing.assert_allclose(measure.dims_err_pct([210, 105, 140], [200, 100, 150]), [5.0, 100 / 15, 5.0])


def test_match_objects_order_and_extra() -> None:
    comps = [[205.0, 138.0, 104.0], [31.0, 29.0, 10.0], [79.0, 61.0, 50.5]]      # 大盒子、雜物、小盒子
    refs = [[60, 80, 50], [210, 140, 105]]                                       # 順序與量到的不同
    out = measure.match_objects(refs, comps)
    assert [j for j, _ in out] == [2, 0]                                         # 雜物（#2）沒有被配對
    e0 = out[0][1]
    assert e0 is not None and max(e0) == pytest.approx(100 / 60)                 # 60 → 61
    e1 = out[1][1]
    assert e1 is not None and max(e1) == pytest.approx(5 / 210 * 100)


def test_match_objects_fewer_components() -> None:
    refs = [[210, 140, 105], [80, 60, 50], [30, 30, 30]]
    out = measure.match_objects(refs, [[208.0, 141.0, 104.0], [79.0, 60.0, 50.0]])
    assert [j for j, _ in out] == [0, 1, None] and out[2] == (None, None)
    assert measure.match_objects([[1, 2, 3]], []) == [(None, None)]
    assert measure.match_objects([], [[1.0, 2.0, 3.0]]) == []
