"""步驟的介面與執行方式。

每個步驟模組（steps/<步驟>.py）定義一個 StepDef 並在 steps/__init__.py 註冊：
    def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict: ...
    STEP = StepDef("cleanup", run, add_arguments=None)

- run 回傳 stats（寫入 stats.json）；品質檢查用 ctx.check()，未達門檻不是例外。
- 執行錯誤時丟 runtime.errors 的例外（InputError、ExternalToolError…），StepContext 會記錄並交給 CLI。

程式來源：
  ② 「讀上游 → 計算 → 檢查 → finish」的流程沿用原資料夾 common/core/step.py
  ③ 自行撰寫（StepDef、execute_step）
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from gs3d_pipeline.config.loader import LoadedConfig
from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.runtime.context import RunOptions, StepContext
from gs3d_pipeline.runtime.errors import ExitCode
from gs3d_pipeline.runtime.paths import ProjectPaths

StepRun = Callable[[StepContext, Gs3dConfig, argparse.Namespace], Mapping[str, Any]]
AddArguments = Callable[[argparse.ArgumentParser], None]


@dataclass(frozen=True)
class StepDef:
    name: str                                     # 必須是 runtime/layout.py 的步驟名稱
    run: StepRun
    add_arguments: AddArguments | None = None     # 步驟專用的 CLI 參數
    description: str = ""
    supports_dry_run: bool = False                # 支援 --dry-run（ctx.options.dry_run 時只組指令、不執行）


def execute_step(step: StepDef, paths: ProjectPaths, scene: str, options: RunOptions, cfg: LoadedConfig,
                 args: argparse.Namespace, verbose: int = 0) -> ExitCode:
    """建立 run、執行步驟、寫入結果；例外由 StepContext 記錄後往外丟。"""
    with StepContext.create(paths, step.name, scene, options, config=cfg.data, config_meta=cfg.meta(),
                            verbose=verbose) as ctx:
        for line in cfg.overrides:
            ctx.log.info(f"本次覆寫的設定（--set，不寫入 configs/）：{line}")
        stats = step.run(ctx, cfg.model, args)
        return ctx.finish(stats)
