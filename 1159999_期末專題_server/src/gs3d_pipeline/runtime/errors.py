"""例外類別與結束碼。

結束碼沿用原資料夾（common/core/step.py）：0 通過門檻、2 未通過門檻、1 執行錯誤；另加 130 = 使用者中斷（Ctrl+C）。
未達門檻不是例外：步驟以 StepContext.check() 記錄，finish() 回傳 CHECK_FAILED。

程式來源：
  ① Python 標準函式庫 enum
  ② 結束碼的定義沿用原資料夾 common/core/step.py
  ③ 自行撰寫（例外階層）
"""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    OK = 0
    ERROR = 1
    CHECK_FAILED = 2
    INTERRUPTED = 130


class Gs3dError(Exception):
    """本套件所有預期內錯誤的基底類別；CLI 印出訊息（不印 traceback），以 exit_code 結束。"""

    exit_code: ExitCode = ExitCode.ERROR


class ConfigError(Gs3dError):
    """設定檔不存在、格式錯誤、未知的鍵、型別或範圍不符、--set 寫錯。"""


class InputError(Gs3dError):
    """找不到上游 run、latest.txt、輸入檔案，或輸入內容不符合預期。"""


class ExternalToolError(Gs3dError):
    """外部工具（COLMAP、gsplat、ffmpeg）找不到、參數名稱不符或執行失敗。"""


class RunStateError(Gs3dError):
    """run 資料夾的狀態不允許此操作，例：要寫入匯入的（唯讀）run。"""
