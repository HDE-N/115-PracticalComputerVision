"""core/floor.py 的代表位置：GPU（torch）與 CPU（NumPy）結果相同（需要 CUDA GPU：pytest -m gpu）。

程式來源：
  ① pytest；NumPy；PyTorch
  ③ 自行撰寫（2026-12-23）
"""

from __future__ import annotations

import numpy as np
import pytest

from gs3d_pipeline.core import floor as F

pytestmark = pytest.mark.gpu


def test_representative_positions_gpu_equals_cpu() -> None:
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("沒有 CUDA GPU")
    rng = np.random.default_rng(0)
    m, n = 500, 20000
    centers = np.c_[rng.uniform(-4, 4, m), rng.uniform(0.8, 1.6, m), rng.uniform(-5, 5, m)]
    yaw, pitch = rng.uniform(0, 2 * np.pi, m), rng.uniform(0.05, 0.6, m)
    f = np.c_[np.cos(pitch) * np.cos(yaw), -np.sin(pitch), np.cos(pitch) * np.sin(yaw)]
    right = np.cross(f, [0.0, 1.0, 0.0])
    right /= np.linalg.norm(right, axis=1, keepdims=True)
    R = np.stack([right, np.cross(f, right), f], 1)
    views = F.Views(centers, R, -np.einsum("mij,mj->mi", R, centers),
                    np.tile([1270.0, 1270.0, 1000.0, 780.0], (m, 1)), np.tile([2020.0, 1515.0], (m, 1)))
    plane = F.FloorPlane(0.0, 0.0, 0.0, 100, 0, 0.0)
    # 範圍比相機大 5 m 以上：包含沒有任何照片看到的點（代表位置是 NaN）
    p = np.c_[rng.uniform(-12, 12, n), rng.uniform(-0.6, -0.03, n), rng.uniform(-12, 12, n)]
    g, gn, gpu = F.representative_positions(p, plane, views, use_gpu=True)
    c, cn, cpu = F.representative_positions(p, plane, views, use_gpu=False)
    assert gpu is True and cpu is False
    np.testing.assert_array_equal(gn, cn)
    np.testing.assert_allclose(g, c, atol=1e-9)
    assert (cn > 0).any() and (cn == 0).any()
