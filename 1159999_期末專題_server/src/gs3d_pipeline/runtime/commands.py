"""執行外部指令（COLMAP、gsplat simple_trainer、ffmpeg）。

- 指令一律是字串陣列（不經 shell），沒有引號與跳脫問題。
- stdout 與 stderr 合併，逐行寫到 logs/<名稱>.log；含錯誤或關鍵字的行同時寫入 logger（主控台與 run.log）。
- on_line(line)：每一行都呼叫，例：訓練步驟解析 tqdm 進度（text 模式下 \\r 也算換行）。
- 使用者按 Ctrl+C 時先結束子程序再往外丟 KeyboardInterrupt，不留下孤兒程序。

程式來源：
  ① Python 標準函式庫 subprocess、shlex、os.environ
  ② 逐行寫 log、關鍵字行印到主控台、保留最後 30 行的做法移植自原資料夾 common/core/step.py 的 Step.run_cmd
  ③ 自行撰寫（CommandResult、中斷時結束子程序、結束碼與找不到指令轉成 ExternalToolError；M5：CommandResult.pid）
"""

from __future__ import annotations

import logging
import os
import shlex
import subprocess
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from gs3d_pipeline.runtime.errors import ExternalToolError

HIGHLIGHT_KEYS: tuple[str, ...] = ("Error", "ERROR", "error:", "Traceback", "Elapsed time", "PSNR")
TAIL_LINES = 30
TERMINATE_TIMEOUT_S = 10.0


@dataclass(frozen=True)
class CommandResult:
    code: int
    seconds: float
    log_path: Path
    tail: list[str] = field(default_factory=list)
    pid: int | None = None          # M5：子程序的 pid（找不到指令時 None）；實驗步驟以它找出子行程建立的 run


def format_cmd(cmd: Sequence[str]) -> str:
    return " ".join(shlex.quote(c) for c in cmd)


def run_command(
    cmd: Sequence[object],
    log_path: Path,
    *,
    logger: logging.Logger,
    check: bool = True,
    cwd: Path | None = None,
    env: Mapping[str, object] | None = None,
    on_line: Callable[[str], None] | None = None,
    ok_codes: Sequence[int] = (0,),
    highlight: Sequence[str] = HIGHLIGHT_KEYS,
) -> CommandResult:
    """執行指令並等待結束。

    check=True：找不到指令或結束碼不在 ok_codes 時丟 ExternalToolError；False 時回傳結束碼（找不到指令 = 127）。
    env：額外的環境變數（併入目前的環境）。
    """
    args = [str(c) for c in cmd]
    if not args:
        raise ValueError("指令是空的")
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("$ " + format_cmd(args))
    tail: deque[str] = deque(maxlen=TAIL_LINES)
    t0 = time.monotonic()
    full_env = {**os.environ, **{k: str(v) for k, v in env.items()}} if env else None
    with open(log_path, "a", encoding="utf-8", errors="replace") as lf:
        lf.write("$ " + format_cmd(args) + "\n")
        lf.flush()
        try:
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=cwd, env=full_env,
                                    text=True, encoding="utf-8", errors="replace", bufsize=1)
        except FileNotFoundError:
            msg = f"找不到指令 {args[0]}（檢查 configs/pipeline.yaml 與 PATH）"
            lf.write(msg + "\n")
            if check:
                raise ExternalToolError(msg) from None
            logger.error(msg)
            return CommandResult(127, round(time.monotonic() - t0, 2), log_path, [msg])
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                lf.write(line)
                tail.append(line.rstrip())
                if any(k in line for k in highlight):
                    logger.info("   " + line.rstrip())         # 原資料夾用 print；本專案函式庫內不用 print
                if on_line is not None:
                    on_line(line)
            code = proc.wait()
        except BaseException:
            _terminate(proc, logger)
            raise
    seconds = round(time.monotonic() - t0, 2)
    result = CommandResult(code, seconds, log_path, list(tail), pid=proc.pid)
    if code not in ok_codes:
        logger.error(f"指令失敗（{code}），最後輸出：\n   " + "\n   ".join(result.tail[-12:]))
        if check:
            raise ExternalToolError(f"{log_path.stem} 失敗（結束碼 {code}），詳見 {log_path}")
    return result


def _terminate(proc: subprocess.Popen[str], logger: logging.Logger) -> None:
    if proc.poll() is not None:
        return
    logger.warning(f"結束子程序 pid={proc.pid}")
    proc.terminate()
    try:
        proc.wait(timeout=TERMINATE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
