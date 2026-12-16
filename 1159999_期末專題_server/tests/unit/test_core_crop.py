"""core/crop.py：自動裁切框（crop: auto，M6c）—— 合成的稀疏點（桌面、盒子、牆、地板、天花板）。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫；M6e（2026-12-16）：x、z 用相機位置的範圍向內縮
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from gs3d_pipeline.core.crop import auto_crop

P: dict[str, Any] = {"table_band_m": 0.01, "min_table_points": 200, "xz_percentile": (1.0, 99.0), "xz_margin_m": 0.05,
                     "max_height_m": 1.0, "height_percentile": 99.0, "height_margin_m": 0.05, "y_min_m": -0.03}


def _room(rng: np.random.Generator, with_box: bool = True) -> np.ndarray:
    """桌面 1.0 × 0.8 m（y ≈ 0）+ 盒子（高 12 cm）+ 牆（x = 1.5）+ 地板（y = −0.75）+ 天花板（y = 2.2）。"""
    table = np.c_[rng.uniform(-0.5, 0.5, 2000), rng.normal(0.0, 0.002, 2000), rng.uniform(-0.4, 0.4, 2000)]
    box = np.c_[rng.uniform(-0.1, 0.1, 500), rng.uniform(0.011, 0.12, 500), rng.uniform(-0.05, 0.05, 500)]
    wall = np.c_[np.full(500, 1.5), rng.uniform(-0.8, 1.5, 500), rng.uniform(-1.0, 1.0, 500)]
    floor = np.c_[rng.uniform(-2, 2, 500), np.full(500, -0.75), rng.uniform(-2, 2, 500)]
    ceiling = np.c_[rng.uniform(-0.4, 0.4, 300), np.full(300, 2.2), rng.uniform(-0.3, 0.3, 300)]
    return np.vstack([table, wall, floor, ceiling, *([box] if with_box else [])])


def test_auto_crop_wraps_table_and_box() -> None:
    crop, info = auto_crop(_room(np.random.default_rng(0)), **P)
    lo, hi = np.array(crop["min"]), np.array(crop["max"])
    # x、z：桌面點的 1–99 百分位（約 ±0.49 / ±0.39）外擴 5 cm；牆上剛好在 |y| ≤ 1 cm 的幾個點被百分位排除
    np.testing.assert_allclose([lo[0], hi[0]], [-0.54, 0.54], atol=0.01)
    np.testing.assert_allclose([lo[2], hi[2]], [-0.44, 0.44], atol=0.01)
    # 高度：盒子頂面（0.12）的 99 百分位 + 5 cm；天花板（> max_height_m）不用
    assert 0.12 + 0.03 < hi[1] < 0.12 + 0.06
    assert lo[1] == -0.03
    assert info["n_table"] >= 2000 and info["n_above"] >= 490 and info["n_above_max_height"] >= 300
    assert info["height_percentile_m"] == pytest.approx(hi[1] - 0.05)


def test_auto_crop_without_objects_uses_max_height() -> None:
    crop, info = auto_crop(_room(np.random.default_rng(1), with_box=False), **{**P, "max_height_m": 0.5})
    assert info["n_above"] == 0 and info["height_percentile_m"] is None
    assert crop["max"][1] == 0.5


def test_auto_crop_is_deterministic() -> None:
    pts = _room(np.random.default_rng(2))
    assert auto_crop(pts, **P) == auto_crop(pts.copy(), **P)


def _ring(n: int = 24, radius: float = 0.4, height: float = 0.5) -> np.ndarray:
    """相機繞桌子一圈（半徑 radius、高 height）。"""
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.c_[radius * np.cos(a), np.full(n, height), radius * np.sin(a)]


def test_auto_crop_uses_camera_range() -> None:
    """M6e：x、z = 相機位置的範圍向內縮 camera_inset_m；桌面延伸到遠處也不影響。"""
    rng = np.random.default_rng(4)
    far = np.c_[rng.uniform(-2.0, -1.0, 800), rng.normal(0.0, 0.002, 800), rng.uniform(-0.4, 0.4, 800)]
    pts = np.vstack([_room(rng), far])                          # 左邊遠處還有一大片桌面
    old, _ = auto_crop(pts, **P)
    assert old["min"][0] < -1.0                                 # M6c：百分位被遠處桌面撐大
    crop, info = auto_crop(pts, **P, cameras=_ring(), camera_inset_m=0.05)
    np.testing.assert_allclose([crop["min"][0], crop["max"][0]], [-0.35, 0.35], atol=1e-9)   # 半徑 0.4 − 0.05
    np.testing.assert_allclose([crop["min"][2], crop["max"][2]], [-0.35, 0.35], atol=1e-9)
    assert info["xz_source"] == "cameras" and info["n_cameras"] == 24 and info["camera_inset_m"] == 0.05
    np.testing.assert_allclose(info["camera_xz_range"]["min"], [-0.4, -0.4], atol=0.01)
    assert 0.12 + 0.03 < crop["max"][1] < 0.12 + 0.06          # 高度：框內的盒子，同 M6c
    assert crop["min"][1] == -0.03


def test_auto_crop_camera_fallback_to_table() -> None:
    """M6e：相機少於 2 個或內縮後沒有範圍時，改用桌面點百分位（同 M6c）；沒給相機時紀錄的鍵同 M6c。"""
    pts = _room(np.random.default_rng(0))
    ref, ref_info = auto_crop(pts, **P)
    assert "xz_source" not in ref_info
    for cams in (np.zeros((1, 3)), np.c_[np.zeros(5), np.ones(5), np.linspace(-0.5, 0.5, 5)]):   # x 沒有範圍
        crop, info = auto_crop(pts, **P, cameras=cams, camera_inset_m=0.05)
        assert crop == ref and info["xz_source"] == "table" and info["n_cameras"] == len(cams)
    crop, info = auto_crop(pts, **P, cameras=_ring(radius=0.04), camera_inset_m=0.05)               # 內縮後是負的
    assert crop == ref and info["xz_source"] == "table"


def test_auto_crop_needs_table_points() -> None:
    rng = np.random.default_rng(3)
    pts = np.c_[rng.uniform(-1, 1, 1000), rng.uniform(0.2, 1.0, 1000), rng.uniform(-1, 1, 1000)]
    with pytest.raises(ValueError, match="桌面附近"):
        auto_crop(pts, **P)
    with pytest.raises(ValueError, match="只有 0 個"):
        auto_crop(np.zeros((0, 3)), **P)
