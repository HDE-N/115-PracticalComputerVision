"""core/render.py（gsplat 渲染）與 core/pointcloud.py 的 render_points（需要 CUDA GPU：pytest -m gpu）。

相機慣例（COLMAP / gsplat）：x_cam = R·X + t；像素 (0, 0) 在左上角像素的左上角，像素中心在 +0.5；x 向右、y 向下。

程式來源：
  ① pytest；NumPy；gsplat v1.5.3（經 core/render.py）；PyTorch
  ③ 自行撰寫
"""

from __future__ import annotations

import numpy as np
import pytest

from gs3d_pipeline.core import pointcloud as pc
from gs3d_pipeline.core.gs_ply import SH_C0, Gaussians

pytestmark = pytest.mark.gpu

W, H = 64, 48
K_CENTER = np.array([[100.0, 0, 32.5], [0, 100.0, 24.5], [0, 0, 1]])     # 主點在像素 (32, 24) 的中心


def _one_gaussian(pos: tuple[float, float, float], k_rest: int = 0) -> Gaussians:
    """一顆紅色、不透明度約 0.993、三軸標準差 4 cm 的高斯（在 2 m 外約 2 px）。"""
    sh0 = (np.array([[1.0, 0.0, 0.0]]) - 0.5) / SH_C0
    return Gaussians(means=np.array([pos], np.float32), sh0=sh0.astype(np.float32),
                     shN=np.zeros((1, 3 * k_rest), np.float32), opacities=np.array([5.0], np.float32),
                     scales=np.log(np.full((1, 3), 0.04, np.float32)), quats=np.array([[1.0, 0, 0, 0]], np.float32))


@pytest.fixture(scope="module")
def renderer_cls() -> type:
    pytest.importorskip("gsplat")
    from gs3d_pipeline.core.render import GaussianRenderer

    return GaussianRenderer


@pytest.mark.parametrize("mode", ["classic", "antialiased"])
@pytest.mark.parametrize(("pos", "tvec", "pixel"), [
    ((0.0, 0.0, 2.0), (0.0, 0.0, 0.0), (24, 32)),             # 光軸上 → 主點
    ((0.1, -0.06, 2.0), (0.0, 0.0, 0.0), (21, 37)),           # x +5 px（右）、y −3 px（上）
    ((0.0, 0.0, 2.0), (-0.1, 0.06, 0.0), (27, 27)),           # 平移相機：t 的方向
])
def test_single_gaussian_lands_on_expected_pixel(cuda: None, renderer_cls: type, mode: str,
                                                 pos: tuple[float, float, float], tvec: tuple[float, float, float],
                                                 pixel: tuple[int, int]) -> None:
    r = renderer_cls(_one_gaussian(pos), mode=mode)
    rgb, alpha = r.render(K_CENTER, np.eye(3), np.array(tvec), W, H)
    assert rgb.shape == (H, W, 3)
    assert alpha.shape == (H, W)
    assert np.unravel_index(int(np.argmax(alpha)), alpha.shape) == pixel
    row, col = pixel
    assert alpha[row, col] > 0.8
    assert rgb[row, col, 0] > 0.8                                  # 紅色、背景黑色
    assert rgb[row, col, 1:].max() < 0.05
    assert alpha[0, 0] < 1e-3
    assert rgb.min() >= 0.0
    assert rgb.max() <= 1.0


def test_renderer_sh_degree_and_mode_check(cuda: None, renderer_cls: type) -> None:
    assert renderer_cls(_one_gaussian((0, 0, 2), k_rest=0)).sh_degree == 0
    assert renderer_cls(_one_gaussian((0, 0, 2), k_rest=3)).sh_degree == 1
    assert renderer_cls(_one_gaussian((0, 0, 2), k_rest=15)).sh_degree == 3
    with pytest.raises(ValueError, match="渲染模式"):
        renderer_cls(_one_gaussian((0, 0, 2)), mode="bogus")


K_POINTS = np.array([[100.0, 0, 32.0], [0, 100.0, 24.0], [0, 0, 1]])  # render_points：像素 = floor(投影座標)


def test_render_points_zbuffer(cuda: None) -> None:
    pts = np.array([[0, 0, 2.0],        # 紅：像素 (24, 32)
                    [0, 0, 3.0],        # 綠：同一像素但較遠 → 被擋住
                    [0.2, 0.1, 2.0],    # 藍：u = 10 + 32 = 42、v = 5 + 24 = 29
                    [0, 0, -1.0],       # 相機後方 → 不畫
                    [10.0, 0, 1.0]])    # 畫面外 → 不畫
    colors = np.array([[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0], [1, 1, 1], [1, 1, 1]])
    img, mask = pc.render_points(pts, colors, K_POINTS, np.eye(3), np.zeros(3), W, H, radius_px=0)
    assert img.shape == (H, W, 3)
    assert mask.shape == (H, W)
    assert int(mask.sum()) == 2
    np.testing.assert_array_equal(img[24, 32], [1, 0, 0])
    np.testing.assert_array_equal(img[29, 42], [0, 0, 1])
    img1, mask1 = pc.render_points(pts, colors, K_POINTS, np.eye(3), np.zeros(3), W, H, radius_px=1)
    assert int(mask1.sum()) == 18                                   # 兩個 3×3 方塊
    assert (img1[23:26, 31:34] == [1, 0, 0]).all()
