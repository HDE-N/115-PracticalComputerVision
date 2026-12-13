"""manifest.json：run 的來源、程式版本、環境、上游與最終狀態。

格式見 docs/data_contracts.md 第 2 節。建立 run 時寫一次（status = running），結束時更新。
M4：加 pid（判斷 interrupted）與 adopted（gs3d runs adopt）。

程式來源：
  ① Python 標準函式庫 os、platform、socket、subprocess（git rev-parse / git status）
  ③ 自行撰寫（原資料夾沒有 manifest）
"""

from __future__ import annotations

import os
import platform
import socket
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline import PACKAGE_NAME, __version__
from gs3d_pipeline.runtime.io import read_json, write_json_atomic

SCHEMA_VERSION = 1
MANIFEST_FILE = "manifest.json"
GIT_TIMEOUT_S = 10


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=GIT_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode == 0 else None


def code_info(root: Path) -> dict[str, Any]:
    """套件版本與 git commit；git_dirty 只看本專案資料夾（不含工作區，工作區已被 .gitignore 排除）。"""
    commit = _git(root, "rev-parse", "HEAD")
    status = _git(root, "status", "--porcelain", "--", ".")
    return {
        "package": PACKAGE_NAME,
        "version": __version__,
        "git_commit": commit.strip() if commit else None,
        "git_dirty": (bool(status.strip()) if status is not None else None),
    }


def environment_info() -> dict[str, Any]:
    return {"python": platform.python_version(), "platform": platform.platform(), "hostname": socket.gethostname()}


def new_manifest(*, step: str, scene: str, run_dir: Path, root: Path, options: dict[str, Any],
                 config: dict[str, Any], created: datetime | None = None) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "step": step,
        "scene": scene,
        "run": Path(run_dir).name,
        "status": "running",
        "exit_code": None,
        "latest_updated": False,
        "created": (created or datetime.now()).isoformat(timespec="seconds"),
        "finished": None,
        "upstream": {},
        "options": options,
        "code": code_info(root),
        "environment": environment_info(),
        "config": config,
        "tools": {},
        "error": None,
        "pid": os.getpid(),                      # M4：判斷 interrupted（行程被強制結束）
        "adopted": None,                         # M4：gs3d runs adopt 的紀錄
    }


def write_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    write_json_atomic(Path(run_dir) / MANIFEST_FILE, manifest)


def read_manifest(run_dir: Path) -> dict[str, Any] | None:
    """沒有 manifest.json（原資料夾的 run，版本 0）時回傳 None。"""
    p = Path(run_dir) / MANIFEST_FILE
    if not p.exists():
        return None
    data = read_json(p)
    return data if isinstance(data, dict) else None
