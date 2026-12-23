"""新網站從 Pi 下載錄影（M11b，PLAN.md 第 5.31 節 N）：Pi 上的清單、開始下載、進度。

- 一次一份；下載中不能再開始另一份（不排隊）。執行 `gs3d pi fetch`，中斷後再按一次會接續（adapters/pi.py）。
- 工作資料夾在 workspace/fetch/job_*/，格式同 workspace/jobs/（webui/jobs.py）；和舊網站分開，舊網站不會接手。
- 下載以 webui/jobrun.py 執行，網站關閉不影響已經開始的下載。

程式來源：
  ① Python 標準函式庫 re、threading
  ② 本專題既有模組：webui/jobs（build_fetch、create_job、read_job、launch_wrapper）、adapters/pi（list_remote）、
     pipeline/datasets（remote_sessions）
  ③ 自行撰寫（M11b，2026-12-23）
"""

from __future__ import annotations

import re
import subprocess
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from gs3d_pipeline.adapters import pi as PI
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.pipeline.datasets import remote_sessions
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui.jobrun import JOB_FILE, OUTPUT_FILE
from gs3d_pipeline.webui.readers import tail_lines

PERCENT_RE = re.compile(r"（(\d{1,3})%）")          # adapters/pi.py ProgressPrinter.text 的格式
LOG_LINES = 20


def pi_view(paths: ProjectPaths, get: PI.HttpGet = PI.http_get) -> dict[str, Any]:
    """GET /api/next/pi：Pi 上的錄影與照片（不含標定）；讀不到時 ok 為 false，error 說明原因。"""
    cfg = load_config(paths).model.pipeline.pi
    try:
        found = remote_sessions(paths, PI.list_remote(PI.PiLink.from_config(cfg), get))
    except PI.PiError as e:
        return {"configured": bool(cfg.host), "ok": False, "error": str(e), "sessions": []}
    keys = ("kind", "scene", "session", "created", "duration_s", "bytes", "downloadable", "reason", "local", "partial")
    return {"configured": True, "ok": True, "error": None,
            "sessions": [{k: s.get(k) for k in keys} for s in found if s.get("kind") in PI.FETCH_KINDS]}


class Fetcher:
    """開始下載與回報進度。狀態都在工作資料夾裡，網站重開後仍看得到。"""

    def __init__(self, paths: ProjectPaths, *,
                 launcher: Callable[[Path], subprocess.Popen[bytes]] = JB.launch_wrapper,
                 alive: Callable[[object, Path], bool] = JB.pid_alive) -> None:
        self.paths = paths
        self.base = paths.workspace / "fetch"
        self.launcher = launcher
        self.alive = alive
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None

    def _latest(self) -> dict[str, Any] | None:
        if self._proc is not None and self._proc.poll() is not None:     # 回收已結束的子程序（避免殭屍程序）
            self._proc = None
        dirs = [p for p in self.base.iterdir() if (p / JOB_FILE).is_file()] if self.base.is_dir() else []
        if not dirs:
            return None
        # job_YYYYMMDD_HHMMSS，同一秒的第二個起多 _n（同 webui/jobs.py）
        d = max(dirs, key=lambda p: (p.name[:19], int(p.name[20:] or 1)))
        return JB.read_job(d, self.alive)

    def view(self) -> dict[str, Any] | None:
        """最近一次下載：state 是 running、done、failed；沒有下載過時 None。"""
        with self._lock:
            job = self._latest()
        if job is None:
            return None
        lines = [x for x in tail_lines(self.base / str(job["job"]) / OUTPUT_FILE, LOG_LINES)[0] if x.strip()]
        percent = next((m for x in reversed(lines) if (m := PERCENT_RE.search(x))), None)
        args = [str(a) for a in job["args"] or []]
        done = job["state"] == "finished" and job["exit_code"] == 0
        state = "running" if job["state"] == "running" else "done" if done else "failed"
        last = lines[-1].strip() if lines else ""
        return {"scene": job["scene"], "session": args[args.index("--session") + 1] if "--session" in args else None,
                "state": state, "progress": int(percent.group(1)) / 100 if percent else None,
                "message": last or ("沒有開始" if state == "failed" else "正在連線")}

    def start(self, body: Mapping[str, Any]) -> None:
        spec = JB.build_fetch(body)
        with self._lock:
            now = self._latest()
            old = [j for j in JB.list_jobs(self.paths, self.alive) if JB.lane_of(j) == JB.FETCH]
            if any(j["state"] == "running" for j in [*old, *([now] if now else [])]):
                raise JB.JobError("正在下載另一份，等它完成再開始")
            d = JB.create_job(self.paths, spec, JB.gs3d_command(self.paths, spec.args), base=self.base)
            self._proc = self.launcher(d)
