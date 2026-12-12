"""步驟清單：名稱、輸出資料夾編號、主要上游。

資料夾編號沿用原資料夾（common/core/io_utils.py 的 STEP_DIRS），原資料夾的 output/ 可以直接匯入工作區。
上游關係給 `gs3d runs import`、`gs3d runs list` 與之後的流程執行（M4）使用。

程式來源：
  ② STEP_DIRS 的名稱與編號沿用原資料夾 common/core/io_utils.py
  ③ 自行撰寫（StepInfo、上游關係）
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StepInfo:
    name: str                 # 步驟名稱（CLI：gs3d run <name>）
    dir_name: str             # 輸出資料夾：runs/<dir_name>/<scene>/
    upstream: str | None      # 主要上游步驟（--input-run 指定的就是它）；None = 讀原始資料
    title: str                # 中文名稱（log、前端顯示）
    experimental: bool = False


STEPS: tuple[StepInfo, ...] = (
    StepInfo("ingest", "06_ingest", None, "匯入"),
    StepInfo("preprocess", "07_preprocess", "ingest", "前處理"),
    StepInfo("sfm", "08_sfm", "preprocess", "SfM 位姿估計"),
    StepInfo("sfm_sweep", "08_sweep", "preprocess", "SfM 設定實驗", experimental=True),
    StepInfo("align", "09_align", "sfm", "尺度與座標對齊"),
    StepInfo("train", "10_train", "align", "3DGS 訓練"),
    StepInfo("train_sweep", "10_sweep", "align", "訓練設定實驗", experimental=True),
    StepInfo("dense", "11_dense", "align", "稠密重建"),
    StepInfo("evaluate", "11_eval", "cleanup", "評估"),
    StepInfo("cleanup", "12_cleanup", "train", "清理"),
    StepInfo("export", "14_export", "cleanup", "網頁匯出"),
)

STEPS_BY_NAME: dict[str, StepInfo] = {s.name: s for s in STEPS}
STEPS_BY_DIR: dict[str, StepInfo] = {s.dir_name: s for s in STEPS}

# 正式流程的執行順序（M4 的 gs3d pipeline run 使用；dense 與實驗工具不在其中）
PIPELINE_ORDER: tuple[str, ...] = ("ingest", "preprocess", "sfm", "align", "train", "cleanup", "evaluate", "export")


def step_info(name: str) -> StepInfo:
    try:
        return STEPS_BY_NAME[name]
    except KeyError:
        raise KeyError(f"未知的步驟：{name}（可用：{', '.join(STEPS_BY_NAME)}）") from None


def step_dir(runs_dir: Path, step: str, scene: str) -> Path:
    """runs/<NN_步驟>/<scene>/"""
    return Path(runs_dir) / step_info(step).dir_name / scene
