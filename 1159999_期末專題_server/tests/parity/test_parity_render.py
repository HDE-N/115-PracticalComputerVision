"""GPU 渲染與原版一致（pytest -m "gpu and parity"，也會被 -m gpu 或 -m parity 選到）。

以原版 train 的 point_cloud.ply 渲染測試視角，平均整張 PSNR 應等於原版 cleanup 記錄的 psnr_full_before
（同一模型、同一組相機、同一光柵化模式；差 < 0.001 dB）。

程式來源：
  ① pytest；NumPy；gsplat v1.5.3（經 core/render.py）
  ③ 自行撰寫
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from conftest import PARITY_RUNS
from gs3d_pipeline.core.colmap_model import read_model
from gs3d_pipeline.core.gs_ply import read_ply
from gs3d_pipeline.core.render import psnr, render_mode_from
from gs3d_pipeline.core.views import select_test_views

pytestmark = [pytest.mark.gpu, pytest.mark.parity]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def test_render_psnr_matches_cleanup(cuda: None, parity_output: Path) -> None:
    pytest.importorskip("gsplat")
    import torch

    from gs3d_pipeline.core.render import GaussianRenderer

    train, align = parity_output / PARITY_RUNS["train"], parity_output / PARITY_RUNS["align"]
    cleanup_st = _json(parity_output / PARITY_RUNS["cleanup"] / "stats.json")
    assert cleanup_st["input_run"] == train.name
    assert cleanup_st["align_run"] == align.name
    st, ast = _json(train / "stats.json"), _json(align / "stats.json")
    mode = render_mode_from(st, None)
    views = select_test_views(read_model(align / ast["sparse_aligned"]), align / ast["dataset_dir"] / "images",
                              int(st["test_every"]))
    g = read_ply(train / st.get("ply", "point_cloud.ply"))
    r = GaussianRenderer(g, mode=mode)
    vals = []
    for v in views:
        gt = v.gt().astype(np.float32) / 255.0
        rgb, _ = r.render(v.K, v.R, v.t, gt.shape[1], gt.shape[0])
        vals.append(psnr(rgb, gt))
    del r
    torch.cuda.empty_cache()
    assert len(vals) == cleanup_st["n_test_views"]
    assert float(np.mean(vals)) == pytest.approx(cleanup_st["psnr_full_before"], abs=1e-3)
