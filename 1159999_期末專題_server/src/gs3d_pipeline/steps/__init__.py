"""各步驟的實作與註冊表。

M0 尚未移植任何步驟；M2 起依 PLAN.md 第 5 節加入（ingest、preprocess、sfm、align…）。
新增步驟的清單見 CONTRIBUTING.md 第 7 節。

程式來源：
  ③ 自行撰寫（註冊表）
"""

from __future__ import annotations

from gs3d_pipeline.steps.base import StepDef

REGISTRY: dict[str, StepDef] = {}


def get_step(name: str) -> StepDef | None:
    """已實作的步驟；尚未移植時回傳 None。"""
    return REGISTRY.get(name)
