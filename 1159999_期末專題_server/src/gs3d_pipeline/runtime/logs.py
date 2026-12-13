"""log 設定：主控台 + run 資料夾的 run.log。

格式沿用原資料夾：主控台「HH:MM:SS [LEVEL] 訊息」，run.log 多日期。
模組不取名 logging.py，避免遮蔽標準函式庫。

程式來源：
  ① Python 標準函式庫 logging
  ② setup_logger 的格式移植自原資料夾 common/core/io_utils.py
  ③ 自行撰寫（verbose 等級、關閉檔案 handler、M4 可指定 logger 名稱與檔名）
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

LOGGER_NAME = "gs3d"
CONSOLE_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
CONSOLE_DATEFMT = "%H:%M:%S"
FILE_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"


def get_logger(name: str | None = None) -> logging.Logger:
    """套件內的 logger：gs3d 或 gs3d.<name>。"""
    return logging.getLogger(LOGGER_NAME if not name else f"{LOGGER_NAME}.{name}")


def setup_logger(run_dir: Path | None = None, verbose: int = 0, *, name: str = LOGGER_NAME,
                 filename: str = "run.log") -> logging.Logger:
    """重設 logger 的 handler；run_dir 不是 None 時另寫 run_dir/<filename>（附加）。

    name 預設為步驟用的 gs3d；流程（M4）用另一個名稱，兩者的 handler 互不影響。
    """
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG if verbose > 0 else logging.INFO)
    close_logger(logger)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter(CONSOLE_FORMAT, CONSOLE_DATEFMT))
    logger.addHandler(sh)
    if run_dir is not None:
        fh = logging.FileHandler(Path(run_dir) / filename, encoding="utf-8")
        fh.setFormatter(logging.Formatter(FILE_FORMAT))
        logger.addHandler(fh)
    logger.propagate = False
    return logger


def close_logger(logger: logging.Logger | None = None) -> None:
    """移除並關閉所有 handler（測試與連續執行多個步驟時避免檔案未關）。"""
    lg = logger or get_logger()
    for h in list(lg.handlers):
        lg.removeHandler(h)
        h.close()
