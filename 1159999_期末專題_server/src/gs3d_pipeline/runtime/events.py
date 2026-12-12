"""事件紀錄（events.jsonl）與目前狀態（status.json）。

- events.jsonl：一行一個事件，只增不改；前端記住讀到的位置，往下讀新增的行即可。
- status.json：目前狀態，每次更新都整檔原子寫入，讀取時一定是完整 JSON。
格式見 docs/data_contracts.md 第 3、4 節。

程式來源：
  ① Python 標準函式庫 datetime、threading
  ③ 自行撰寫（原資料夾沒有事件紀錄）
"""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline.runtime.io import append_jsonl, write_json_atomic

SCHEMA_VERSION = 1
EVENTS_FILE = "events.jsonl"
STATUS_FILE = "status.json"

EVENT_TYPES = frozenset({
    "run_start", "upstream", "stage_start", "stage_end", "progress", "command_start", "command_end",
    "check", "warning", "error", "run_end",
})


def now_ms() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


class EventLog:
    """一個 run 的事件與狀態；外部指令的輸出執行緒也可能呼叫，所以寫入時加鎖。"""

    def __init__(self, run_dir: Path, step: str, scene: str) -> None:
        self.run_dir = Path(run_dir)
        self.events_path = self.run_dir / EVENTS_FILE
        self.status_path = self.run_dir / STATUS_FILE
        self._seq = 0
        self._lock = threading.Lock()
        self._status: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION, "step": step, "scene": scene, "run": self.run_dir.name,
            "state": "running", "stage": None, "progress": None, "message": "", "exit_code": None,
            "updated": now_ms(),
        }

    @property
    def status(self) -> dict[str, Any]:
        return dict(self._status)

    def emit(self, type_: str, **fields: Any) -> dict[str, Any]:
        if type_ not in EVENT_TYPES:
            raise ValueError(f"未定義的事件類型：{type_}")
        with self._lock:
            self._seq += 1
            rec = {"ts": now_ms(), "seq": self._seq, "type": type_, **fields}
            append_jsonl(self.events_path, rec)
        return rec

    def update_status(self, **fields: Any) -> None:
        unknown = set(fields) - set(self._status)
        if unknown:
            raise ValueError(f"status.json 沒有這些欄位：{sorted(unknown)}")
        with self._lock:
            self._status.update(fields)
            self._status["updated"] = now_ms()
            write_json_atomic(self.status_path, self._status)
