"""網頁介面（M8a）讀取 run、流程與系統狀態的函式：不依賴 Flask，只讀不寫。

- run、流程的名稱與路徑都先檢查（步驟要已註冊、場景要列得出、run 要已存在），不合規定時 raise NotFound（網頁回 404）。
- 檔案不存在或讀不到時為 None，網頁不因單一 run 的檔案損壞而失敗（同 pipeline/catalog.py）。
- 由原資料夾匯入的 run 是工作區內的符號連結（runtime/run.import_runs），路徑用工作區內的名稱，不解析連結。
- `gs3d doctor` 會 import torch 並初始化 CUDA，以子程序執行，不在網頁伺服器內佔用顯示卡記憶體。

程式來源：
  ① Python 標準函式庫 json、math、shutil、subprocess、collections.deque；
     nvidia-smi 的 --query-gpu / --query-compute-apps
  ② 本專題既有模組：pipeline/catalog（場景清單、主要產出）、pipeline/record（流程紀錄）、
     runtime/run（run 狀態、latest、採用、匯入）、runtime/layout（步驟清單）
  ③ 自行撰寫（M8a，2026-12-16，PLAN.md 第 5.14 節）
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
from collections import deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline.pipeline.catalog import list_outputs, scene_names
from gs3d_pipeline.pipeline.record import LOG_FILE, PIPELINE_FILE, read_pipeline, scene_dir
from gs3d_pipeline.runtime.errors import Gs3dError
from gs3d_pipeline.runtime.events import EVENTS_FILE, STATUS_FILE
from gs3d_pipeline.runtime.layout import STEPS_BY_NAME, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import (
    RUN_NAME_RE,
    adopted_by,
    imported_adoptions,
    is_adopted,
    is_imported,
    read_latest,
    run_status,
)

LOG_TAIL_DEFAULT = 300          # run.log、pipeline.log 預設顯示的行數
LOG_TAIL_MAX = 5000
EVENTS_MAX = 2000               # 一次最多回傳的事件數（其餘下次再讀）
SUMMARY_MAX_BYTES = 1_000_000   # summary.md 只讀前 1 MB
IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png"})
FILE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".csv", ".md", ".json", ".txt", ".log"})   # M8a 決定 3
DOCTOR_TIMEOUT_S = 60
NVIDIA_TIMEOUT_S = 10
GPU_FIELDS = ("index", "name", "utilization.gpu", "memory.used", "memory.total", "temperature.gpu")
GPU_KEYS = ("index", "name", "utilization_pct", "memory_used_mib", "memory_total_mib", "temperature_c")
APP_FIELDS = ("pid", "process_name", "used_memory")
APP_KEYS = ("pid", "process_name", "memory_used_mib")

Runner = Callable[..., Any]     # subprocess.run 的替身（單元測試用）


class NotFound(Exception):
    """步驟、場景、run 不存在，或名稱不合規定：網頁回 404。"""


# ---------------------------------------------------------------- 小工具
def read_json_safe(path: Path) -> Any:
    """讀 JSON；不存在或讀不到時回傳 None。"""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def json_safe(data: Any) -> Any:
    """NaN、±inf 換成 None（原資料夾匯入的 run 可能有；瀏覽器的 JSON.parse 不接受）。"""
    if isinstance(data, float):
        return data if math.isfinite(data) else None
    if isinstance(data, dict):
        return {str(k): json_safe(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [json_safe(v) for v in data]
    return data


def clamp_int(value: str | None, default: int, lo: int, hi: int) -> int:
    """網址參數轉整數並限制範圍；不是整數時用預設值。"""
    try:
        n = int(value) if value is not None else default
    except ValueError:
        n = default
    return min(max(n, lo), hi)


def tail_lines(path: Path, n: int) -> tuple[list[str], int]:
    """（最後 n 行, 總行數）；檔案不存在時 ([], 0)。"""
    buf: deque[str] = deque(maxlen=max(n, 0))
    total = 0
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                buf.append(line.rstrip("\n"))
                total += 1
    except OSError:
        return [], 0
    return list(buf), total


def events_after(path: Path, after: int, limit: int = EVENTS_MAX) -> tuple[list[dict[str, Any]], int]:
    """（第 after 行之後的事件, 下次的 after）。after 從 0 起算；沒有換行的最後一行（正在寫入）留到下次。"""
    out: list[dict[str, Any]] = []
    n = 0
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.endswith("\n") or len(out) >= limit:
                    break
                n += 1
                if n <= after:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict):
                    out.append(rec)
    except OSError:
        return [], max(after, 0)
    return out, n


def _num(text: str) -> int | float | None:
    """nvidia-smi 的數字欄位；[N/A] 等非數字為 None。"""
    try:
        x = float(text)
    except ValueError:
        return None
    return int(x) if x.is_integer() else x


# ---------------------------------------------------------------- 名稱檢查
def check_scene(paths: ProjectPaths, scene: str) -> None:
    if scene not in scene_names(paths):
        raise NotFound(f"沒有場景 {scene}")


def run_dir_of(paths: ProjectPaths, step: str, scene: str, run: str) -> Path:
    """runs/<NN_步驟>/<場景>/<run>：步驟要已註冊、場景要列得出、run 要存在。

    run 名稱同 list_runs 的 RUN_NAME_RE（含 _2 字尾），所以不會含 / 或 ..。
    """
    if step not in STEPS_BY_NAME:
        raise NotFound(f"未知的步驟：{step}")
    check_scene(paths, scene)
    rd = step_dir(paths.runs_dir, step, scene) / run
    if not RUN_NAME_RE.match(run) or not rd.is_dir():
        raise NotFound(f"沒有 run：{step} / {scene} / {run}")
    return rd


def pipeline_dir_of(paths: ProjectPaths, scene: str, run: str) -> Path:
    check_scene(paths, scene)
    d = scene_dir(paths, scene) / run
    if not RUN_NAME_RE.match(run) or not (d / PIPELINE_FILE).is_file():
        raise NotFound(f"沒有流程紀錄：{scene} / {run}")
    return d


# ---------------------------------------------------------------- run
def _summary_md(rd: Path) -> str | None:
    """run 資料夾第一層檔名以 summary.md 結尾的檔案（evaluate、sfm_sweep、train_sweep）。"""
    for p in sorted(rd.iterdir()):
        if p.is_file() and p.name.endswith("summary.md"):
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read(SUMMARY_MAX_BYTES)
    return None


def run_detail(paths: ProjectPaths, step: str, scene: str, run: str) -> dict[str, Any]:
    """/api/run/<步驟>/<場景>/<run>（docs/api.md 第 5 節）。"""
    rd = run_dir_of(paths, step, scene, run)
    info = STEPS_BY_NAME[step]
    status, code, created = run_status(rd)
    imported = is_imported(rd)
    adopted = (step, scene, run) in imported_adoptions(paths) if imported else is_adopted(rd)
    images = [paths.ws_rel(p) for p in sorted(rd.iterdir()) if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES]
    return json_safe({
        "step": step, "title": info.title, "scene": scene, "run": run, "path": paths.ws_rel(rd),
        "status": status, "exit_code": code, "created": created, "imported": imported,
        "is_latest": read_latest(rd.parent) == run, "adopted": adopted,
        "adopted_by": adopted_by(rd) if adopted and not imported else None,
        "manifest": read_json_safe(rd / "manifest.json"), "checks": read_json_safe(rd / "checks.json"),
        "stats": read_json_safe(rd / "stats.json"), "timing": read_json_safe(rd / "timing.json"),
        "run_status": read_json_safe(rd / STATUS_FILE),
        "images": images, "outputs": list_outputs(paths, rd, info.outputs), "summary_md": _summary_md(rd),
        "adopt_command": f"gs3d runs adopt --scene {scene} --step {step} {run}",
    })


def run_log(paths: ProjectPaths, step: str, scene: str, run: str, tail: int) -> dict[str, Any]:
    lines, total = tail_lines(run_dir_of(paths, step, scene, run) / "run.log", tail)
    return {"lines": lines, "total": total}


def run_events(paths: ProjectPaths, step: str, scene: str, run: str, after: int) -> dict[str, Any]:
    events, nxt = events_after(run_dir_of(paths, step, scene, run) / EVENTS_FILE, after)
    return json_safe({"events": events, "next": nxt})


# ---------------------------------------------------------------- 流程
def pipeline_detail(paths: ProjectPaths, scene: str, run: str) -> dict[str, Any]:
    """/api/pipeline/<場景>/<run>：pipeline.json（state 含中斷判斷）、status.json、目前步驟的 status.json、log 末段。"""
    d = pipeline_dir_of(paths, scene, run)
    try:
        data: dict[str, Any] = read_pipeline(d)
    except (OSError, ValueError, Gs3dError) as e:        # 損壞的紀錄只列出錯誤（同 catalog）
        data = {"state": "unknown", "error": str(e)}
    status = read_json_safe(d / STATUS_FILE)
    current = None
    if data.get("state") == "running" and isinstance(status, dict) and status.get("current_path"):
        current = read_json_safe(paths.workspace / str(status["current_path"]) / STATUS_FILE)
    lines, _ = tail_lines(d / LOG_FILE, LOG_TAIL_DEFAULT)
    return json_safe({"scene": scene, "run": run, "path": paths.ws_rel(d), "pipeline": data, "status": status,
                      "current": current, "log": lines})


# ---------------------------------------------------------------- 系統
def _nvidia_query(run: Runner, query: str, fields: tuple[str, ...], keys: tuple[str, ...],
                  text_keys: frozenset[str]) -> list[dict[str, Any]] | None:
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return None
    try:
        cp = run([exe, f"--{query}=" + ",".join(fields), "--format=csv,noheader,nounits"],
                 capture_output=True, text=True, timeout=NVIDIA_TIMEOUT_S, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if cp.returncode != 0:
        return None
    out: list[dict[str, Any]] = []
    for line in str(cp.stdout).splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != len(fields):
            continue
        out.append({k: (v if k in text_keys else _num(v)) for k, v in zip(keys, parts, strict=True)})
    return out


def system_info(paths: ProjectPaths, run: Runner = subprocess.run) -> dict[str, Any]:
    """/api/system：GPU（nvidia-smi；沒有時為 null）、使用 GPU 的程序、工作區磁碟空間。"""
    gpus = _nvidia_query(run, "query-gpu", GPU_FIELDS, GPU_KEYS, frozenset({"name"}))
    apps = (_nvidia_query(run, "query-compute-apps", APP_FIELDS, APP_KEYS, frozenset({"process_name"}))
            if gpus is not None else None)
    base = paths.workspace if paths.workspace.is_dir() else paths.root
    du = shutil.disk_usage(base)
    return {"gpus": gpus, "gpu_apps": apps,
            "disk": {"path": base.as_posix(), "total_bytes": du.total, "used_bytes": du.used, "free_bytes": du.free},
            "time": datetime.now().isoformat(timespec="seconds")}


def doctor(paths: ProjectPaths, run: Runner = subprocess.run) -> dict[str, Any]:
    """/api/doctor：子程序執行 `gs3d doctor --json`（同一個 Python，逾時 DOCTOR_TIMEOUT_S 秒）。"""
    cmd = [sys.executable, "-m", "gs3d_pipeline", "--root", str(paths.root), "--workspace", str(paths.workspace),
           "doctor", "--json"]
    try:
        cp = run(cmd, capture_output=True, text=True, timeout=DOCTOR_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        return {"exit_code": None, "findings": None, "error": f"gs3d doctor 超過 {DOCTOR_TIMEOUT_S} 秒沒有結束"}
    except OSError as e:
        return {"exit_code": None, "findings": None, "error": f"無法執行 gs3d doctor：{e}"}
    try:
        findings = json.loads(cp.stdout)
    except ValueError:
        findings = None
    out: dict[str, Any] = {"exit_code": cp.returncode, "findings": findings if isinstance(findings, list) else None,
                           "error": None}
    if out["findings"] is None:
        tail = (str(cp.stdout) + str(cp.stderr)).strip().splitlines()[-20:]
        out["error"] = "gs3d doctor 沒有輸出 JSON：" + " / ".join(tail)
    return out
