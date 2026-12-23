"""新網站的排程（M10c-1，PLAN.md 第 5.27 節 I）：順序、暫停、開始時間、取消、重新排入。

workspace/schedule/
├── .leader                 負責排程的網站持有的鎖（flock；程序結束時自動放開）
├── queue.json              {paused, order: [工作], not_before: {工作: 時間戳}}
└── job_YYYYMMDD_HHMMSS/    格式同 workspace/jobs/（webui/jobs.py），job.json 多 `plan`；version.json（rebuild_run）

- 和舊網站的 workspace/jobs/ 分開：舊網站不認得順序、暫停與開始時間，不能讓它啟動這裡的工作。
- 一次一個。busy_reason() 沒有任何工作、而且持續 SETTLE_S 秒才開始：兩個步驟或腳本之間的空檔不會被當成空閒。
- 工作以 webui/jobrun.py 執行（獨立的 process group），網站關閉不影響已經開始的工作。
- 停止同 M8b：SIGINT，STOP_GRACE_S 秒後還沒結束送 SIGTERM。

程式來源：
  ① Python 標準函式庫 fcntl（flock）、threading、time；Linux 的 /proc/<pid>/cmdline
  ② 本專題既有模組：webui/jobs（read_job、launch_wrapper、external_busy、狀態檔的格式）、
     webui/overview（running_scripts）、webui/rebuild（計劃與預估時間）、webui/rebuild_run（執行）、
     runtime/io（write_json_atomic）
  ③ 自行撰寫（M10c-1，2026-12-22）；M11c（2026-12-23）：重新排入時可以帶建議的設定
"""

from __future__ import annotations

import contextlib
import fcntl
import logging
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from gs3d_pipeline.runtime.io import write_json_atomic
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui.jobrun import JOB_FILE
from gs3d_pipeline.webui.overview import running_scripts
from gs3d_pipeline.webui.phrases import step_text
from gs3d_pipeline.webui.readers import read_json_safe
from gs3d_pipeline.webui.rebuild import RebuildError, change_plan, estimate
from gs3d_pipeline.webui.rebuild_run import VERSION_FILE

log = logging.getLogger("gs3d.webui")

QUEUE_FILE = "queue.json"
LEADER_FILE = ".leader"
SCHEMA_VERSION = 1
TICK_S = 3.0
SETTLE_S = 15.0                 # 伺服器要持續空閒這麼久才開始下一個工作
HISTORY_MAX = 10
DONE_STEP = frozenset({"passed", "warned"})
STATE_TEXT = {"passed": "完成", "passed_with_warnings": "完成，有項目未達標", "failed": "沒有完成", "error": "執行錯誤",
              "interrupted": "已停止", "cancelled": "已取消", "lost": "意外中斷", "running": "執行中"}


def schedule_dir(paths: ProjectPaths) -> Path:
    return paths.workspace / "schedule"


def terminal_command(proc_root: Path = Path("/proc")) -> str | None:
    """終端機正在執行的 `gs3d run …`、`gs3d pipeline run …`；沒有時 None。

    指令剛啟動、還沒建立 run 的幾秒內，工作區裡看不到它，所以另外看程序清單。
    """
    try:
        procs = [p for p in proc_root.iterdir() if p.name.isdigit()]
    except OSError:
        return None
    for p in procs:
        try:
            argv = (p / "cmdline").read_bytes().decode("utf-8", errors="replace").rstrip("\0").split("\0")
        except OSError:                          # 程序剛結束，或不是自己的程序
            continue
        for i, a in enumerate(argv[:4]):         # gs3d …、python …/bin/gs3d …、python -m gs3d_pipeline …
            if a == "gs3d_pipeline" or a == "gs3d" or a.endswith("/bin/gs3d"):
                rest = argv[i + 1:]
                if "run" in rest and "--help" not in rest and (rest[0] == "run" or "pipeline" in rest):
                    return "gs3d " + " ".join(rest)
                break
    return None


def busy_reason(paths: ProjectPaths, proc_root: Path = Path("/proc")) -> str | None:
    """現在不能開始新工作的原因（給使用者看）；可以開始時 None。"""
    scripts = running_scripts(paths, proc_root)
    if scripts:
        return f"等待從終端機啟動的「{scripts[0]['title']}」結束"
    for j in JB.list_jobs(paths):
        if j["queued"] and JB.lane_of(j) == "gpu" and j["state"] in ("running", "queued"):
            return "等待舊網站送出的工作結束"
    if (reason := JB.external_busy(paths)) is not None:
        return reason
    return "等待從終端機啟動的重建結束" if terminal_command(proc_root) else None


def rebuild_command(paths: ProjectPaths, job_dir: Path) -> list[str]:
    return [sys.executable, "-m", "gs3d_pipeline.webui.rebuild_run", "--root", str(paths.root),
            "--workspace", str(paths.workspace), str(job_dir)]


class Scheduler:
    """排程的讀寫與執行；start() 之後由背景執行緒每 TICK_S 秒檢查一次。"""

    def __init__(self, paths: ProjectPaths, *,
                 command_for: Callable[[ProjectPaths, Path], list[str]] = rebuild_command,
                 busy: Callable[[ProjectPaths], str | None] = busy_reason,
                 launcher: Callable[[Path], subprocess.Popen[bytes]] = JB.launch_wrapper,
                 alive: Callable[[object, Path], bool] = JB.pid_alive,
                 clock: Callable[[], float] = time.time) -> None:
        self.paths = paths
        self.base = schedule_dir(paths)
        self.command_for = command_for
        self.busy = busy
        self.launcher = launcher
        self.alive = alive
        self.clock = clock
        self.waiting: str | None = None          # 排隊的工作為什麼還沒開始
        self._idle_since: float | None = None
        self._procs: dict[str, subprocess.Popen[bytes]] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._leader: IO[str] | None = None

    # ---------------------------------------------------------------- 檔案
    def _queue(self) -> dict[str, Any]:
        q = read_json_safe(self.base / QUEUE_FILE)
        q = q if isinstance(q, dict) else {}
        order, times = q.get("order"), q.get("not_before")
        return {"paused": q.get("paused") is True, "order": list(order) if isinstance(order, list) else [],
                "not_before": dict(times) if isinstance(times, dict) else {}}

    def _save_queue(self, q: Mapping[str, Any]) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        write_json_atomic(self.base / QUEUE_FILE, {"schema_version": SCHEMA_VERSION, **q})

    def _job_dir(self, name: str) -> Path:
        d = self.base / name
        if not JB.JOB_RE.match(name) or not (d / JOB_FILE).is_file():
            raise RebuildError(f"沒有這個工作：{name}")
        return d

    def read(self, d: Path) -> dict[str, Any]:
        """一個工作：jobs.read_job 的狀態，加上計劃與每一步的結果。state 是給使用者看的最終狀態。"""
        job = JB.read_job(d, self.alive)
        version = read_json_safe(d / VERSION_FILE)
        version = version if isinstance(version, dict) else None
        state = str(job["state"])
        if state == "finished":                  # 沒有 version.json = 還沒開始第一步就失敗
            state = str(version["state"]) if version else "error"
            if state == "running":               # 包裝程式結束了，但重建沒有機會寫下結果（例：被強制結束）
                state = "interrupted" if job["exit_code"] in (130, 143) else "error"
        raw = read_json_safe(d / JOB_FILE)
        plan = raw.get("plan") if isinstance(raw, dict) else None
        return {**job, "state": state, "plan": plan if isinstance(plan, dict) else {}, "version": version}

    def jobs(self) -> list[dict[str, Any]]:
        """全部的工作，舊的在前。"""
        if not self.base.is_dir():
            return []

        def key(p: Path) -> tuple[str, int]:     # job_YYYYMMDD_HHMMSS 是前 19 字，之後是 _n（同 webui/jobs.py）
            return p.name[:19], int(p.name[20:]) if len(p.name) > 19 else 1

        dirs = sorted((p for p in self.base.iterdir() if JB.JOB_RE.match(p.name) and (p / JOB_FILE).is_file()), key=key)
        return [self.read(d) for d in dirs]

    @staticmethod
    def _ordered(jobs: Sequence[dict[str, Any]], order: Sequence[str]) -> list[dict[str, Any]]:
        """排隊中的工作，依 queue.json 的順序；沒有記到的接在後面。"""
        rank = {n: i for i, n in enumerate(order)}
        waiting = [j for j in jobs if j["state"] == "queued"]
        return sorted(waiting, key=lambda j: rank.get(str(j["job"]), len(rank)))

    # ---------------------------------------------------------------- 操作
    def add(self, plan: Mapping[str, Any], not_before: float | None = None) -> dict[str, Any]:
        with self._lock:
            self.base.mkdir(parents=True, exist_ok=True)
            now = datetime.fromtimestamp(self.clock())
            stamp = now.strftime("job_%Y%m%d_%H%M%S")
            i = 1
            while True:
                d = self.base / (stamp if i == 1 else f"{stamp}_{i}")
                try:
                    d.mkdir()
                    break
                except FileExistsError:
                    i += 1
            q = self._queue()                    # 先寫順序再寫 job.json：job.json 出現時工作才算存在
            q["order"] = [*q["order"], d.name]
            if not_before is not None:
                q["not_before"][d.name] = not_before
            self._save_queue(q)
            write_json_atomic(d / JOB_FILE, {
                "schema_version": SCHEMA_VERSION, "job": d.name, "kind": "rebuild", "scene": plan["scene"],
                "step": None, "dry_run": False, "queued": True, "args": [], "command": f"重建 {plan['scene']}",
                "cmd": self.command_for(self.paths, d), "cwd": str(self.paths.root),
                "created": now.isoformat(timespec="seconds"), "plan": dict(plan)})
            return self.read(d)

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self._save_queue({**self._queue(), "paused": paused})
            self.waiting = None

    def move(self, name: str, up: bool) -> None:
        """往前或往後一格；已經在最前面或最後面時不變。"""
        with self._lock:
            q = self._queue()
            order = [str(j["job"]) for j in self._ordered(self.jobs(), q["order"])]
            if name not in order:
                raise RebuildError("這個工作已經開始或結束，不能調整順序")
            i = order.index(name)
            j = i - 1 if up else i + 1
            if 0 <= j < len(order):
                order[i], order[j] = order[j], order[i]
            self._save_queue({**q, "order": order})

    def stop_job(self, name: str) -> None:
        """排隊中：取消；執行中：停止。"""
        with self._lock:
            d = self._job_dir(name)
            job = self.read(d)
            if job["state"] == "queued":
                write_json_atomic(d / JB.CANCELLED_FILE, {"cancelled": JB._now()})
            elif job["state"] == "running":
                if job["stop_requested"] is None:
                    JB._signal_group(job["pid"], signal.SIGINT)
                    write_json_atomic(d / JB.STOP_FILE, {"requested": JB._now(), "requested_ts": self.clock(),
                                                         "sigterm": None})
            else:
                raise RebuildError("這個工作已經結束")

    def retry(self, name: str, changes: Any = None) -> dict[str, Any]:
        """把沒有完成的工作重新排到最後：已經完成的步驟直接沿用，從沒完成的那一步接著跑。
        changes：{參數: 值}，失敗說明建議的設定（M11c）。"""
        with self._lock:
            job = self.read(self._job_dir(name))
            if job["state"] not in ("failed", "error", "interrupted", "lost", "cancelled"):
                raise RebuildError("只有沒有完成的工作可以重新排入")
            plan = dict(job["plan"])
            results = (job["version"] or {}).get("results") or {}
            done: list[str] = []
            for s in plan["steps"]:
                if results.get(s, {}).get("status") not in DONE_STEP:
                    break
                done.append(s)
            if done:
                rest = [s for s in plan["steps"] if s not in done]
                if not rest:
                    raise RebuildError("這個工作的每一步都已經完成")
                plan.update(steps=rest, from_step=rest[0],
                            inputs={**plan["inputs"], **{s: ",".join(results[s]["runs"]) for s in done}},
                            ingest=[] if "ingest" in done else plan["ingest"],
                            reasons=[{"step": rest[0], "title": step_text(rest[0]).title,
                                      "text": "接著上次沒有完成的地方"}])
            return self.add(change_plan(self.paths, plan, changes) if changes else plan)

    # ---------------------------------------------------------------- 執行
    def tick(self) -> None:
        with self._lock:
            for name, p in list(self._procs.items()):            # 回收已結束的子程序（避免殭屍程序）
                if p.poll() is not None:
                    del self._procs[name]
            jobs = self.jobs()
            self._escalate(jobs)
            self.waiting = self._start_next(jobs)

    def _start_next(self, jobs: Sequence[dict[str, Any]]) -> str | None:
        """可以時啟動下一個工作；不能時回傳原因（沒有排隊的工作時 None）。"""
        q = self._queue()
        queued = self._ordered(jobs, q["order"])
        reason: str | None = None
        ready: list[dict[str, Any]] = []
        if queued:
            now = self.clock()
            ready = [j for j in queued if float(q["not_before"].get(j["job"]) or 0) <= now]
            running = [j for j in jobs if j["state"] == "running"]
            if running:
                reason = f"等待「{running[0]['plan'].get('name')}」完成"
            elif q["paused"]:
                reason = "排程已暫停"
            elif not ready:
                reason = "還沒到指定的開始時間"
            else:
                reason = self.busy(self.paths)
        if not ready or reason is not None:
            self._idle_since = None
            return reason
        if self._idle_since is None:
            self._idle_since = self.clock()
        if self.clock() - self._idle_since < SETTLE_S:
            return "伺服器空閒，即將開始"
        self._idle_since = None
        job = ready[0]
        log.info(f"開始重建 {job['job']}：{job['scene']}")
        self._procs[str(job["job"])] = self.launcher(self.base / str(job["job"]))
        return None

    def _escalate(self, jobs: Sequence[Mapping[str, Any]]) -> None:
        for j in jobs:
            if j["state"] != "running" or j["stop_requested"] is None:
                continue
            path = self.base / str(j["job"]) / JB.STOP_FILE
            stop = read_json_safe(path)
            if not isinstance(stop, dict) or stop.get("sigterm") is not None:
                continue
            if self.clock() - float(stop.get("requested_ts") or 0) >= JB.STOP_GRACE_S:
                JB._signal_group(j["pid"], signal.SIGTERM)
                write_json_atomic(path, {**stop, "sigterm": JB._now()})

    # ---------------------------------------------------------------- 背景執行緒
    def lead(self) -> bool:
        """取得排程的鎖；另一個網站正在負責時回傳 False。"""
        self.base.mkdir(parents=True, exist_ok=True)
        f = open(self.base / LEADER_FILE, "a", encoding="utf-8")  # noqa: SIM115  鎖要持有到程式結束
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self._leader = f
        return True

    def start(self) -> None:
        def loop() -> None:
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception:                                 # 一次檢查失敗不能讓排程停擺
                    log.exception("排程檢查失敗")
                self._stop.wait(TICK_S)
        threading.Thread(target=loop, name="gs3d-schedule", daemon=True).start()

    def close(self) -> None:
        self._stop.set()
        if self._leader is not None:
            with contextlib.suppress(OSError):
                self._leader.close()
            self._leader = None

    # ---------------------------------------------------------------- 給網頁
    def _entry(self, j: Mapping[str, Any]) -> dict[str, Any]:
        plan, version = j["plan"], j["version"] or {}
        results = version.get("results") or {}
        steps = [{"title": step_text(s).title, "status": results.get(s, {}).get("status", "waiting"),
                  "failed_checks": results.get(s, {}).get("failed_checks", [])} for s in plan.get("steps", [])]
        return {"job": j["job"], "scene": j["scene"], "title": plan.get("title"), "name": plan.get("name"),
                "state": j["state"], "state_text": STATE_TEXT.get(j["state"], j["state"]), "steps": steps,
                "changes": plan.get("changes", []), "created": j["created"], "started": j["started"],
                "finished": j["finished"], "seconds": j["seconds"], "message": version.get("message") or "",
                "stopping": j["state"] == "running" and j["stop_requested"] is not None,
                "can_retry": j["state"] in ("failed", "error", "interrupted", "lost", "cancelled"),
                "export_run": version.get("runs", {}).get("export") if "export" in results else None}

    def view(self) -> dict[str, Any]:
        """GET /api/next/queue 的 schedule。"""
        with self._lock:
            jobs, q = self.jobs(), self._queue()
            queued = []
            for j in self._ordered(jobs, q["order"]):
                queued.append({**self._entry(j), "not_before": q["not_before"].get(j["job"]),
                               "estimate": estimate_or_none(self.paths, j["plan"])})
            ended = [j for j in jobs if j["state"] not in ("queued", "running")]
            return {"paused": q["paused"], "waiting": self.waiting if queued else None, "queued": queued,
                    "running": [self._entry(j) for j in jobs if j["state"] == "running"],
                    "history": [self._entry(j) for j in reversed(ended[-HISTORY_MAX:])]}


def estimate_or_none(paths: ProjectPaths, plan: Mapping[str, Any]) -> dict[str, Any] | None:
    """預估時間；設定檔在加入之後被改到不能用時 None（執行時會有正式的錯誤訊息）。"""
    try:
        return estimate(paths, plan)
    except Exception:                            # 只影響顯示，不能讓整個排程頁讀不到
        log.exception("無法預估時間")
        return None
