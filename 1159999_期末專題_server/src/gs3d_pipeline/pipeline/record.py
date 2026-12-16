"""流程紀錄與流程鎖（M4）。

workspace/pipelines/<scene>/
├── .lock                  執行中的流程（同一場景同時只能有一個）
└── run_YYYYMMDD_HHMMSS/   一個流程：pipeline.json、status.json、events.jsonl、pipeline.log（接續也寫在這裡）

格式見 docs/data_contracts.md 第 10 節；行為見 docs/pipeline.md。
- pipeline.json：要求、每一步最近一次的結果、每次執行（含接續）的紀錄；每次變動都整檔原子寫入。
- status.json / events.jsonl：沿用 runtime/events.py 的 EventLog，擴充流程用的事件類型與 status 欄位。
- 流程的 log 用獨立的 logger（gs3d-pipeline），和步驟的 gs3d logger 互不影響。
- 鎖檔：先寫暫存檔再建立硬連結（已存在就失敗），建立與寫入內容是同一個原子操作，不會讀到空的鎖檔。

程式來源：
  ① Python 標準函式庫 os、socket、json、time、logging、pathlib（Path.hardlink_to）
  ② run 資料夾的命名沿用 runtime/run.py 的 create_run_dir；事件 / 狀態沿用 runtime/events.py
  ③ 自行撰寫（原資料夾沒有流程執行）；M6d（2026-12-15）：一步多個 run 時 results 的 run 以逗號連接；
     M6e（2026-12-16）：步驟狀態 warned（品質門檻未過、自動採用）也算完成
"""

from __future__ import annotations

import json
import os
import socket
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline.runtime.errors import InputError, RunStateError
from gs3d_pipeline.runtime.events import EventLog
from gs3d_pipeline.runtime.io import read_json, read_json_or, write_json_atomic
from gs3d_pipeline.runtime.logs import close_logger, setup_logger
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import RUN_NAME_RE, create_run_dir, process_gone, resolve_run

SCHEMA_VERSION = 1
PIPELINE_FILE = "pipeline.json"
LOCK_FILE = ".lock"
LOG_FILE = "pipeline.log"
LOGGER_NAME = "gs3d-pipeline"
PIPELINE_EVENT_TYPES = frozenset({
    "pipeline_start", "resume", "step_start", "step_end", "warning", "error", "pipeline_end",
})


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def scene_dir(paths: ProjectPaths, scene: str) -> Path:
    """workspace/pipelines/<scene>/"""
    return paths.pipelines_dir / scene


# ---------------------------------------------------------------- 讀取
def list_pipelines(paths: ProjectPaths, scene: str) -> list[Path]:
    """該場景的流程資料夾（依名稱排序 = 依建立時間）。"""
    d = scene_dir(paths, scene)
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if RUN_NAME_RE.match(p.name) and (p / PIPELINE_FILE).is_file())


def find_pipeline(paths: ProjectPaths, scene: str, ref: str | None = None) -> Path:
    """ref 省略或 latest：該場景最新的流程；否則為流程的 run 名稱或路徑。"""
    if ref is None or ref == "latest":
        runs = list_pipelines(paths, scene)
        if not runs:
            raise InputError(f"場景 {scene} 沒有流程紀錄（{paths.rel(scene_dir(paths, scene))}）；"
                             "請先執行 gs3d pipeline run")
        return runs[-1]
    p = resolve_run(scene_dir(paths, scene), ref)
    if not (p / PIPELINE_FILE).is_file():
        raise InputError(f"{p} 不是流程紀錄（沒有 {PIPELINE_FILE}）")
    return p


def effective_state(data: dict[str, Any]) -> str:
    """pipeline.json 的狀態；running 但行程已不存在時為 interrupted（只在讀取時判斷）。"""
    state = str(data.get("state", "unknown"))
    if state == "running" and process_gone(data.get("pid"), data.get("hostname")):
        return "interrupted"
    return state


def read_pipeline(run_dir: Path) -> dict[str, Any]:
    """讀 pipeline.json，state 換成 effective_state。"""
    data = read_json(Path(run_dir) / PIPELINE_FILE)
    if not isinstance(data, dict):
        raise InputError(f"{run_dir / PIPELINE_FILE} 格式不對（不是 JSON 物件）")
    data["state"] = effective_state(data)
    return data


def pipeline_status(paths: ProjectPaths, scene: str, ref: str | None = None) -> dict[str, Any]:
    """gs3d pipeline status：流程紀錄、status.json、目前步驟 run 的 status.json、鎖。"""
    run_dir = find_pipeline(paths, scene, ref)
    data = read_pipeline(run_dir)
    status = read_json_or(run_dir / "status.json", None)
    current = None
    if data["state"] == "running" and isinstance(status, dict) and status.get("current_path"):
        current = read_json_or(paths.workspace / str(status["current_path"]) / "status.json", None)
    return {"path": paths.ws_rel(run_dir), "pipeline": data, "status": status, "current": current,
            "lock": active_lock(paths, scene)}


# ---------------------------------------------------------------- 鎖
def read_lock(path: Path) -> dict[str, Any] | None:
    """鎖檔內容；不存在時 None；內容損壞時 {}（視為過期）。"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def lock_is_stale(info: dict[str, Any]) -> bool:
    """鎖檔已過期：內容損壞，或同一台主機上已經沒有該 pid。其他主機的鎖無法判斷，視為有效。"""
    return not info or process_gone(info.get("pid"), info.get("hostname"))


def active_lock(paths: ProjectPaths, scene: str) -> dict[str, Any] | None:
    """有效的流程鎖內容（gs3d run 印警告用）；沒有或已過期時 None。"""
    info = read_lock(scene_dir(paths, scene) / LOCK_FILE)
    if info is None or lock_is_stale(info):
        return None
    return info


class PipelineLock:
    """一個場景的流程鎖。acquire() 取得；release() 只刪除自己建立的鎖。"""

    def __init__(self, path: Path, info: dict[str, Any]) -> None:
        self.path = path
        self.info = info

    @classmethod
    def acquire(cls, paths: ProjectPaths, scene: str) -> tuple[PipelineLock, dict[str, Any] | None]:
        """回傳 (鎖, 被移除的過期鎖內容或 None)；已有有效的鎖時丟 RunStateError。"""
        d = scene_dir(paths, scene)
        d.mkdir(parents=True, exist_ok=True)
        path = d / LOCK_FILE
        info = {"pid": os.getpid(), "hostname": socket.gethostname(), "started": now_iso()}
        stale: dict[str, Any] | None = None
        tmp = d / f".lock.{os.getpid()}.tmp"
        for _ in range(3):
            tmp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
            try:
                path.hardlink_to(tmp)            # 已存在時 FileExistsError；建立與內容是同一個原子操作
                return cls(path, info), stale
            except FileExistsError:
                other = read_lock(path)
                if other is None:                # 剛好被另一個流程刪除：再試一次
                    continue
                if not lock_is_stale(other):
                    msg = (f"場景 {scene} 已有流程在執行（pid {other.get('pid')}、主機 {other.get('hostname')}、"
                           f"開始 {other.get('started')}）")
                    if other.get("hostname") != info["hostname"]:
                        msg += f"；鎖檔來自其他主機，無法確認是否仍在執行，確認沒有在執行後刪除 {path}"
                    raise RunStateError(msg) from None
                stale = other
                path.unlink(missing_ok=True)
            finally:
                tmp.unlink(missing_ok=True)
        raise RunStateError(f"無法取得流程鎖 {path}（重試 3 次）")

    def release(self) -> None:
        cur = read_lock(self.path)
        if cur and cur.get("pid") == self.info["pid"] and cur.get("hostname") == self.info["hostname"]:
            self.path.unlink(missing_ok=True)


# ---------------------------------------------------------------- 寫入
class PipelineRecord:
    """一個流程資料夾的寫入端：pipeline.json、status.json、events.jsonl、pipeline.log。"""

    def __init__(self, paths: ProjectPaths, run_dir: Path, data: dict[str, Any], verbose: int = 0) -> None:
        self.paths = paths
        self.run_dir = Path(run_dir)
        self.data = data
        n_total = len(data["steps"])
        self.events = EventLog(self.run_dir, "pipeline", str(data["scene"]), event_types=PIPELINE_EVENT_TYPES,
                               extra_status={"steps_total": n_total, "steps_done": 0, "current_step": None,
                                             "current_run": None, "current_path": None})
        self.log = setup_logger(self.run_dir, verbose, name=LOGGER_NAME, filename=LOG_FILE)
        self.last_step: str | None = None
        self._done = 0
        self._t0 = time.monotonic()

    # ---- 建立 / 開啟
    @classmethod
    def create(cls, paths: ProjectPaths, *, scene: str, request: dict[str, Any], steps: Sequence[str],
               config_hash: str, verbose: int = 0) -> PipelineRecord:
        run_dir = create_run_dir(scene_dir(paths, scene))
        data: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION, "scene": scene, "run": run_dir.name,
            "created": now_iso(), "finished": None,
            "request": request, "steps": list(steps), "config_hash": config_hash,
            "state": "running", "exit_code": None, "stopped_at": None,
            "pid": os.getpid(), "hostname": socket.gethostname(),
            "results": {}, "attempts": [],
        }
        rec = cls(paths, run_dir, data, verbose)
        rec.save()
        return rec

    @classmethod
    def open(cls, paths: ProjectPaths, run_dir: Path, verbose: int = 0) -> PipelineRecord:
        data = read_json(Path(run_dir) / PIPELINE_FILE)
        if not isinstance(data, dict):
            raise InputError(f"{run_dir / PIPELINE_FILE} 格式不對（不是 JSON 物件）")
        return cls(paths, run_dir, data, verbose)

    def save(self) -> None:
        write_json_atomic(self.run_dir / PIPELINE_FILE, self.data)

    @property
    def n_total(self) -> int:
        return len(self.data["steps"])

    def _progress(self) -> float:
        return self._done / self.n_total if self.n_total else 1.0

    # ---- 一次執行（第一次或接續）
    def begin_attempt(self, start_step: str | None, skipped: Sequence[str], config_hash: str) -> int:
        attempts: list[dict[str, Any]] = self.data["attempts"]
        if attempts and attempts[-1].get("state") == "running":
            attempts[-1]["state"] = "interrupted"          # 上一次被強制結束，沒有寫入結果
        n = len(attempts) + 1
        attempts.append({"n": n, "started": now_iso(), "finished": None, "start_step": start_step,
                         "skipped": list(skipped), "pid": os.getpid(), "config_hash": config_hash,
                         "state": "running", "exit_code": None})
        self.data.update(state="running", exit_code=None, stopped_at=None, finished=None,
                         pid=os.getpid(), hostname=socket.gethostname())
        self.save()
        self._done = len(skipped)
        self._t0 = time.monotonic()
        req = self.data["request"]
        if n == 1:
            self.events.emit("pipeline_start", attempt=n, steps=self.data["steps"],
                             **{"from": req.get("from"), "to": req.get("to")})
        else:
            self.events.emit("resume", attempt=n, start_step=start_step, skipped=list(skipped))
        self.events.update_status(state="running", exit_code=None, steps_done=self._done, progress=self._progress(),
                                  current_step=None, current_run=None, current_path=None,
                                  message=f"第 {n} 次執行" + (f"，從 {start_step} 開始" if start_step else ""))
        return n

    @property
    def attempt(self) -> int:
        return len(self.data["attempts"])

    # ---- 步驟
    def step_begin(self, step: str, input_run: str | None) -> None:
        """步驟開始前（run 資料夾還沒建立）。"""
        self.last_step = step
        self.data["results"][step] = {"run": None, "status": "running", "exit_code": None, "attempt": self.attempt,
                                      "input_run": input_run, "started": now_iso(), "finished": None, "seconds": None}
        self.save()
        self.events.update_status(current_step=step, current_run=None, current_path=None, message=f"{step} 開始")

    def step_run_created(self, step: str, run_dir: Path) -> None:
        """execute_step 的 on_start：run 資料夾建立後馬上記錄。

        同一步在一次執行中建立多個 run（M6d：多個 --source 各 ingest 一次）時，run 以逗號連接。
        """
        r = self.data["results"][step]
        r["run"] = f"{r['run']},{run_dir.name}" if r.get("run") else run_dir.name
        self.save()
        path = self.paths.ws_rel(run_dir)
        self.events.emit("step_start", step=step, run=run_dir.name, path=path, input_run=r.get("input_run"))
        self.events.update_status(current_step=step, current_run=run_dir.name, current_path=path,
                                  message=f"{step} 執行中")

    def step_end(self, step: str, status: str, exit_code: int, seconds: float, *,
                 failed_checks: Sequence[str] | None = None, error: str | None = None) -> None:
        r = self.data["results"][step]
        r.update(status=status, exit_code=exit_code, finished=now_iso(), seconds=round(seconds, 2))
        if failed_checks:
            r["failed_checks"] = list(failed_checks)
        if error:
            r["error"] = error
        self.save()
        self.events.emit("step_end", step=step, run=r.get("run"), status=status, exit_code=exit_code,
                         seconds=round(seconds, 2))
        if status in ("passed", "warned"):              # warned（M6e）：品質門檻未過、已自動採用，也算完成
            self._done += 1
        self.events.update_status(steps_done=self._done, progress=self._progress(), current_step=None,
                                  current_run=None, current_path=None, message=f"{step}：{status}")

    # ---- 訊息與結束
    def warn(self, message: str) -> None:
        self.log.warning(message)
        self.events.emit("warning", message=message)

    def error(self, message: str, error_type: str) -> None:
        self.log.error(message)
        self.events.emit("error", message=message, error_type=error_type)

    def finish(self, state: str, exit_code: int, stopped_at: str | None, message: str) -> None:
        now = now_iso()
        self.data.update(state=state, exit_code=exit_code, stopped_at=stopped_at, finished=now)
        if self.data["attempts"]:
            self.data["attempts"][-1].update(finished=now, state=state, exit_code=exit_code)
        self.save()
        self.events.emit("pipeline_end", state=state, exit_code=exit_code, stopped_at=stopped_at,
                         seconds=round(time.monotonic() - self._t0, 2))
        self.events.update_status(state=state, exit_code=exit_code, current_step=None, current_run=None,
                                  current_path=None, message=message)

    def close(self) -> None:
        close_logger(self.log)
