"""StepContext：一個步驟執行一次的環境（run 資料夾、上游、計時、外部指令、檢查、事件、latest.txt）。

用法（steps/ 內）：
    with StepContext.create(paths, "cleanup", "box_001", options, config=cfg_dump, config_meta=meta) as ctx:
        src = ctx.upstream("train")
        with ctx.stage("讀取 PLY"):
            ...
        ctx.check("清理後高斯數", n > 0, f"{n} 顆")
        code = ctx.finish({"input_run": src.name, ...})

- 結束碼與 latest.txt 的規則與原資料夾 Step.finish 相同：
  - 通過門檻 → 0，更新 latest；未通過 → 2，不更新。
  - --force-latest：未通過也更新 latest，結束碼 0（使用者確認採用）。
  - --no-latest：結束碼照常 0 / 2，latest 不更新；兩者同時指定時以 --no-latest 為準。
- with 區塊內發生例外：寫入 checks.json（含 error）、timing、manifest、status、error 事件，再往外丟，由 CLI 轉成結束碼。
- 設定以 dict 傳入（config/ 在 runtime/ 之上，本模組不 import config/）。

程式來源：
  ② 上游解析、計時、檢查、finish / fail 的規則移植自原資料夾 common/core/step.py 的 Step
  ③ 自行撰寫（事件 / 狀態 / manifest、context manager、RunOptions）；
     M6d（2026-12-15）：upstreams()、split_input_runs（preprocess 合併多段錄影時的多個 --input-run）；
     M6e（2026-12-16）：check() 的 required（必要條件）
"""

from __future__ import annotations

import contextlib
import logging
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Any

from gs3d_pipeline.runtime.checks import CheckList
from gs3d_pipeline.runtime.commands import CommandResult, run_command
from gs3d_pipeline.runtime.errors import ExitCode, Gs3dError, InputError, RunStateError
from gs3d_pipeline.runtime.events import EventLog
from gs3d_pipeline.runtime.io import write_json_atomic, write_yaml_atomic
from gs3d_pipeline.runtime.layout import step_dir, step_info
from gs3d_pipeline.runtime.logs import close_logger, setup_logger
from gs3d_pipeline.runtime.manifest import new_manifest, write_manifest
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import create_run_dir, is_imported, resolve_run, set_latest


def split_input_runs(value: str | None) -> list[str]:
    """--input-run 的值 → run 名稱的清單（M6d：多個以逗號連接；空白與空項略過）；None → []。"""
    return [s.strip() for s in (value or "").split(",") if s.strip()]


@dataclass(frozen=True)
class RunOptions:
    input_run: str | None = None          # 主要上游的 run（名稱或路徑）；None = latest；多個以逗號連接（M6d）
    force_latest: bool = False
    no_latest: bool = False
    overrides: tuple[str, ...] = ()       # --set KEY=VALUE（只記錄；套用在 config 載入時）
    dry_run: bool = False                 # --dry-run：只組指令、檢查參數，不執行；不更新 latest（M2）

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["overrides"] = list(self.overrides)
        return d


@dataclass
class StepContext:
    paths: ProjectPaths
    step: str
    scene: str
    options: RunOptions
    config: dict[str, Any]
    run_dir: Path
    sdir: Path
    log: logging.Logger
    events: EventLog
    manifest: dict[str, Any]
    checks: CheckList = field(default_factory=CheckList)
    stages: dict[str, float] = field(default_factory=dict)
    t0: float = field(default_factory=time.monotonic)
    exit_code: ExitCode | None = None
    _stage: str | None = None

    # ---------------------------------------------------------------- 建立
    @classmethod
    def create(cls, paths: ProjectPaths, step: str, scene: str, options: RunOptions, *,
               config: Mapping[str, Any], config_meta: Mapping[str, Any] | None = None,
               verbose: int = 0) -> StepContext:
        """建立 run 資料夾並寫入 config_used.yaml、manifest.json、status.json、run_start 事件。"""
        step_info(step)                                   # 未知步驟 → KeyError
        sdir = step_dir(paths.runs_dir, step, scene)
        run_dir = create_run_dir(sdir)
        log = setup_logger(run_dir, verbose)
        events = EventLog(run_dir, step, scene)
        cfg = dict(config)
        write_yaml_atomic(run_dir / "config_used.yaml", {
            "step": step, "scene": scene,
            "options": {k: v for k, v in options.to_dict().items() if k != "overrides"},
            "overrides": list(options.overrides),
            "config": cfg,
        })
        manifest = new_manifest(step=step, scene=scene, run_dir=run_dir, root=paths.root,
                                options=options.to_dict(), config=dict(config_meta or {}),
                                created=datetime.now())
        write_manifest(run_dir, manifest)
        ctx = cls(paths=paths, step=step, scene=scene, options=options, config=cfg, run_dir=run_dir, sdir=sdir,
                  log=log, events=events, manifest=manifest)
        events.update_status(state="running", message="開始")
        events.emit("run_start", step=step, scene=scene, run=run_dir.name)
        log.info(f"===== {step}（{scene}）輸出：{paths.rel(run_dir)} =====")
        return ctx

    # ---------------------------------------------------------------- 設定
    @property
    def params(self) -> dict[str, Any]:
        """本步驟的參數區段：config['params'][step]（沒有時為空 dict）。"""
        p = self.config.get("params", {})
        return dict(p.get(self.step, {})) if isinstance(p, Mapping) else {}

    # ---------------------------------------------------------------- 上游
    def upstream(self, step: str | None = None, *, primary: bool = True, scene: str | None = None,
                 ref: str | Path | None = None) -> Path:
        """上游 run 資料夾。step 省略時用 layout 定義的主要上游。

        - ref 指定時用該 run（M3：例如 cleanup 讀 train 記錄的 align run），不套用 --input-run；
        - 否則 primary=True 才套用 --input-run，其餘用 latest.txt。
        找不到 ref 指定的 run 時，錯誤訊息提示以 `gs3d runs import` 匯入原資料夾的 run。
        """
        up = step or step_info(self.step).upstream
        if up is None:
            raise RunStateError(f"{self.step} 沒有上游步驟")
        sdir = step_dir(self.paths.runs_dir, up, scene or self.scene)
        if ref is not None:
            try:
                p = resolve_run(sdir, ref)
            except InputError as e:
                raise InputError(f"{e}；{up} 的 run {Path(str(ref)).name} 由上游記錄，"
                                 f"若是原資料夾的 run，請先以 `gs3d runs import` 匯入") from e
        else:
            names = split_input_runs(self.options.input_run) if primary else []
            if len(names) > 1:
                raise InputError(f"{self.step} 只能指定一個 --input-run（多個只有 preprocess 合併多段錄影時可用）："
                                 f"{', '.join(names)}")
            p = resolve_run(sdir, names[0] if names else None)
        imported = is_imported(p)
        self.manifest["upstream"][up] = {"run": p.name, "path": p.as_posix(), "imported": imported}
        write_manifest(self.run_dir, self.manifest)
        self.events.emit("upstream", step=up, run=p.name, path=p.as_posix(), imported=imported)
        self.log.info(f"輸入（{up}）：{self.paths.rel(p)}" + ("（匯入）" if imported else ""))
        return p

    def upstreams(self) -> list[Path]:
        """主要上游的多個 run（M6d：preprocess 合併多段錄影）：--input-run 可給多個（以逗號連接），省略 = latest。

        只有一個時與 upstream() 完全相同（manifest 也一樣）；多個時 manifest["upstream"][上游] 的 run 為
        逗號連接的名稱、path 為第一個，另有 runs 列出每一個。同一個 run 重複時為 InputError。
        """
        names = split_input_runs(self.options.input_run)
        if len(names) <= 1:
            return [self.upstream()]
        up = step_info(self.step).upstream
        if up is None:
            raise RunStateError(f"{self.step} 沒有上游步驟")
        sdir = step_dir(self.paths.runs_dir, up, self.scene)
        ps = [resolve_run(sdir, n) for n in names]
        dup = sorted({p.name for p in ps if sum(q.resolve() == p.resolve() for q in ps) > 1})
        if dup:
            raise InputError(f"--input-run 重複指定同一個 {up} run：{', '.join(dup)}")
        runs: list[dict[str, Any]] = [{"run": p.name, "path": p.as_posix(), "imported": is_imported(p)} for p in ps]
        self.manifest["upstream"][up] = {"run": ",".join(p.name for p in ps), "path": ps[0].as_posix(),
                                         "imported": any(r["imported"] for r in runs), "runs": runs}
        write_manifest(self.run_dir, self.manifest)
        for r in runs:
            self.events.emit("upstream", step=up, run=r["run"], path=r["path"], imported=r["imported"])
            self.log.info(f"輸入（{up}）：{self.paths.rel(Path(r['path']))}" + ("（匯入）" if r["imported"] else ""))
        return ps

    # ---------------------------------------------------------------- 計時與進度
    @contextlib.contextmanager
    def stage(self, name: str) -> Iterator[None]:
        t = time.monotonic()
        prev = self._stage
        self._stage = name
        self.log.info(f"-- {name}")
        self.events.emit("stage_start", name=name)
        self.events.update_status(stage=name, progress=None, message="")
        try:
            yield
        finally:
            dt = time.monotonic() - t
            self.stages[name] = round(self.stages.get(name, 0.0) + dt, 2)
            self.events.emit("stage_end", name=name, seconds=round(dt, 2))
            self._stage = prev

    def progress(self, fraction: float | None, message: str = "") -> None:
        """進度（0–1，不知道時 None）；只寫事件與 status，不寫 log。"""
        f = None if fraction is None else min(max(float(fraction), 0.0), 1.0)
        self.events.emit("progress", fraction=f, message=message, stage=self._stage)
        self.events.update_status(progress=f, message=message)

    def warn(self, message: str) -> None:
        self.log.warning(message)
        self.events.emit("warning", message=message)

    def set_tool_version(self, tool: str, version: str) -> None:
        self.manifest["tools"][tool] = version
        write_manifest(self.run_dir, self.manifest)

    # ---------------------------------------------------------------- 外部指令
    def run_command(self, cmd: Sequence[object], log_name: str, *, check: bool = True, cwd: Path | None = None,
                    env: Mapping[str, object] | None = None, on_line: Callable[[str], None] | None = None,
                    ok_codes: Sequence[int] = (0,)) -> CommandResult:
        args = [str(c) for c in cmd]
        self.events.emit("command_start", log_name=log_name, cmd=args)
        res: CommandResult | None = None
        try:
            res = run_command(args, self.run_dir / "logs" / f"{log_name}.log", logger=self.log, check=check,
                              cwd=cwd, env=env, on_line=on_line, ok_codes=ok_codes)
            return res
        finally:
            if res is not None:
                self.events.emit("command_end", log_name=log_name, code=res.code, seconds=res.seconds)
            else:
                self.events.emit("command_end", log_name=log_name, code=None, seconds=None)

    # ---------------------------------------------------------------- 檢查與結束
    def check(self, name: str, ok: bool, detail: str = "", warn_only: bool = False, required: bool = False) -> bool:
        """登記一項檢查。required（M6e）：必要條件，gs3d pipeline run 只在必要條件未過時停止。"""
        c = self.checks.add(name, ok, detail, warn_only, required)
        self.log.info(c.line())
        self.events.emit("check", name=c.name, ok=c.ok, warn_only=c.warn_only, detail=c.detail,
                         **({"required": True} if c.required else {}))
        return c.ok

    def _total(self) -> float:
        return round(time.monotonic() - self.t0, 2)

    def finish(self, stats: Mapping[str, Any]) -> ExitCode:
        """寫入 stats / timing / checks，決定 latest.txt 與結束碼。"""
        total = self._total()
        write_json_atomic(self.run_dir / "stats.json", dict(stats))
        write_json_atomic(self.run_dir / "timing.json", {"total_s": total, "stages_s": self.stages})
        write_json_atomic(self.run_dir / "checks.json", self.checks.to_json())
        passed = self.checks.passed
        failed = self.checks.failed_names()
        latest_updated = False
        if self.options.dry_run:
            # dry-run 沒有執行處理，檢查只有參數名稱一類；未通過時步驟應已丟出例外
            self.log.info(f"===== dry-run 完成（{total:.0f} s）：只組指令與檢查參數，沒有執行；latest.txt 不更新 =====")
            self._close("dry_run", ExitCode.OK, total, False, error=None)
            return ExitCode.OK
        if self.options.no_latest:
            if self.options.force_latest:
                self.log.warning("同時指定 --no-latest 與 --force-latest：以 --no-latest 為準")
            code = ExitCode.OK if passed else ExitCode.CHECK_FAILED
            self.log.info(f"===== 完成（{total:.0f} s），" + ("通過門檻" if passed else f"未通過門檻：{failed}")
                          + "；--no-latest：latest.txt 不更新 =====")
        elif passed or self.options.force_latest:
            set_latest(self.sdir, self.run_dir)
            latest_updated = True
            code = ExitCode.OK
            self.log.info(f"===== 完成（{total:.0f} s），latest.txt -> {self.run_dir.name}"
                          + ("（未通過門檻，--force-latest 強制採用）" if not passed else "") + " =====")
        else:
            code = ExitCode.CHECK_FAILED
            self.log.warning(f"===== 未通過門檻：{failed}；latest.txt 未更新。"
                             f"確認要採用時加 --force-latest，或用 --input-run {self.run_dir.name} 給下一步 =====")
        self._close("passed" if passed else "failed", code, total, latest_updated, error=None)
        return code

    def fail(self, message: str, error_type: str = "Gs3dError",
             exit_code: ExitCode = ExitCode.ERROR) -> ExitCode:
        """記錄執行錯誤（checks.json 含 error），回傳結束碼（預設 1）。"""
        total = self._total()
        self.log.error(message)
        write_json_atomic(self.run_dir / "checks.json", self.checks.to_json(error=message))
        write_json_atomic(self.run_dir / "timing.json", {"total_s": total, "stages_s": self.stages})
        self.events.emit("error", message=message, error_type=error_type)
        self._close("error", exit_code, total, False, error=message)
        return exit_code

    def _close(self, status: str, code: ExitCode, total: float, latest_updated: bool, error: str | None) -> None:
        self.exit_code = code
        self.manifest.update(status=status, exit_code=int(code), latest_updated=latest_updated,
                             finished=datetime.now().isoformat(timespec="seconds"), error=error)
        write_manifest(self.run_dir, self.manifest)
        messages = {"passed": "通過門檻", "failed": "未通過門檻", "dry_run": "dry-run（沒有執行）"}
        self.events.update_status(state=status, exit_code=int(code), stage=None,
                                  message=error or messages.get(status, status))
        self.events.emit("run_end", status=status, exit_code=int(code), seconds=total, latest_updated=latest_updated)

    # ---------------------------------------------------------------- context manager
    def __enter__(self) -> StepContext:
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 tb: TracebackType | None) -> None:
        try:
            if exc is not None and self.exit_code is None:
                if isinstance(exc, KeyboardInterrupt):
                    self.fail("使用者中斷", "KeyboardInterrupt", ExitCode.INTERRUPTED)
                elif isinstance(exc, Gs3dError):
                    self.fail(str(exc), type(exc).__name__, exc.exit_code)
                else:
                    self.log.error("未預期的錯誤", exc_info=(type(exc), exc, tb))
                    self.fail(f"{type(exc).__name__}: {exc}", type(exc).__name__)
            elif exc is None and self.exit_code is None:
                self.fail("步驟沒有呼叫 finish()（程式錯誤）", "RunStateError")
        finally:
            close_logger(self.log)
