"""依序執行正式流程的步驟、必要條件未過即停止、接續（M4：gs3d pipeline run）。

    outcome = run_pipeline(paths, PipelineRequest("box_001", source="…/20261202_175718"))
    outcome = resume_pipeline(paths, "box_001")

- 步驟順序：runtime/layout.py 的 PIPELINE_ORDER（ingest → … → export）；--from / --to 限定範圍。
- 每一步以 steps/base.py 的 execute_step 執行（同 gs3d run）：run 資料夾、檔案、結束碼都相同。
- 主要上游在本次流程中有執行（或接續時已完成）時，以 --input-run 指定那個 run，不讀 latest。
- 未達門檻（M6e，docs/pipeline.md 第 2 節）：步驟結束碼 2 時讀 checks.json，
  只有品質門檻未過 → 警告、自動採用為 latest（adopt_run by="pipeline"）並繼續，步驟狀態 warned；
  必要條件（required）未過 → 停止（結束碼 2）。全部跑完且有 warned 時狀態 passed_with_warnings、結束碼 0。
- 結束碼 1（錯誤）、130（Ctrl+C）時停止；每一步之後釋放 GPU 快取。
- 開始前檢查（plan_pipeline）的錯誤一次列完，有錯誤時不建立任何 run。
- 接續：略過紀錄中「run 目前是 latest」的步驟，從第一個不是的步驟接著執行（docs/pipeline.md 第 4 節）。
- 多段錄影（M6d）：--source 可多個，ingest 每個各執行一次（任一段必要條件未過即停止），preprocess 一次合併全部。

程式來源：
  ① Python 標準函式庫 dataclasses、time
  ② 步驟的執行沿用 steps/base.py 的 execute_step；結束碼的規則沿用原資料夾 common/core/step.py；
     採用沿用 runtime/run.py 的 adopt_run
  ③ 自行撰寫（原資料夾沒有 run_pipeline.py；對應原 REFACTOR_PLAN P3-2）；
     M6d（2026-12-15）：多個 --source（每個各 ingest 一次，preprocess 以逗號連接的 --input-run 合併）；
     M6e（2026-12-16）：品質門檻未過時自動採用並繼續（check_failures、_auto_adopt、passed_with_warnings）
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from gs3d_pipeline.adapters.colmap import find_colmap
from gs3d_pipeline.adapters.gsplat import TRAINER_SCRIPT
from gs3d_pipeline.config.loader import LoadedConfig, load_config
from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.gpu import cuda_available, release_cuda_cache
from gs3d_pipeline.pipeline.record import PipelineLock, PipelineRecord, find_pipeline, read_pipeline
from gs3d_pipeline.runtime.context import RunOptions
from gs3d_pipeline.runtime.errors import ExitCode, Gs3dError, InputError
from gs3d_pipeline.runtime.io import read_json_or
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, step_dir, step_info
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import adopt_run, read_latest
from gs3d_pipeline.steps import REGISTRY
from gs3d_pipeline.steps.base import StepDef, default_args, execute_step
from gs3d_pipeline.steps.ingest import resolve_source

Registry = Mapping[str, StepDef]


@dataclass(frozen=True)
class PipelineRequest:
    scene: str
    from_step: str = PIPELINE_ORDER[0]
    to_step: str = PIPELINE_ORDER[-1]
    source: str | None = None                    # ingest 的 --source（記錄時存絕對路徑）
    overrides: tuple[str, ...] = ()              # --set KEY=VALUE，套用到每一步
    verbose: int = 0
    extra_sources: tuple[str, ...] = ()          # 第 2 個起的 --source（M6d：多段錄影，各 ingest 一次）

    @property
    def sources(self) -> list[str]:
        return ([self.source] if self.source else []) + list(self.extra_sources)

    def to_record(self) -> dict[str, Any]:
        d: dict[str, Any] = {"from": self.from_step, "to": self.to_step, "source": self.source,
                             "overrides": list(self.overrides), "verbose": self.verbose}
        if self.extra_sources:                   # 只有一個 --source 時紀錄與 M6d 之前相同
            d["sources"] = self.sources
        return d

    @classmethod
    def from_record(cls, scene: str, d: Mapping[str, Any]) -> PipelineRequest:
        srcs = [str(s) for s in d.get("sources") or []]
        return cls(scene=scene, from_step=str(d.get("from", PIPELINE_ORDER[0])),
                   to_step=str(d.get("to", PIPELINE_ORDER[-1])), source=srcs[0] if srcs else d.get("source"),
                   overrides=tuple(d.get("overrides") or ()), verbose=int(d.get("verbose") or 0),
                   extra_sources=tuple(srcs[1:]))


@dataclass
class PipelinePlan:
    steps: list[str]                             # 本次要執行的步驟
    inputs: dict[str, str]                       # 步驟 → 主要上游的說明
    source: Path | None = None
    problems: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)   # 接續時略過的步驟 → run
    sources: list[Path] = field(default_factory=list)        # 全部的 --source（M6d；第一個 = source）

    @property
    def ok(self) -> bool:
        return not self.problems

    def lines(self) -> list[str]:
        out = []
        if self.skipped:
            out.append("略過（已完成，run 仍是 latest）：" + "、".join(f"{s} {r}" for s, r in self.skipped.items()))
        out.append("執行：" + (" → ".join(self.steps) if self.steps else "（沒有，全部已完成）"))
        out += [f"  {s:<11} 輸入：{self.inputs.get(s, '')}" for s in self.steps]
        return out


@dataclass(frozen=True)
class PipelineOutcome:
    code: ExitCode
    state: str              # passed | passed_with_warnings | failed | error | interrupted | dry_run
    plan: PipelinePlan
    record_dir: Path | None = None


# ---------------------------------------------------------------- 開始前檢查
def select_steps(from_step: str, to_step: str) -> list[str]:
    for s in (from_step, to_step):
        if s not in PIPELINE_ORDER:
            raise InputError(f"{s} 不在流程中（流程的步驟：{'、'.join(PIPELINE_ORDER)}）")
    i, j = PIPELINE_ORDER.index(from_step), PIPELINE_ORDER.index(to_step)
    if i > j:
        raise InputError(f"--from {from_step} 在 --to {to_step} 之後")
    return list(PIPELINE_ORDER[i:j + 1])


def tool_problems(paths: ProjectPaths, cfg: Gs3dConfig, steps: Sequence[str]) -> list[str]:
    """外部工具：範圍包含 sfm → COLMAP 執行檔；包含 train → simple_trainer.py、Python、CUDA GPU。"""
    out: list[str] = []
    if "sfm" in steps:
        cc = cfg.pipeline.colmap
        if find_colmap(cc.bin, paths.in_root(cc.bin)) is None:
            out.append(f"sfm：找不到 COLMAP 執行檔 {cc.bin}（configs/pipeline.yaml 的 colmap.bin）")
    if "train" in steps:
        tc = cfg.pipeline.trainer
        script = paths.in_root(tc.gsplat_dir) / TRAINER_SCRIPT
        if not script.is_file():
            out.append(f"train：找不到 {script}（configs/pipeline.yaml 的 trainer.gsplat_dir）")
        py = cfg.pipeline.python
        if py not in (None, "python") and not paths.in_root(py).exists():
            out.append(f"train：找不到 Python {py}（configs/pipeline.yaml 的 python）")
        if not cuda_available():
            out.append("train：沒有可用的 CUDA GPU（gsplat 訓練只能在 GPU 上執行）")
    return out


def plan_pipeline(paths: ProjectPaths, request: PipelineRequest, cfg: LoadedConfig, *, registry: Registry,
                  steps: Sequence[str] | None = None, produced: Mapping[str, str] | None = None,
                  check_tools: bool = True) -> PipelinePlan:
    """要執行的步驟、各步的輸入與開始前檢查的錯誤（不建立任何檔案）。

    steps 省略時依 request 的 --from / --to；produced 是接續時已完成的步驟 → run。
    """
    todo = list(steps) if steps is not None else select_steps(request.from_step, request.to_step)
    done = dict(produced or {})
    problems = [f"{s}：步驟尚未實作" for s in todo if registry.get(s) is None]
    sources: list[Path] = []
    if "ingest" in todo:
        if not request.sources:
            problems.append("ingest：需要 --source <Pi 下載的 session 資料夾>")
        for raw in request.sources:
            src = resolve_source(paths, raw)
            if not (src / "session.json").is_file():
                problems.append(f"ingest：{src} 不是拍攝 session（找不到 session.json）")
            if any(src.resolve() == p.resolve() for p in sources):
                problems.append(f"ingest：--source 重複指定 {src}")
            else:
                sources.append(src)
    elif request.extra_sources and "ingest" not in done:   # 接續時 ingest 已完成 → 不是問題
        problems.append("多個 --source 只在範圍包含 ingest 時使用；從 preprocess 開始時請先以 "
                        "gs3d run preprocess --input-run <ingest run> --input-run …（可重複）合併，再 --from sfm")
    source = sources[0] if sources else None
    inputs: dict[str, str] = {}
    for s in todo:
        up = step_info(s).upstream
        if up is None:
            inputs[s] = ("原始資料 " + "、".join(str(p) for p in sources)) if sources else "原始資料（--source）"
        elif up in todo and up == "ingest" and len(sources) > 1:
            inputs[s] = f"{up}：本次產生的 {len(sources)} 個 run（合併多段錄影）"
        elif up in todo:
            inputs[s] = f"{up}：本次產生的 run"
        elif up in done:
            inputs[s] = f"{up}：{done[up]}（先前完成）"
        else:
            sdir = step_dir(paths.runs_dir, up, request.scene)
            name = read_latest(sdir)
            if name is None or not (sdir / name).is_dir():
                problems.append(f"{s}：上游 {up} 沒有 latest（{paths.rel(sdir)}）；請先執行 {up}，或把 --from 往前")
                inputs[s] = f"{up}：（沒有 latest）"
            else:
                inputs[s] = f"{up}：latest = {name}"
    if check_tools:
        problems += tool_problems(paths, cfg.model, todo)
    return PipelinePlan(todo, inputs, source, problems, {s: r for s, r in done.items()}, sources)


# ---------------------------------------------------------------- 執行
def check_failures(run_dir: Path) -> tuple[list[str], list[str]]:
    """（未通過的檢查, 其中的必要條件）：checks.json 中 ok 為 false 且不是 warn_only 的項目（M6e）。"""
    ck = read_json_or(Path(run_dir) / "checks.json", None)
    if not isinstance(ck, dict):
        return [], []
    bad = [c for c in ck.get("checks", []) if isinstance(c, dict) and not c.get("ok") and not c.get("warn_only")]
    return [str(c.get("name")) for c in bad], [str(c.get("name")) for c in bad if c.get("required")]


def _auto_adopt(paths: ProjectPaths, rec: PipelineRecord, scene: str, step: str, run_dir: Path) -> list[str] | None:
    """結束碼 2 的 run：只有品質門檻未過時自動採用為 latest，回傳未過的檢查；
    有必要條件未過、或讀不到未過的檢查（不應發生）時不採用，回傳 None（流程停止）。"""
    failed, required = check_failures(run_dir)
    if not failed or required:
        return None
    adopt_run(paths, scene, step, run_dir.name, by="pipeline", failed_checks=failed)
    rec.warn(f"{step} 未通過品質門檻：{'、'.join(failed)}；流程自動採用 {run_dir.name} 為 latest，繼續執行"
             f"（之後要改用其他 run：gs3d runs adopt --scene {scene} --step {step} <run>）")
    return failed


def _execute(paths: ProjectPaths, rec: PipelineRecord, cfg: LoadedConfig, request: PipelineRequest,
             steps: Sequence[str], produced: dict[str, str], registry: Registry) -> tuple[ExitCode, str, str | None]:
    """依序執行；回傳（結束碼, 流程狀態, 停在哪一步）。Ctrl+C 往外丟（呼叫端記錄 interrupted）。

    步驟結束碼 2 且只有品質門檻未過時：自動採用、狀態 warned、繼續（M6e）。
    """
    log = rec.log
    scene = request.scene
    for i, name in enumerate(steps, 1):
        step = registry[name]
        info = step_info(name)
        input_run = produced.get(info.upstream) if info.upstream else None
        # ingest：每個 --source 各執行一次（M6d；只有一個時同 M6d 之前），其他步驟執行一次
        srcs: list[str | None] = [*request.sources] or [None]
        extras: list[dict[str, Any]] = ([{"scene": scene, "source": s} for s in srcs]
                                        if name == "ingest" else [{"scene": scene}])
        options = RunOptions(input_run=input_run, overrides=tuple(request.overrides))
        log.info(f"===== 流程 {i}/{len(steps)}：{name}（{info.title}）"
                 + (f"，輸入 {info.upstream} {input_run}" if input_run else "")
                 + (f"，{len(extras)} 個來源" if len(extras) > 1 else "") + " =====")
        rec.step_begin(name, input_run)
        created: list[Path] = []

        def on_start(p: Path, _name: str = name, _created: list[Path] = created) -> None:
            _created.append(p)
            rec.step_run_created(_name, p)

        t = time.monotonic()
        warned: list[str] = []                   # 自動採用的 run 未過的品質門檻（M6e）
        try:
            code = ExitCode.OK
            for k, extra in enumerate(extras, 1):
                if len(extras) > 1:
                    log.info(f"----- {name} 來源 {k}/{len(extras)}：{extra['source']} -----")
                c = execute_step(step, paths, scene, options, cfg, default_args(step, **extra), request.verbose,
                                 on_start=on_start)
                if c == ExitCode.CHECK_FAILED and created:
                    adopted = _auto_adopt(paths, rec, scene, name, created[-1])
                    if adopted is not None:
                        tag = f"{created[-1].name}：" if len(extras) > 1 else ""
                        warned += [tag + x for x in adopted]
                        continue
                code = c
                if code != ExitCode.OK:
                    break
        except KeyboardInterrupt:
            rec.step_end(name, "interrupted", int(ExitCode.INTERRUPTED), time.monotonic() - t)
            raise
        except Gs3dError as e:
            rec.step_end(name, "error", int(e.exit_code), time.monotonic() - t, error=str(e))
            rec.error(f"{name} 執行錯誤：{e}", type(e).__name__)
            return e.exit_code, "error", name
        except Exception as e:
            rec.step_end(name, "error", int(ExitCode.ERROR), time.monotonic() - t, error=f"{type(e).__name__}: {e}")
            raise
        finally:
            release_cuda_cache()
        dt = time.monotonic() - t
        if code == ExitCode.OK:
            if warned:
                rec.step_end(name, "warned", int(ExitCode.CHECK_FAILED), dt, failed_checks=warned)
            else:
                rec.step_end(name, "passed", int(code), dt)
            produced[name] = ",".join(p.name for p in created)     # 多個來源的 ingest：逗號連接（M6d）
            continue
        failed, required = check_failures(created[-1]) if created else ([], [])
        rec.step_end(name, "failed", int(code), dt, failed_checks=failed)
        run = created[-1].name if created else "<run>"
        rec.warn(f"{name} 必要條件未通過：{'、'.join(required) or '（見 checks.json）'}"
                 + (f"（全部未通過：{'、'.join(failed)}）" if len(failed) > len(required) else "")
                 + "；流程停止，後面的步驟沒有執行。")
        log.warning(f"修正輸入或設定後接續：gs3d pipeline run --scene {scene} --resume（會重跑 {name}）")
        log.warning(f"確定要用這個 run 時：gs3d runs adopt --scene {scene} --step {name} {run}，再 --resume")
        return code, "failed", name
    results = rec.data["results"]
    warned_any = any(isinstance(r, dict) and r.get("status") == "warned" for r in results.values())
    return ExitCode.OK, ("passed_with_warnings" if warned_any else "passed"), None


def _summary_lines(rec: PipelineRecord) -> list[str]:
    out = [f"{'步驟':<9}{'run':<26}{'狀態':<11}{'碼':>2}  秒"]
    for s in rec.data["steps"]:
        r = rec.data["results"].get(s)
        if r is None:
            out.append(f"{s:<11}{'—':<26}{'未執行':<10}")
            continue
        code = "" if r.get("exit_code") is None else str(r["exit_code"])
        sec = "" if r.get("seconds") is None else f"{r['seconds']:.0f}"
        out.append(f"{s:<11}{r.get('run') or '—':<26}{r.get('status', ''):<13}{code:>3}  {sec}")
    return out


def _warning_lines(rec: PipelineRecord) -> list[str]:
    """未過的品質門檻（狀態 warned 的步驟，含接續前的執行；M6e）。"""
    out = []
    for s in rec.data["steps"]:
        r = rec.data["results"].get(s)
        if isinstance(r, dict) and r.get("status") == "warned":
            out.append(f"  {s} {r.get('run')}：{'、'.join(r.get('failed_checks') or []) or '（見 checks.json）'}")
    return ["未過的品質門檻（已自動採用；數據見各 run 的 checks.json）：", *out] if out else []


def _run_attempt(paths: ProjectPaths, rec: PipelineRecord, cfg: LoadedConfig, request: PipelineRequest,
                 plan: PipelinePlan, registry: Registry) -> PipelineOutcome:
    n = rec.begin_attempt(plan.steps[0] if plan.steps else None, list(plan.skipped), cfg.hash)
    log = rec.log
    log.info(f"===== 流程 {rec.run_dir.name}（{request.scene}）第 {n} 次執行；紀錄：{paths.rel(rec.run_dir)} =====")
    for line in plan.lines():
        log.info(line)
    try:
        try:
            code, state, stopped = _execute(paths, rec, cfg, request, plan.steps, dict(plan.skipped), registry)
        except KeyboardInterrupt:
            code, state, stopped = ExitCode.INTERRUPTED, "interrupted", rec.last_step
        except BaseException as e:                # 未預期的錯誤（程式錯誤）：記錄後往外丟，CLI 會印出 traceback
            rec.error(f"未預期的錯誤：{type(e).__name__}: {e}", type(e).__name__)
            rec.finish("error", int(ExitCode.ERROR), rec.last_step, f"{type(e).__name__}: {e}")
            raise
        messages = {"passed": "全部通過", "passed_with_warnings": "全部完成，有未過的品質門檻（已自動採用）",
                    "failed": f"停在 {stopped}（必要條件未通過）",
                    "error": f"停在 {stopped}（執行錯誤）", "interrupted": f"在 {stopped} 被中斷（Ctrl+C）"}
        rec.finish(state, int(code), stopped, messages[state])
        log.info(f"===== 流程結束：{messages[state]}，結束碼 {int(code)} =====")
        for line in _summary_lines(rec):
            log.info(line)
        for line in _warning_lines(rec):
            log.warning(line)
        if state in ("error", "interrupted"):
            log.info(f"修正後接續：gs3d pipeline run --scene {request.scene} --resume")
        return PipelineOutcome(code, state, plan, rec.run_dir)
    finally:
        rec.close()


def run_pipeline(paths: ProjectPaths, request: PipelineRequest, *, registry: Registry | None = None,
                 check_tools: bool = True, dry_run: bool = False) -> PipelineOutcome:
    """執行一個新的流程。開始前檢查有錯誤（或 dry_run）時不建立任何 run，結束碼 1（dry_run 通過時 0）。"""
    reg = REGISTRY if registry is None else registry
    cfg = load_config(paths, request.scene, list(request.overrides))
    plan = plan_pipeline(paths, request, cfg, registry=reg, check_tools=check_tools)
    if not plan.ok:
        return PipelineOutcome(ExitCode.ERROR, "error", plan)
    if dry_run:
        return PipelineOutcome(ExitCode.OK, "dry_run", plan)
    req = (replace(request, source=str(plan.sources[0]), extra_sources=tuple(str(p) for p in plan.sources[1:]))
           if plan.sources else request)
    lock, stale = PipelineLock.acquire(paths, request.scene)
    try:
        rec = PipelineRecord.create(paths, scene=request.scene, request=req.to_record(), steps=plan.steps,
                                    config_hash=cfg.hash, verbose=req.verbose)
        if stale is not None:
            rec.warn(f"移除過期的流程鎖（pid {stale.get('pid')}、開始 {stale.get('started')}；行程已不存在）")
        return _run_attempt(paths, rec, cfg, req, plan, reg)
    finally:
        lock.release()


def completed_steps(paths: ProjectPaths, scene: str, data: Mapping[str, Any]) -> tuple[dict[str, str], list[str]]:
    """接續：（已完成的步驟 → run, 要執行的步驟）。已完成 = 紀錄中該步的 run 目前是 latest，從頭連續判斷。

    一步有多個 run（M6d：多個來源的 ingest，逗號連接）時：每個 run 都還在、且最後一個是 latest 才算完成。
    """
    done: dict[str, str] = {}
    steps = [str(s) for s in data.get("steps", [])]
    results = data.get("results", {})
    for i, s in enumerate(steps):
        r = results.get(s) if isinstance(results, dict) else None
        run = r.get("run") if isinstance(r, dict) else None
        names = [x for x in str(run or "").split(",") if x]
        sdir = step_dir(paths.runs_dir, s, scene)
        if (not names or read_latest(sdir) != names[-1]
                or (len(names) > 1 and not all((sdir / x).is_dir() for x in names))):
            return done, steps[i:]
        done[s] = str(run)
    return done, []


def resume_pipeline(paths: ProjectPaths, scene: str, ref: str | None = None, *, registry: Registry | None = None,
                    check_tools: bool = True, verbose: int | None = None,
                    dry_run: bool = False) -> PipelineOutcome:
    """接續該場景最新的（或指定的）流程，沿用原本的範圍、--source、--set。"""
    reg = REGISTRY if registry is None else registry
    run_dir = find_pipeline(paths, scene, ref)
    data = read_pipeline(run_dir)
    request = PipelineRequest.from_record(scene, data.get("request", {}))
    if verbose is not None:
        request = replace(request, verbose=max(verbose, request.verbose))
    cfg = load_config(paths, scene, list(request.overrides))
    done, todo = completed_steps(paths, scene, data)
    plan = plan_pipeline(paths, request, cfg, registry=reg, steps=todo, produced=done, check_tools=check_tools)
    if not plan.ok:
        return PipelineOutcome(ExitCode.ERROR, "error", plan, run_dir)
    if dry_run:
        return PipelineOutcome(ExitCode.OK, "dry_run", plan, run_dir)
    lock, stale = PipelineLock.acquire(paths, scene)
    try:
        rec = PipelineRecord.open(paths, run_dir, request.verbose)
        if stale is not None:
            rec.warn(f"移除過期的流程鎖（pid {stale.get('pid')}、開始 {stale.get('started')}；行程已不存在）")
        if data.get("config_hash") != cfg.hash:
            rec.warn("設定檔在上次執行之後改過（設定雜湊不同），以目前的設定接續")
        return _run_attempt(paths, rec, cfg, request, plan, reg)
    finally:
        lock.release()
