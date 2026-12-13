"""步驟共用的小工具：讀上游 run 資料夾的固定檔案，交給 core 的純函式。

- board_outline_of_run(board_cfg, align_run)：ChArUco 對齊時的板子外框（世界座標），否則 None
- test_views(align_run, test_every)：測試視角（同 gsplat：依攤平後的檔名排序，每 test_every 張取 1 張）
- render_mode_of(train_run)：train run 的光柵化模式（classic / antialiased）

這三個函式原本在原資料夾的 common/core/，但它們知道 run 資料夾的結構（alignment.json、stats.json 的鍵、
gsplat/cfg.yml），依本專案的分層屬於 steps/（core 不知道 run 資料夾）。匯入的原版 run 也照樣可讀。

程式來源：
  ② 移植自原資料夾（2026-12-12，行為不變）：common/core/plots.py 的 board_outline_of_run、
     common/core/views.py 的 test_views、common/core/gs_render.py 的 render_mode_of；
     本專題 core/plots.py（board_outline_world）、core/views.py（select_test_views）、
     core/render.py（render_mode_from）、core/colmap_model.py（read_model）
  ③ 自行撰寫：無
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.core.colmap_model import read_model
from gs3d_pipeline.core.plots import board_outline_world
from gs3d_pipeline.core.render import render_mode_from
from gs3d_pipeline.core.views import TestView, select_test_views
from gs3d_pipeline.runtime.io import read_json


def _stats(run: Path) -> dict[str, Any]:
    p = Path(run) / "stats.json"
    return dict(read_json(p)) if p.exists() else {}


def board_outline_of_run(board_cfg: Mapping[str, Any], align_run: Path) -> np.ndarray | None:
    """依 align run 的 alignment.json：ChArUco 對齊時回傳板子外框（世界座標），否則 None。"""
    p = Path(align_run) / "alignment.json"
    align = read_json(p) if p.exists() else {}
    if align.get("mode") != "charuco":
        return None
    return board_outline_world(board_cfg, align.get("origin", "board_center"))


def test_views(align_run: Path, test_every: int) -> list[TestView]:
    """align run 的測試視角：模型 sparse_aligned/、影像 dataset/images/（路徑依 stats.json 的鍵）。"""
    align_run = Path(align_run)
    st = _stats(align_run)
    model = read_model(align_run / st.get("sparse_aligned", "sparse_aligned"))
    return select_test_views(model, align_run / st.get("dataset_dir", "dataset") / "images", test_every)


def render_mode_of(train_run: Path) -> str:
    """train run 的光柵化模式。

    stats.json 的 rasterize_mode；沒有時讀 gsplat/cfg.yml 的 antialiased；都沒有 = classic。
    """
    train_run = Path(train_run)
    st = train_run / "stats.json"
    cfg = train_run / "gsplat" / "cfg.yml"
    return render_mode_from(_stats(train_run) if st.exists() else None,
                            cfg.read_text(encoding="utf-8", errors="replace") if cfg.exists() else None)
