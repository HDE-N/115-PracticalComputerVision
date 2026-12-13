"""steps/_runs.py 的 M6a 新增：image_table_of（images.csv 或依 images/ 重建）、table_y_of（桌面高度的來源）。

程式來源：
  ① pytest
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節第 0.1、0.2 項）
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import SCENE
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.core.image_table import IMAGE_TABLE, ImageRow, save_table
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.steps._runs import image_table_of, table_y_of


def test_table_y_of_sources(project: ProjectPaths) -> None:
    y, src = table_y_of(load_config(project, SCENE).model)            # 合成板子 thickness_mm 2.4
    assert y == pytest.approx(-0.0024) and "2.4 mm" in src
    y, src = table_y_of(load_config(project, SCENE, ["params.evaluate.table_y_m=-0.003"]).model)
    assert y == -0.003 and src == "params evaluate.table_y_m"
    y, src = table_y_of(load_config(project, SCENE, ["scene.align.mode=none"]).model)
    assert y == 0.0 and "none" in src
    y, _src = table_y_of(load_config(project, SCENE, ["board.thickness_mm=0"]).model)
    assert y == 0.0


def test_image_table_of_prefers_csv_then_rebuilds(tmp_path: Path) -> None:
    run = tmp_path / "run_x"
    for f in ("cam0/group_00001.jpg", "cam1/group_00001.jpg"):
        (run / "images" / f).parent.mkdir(parents=True, exist_ok=True)
        (run / "images" / f).write_bytes(b"")
    (run / "stats.json").write_text(json.dumps({"images_dir": "images"}), encoding="utf-8")
    # 沒有 images.csv（匯入的原版 run、M6a 之前的 run）：依 images/ 重建，group = 檔名主幹
    assert image_table_of(run) == [ImageRow("cam0/group_00001.jpg", 0, None, "group_00001"),
                                   ImageRow("cam1/group_00001.jpg", 1, None, "group_00001")]
    rows = [ImageRow("cam0/000000100.jpg", 0, 0.1, segment=1, frame=3)]
    save_table(run / IMAGE_TABLE, rows)
    assert image_table_of(run) == rows                                  # 有 images.csv 時以它為準
