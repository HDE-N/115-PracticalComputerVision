"""網頁工作的包裝程式（M8b）：`python -m gs3d_pipeline.webui.jobrun <工作資料夾>`。

網頁伺服器以新的 process group 啟動本程式（webui/jobs.py），本程式再執行 job.json 的 `cmd`（`gs3d …`），
把輸出寫到 output.log，結束後把結束碼寫進 result.json（docs/data_contracts.md 第 17 節）。
- 與網頁伺服器分開：網頁伺服器關掉或重新啟動，工作照常執行，結束碼也照常記錄。
- 停止：網頁送 SIGINT（之後可能再送 SIGTERM）給整個 process group。
  - 本程式對這兩個訊號只裝空的處理函式：自己不結束，等 `gs3d` 結束後寫下結束碼；
  - 處理函式在 exec 時會恢復成預設，所以 `gs3d` 照常收到 SIGINT（KeyboardInterrupt，run 記為中斷）。
- 被訊號結束的程序（結束碼 < 0）記為 128 + 訊號編號（同 shell：SIGINT 130、SIGTERM 143）。

程式來源：
  ① Python 標準函式庫 subprocess、signal、os.environ
  ② 本專題既有模組：runtime/io（write_json_atomic、read_json）
  ③ 自行撰寫（M8b，2026-12-16，PLAN.md 第 5.15 節）
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from types import FrameType

from gs3d_pipeline.runtime.io import read_json, write_json_atomic

JOB_FILE = "job.json"
RESULT_FILE = "result.json"
OUTPUT_FILE = "output.log"


def _ignore(signum: int, frame: FrameType | None) -> None:
    """空的處理函式：包裝程式不因停止訊號結束（exec 後的子程序恢復預設處理）。"""


def exit_code_of(returncode: int) -> int:
    return 128 - returncode if returncode < 0 else returncode


def run_job(job_dir: Path) -> int:
    job = read_json(job_dir / JOB_FILE)
    cmd = [str(x) for x in job["cmd"]]
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}            # 輸出即時寫進 output.log
    t0 = time.monotonic()
    with open(job_dir / OUTPUT_FILE, "ab") as out:
        try:
            proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    cwd=job.get("cwd"), env=env)
            code = exit_code_of(proc.wait())
        except OSError as e:
            out.write(f"無法執行：{e}\n".encode())
            code = 1
    write_json_atomic(job_dir / RESULT_FILE, {"exit_code": code,
                                              "finished": datetime.now().isoformat(timespec="seconds"),
                                              "seconds": round(time.monotonic() - t0, 2)})
    return code


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("用法：python -m gs3d_pipeline.webui.jobrun <工作資料夾>", file=sys.stderr)
        return 1
    signal.signal(signal.SIGINT, _ignore)
    signal.signal(signal.SIGTERM, _ignore)
    run_job(Path(args[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
