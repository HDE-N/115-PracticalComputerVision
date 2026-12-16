"""core/crop.py：自動裁切框（crop: auto，M6c）—— 合成的稀疏點（桌面、盒子、牆、地板、天花板）。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫；M6e（2026-12-16）：x、z 用相機位置的範圍向內縮；
     M7b（2026-12-16）：教室的 auto_crop_room（合成的 8 × 6 × 3 m 教室、窗外的點、地板下方的反光點）；
     core/plots.py draw_align_check 的範圍包含教室的框（物品的框不改變範圍）
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from gs3d_pipeline.core.colmap_model import Camera, Image, Model
from gs3d_pipeline.core.crop import auto_crop, auto_crop_room
from gs3d_pipeline.core.plots import draw_align_check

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


# ---------------------------------------------------------------- 教室（M7b）
ROOM: dict[str, Any] = {"xz_percentile": (0.5, 99.5), "y_percentile": 99.5, "margin_m": 0.10, "y_min_m": -0.05,
                        "min_points": 1000}
N_WINDOW = 20                                   # 窗外的點：約全部的 0.3%


def _classroom(rng: np.random.Generator, n_window: int = N_WINDOW) -> np.ndarray:
    """8 × 6 × 3 m 的教室：牆 x = ±4、z = ±3，地板 y ≈ −2.4 mm，天花板 y = 3，桌面 y 0.7–0.75；
    窗外的點（對面的大樓）在 x = 9–19 m、y 0–10 m。地板下方有反光造成的點（y −0.5）。"""
    walls_x = np.c_[rng.choice([-4.0, 4.0], 2000), rng.uniform(0, 3, 2000), rng.uniform(-3, 3, 2000)]
    walls_z = np.c_[rng.uniform(-4, 4, 2000), rng.uniform(0, 3, 2000), rng.choice([-3.0, 3.0], 2000)]
    floor = np.c_[rng.uniform(-4, 4, 300), rng.normal(-0.0024, 0.002, 300), rng.uniform(-3, 3, 300)]
    mirror = np.c_[rng.uniform(-1, 1, 50), np.full(50, -0.5), rng.uniform(-1, 1, 50)]
    ceiling = np.c_[rng.uniform(-4, 4, 800), np.full(800, 3.0), rng.uniform(-3, 3, 800)]
    desks = np.c_[rng.uniform(-3, 3, 1500), rng.uniform(0.7, 0.75, 1500), rng.uniform(-2, 2, 1500)]
    window = np.c_[rng.uniform(9, 19, n_window), rng.uniform(0, 10, n_window), rng.uniform(-3, 3, n_window)]
    return np.vstack([walls_x, walls_z, floor, mirror, ceiling, desks, window])


def test_room_crop_wraps_classroom() -> None:
    pts = _classroom(np.random.default_rng(0))
    cams = _ring(n=40, radius=1.5, height=1.2)
    crop, info = auto_crop_room(pts, **ROOM, cameras=cams)
    # 牆、天花板外擴 0.10 m；窗外的點（0.3%）不撐大框；底面固定 −0.05（地板下方的反光點不影響）
    np.testing.assert_allclose(crop["min"], [-4.1, -0.05, -3.1], atol=1e-9)
    np.testing.assert_allclose(crop["max"], [4.1, 3.1, 3.1], atol=1e-9)
    assert info["method"] == "room" and info["n_points"] == len(pts) and info["n_outside_xz"] == N_WINDOW
    assert info["height_percentile_m"] == pytest.approx(3.0) and info["n_cameras"] == 40
    assert info["xz_percentile"] == [0.5, 99.5] and info["margin_m"] == 0.10 and info["y_min_m"] == -0.05
    for k in ("x_min", "x_max"):
        assert info["reach_m"][k] == pytest.approx(2.6, abs=0.01)          # 4.1 − 1.5
    for k in ("z_min", "z_max"):
        assert info["reach_m"][k] == pytest.approx(1.6, abs=0.01)          # 3.1 − 1.5
    # 物品的做法會把教室切掉（相機範圍內縮），所以教室要用另一種做法
    obj, _ = auto_crop(pts, **{**P, "min_table_points": 100}, cameras=cams, camera_inset_m=0.05)
    assert obj["max"][0] < 1.5 and obj["max"][1] <= 1.0


def test_room_crop_without_cameras_and_deterministic() -> None:
    pts = _classroom(np.random.default_rng(1))
    crop, info = auto_crop_room(pts, **ROOM)
    assert "reach_m" not in info and info["n_cameras"] == 0
    assert auto_crop_room(pts.copy(), **ROOM) == (crop, info)


def test_room_crop_errors() -> None:
    rng = np.random.default_rng(2)
    with pytest.raises(ValueError, match="只有 999 個"):
        auto_crop_room(rng.uniform(-1, 1, (999, 3)), **ROOM)
    low = np.c_[rng.uniform(-1, 1, 2000), np.full(2000, -1.0), rng.uniform(-1, 1, 2000)]   # 全部在底面以下
    with pytest.raises(ValueError, match="高度上限"):
        auto_crop_room(low, **ROOM)


# ---------------------------------------------------------------- core/plots.py draw_align_check 的範圍（M7b）
CROP_COLOR = (220, 120, 0)
PANEL = 700


def _cams_model() -> Model:
    """兩台相機（中心 x = ±0.3、y 0.4～0.5、z −0.5），沒有稀疏點。"""
    cams = {1: Camera(1, "PINHOLE", 32, 24, np.array([30.0, 30.0, 16.0, 12.0]))}
    centers = [(-0.3, 0.4, -0.5), (0.3, 0.5, -0.5)]
    images = {k + 1: Image(k + 1, np.array([1.0, 0.0, 0.0, 0.0]), -np.array(c), 1, f"cam{k}/group_00001.jpg")
              for k, c in enumerate(centers)}
    return Model(cams, images, {})


def _board() -> tuple[np.ndarray, np.ndarray]:
    outline = np.array([[-0.18, 0.0, -0.135], [0.18, 0.0, -0.135], [0.18, 0.0, 0.135], [-0.18, 0.0, 0.135]])
    return outline[:2] * 0.5, outline


def _crop_pixels(img: np.ndarray, col0: int) -> np.ndarray:
    """一個面板（col0 起 PANEL 寬）中裁切框顏色的像素座標（列、行）。"""
    panel = img[:, col0:col0 + PANEL]
    return np.argwhere(np.all(panel == CROP_COLOR, axis=2))


def test_align_check_range_includes_room_crop() -> None:
    """教室的框（8 × 6 m）遠大於相機與板子的範圍：圖的範圍擴大到包含框，兩個面板都畫得到整個框。"""
    corners, outline = _board()
    crop = {"min": [-4.0, -0.05, -3.0], "max": [4.0, 3.0, 3.0]}
    img = draw_align_check(_cams_model(), corners, outline, crop, panel=PANEL)
    assert img.shape == (PANEL, 2 * PANEL + 6, 3)
    for col0 in (0, PANEL + 6):                                   # 俯視、側視
        rc = _crop_pixels(img, col0)
        assert len(rc) > 0
        assert rc.min(0).min() >= 20 and rc.max(0).max() <= PANEL - 20   # 框完整在面板內
        assert rc[:, 1].max() - rc[:, 1].min() > 500                    # x 方向佔面板大部分


def test_align_check_range_unchanged_for_object_crop() -> None:
    """物品的框在相機與板子的範圍內：有框與沒有框的圖只差框線本身（範圍不變）。"""
    corners, outline = _board()
    crop = {"min": [-0.2, -0.03, -0.15], "max": [0.2, 0.15, 0.15]}
    with_crop = draw_align_check(_cams_model(), corners, outline, crop, panel=PANEL)
    without = draw_align_check(_cams_model(), corners, outline, None, panel=PANEL)
    diff = np.any(with_crop != without, axis=2)
    assert diff.sum() > 100
    assert np.all(with_crop[diff] == CROP_COLOR)
