"""core/render.py 的 CPU 部分：渲染模式判斷、PSNR。GPU 渲染在 tests/gpu/test_gpu_render.py。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from gs3d_pipeline.core.render import RENDER_MODES, psnr, render_mode_from


@pytest.mark.parametrize(("stats", "cfg", "expect"), [
    ({"rasterize_mode": "antialiased"}, None, "antialiased"),
    ({"rasterize_mode": "classic"}, "antialiased: true\n", "classic"),         # stats 優先
    ({"rasterize_mode": "bogus"}, "antialiased: true\n", "antialiased"),       # 不認得的值 → 看 cfg.yml
    ({}, "data_dir: x\nantialiased: true\nsteps: 3\n", "antialiased"),
    (None, "antialiased: false\n", "classic"),
    (None, "  antialiased: true\n", "classic"),                                # 只認最上層的鍵
    (None, "antialiased: true  \n", "antialiased"),
    (None, None, "classic"),
])
def test_render_mode_from(stats: dict | None, cfg: str | None, expect: str) -> None:
    assert render_mode_from(stats, cfg) == expect
    assert expect in RENDER_MODES


def test_psnr() -> None:
    a = np.zeros((4, 4, 3))
    b = np.full((4, 4, 3), 0.1)
    assert psnr(a, b) == pytest.approx(20.0)                                   # MSE 0.01
    assert psnr(a, a) == math.inf
    mask = np.zeros((4, 4), bool)
    assert math.isnan(psnr(a, b, mask))
    b2 = b.copy()
    b2[0, 0] = 1.0                                                             # 遮罩外的大誤差不影響
    mask[1:, :] = True
    assert psnr(a, b2, mask) == pytest.approx(20.0)
    assert psnr(a, b2) < 20.0
