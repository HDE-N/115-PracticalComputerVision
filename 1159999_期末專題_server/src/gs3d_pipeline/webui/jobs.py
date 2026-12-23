"""網頁送出的工作（M8b）：組 `gs3d` 指令、檢查、工作紀錄、排隊、停止（PLAN.md 第 5.15 節）。

- 只組固定幾種 `gs3d` 指令（流程、接續、單一步驟、試跑、採用）；表單欄位逐項檢查，不合規定時 raise JobError（400）。
  - `--source` 只能是 workspace/incoming/<場景>/ 底下的資料夾；`--input-run` 要是上游已存在的 run；
  - `--set` 以 config/loader.load_config 驗證（同 `gs3d config check --set`），不寫入設定檔。
- 工作紀錄 workspace/jobs/job_*/（docs/data_contracts.md 第 17 節）：
  job.json（網頁伺服器建立時）、started.json（開始時）、result.json（包裝程式結束時）、stop.json、cancelled.json。
  每個檔由一方寫入，狀態讀取時推得，不會互相覆蓋。
- 執行：包裝程式 webui/jobrun.py 以新的 process group 啟動，與網頁伺服器分開（決定 5）。
- 排隊（決定 1）：一次一個；工作區中有執行中的 run 或流程（含終端機啟動的）時等待。
- 停止（決定 2）：SIGINT 給整個 process group（同 Ctrl+C），STOP_GRACE_S 秒後還沒結束送 SIGTERM；排隊中直接取消。
- M8c（2026-12-16）：從 Pi 下載（kind = fetch，`gs3d pi fetch`）有自己的佇列（M8c 決定 3）：
  下載一次一個，與 GPU 工作同時進行；要下載的 session 正被排隊或執行中的工作使用時等待，
  GPU 工作要用的 session 正在下載時也等待。
- M8d（2026-12-16）：部署（kind = deploy，`gs3d deploy`）不排隊，同採用直接執行（M8d 決定 6）。

程式來源：
  ① Python 標準函式庫 subprocess（start_new_session）、os.killpg、signal、threading、shlex；Linux /proc/<pid>/cmdline
  ② 本專題既有模組：config/loader（場景清單、--set 驗證）、runtime/run（run 清單、狀態、RUN_NAME_RE）、
     runtime/layout（步驟與上游、PIPELINE_ORDER）、pipeline/record（流程紀錄）、steps（是否支援 --dry-run）、
     adapters/pi（M8c：名稱規則、incoming 路徑）
  ③ 自行撰寫（M8b、M8c，2026-12-16）
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline.adapters.pi import PiError, check_names, incoming_dir
from gs3d_pipeline.config.loader import list_scenes, load_config
from gs3d_pipeline.pipeline.record import PIPELINE_FILE, list_pipelines, read_pipeline, scene_dir
from gs3d_pipeline.runtime.errors import ConfigError, Gs3dError
from gs3d_pipeline.runtime.io import write_json_atomic
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, STEPS, STEPS_BY_NAME, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import RUN_NAME_RE, list_runs, read_latest
from gs3d_pipeline.steps import REGISTRY
from gs3d_pipeline.webui.jobrun import JOB_FILE, OUTPUT_FILE, RESULT_FILE
from gs3d_pipeline.webui.readers import LOG_TAIL_DEFAULT, read_json_safe, tail_lines

log = logging.getLogger("gs3d.webui")

SCHEMA_VERSION = 1
STARTED_FILE = "started.json"
STOP_FILE = "stop.json"
CANCELLED_FILE = "cancelled.json"
JOB_RE = re.compile(r"^job_\d{8}_\d{6}(?:_\d+)?$")
PRESETS_RE = re.compile(r"^[A-Za-z0-9_-]+(?:,[A-Za-z0-9_-]+)*$")
STOP_GRACE_S = 30.0             # SIGINT 後多久送 SIGTERM（決定 2）
SYNC_TIMEOUT_S = 600.0          # 試跑、採用（不排隊）最多等多久
TICK_S = 2.0                    # 排隊檢查的間隔
SWEEP_STEPS = frozenset({"sfm_sweep", "train_sweep"})
EXIT_TEXT = {0: "完成", 2: "未達門檻", 1: "錯誤", 130: "中斷", 143: "被結束（SIGTERM）"}
FETCH = "fetch"                 # M8c：從 Pi 下載，自己一個佇列（M8c 決定 3）
LANES = ("gpu", FETCH)
DEPLOY = "deploy"               # M8d：部署到 GitHub Pages（不排隊）
SYNC_KINDS = frozenset({"adopt", DEPLOY})


def lane_of(job: Mapping[str, Any]) -> str:
    return FETCH if job.get("kind") == FETCH else "gpu"


class JobError(Exception):
    """送出的內容不合規定，或這個工作現在不能這樣操作：網頁回 400。"""


@dataclass(frozen=True)
class JobSpec:
    kind: str                   # pipeline | resume | step | adopt | fetch | deploy
    scene: str
    args: tuple[str, ...]       # gs3d 之後的參數
    step: str | None = None
    dry_run: bool = False

    @property
    def queued(self) -> bool:
        """流程、接續、單一步驟（非試跑）、下載排隊；試跑、採用、部署直接執行（M8d 決定 6）。"""
        return self.kind not in SYNC_KINDS and not self.dry_run

    @property
    def command(self) -> str:
        return shlex.join(["gs3d", *self.args])


# ---------------------------------------------------------------- 欄位檢查
def _str(body: Mapping[str, Any], key: str) -> str | None:
    v = body.get(key)
    if v is None or v == "":
        return None
    if not isinstance(v, str):
        raise JobError(f"{key} 要是字串")
    return v


def _str_list(body: Mapping[str, Any], key: str) -> list[str]:
    v = body.get(key) or []
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise JobError(f"{key} 要是字串的清單")
    return [x for x in v if x.strip()]


def check_scene(paths: ProjectPaths, scene: str | None) -> str:
    if not scene or scene not in list_scenes(paths):
        raise JobError(f"沒有場景設定檔：{scene}（configs/scenes/<場景>.yaml）")
    return scene


def check_sets(paths: ProjectPaths, scene: str, sets: Sequence[str]) -> list[str]:
    """--set：同 `gs3d config check --scene S --set …`（不合法 → JobError，訊息同 CLI）。"""
    out = [s.strip() for s in sets]
    if not out:
        return out
    try:
        load_config(paths, scene, out)
    except ConfigError as e:
        raise JobError(f"--set 不合法：{e}") from None
    return out


def incoming_sessions(paths: ProjectPaths, scene: str) -> list[str]:
    """workspace/incoming/<場景>/ 底下的資料夾（不含 . 開頭）。"""
    d = incoming_dir(paths, scene)
    if not d.is_dir():
        return []
    return sorted(p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith("."))


def check_session(paths: ProjectPaths, scene: str, name: str) -> str:
    """--source：incoming/<場景>/ 底下的資料夾名稱 → 絕對路徑。"""
    if name not in incoming_sessions(paths, scene):
        raise JobError(f"incoming/{scene}/ 底下沒有 {name}（--source 只能選這裡的資料夾）")
    return (incoming_dir(paths, scene) / name).as_posix()


def check_run(paths: ProjectPaths, step: str, scene: str, run: str) -> str:
    if not RUN_NAME_RE.match(run) or not (step_dir(paths.runs_dir, step, scene) / run).is_dir():
        raise JobError(f"{step} 沒有 run：{run}（場景 {scene}）")
    return run


def check_pipeline_run(paths: ProjectPaths, scene: str, run: str) -> str:
    if not RUN_NAME_RE.match(run) or not (scene_dir(paths, scene) / run / PIPELINE_FILE).is_file():
        raise JobError(f"場景 {scene} 沒有流程 run：{run}")
    return run


def build_fetch(body: Mapping[str, Any]) -> JobSpec:
    """kind = fetch（M8c）：gs3d pi fetch --scene S --session X --kind K。場景可以還沒有設定檔。"""
    scene, session = _str(body, "scene") or "", _str(body, "session") or ""
    kind_on_pi = _str(body, "kind_on_pi") or "video"
    if body.get("dry_run") or _str_list(body, "sets"):
        raise JobError("下載沒有試跑與 --set")
    try:
        check_names(scene, session, kind_on_pi)
    except PiError as e:
        raise JobError(str(e)) from None
    return JobSpec(FETCH, scene, ("pi", "fetch", "--scene", scene, "--session", session, "--kind", kind_on_pi))


def build_deploy(paths: ProjectPaths, body: Mapping[str, Any]) -> JobSpec:
    """kind = deploy（M8d）：gs3d deploy --scene S [--run R] [--dry-run]。不排隊（同採用）。"""
    scene = check_scene(paths, _str(body, "scene"))
    dry = body.get("dry_run", False)
    if not isinstance(dry, bool):
        raise JobError("dry_run 要是 true / false")
    if _str_list(body, "sets"):
        raise JobError("部署沒有 --set")
    args = ["deploy", "--scene", scene]
    run = _str(body, "run")
    if run is not None:
        args += ["--run", check_run(paths, "export", scene, run)]
    if dry:
        args.append("--dry-run")
    return JobSpec(DEPLOY, scene, tuple(args), None, dry)


def build_spec(paths: ProjectPaths, body: Mapping[str, Any]) -> JobSpec:
    """POST /api/jobs 的內容 → JobSpec（docs/api.md 第 6 節「工作的欄位」）。"""
    kind = body.get("kind")
    if kind == FETCH:
        return build_fetch(body)
    if kind == DEPLOY:
        return build_deploy(paths, body)
    scene = check_scene(paths, _str(body, "scene"))
    dry = body.get("dry_run", False)
    if not isinstance(dry, bool):
        raise JobError("dry_run 要是 true / false")
    sets = check_sets(paths, scene, _str_list(body, "sets"))
    step: str | None = None
    if kind == "pipeline":
        args = ["pipeline", "run", "--scene", scene]
        for name in _str_list(body, "sources"):
            args += ["--source", check_session(paths, scene, name)]
        for key, flag in (("from", "--from"), ("to", "--to")):
            v = _str(body, key)
            if v is not None:
                if v not in PIPELINE_ORDER:
                    raise JobError(f"{key} 要是流程的步驟（{'、'.join(PIPELINE_ORDER)}）")
                args += [flag, v]
    elif kind == "resume":
        if sets:
            raise JobError("接續沿用原流程的設定，不能加 --set")
        args = ["pipeline", "run", "--scene", scene, "--resume"]
        run = _str(body, "run")
        if run is not None:
            args.append(check_pipeline_run(paths, scene, run))
    elif kind == "step":
        step = _str(body, "step")
        if step is None or step not in REGISTRY:
            raise JobError(f"未知的步驟：{step}")
        args = _step_args(paths, scene, step, body)
        if dry and not REGISTRY[step].supports_dry_run:
            ok = "、".join(n for n, s in REGISTRY.items() if s.supports_dry_run)
            raise JobError(f"{step} 不支援試跑（支援：{ok}）")
    else:
        raise JobError("kind 要是 pipeline、resume、step、fetch 或 deploy")
    for s in sets:
        args += ["--set", s]
    if dry:
        args.append("--dry-run")
    return JobSpec(str(kind), scene, tuple(args), step, dry)


def _step_args(paths: ProjectPaths, scene: str, step: str, body: Mapping[str, Any]) -> list[str]:
    info = STEPS_BY_NAME[step]
    args = ["run", step, "--scene", scene]
    inputs = _str_list(body, "input_runs")
    if inputs:
        if info.upstream is None:
            raise JobError(f"{step} 沒有上游 run（ingest 用 source 選 session）")
        if len(inputs) > 1 and step != "preprocess":
            raise JobError("只有 preprocess 可以給多個輸入 run（多段錄影合併）")
        for r in inputs:
            args += ["--input-run", check_run(paths, info.upstream, scene, r)]
    source = _str(body, "source")
    if step == "ingest":
        if source is None:
            raise JobError("ingest 要選 incoming 底下的 session")
        args += ["--source", check_session(paths, scene, source)]
    elif source is not None:
        raise JobError("只有 ingest 有 source")
    latest = body.get("latest", "default") or "default"
    if latest == "no":
        args.append("--no-latest")
    elif latest == "force":
        args.append("--force-latest")
    elif latest != "default":
        raise JobError("latest 要是 default、no 或 force")
    presets = _str(body, "presets")
    if presets is not None:
        if step not in SWEEP_STEPS:
            raise JobError("只有 sfm_sweep、train_sweep 有 presets")
        if not PRESETS_RE.match(presets):
            raise JobError("presets 要是逗號分隔的設定組名稱（英數字、_、-）")
        args += ["--presets", presets]
    return args


def build_adopt(paths: ProjectPaths, body: Mapping[str, Any]) -> JobSpec:
    """POST /api/adopt → gs3d runs adopt --scene S --step STEP RUN。"""
    scene = check_scene(paths, _str(body, "scene"))
    step = _str(body, "step")
    if step is None or step not in STEPS_BY_NAME:
        raise JobError(f"未知的步驟：{step}")
    run = check_run(paths, step, scene, _str(body, "run") or "")
    return JobSpec("adopt", scene, ("runs", "adopt", "--scene", scene, "--step", step, run), step)


def form_options(paths: ProjectPaths, scene: str) -> dict[str, Any]:
    """GET /api/form/<場景>：步驟、各步驟的 run（新的在前）與 latest、流程 run、incoming 的 session。"""
    check_scene(paths, scene)
    runs: dict[str, list[str]] = {}
    for r in list_runs(paths, scene):
        runs.setdefault(r.step, []).append(r.run)
    steps = [{"name": s.name, "title": s.title, "upstream": s.upstream, "experimental": s.experimental,
              "dry_run": REGISTRY[s.name].supports_dry_run} for s in STEPS if s.name in REGISTRY]
    return {"scene": scene, "steps": steps, "pipeline_order": list(PIPELINE_ORDER),
            "runs": {k: sorted(v, reverse=True) for k, v in runs.items()},
            "latest": {s.name: read_latest(step_dir(paths.runs_dir, s.name, scene)) for s in STEPS},
            "pipelines": sorted((p.name for p in list_pipelines(paths, scene)), reverse=True),
            "sessions": incoming_sessions(paths, scene)}


# ---------------------------------------------------------------- 工作紀錄
def jobs_dir(paths: ProjectPaths) -> Path:
    return paths.workspace / "jobs"


def job_dir_of(paths: ProjectPaths, name: str) -> Path:
    d = jobs_dir(paths) / name
    if not JOB_RE.match(name) or not (d / JOB_FILE).is_file():
        raise JobError(f"沒有工作：{name}")
    return d


def gs3d_command(paths: ProjectPaths, args: Sequence[str]) -> list[str]:
    """實際執行的指令：同一個 Python 的 `-m gs3d_pipeline`（= gs3d），工作區與專案根目錄同網頁伺服器。"""
    return [sys.executable, "-m", "gs3d_pipeline", "--root", str(paths.root), "--workspace", str(paths.workspace),
            *args]


def wrapper_command(job: Path) -> list[str]:
    return [sys.executable, "-m", "gs3d_pipeline.webui.jobrun", str(job)]


def create_job(paths: ProjectPaths, spec: JobSpec, cmd: Sequence[str], now: datetime | None = None,
               base: Path | None = None) -> Path:
    """base（M11b）：工作資料夾放在哪裡，省略時 workspace/jobs/（新網站的下載放在 workspace/fetch/）。"""
    base = base if base is not None else jobs_dir(paths)
    base.mkdir(parents=True, exist_ok=True)
    t = now or datetime.now()
    stamp = t.strftime("job_%Y%m%d_%H%M%S")
    for i in range(1, 1000):
        d = base / (stamp if i == 1 else f"{stamp}_{i}")
        try:
            d.mkdir()
        except FileExistsError:
            continue
        write_json_atomic(d / JOB_FILE, {
            "schema_version": SCHEMA_VERSION, "job": d.name, "kind": spec.kind, "scene": spec.scene,
            "step": spec.step, "dry_run": spec.dry_run, "queued": spec.queued, "args": list(spec.args),
            "command": spec.command, "cmd": list(cmd), "cwd": str(paths.root),
            "created": t.isoformat(timespec="seconds")})
        return d
    raise JobError("同一秒建立了太多工作")


def pid_alive(pid: object, job: Path) -> bool:
    """包裝程式還在：/proc/<pid>/cmdline 含工作資料夾名稱（避免 pid 被重複使用；殭屍程序的 cmdline 是空的）。"""
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        return job.name.encode() in Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False


def read_job(d: Path, alive: Callable[[object, Path], bool] = pid_alive) -> dict[str, Any]:
    """工作的內容與狀態（data_contracts 第 17 節）。"""
    job = read_json_safe(d / JOB_FILE) or {}
    started = read_json_safe(d / STARTED_FILE)
    stop = read_json_safe(d / STOP_FILE)
    state = "queued"
    if (d / CANCELLED_FILE).exists():
        state = "cancelled"
    elif isinstance(started, dict):
        running = alive(started.get("pid"), d)
        state = "running" if running else "lost"
    result = read_json_safe(d / RESULT_FILE)          # 在檢查程序之後讀：程序剛結束時不會誤判成 lost
    if isinstance(result, dict) and state != "cancelled":
        state = "finished"
    code = result.get("exit_code") if isinstance(result, dict) else None
    keys = ("job", "kind", "scene", "step", "dry_run", "queued", "args", "command", "created")
    return {**{k: job.get(k) for k in keys}, "job": d.name, "state": state, "exit_code": code,
            "exit_text": (EXIT_TEXT.get(code, f"結束碼 {code}") if code is not None else None),
            "pid": started.get("pid") if isinstance(started, dict) else None,
            "started": started.get("started") if isinstance(started, dict) else None,
            "finished": result.get("finished") if isinstance(result, dict) else None,
            "seconds": result.get("seconds") if isinstance(result, dict) else None,
            "stop_requested": stop.get("requested") if isinstance(stop, dict) else None}


def list_jobs(paths: ProjectPaths, alive: Callable[[object, Path], bool] = pid_alive) -> list[dict[str, Any]]:
    """所有工作，舊的在前（同一秒的 _2、_10 依建立時間再依數字排）。"""
    base = jobs_dir(paths)
    if not base.is_dir():
        return []

    def order(p: Path) -> tuple[str, int]:            # job_YYYYMMDD_HHMMSS 是前 19 字，之後是 _n
        return p.name[:19], int(p.name[20:]) if len(p.name) > 19 else 1

    dirs = sorted((p for p in base.iterdir() if JOB_RE.match(p.name) and (p / JOB_FILE).is_file()), key=order)
    return [read_job(d, alive) for d in dirs]


def job_detail(paths: ProjectPaths, name: str, alive: Callable[[object, Path], bool] = pid_alive) -> dict[str, Any]:
    """GET /api/jobs/<job>：工作 + output.log 末段 + 該場景在工作期間建立的 run 與流程。"""
    d = job_dir_of(paths, name)
    job = read_job(d, alive)
    lines, total = tail_lines(d / OUTPUT_FILE, LOG_TAIL_DEFAULT)
    return {**job, "log": lines, "log_total": total, "related": related_runs(paths, job)}


def related_runs(paths: ProjectPaths, job: Mapping[str, Any]) -> list[dict[str, Any]]:
    scene, t0 = job.get("scene"), job.get("started")
    if not scene or not t0 or job.get("kind") in ("adopt", FETCH, DEPLOY):
        return []
    t1 = job.get("finished") or datetime.now().isoformat(timespec="seconds")
    lo, hi = str(t0)[:19], str(t1)[:19]
    out: list[dict[str, Any]] = [
        {"kind": "run", "step": r.step, "run": r.run, "status": r.status, "created": r.created}
        for r in list_runs(paths, str(scene)) if r.created and lo <= r.created[:19] <= hi]
    for p in list_pipelines(paths, str(scene)):
        created = datetime.strptime(p.name[4:19], "%Y%m%d_%H%M%S").isoformat()
        if lo <= created <= hi:
            out.append({"kind": "pipeline", "step": None, "run": p.name, "status": None, "created": created})
    return sorted(out, key=lambda x: str(x["created"]))


# ---------------------------------------------------------------- 執行
def external_busy(paths: ProjectPaths) -> str | None:
    """工作區中有執行中的 run 或流程（含終端機啟動的）時，回傳說明；否則 None（決定 1）。"""
    for r in list_runs(paths):
        if r.status == "running":
            return f"等待執行中的 {r.step}（{r.scene} {r.run}）結束"
    if paths.pipelines_dir.is_dir():
        for sd in sorted(p for p in paths.pipelines_dir.iterdir() if p.is_dir()):
            for p in list_pipelines(paths, sd.name):
                try:
                    state = read_pipeline(p).get("state")
                except (OSError, ValueError, Gs3dError):
                    continue
                if state == "running":
                    return f"等待執行中的流程（{sd.name} {p.name}）結束"
    return None


def launch_wrapper(job: Path) -> subprocess.Popen[bytes]:
    """以新的 process group 啟動包裝程式（與網頁伺服器分開）；寫 started.json。"""
    proc = subprocess.Popen(wrapper_command(job), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    write_json_atomic(job / STARTED_FILE, {"pid": proc.pid, "started": datetime.now().isoformat(timespec="seconds"),
                                           "hostname": socket.gethostname()})
    return proc


class JobQueue:
    """排隊與執行（網頁伺服器內一個背景執行緒，每 TICK_S 秒檢查一次）。"""

    def __init__(self, paths: ProjectPaths, *,
                 command_for: Callable[[ProjectPaths, Sequence[str]], list[str]] = gs3d_command,
                 busy_check: Callable[[ProjectPaths], str | None] = external_busy,
                 alive: Callable[[object, Path], bool] = pid_alive,
                 launcher: Callable[[Path], subprocess.Popen[bytes]] = launch_wrapper,
                 clock: Callable[[], float] = time.time) -> None:
        self.paths = paths
        self.command_for = command_for
        self.busy_check = busy_check
        self.alive = alive
        self.launcher = launcher
        self.clock = clock
        self.busy: str | None = None         # 排隊的工作為什麼還沒開始
        self._procs: dict[str, subprocess.Popen[bytes]] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- 送出
    def submit(self, spec: JobSpec) -> dict[str, Any]:
        """建立工作；排隊的工作回傳紀錄，不排隊的（試跑、採用）執行完才回傳（含 log）。"""
        d = create_job(self.paths, spec, self.command_for(self.paths, spec.args))
        if spec.queued:
            return read_job(d, self.alive)
        proc = self.launcher(d)
        try:
            proc.wait(timeout=SYNC_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            _signal_group(proc.pid, signal.SIGTERM)
            proc.wait()
        return job_detail(self.paths, d.name, self.alive)

    # ---- 停止 / 取消
    def stop_job(self, name: str) -> dict[str, Any]:
        with self._lock:
            d = job_dir_of(self.paths, name)
            job = read_job(d, self.alive)
            if job["state"] == "queued":
                write_json_atomic(d / CANCELLED_FILE, {"cancelled": _now()})
            elif job["state"] == "running":
                if not job["queued"]:
                    raise JobError("試跑、採用、部署不能停止（會在幾分鐘內結束）")
                if job["stop_requested"] is None:
                    _signal_group(job["pid"], signal.SIGINT)
                    write_json_atomic(d / STOP_FILE, {"requested": _now(), "requested_ts": self.clock(),
                                                      "sigterm": None})
            else:
                raise JobError(f"工作已結束（{job['state']}），不能停止")
            return read_job(d, self.alive)

    # ---- 排隊
    def tick(self) -> None:
        with self._lock:
            for name, p in list(self._procs.items()):           # 回收已結束的子程序（避免殭屍程序）
                if p.poll() is not None:
                    del self._procs[name]
            jobs = list_jobs(self.paths, self.alive)
            self._escalate(jobs)
            reasons = [r for lane in LANES if (r := self._tick_lane(jobs, lane))]
            self.busy = "；".join(reasons) or None

    def _tick_lane(self, jobs: Sequence[Mapping[str, Any]], lane: str) -> str | None:
        """一個佇列（gpu / fetch）：可以開始就啟動第一個排隊的工作；不能開始時回傳原因。"""
        mine = [j for j in jobs if j["queued"] and lane_of(j) == lane]
        running = [j for j in mine if j["state"] == "running"]
        waiting = [j for j in mine if j["state"] == "queued"]
        if not waiting:
            return None
        if running:
            return f"等待工作 {running[0]['job']}（{running[0]['command']}）結束"
        nxt = waiting[0]
        if lane == FETCH:                   # 要下載的 session 正被 GPU 工作使用（排隊或執行中）
            target = _fetch_target(self.paths, nxt.get("args"))
            users = [j for j in jobs if j["queued"] and lane_of(j) != FETCH
                     and j["state"] in ("queued", "running") and target in (j.get("args") or ())]
            if users:
                return f"下載等待工作 {users[0]['job']}（使用同一個 session）結束"
        else:
            reason = self.busy_check(self.paths)
            if reason:
                return reason
            for j in jobs:                  # GPU 工作要用的 session 正在下載
                if j["state"] == "running" and lane_of(j) == FETCH:
                    target = _fetch_target(self.paths, j.get("args"))
                    if target in (nxt.get("args") or ()):
                        return f"等待下載 {j['job']}（{j['command']}）結束"
        log.info(f"開始工作 {nxt['job']}：{nxt['command']}")
        self._procs[str(nxt["job"])] = self.launcher(jobs_dir(self.paths) / str(nxt["job"]))
        return None

    def _escalate(self, jobs: Sequence[Mapping[str, Any]]) -> None:
        """停止後 STOP_GRACE_S 秒還沒結束：送 SIGTERM（只送一次）。"""
        for j in jobs:
            if j["state"] != "running" or j["stop_requested"] is None:
                continue
            d = jobs_dir(self.paths) / str(j["job"])
            stop = read_json_safe(d / STOP_FILE)
            if not isinstance(stop, dict) or stop.get("sigterm") is not None:
                continue
            if self.clock() - float(stop.get("requested_ts") or 0) >= STOP_GRACE_S:
                _signal_group(j["pid"], signal.SIGTERM)
                write_json_atomic(d / STOP_FILE, {**stop, "sigterm": _now()})

    def start(self) -> None:
        """背景執行緒：每 TICK_S 秒 tick 一次（gs3d serve 啟動時呼叫）。"""
        def loop() -> None:
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception:                    # 排隊檢查失敗不能讓執行緒結束
                    log.exception("排隊檢查失敗")
                self._stop.wait(TICK_S)
        self._thread = threading.Thread(target=loop, name="gs3d-jobs", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()


def _fetch_target(paths: ProjectPaths, args: object) -> str | None:
    """下載工作的參數（pi fetch --scene S --session X …）→ 下載到的資料夾（同 check_session 的寫法）。"""
    if not isinstance(args, (list, tuple)):
        return None
    a = [str(x) for x in args]
    try:
        scene, session = a[a.index("--scene") + 1], a[a.index("--session") + 1]
    except (ValueError, IndexError):
        return None
    return (incoming_dir(paths, scene) / session).as_posix()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _signal_group(pid: object, sig: signal.Signals) -> None:
    """送訊號給整個 process group（包裝程式以 start_new_session 啟動，pgid = pid）。"""
    if not isinstance(pid, int) or pid <= 0:
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, sig)
