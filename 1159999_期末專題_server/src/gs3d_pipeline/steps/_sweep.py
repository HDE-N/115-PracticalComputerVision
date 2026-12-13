"""實驗步驟（sfm_sweep、train_sweep）共用：設定組、子行程、以 pid 找 run、sweep_state.json、接續、硬碟檢查。

每一組設定以子行程執行同一個套件的 CLI（同原版「每組一個獨立行程」：一組當掉只影響該組，
每組結束時 GPU 記憶體由作業系統完全釋放）：
    python -m gs3d_pipeline --root … --workspace … run <sfm|align|train> --scene … --no-latest \
        [--input-run …] [使用者的 --set …] [--set pipeline.<…>.preset=<名稱>]
子行程建立的 run 以 manifest.json 的 pid 找出（原版比對執行前後的資料夾差異，同時有其他執行時會抓錯）。

程式來源：
  ① Python 標準函式庫 argparse、shutil.disk_usage、sys.executable
  ② 移植自原資料夾 tools/sfm_sweep.py、tools/train_sweep.py（2026-12-13）：設定組的檢查與訊息、
     子行程輸出的篩選（SHOW_KEYS）、硬碟剩餘空間檢查、sweep_state.json 的格式與接續；
     runtime（StepContext.run_command、HIGHLIGHT_KEYS、read_manifest、resolve_run、write_json_atomic）
  ③ 自行撰寫：子行程指令（python -m gs3d_pipeline）、以 pid 找出子行程建立的 run、主要上游只解析一次（M5）
"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gs3d_pipeline.runtime.commands import HIGHLIGHT_KEYS, CommandResult
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import read_json, write_json_atomic
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.manifest import read_manifest
from gs3d_pipeline.runtime.run import resolve_run

STATE_FILE = "sweep_state.json"
CHILD_OK_CODES = (0, 2)            # 2 = 該組未通過門檻，屬預期，仍然比較

State = dict[str, dict[str, Any]]


# ---------------------------------------------------------------- CLI 參數
def add_arguments(p: argparse.ArgumentParser) -> None:
    """sfm_sweep、train_sweep 共用的參數。兩個步驟都會呼叫；第二次呼叫時參數已存在，直接略過。"""
    try:
        p.add_argument("--presets", help="（sfm_sweep、train_sweep）逗號分隔的設定組名稱"
                                         "（預設 params.sfm_sweep.presets / params.sweep.presets）")
    except argparse.ArgumentError:
        return
    p.add_argument("--resume", metavar="SWEEP_RUN",
                   help="（sfm_sweep、train_sweep）接續先前的 sweep run（08_sweep / 10_sweep 下的名稱）："
                        "已完成的組直接沿用")
    p.add_argument("--reuse", action="append", default=[], metavar="名稱=TRAIN_RUN",
                   help="（train_sweep）沿用已訓練好的 train run，例：--reuse baseline=run_20261203_090816"
                        "（可重複指定）")


# ---------------------------------------------------------------- 設定組
def preset_names(arg: str | None, default: Sequence[str]) -> list[str]:
    """--presets（逗號分隔）或設定檔的預設清單。"""
    if arg:
        return [s.strip() for s in arg.split(",") if s.strip()]
    return [str(s) for s in default]


def check_presets(names: Sequence[str], available: Iterable[str], where: str) -> None:
    """設定組必須存在且不重複（同原版）；不符時丟 InputError（結束碼 1）。"""
    avail = list(available)
    if not avail:
        raise InputError(f"configs/pipeline.yaml 沒有 {where}")
    unknown = [n for n in names if n not in avail]
    if unknown or not names:
        raise InputError(f"未知的設定組 {unknown or '（空）'}；可用：{', '.join(avail)}")
    if len(set(names)) != len(names):
        raise InputError(f"設定組重複：{list(names)}")


# ---------------------------------------------------------------- sweep_state.json
def save_state(run_dir: Path, order: Sequence[str], state: State) -> None:
    write_json_atomic(run_dir / STATE_FILE, {"order": list(order), "presets": state})


def load_resume(ctx: StepContext, ref: str, is_usable: Callable[[Mapping[str, Any]], bool]) -> State:
    """--resume：先前 sweep run 中狀態 done、且 is_usable（對應的 run 還在）的組，標記 source = resume <run>。"""
    prev = resolve_run(ctx.sdir, ref)
    p = prev / STATE_FILE
    if not p.exists():
        ctx.log.warning(f"{ctx.paths.rel(prev)} 沒有 {STATE_FILE}，全部重新執行")
        return {}
    out: State = {}
    for n, e in (read_json(p).get("presets") or {}).items():
        if e.get("status") == "done" and is_usable(e):
            out[n] = {**e, "source": f"resume {prev.name}"}
    ctx.log.info(f"接續 {prev.name}：沿用已完成的組：{'、'.join(sorted(out)) or '（無）'}")
    return out


# ---------------------------------------------------------------- 硬碟
def free_space_gb(path: Path) -> float:
    # [引用] Python 標準函式庫 shutil.disk_usage：剩餘空間（bytes）
    return shutil.disk_usage(path).free / 1e9


# ---------------------------------------------------------------- 主要上游（只解析一次）
class PrimaryUpstream:
    """主要上游 run（--input-run 或 latest）在第一組要執行時解析一次，之後各組都用同一個。

    原版每組讀當時的 latest；執行中 latest 改變時，各組會用到不同的資料。全部沿用（--resume / --reuse）時不解析。
    """

    def __init__(self, ctx: StepContext) -> None:
        self.ctx = ctx
        self._name: str | None = None

    def name(self) -> str:
        if self._name is None:
            self._name = self.ctx.upstream().name
        return self._name


# ---------------------------------------------------------------- 子行程
@dataclass(frozen=True)
class ChildResult:
    code: int                 # 子行程的結束碼；-1 = 沒有正常啟動或執行時發生例外（同原版）
    run: str | None           # 子行程建立的 run 名稱（找不到時 None）
    pid: int | None


def child_command(ctx: StepContext, step: str, *, input_run: str | None, overrides: Sequence[str],
                  preset: tuple[str, str] | None = None) -> list[str]:
    """子行程的指令：使用者的 --set 先加，設定組放最後（以本次的設定組為準，同原版）。"""
    cmd = [sys.executable, "-m", "gs3d_pipeline", "--root", str(ctx.paths.root),
           "--workspace", str(ctx.paths.workspace), "run", step, "--scene", ctx.scene, "--no-latest"]
    if input_run:
        cmd += ["--input-run", input_run]
    for s in overrides:
        cmd += ["--set", s]
    if preset is not None:
        cmd += ["--set", f"{preset[0]}={preset[1]}"]
    return cmd


def show_filter(ctx: StepContext, keys: Sequence[str]) -> Callable[[str], None]:
    """子行程輸出中要顯示的行（進度、檢查結果）；run_command 本來就會顯示的行（HIGHLIGHT_KEYS）不重複顯示。"""
    def show(line: str) -> None:
        s = line.rstrip()
        if any(k in s for k in keys) and not any(k in s for k in HIGHLIGHT_KEYS):
            ctx.log.info("   │ " + s)
    return show


def launch(ctx: StepContext, cmd: Sequence[str], log_name: str, show_keys: Sequence[str]) -> CommandResult:
    """執行子行程並等待結束（測試以 monkeypatch 換掉這個函式）。完整輸出寫到 logs/<log_name>.log。"""
    return ctx.run_command(cmd, log_name, check=False, env={"PYTHONUNBUFFERED": "1"},
                           on_line=show_filter(ctx, show_keys), ok_codes=CHILD_OK_CODES)


def existing_runs(sdir: Path) -> set[str]:
    return {p.name for p in sdir.glob("run_*")} if sdir.exists() else set()


def find_child_run(sdir: Path, pid: int | None, before: set[str]) -> str | None:
    """執行後新出現的 run 中，manifest.json 的 pid 等於子行程 pid 的那一個（有多個時取最新）。"""
    if pid is None:
        return None
    mine = [n for n in sorted(existing_runs(sdir) - before) if (read_manifest(sdir / n) or {}).get("pid") == pid]
    return mine[-1] if mine else None


def run_child(ctx: StepContext, step: str, cmd: Sequence[str], log_name: str,
              show_keys: Sequence[str]) -> ChildResult:
    """執行一組的一個步驟；任何錯誤（Ctrl+C 除外）只影響這一組，記為結束碼 -1。"""
    sdir = step_dir(ctx.paths.runs_dir, step, ctx.scene)
    before = existing_runs(sdir)
    try:
        res = launch(ctx, cmd, log_name, show_keys)
        code, pid = res.code, res.pid
    except Exception as e:  # 任何錯誤都只影響這一組（同原版）
        ctx.log.error(f"{log_name} 執行失敗：{type(e).__name__}: {e}")
        code, pid = -1, None
    return ChildResult(code, find_child_run(sdir, pid, before), pid)


# ---------------------------------------------------------------- 比較表的數字格式（同原版）
def fmt(v: float | None, f: str, signed: bool = False) -> str:
    if v is None:
        return "—"
    return format(v, ("+" if signed else "") + f)
