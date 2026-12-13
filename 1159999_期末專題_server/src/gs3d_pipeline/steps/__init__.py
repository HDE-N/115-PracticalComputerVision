"""各步驟的實作與註冊表。

M2：ingest、preprocess、sfm、align；M3：train、cleanup、evaluate、export、dense（PLAN.md 第 5 節）。
新增步驟的清單見 CONTRIBUTING.md 第 7 節。steps/_runs.py 是步驟共用的小工具，不是步驟。

程式來源：
  ③ 自行撰寫（註冊表）
"""

from __future__ import annotations

from gs3d_pipeline.steps import align, cleanup, dense, evaluate, export, ingest, preprocess, sfm, train
from gs3d_pipeline.steps.base import StepDef

REGISTRY: dict[str, StepDef] = {s.name: s for s in (ingest.STEP, preprocess.STEP, sfm.STEP, align.STEP, train.STEP,
                                                    cleanup.STEP, evaluate.STEP, export.STEP, dense.STEP)}


def get_step(name: str) -> StepDef | None:
    """已實作的步驟；尚未移植時回傳 None。"""
    return REGISTRY.get(name)
