"""core/compare.py（M5：train_sweep 的物體區域比較用的純計算）與 core/plots.py 的 draw_sweep_compare。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from gs3d_pipeline.core.compare import color_fit, crop_gaussians, downscale, mask_bbox, nanmean, scale_K
from gs3d_pipeline.core.gs_ply import Gaussians
from gs3d_pipeline.core.plots import draw_sweep_compare


def test_nanmean() -> None:
    assert nanmean([1.0, None, 3.0]) == 2.0
    assert nanmean([1.0, float("nan"), 3.0]) == 2.0
    assert nanmean([]) is None
    assert nanmean([None, None]) is None
    assert nanmean([float("nan")]) is None                   # 全部 NaN：不警告，回傳 None
    assert nanmean(x for x in (2.0, 4.0)) == 3.0             # 也接受產生器


def _gaussians(means: np.ndarray) -> Gaussians:
    n = len(means)
    return Gaussians(means=means.astype(np.float32), sh0=np.zeros((n, 3), np.float32), shN=np.zeros((n, 0), np.float32),
                     opacities=np.zeros(n, np.float32), scales=np.zeros((n, 3), np.float32),
                     quats=np.tile(np.array([1, 0, 0, 0], np.float32), (n, 1)))


def test_crop_gaussians() -> None:
    g = _gaussians(np.array([[0, 0, 0], [0.1, 0.05, 0.1], [0.2, 0, 0], [-0.1, -0.01, 0]], float))
    crop = {"min": [-0.15, 0.0, -0.15], "max": [0.15, 0.1, 0.15]}
    out = crop_gaussians(g, crop)
    assert len(out) == 2                                   # 邊界上（含等號）與框內；x = 0.2、y = −0.01 在框外
    assert np.allclose(out.means, [[0, 0, 0], [0.1, 0.05, 0.1]])
    assert crop_gaussians(g, None) is g and crop_gaussians(g, {}) is g


def test_color_fit_recovers_affine() -> None:
    rng = np.random.default_rng(0)
    rgb = rng.uniform(0.1, 0.6, (40, 50, 3)).astype(np.float32)
    A = np.array([[0.9, 0.05, 0.0], [0.02, 1.1, 0.03], [0.0, 0.04, 0.8]])
    b = np.array([0.05, -0.02, 0.1])
    gt = np.clip(rgb.reshape(-1, 3) @ A + b, 0, 1).reshape(rgb.shape)
    mask = np.ones(rgb.shape[:2], bool)
    out = color_fit(rgb, gt, mask)
    assert out.dtype == np.float32 and out.shape == rgb.shape
    assert np.abs(out - gt).max() < 1e-5
    assert out.min() >= 0.0 and out.max() <= 1.0


def test_color_fit_small_mask_unchanged() -> None:
    rgb = np.full((20, 20, 3), 0.3, np.float32)
    mask = np.zeros((20, 20), bool)
    mask[:9, :11] = True                                   # 99 個像素 < 100：不校正
    assert color_fit(rgb, rgb * 2, mask) is rgb


def test_mask_bbox() -> None:
    m = np.zeros((100, 200), bool)
    m[40:60, 50:150] = True                                # 外框 20 × 100
    assert mask_bbox(m) == (37, 63, 35, 165)               # 外擴 15%：y 3、x 15
    assert mask_bbox(m, pad=0.0) == (40, 60, 50, 150)
    m2 = np.zeros((100, 200), bool)
    m2[0:10, 190:200] = True
    assert mask_bbox(m2) == (0, 11, 189, 200)              # 裁到影像範圍內
    assert mask_bbox(np.zeros((30, 40), bool)) == (0, 30, 0, 40)   # 空遮罩：整張


def test_scale_K_and_downscale() -> None:
    K = np.array([[1000.0, 0, 512], [0, 1000.0, 384], [0, 0, 1]])
    K2 = scale_K(K, 0.25)
    assert np.allclose(K2, [[250, 0, 128], [0, 250, 96], [0, 0, 1]])
    img = np.zeros((1536, 2048, 3), np.uint8)
    img[:, 1024:] = 200
    small = downscale(img, 0.25)
    assert small.shape == (384, 512, 3)
    assert small[0, 0, 0] == 0 and small[0, -1, 0] == 200   # 面積平均：邊界兩側不混色
    assert downscale(np.zeros((3, 3, 3), np.uint8), 0.1).shape == (1, 1, 3)   # 至少 1 像素
    assert math.isclose(scale_K(K, 1.0)[0, 0], 1000.0)


def test_draw_sweep_compare() -> None:
    gt = np.zeros((100, 200, 3), np.uint8)
    m = np.zeros((100, 200), bool)
    m[40:60, 50:150] = True
    img = draw_sweep_compare([("group_00001 cam0", gt, gt, gt, m), ("group_00009 cam1", gt, gt, gt, m)],
                             ("bilagrid (ref)", "bilagrid_aa"), tile_w=104)
    assert img is not None and img.dtype == np.uint8
    # 每列：3 張 104 寬 + 2 條 6 寬的分隔；外框 26 × 130 → 高 round(26 × 104 / 130) = 21，列下方 6 的分隔
    assert img.shape == (2 * (21 + 6), 3 * 104 + 2 * 6, 3)
    assert draw_sweep_compare([], ("a", "b")) is None


@pytest.mark.parametrize("s", [1.0, 0.5])
def test_downscale_identity_shape(s: float) -> None:
    img = np.zeros((10, 20, 3), np.uint8)
    assert downscale(img, s).shape == (round(10 * s), round(20 * s), 3)
