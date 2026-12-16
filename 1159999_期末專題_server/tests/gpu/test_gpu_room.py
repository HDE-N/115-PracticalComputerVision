"""core/room.py 的平面圖格點計數：GPU（torch.bincount）與 CPU（np.bincount）結果相同（需要 CUDA GPU：pytest -m gpu）。

程式來源：
  ① pytest；NumPy；PyTorch
  ③ 自行撰寫（M7d，2026-12-16）
"""

from __future__ import annotations

import numpy as np
import pytest

from gs3d_pipeline.core import room as R

pytestmark = pytest.mark.gpu


def test_floor_grid_gpu_equals_cpu() -> None:
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("沒有 CUDA GPU")
    rng = np.random.default_rng(0)
    n = 2_000_000
    means = np.c_[rng.uniform(-6, 6, n), rng.uniform(-0.5, 3.5, n), rng.uniform(-5, 5, n)].astype(np.float32)
    alpha = rng.uniform(0, 1, n).astype(np.float32)
    def grid(gpu: bool) -> tuple[np.ndarray, dict[str, object]]:
        return R.floor_grid(means, alpha, -0.0024, (-5.0, -4.0), (5.0, 4.0), cell=0.05, obstacle_y=(0.1, 1.8),
                            min_alpha=0.5, use_gpu=gpu)

    g, gi = grid(True)
    c, ci = grid(False)
    assert gi["gpu"] is True and ci["gpu"] is False
    assert g.shape == (160, 200) and g.dtype == np.int64
    np.testing.assert_array_equal(g, c)
    assert g.sum() > 0
