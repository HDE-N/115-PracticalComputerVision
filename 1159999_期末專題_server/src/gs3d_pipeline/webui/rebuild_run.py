"""執行一次從網頁排程的重建（M10c-1，PLAN.md 第 5.27 節 I）。

    python -m gs3d_pipeline.webui.rebuild_run --root <專案> --workspace <工作區> <工作資料夾>

- 依工作資料夾 job.json 的 `plan`（webui/rebuild.py 的 make_plan）逐步執行。
- 和 `gs3d pipeline run` 的差別：每一步都不更新 latest（RunOptions.no_latest）、明確指定輸入的 run，
  所以跑完不會改變目前展示的版本；要採用時由使用者在網頁按「使用這個版本」（webui/versions.py）。
- 停止的規則相同：只有品質門檻未過時繼續，必要條件未過、錯誤、Ctrl+C 時停止。
- 取得該場景的流程鎖：同一個場景不會和 `gs3d pipeline run` 同時執行。
- 開始前確認標定檔和加入排程時相同（SHA-256）：每個資料集要用自己的內外參。
- 每一步的 run 與結果寫進工作資料夾的 version.json（重新排入時從沒完成的那一步接著跑）。
- 結束碼同 gs3d：0 完成（可能有品質門檻未過）、2 必要條件未過、1 錯誤、130 中斷。

程式來源：
  ① Python 標準函式庫 argparse、time、traceback
  ② 本專題既有模組：pipeline/runner（check_failures、tool_problems 與停止的規則）、pipeline/record（PipelineLock）、
     steps/base（execute_step）、config/loader（load_config）
  ③ 自行撰寫（M10c-1，2026-12-22）
"""

from __future__ import annotations

import argparse
import sys
import time
import traceback
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline.adapters.pi import incoming_dir
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.core.gpu import release_cuda_cache
from gs3d_pipeline.pipeline.record import PipelineLock
from gs3d_pipeline.pipeline.runner import check_failures, tool_problems
from gs3d_pipeline.runtime.context import RunOptions
from gs3d_pipeline.runtime.errors import ExitCode, Gs3dError, InputError
from gs3d_pipeline.runtime.io import read_json, write_json_atomic
from gs3d_pipeline.runtime.layout import step_dir, step_info
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.steps import REGISTRY
from gs3d_pipeline.steps.base import StepDef, default_args, execute_step
from gs3d_pipeline.webui.jobrun import JOB_FILE

VERSION_FILE = "version.json"
SCHEMA_VERSION = 1


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Rebuild:
    """一次重建：依序執行 plan 的步驟，每次有變動就寫 version.json。"""

    def __init__(self, paths: ProjectPaths, job_dir: Path, *, registry: Mapping[str, StepDef] | None = None,
                 check_tools: bool = True) -> None:
        self.paths = paths
        self.job_dir = Path(job_dir)
        self.registry = REGISTRY if registry is None else registry
        self.check_tools = check_tools
        self.plan: dict[str, Any] = read_json(self.job_dir / JOB_FILE)["plan"]
        self.scene = str(self.plan["scene"])
        self.data: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION, "job": self.job_dir.name, "scene": self.scene, "state": "running",
            "started": _now(), "finished": None, "message": "", "runs": dict(self.plan["inputs"]), "results": {}}

    def _save(self) -> None:
        write_json_atomic(self.job_dir / VERSION_FILE, self.data)

    def _finish(self, state: str, code: ExitCode, message: str) -> int:
        self.data.update(state=state, finished=_now(), message=message)
        self._save()
        print(f"===== {message}（結束碼 {int(code)}）=====", flush=True)
        return int(code)

    def _sets_for(self, step: str) -> tuple[str, ...]:
        """匯出時指定這一次的量測結果；沒有指定時 export 會用目前採用的版本。"""
        sets = [str(s) for s in self.plan["sets"]]
        measured = self.data["runs"].get("evaluate")
        if step == "export" and measured:
            sets.append(f"params.export.evaluate_run={measured}")
        return tuple(sets)

    def _calls(self, step: str) -> list[dict[str, Any]]:
        """這一步要執行幾次；只有匯入會有多次（一份錄影一次），run 有值的是已經匯入過的。"""
        if step != "ingest":
            return [{"run": None, "args": {"scene": self.scene}}]
        return [{"run": x["run"], "args": {"scene": self.scene,
                                           "source": str(incoming_dir(self.paths, self.scene) / x["session"])}}
                for x in self.plan["ingest"]]

    def _step(self, name: str) -> tuple[ExitCode, list[str]]:
        """執行一步；回傳（結束碼, 未過的必要條件）。結果寫進 results、runs。"""
        sets, step = self._sets_for(name), self.registry[name]
        cfg = load_config(self.paths, self.scene, sets)
        up = step_info(name).upstream
        options = RunOptions(input_run=self.data["runs"].get(up) if up else None, no_latest=True, overrides=sets)
        entry: dict[str, Any] = {"status": "running", "runs": [], "failed_checks": [], "seconds": None}
        self.data["results"][name] = entry
        self._save()
        failed: list[str] = []
        for call in self._calls(name):
            if call["run"]:
                entry["runs"].append(call["run"])
                continue

            def started(p: Path, runs: list[str] = entry["runs"]) -> None:
                runs.append(p.name)
                self._save()

            code = execute_step(step, self.paths, self.scene, options, cfg, default_args(step, **call["args"]),
                                on_start=started)
            if code == ExitCode.OK:
                continue
            if code != ExitCode.CHECK_FAILED:
                return code, []
            bad, required = check_failures(step_dir(self.paths.runs_dir, name, self.scene) / entry["runs"][-1])
            entry["failed_checks"] += bad
            if required or not bad:                    # 規則同 gs3d pipeline run（M6e）
                return code, required or ["（見 checks.json）"]
            failed += bad
        self.data["runs"][name] = ",".join(entry["runs"])
        entry["status"] = "warned" if failed else "passed"
        return ExitCode.OK, []

    def run(self) -> int:
        self._save()
        steps = [str(s) for s in self.plan["steps"]]
        lock: PipelineLock | None = None
        name = ""
        try:
            lock, _ = PipelineLock.acquire(self.paths, self.scene)
            cfg = load_config(self.paths, self.scene, [str(s) for s in self.plan["sets"]])
            planned, rig = self.plan["calibration"], cfg.sources.get("rig")
            if planned["sha256"] != (rig.sha256 if rig else None):       # 每個資料集要用自己的內外參
                raise InputError(f"標定檔在加入排程之後換過（當時是 {planned['file']}，{planned['calibrated']}）："
                                 "為了避免用到不對的內外參，沒有開始。請在場景檔的 rig_file 指定正確的標定，再重新建立")
            if self.check_tools:
                problems = tool_problems(self.paths, cfg.model, steps)
                if problems:
                    raise InputError("；".join(problems))
            for i, name in enumerate(steps, 1):
                print(f"===== {i}/{len(steps)}：{step_info(name).title}（{name}）=====", flush=True)
                t0 = time.monotonic()
                try:
                    code, required = self._step(name)
                finally:
                    if name in self.data["results"]:
                        self.data["results"][name]["seconds"] = round(time.monotonic() - t0, 1)
                    release_cuda_cache()
                if code != ExitCode.OK:
                    self.data["results"][name]["status"] = "failed"
                    where = step_info(name).title
                    return self._finish("failed", code, f"停在「{where}」：{'、'.join(required)} 未通過")
                self._save()
        except KeyboardInterrupt:
            self._mark(name, "interrupted")
            return self._finish("interrupted", ExitCode.INTERRUPTED, "已停止")
        except Gs3dError as e:
            self._mark(name, "error")
            return self._finish("error", e.exit_code, str(e))
        except Exception as e:
            traceback.print_exc()
            self._mark(name, "error")
            return self._finish("error", ExitCode.ERROR, f"未預期的錯誤：{type(e).__name__}: {e}")
        finally:
            if lock is not None:
                lock.release()
        warned = any(r["status"] == "warned" for r in self.data["results"].values())
        return self._finish("passed_with_warnings" if warned else "passed", ExitCode.OK,
                            "完成，有項目未達標" if warned else "完成")

    def _mark(self, step: str, status: str) -> None:
        if step in self.data["results"]:
            self.data["results"][step]["status"] = status


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m gs3d_pipeline.webui.rebuild_run", description="執行網頁排程的一次重建")
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--workspace", type=Path, required=True)
    ap.add_argument("job_dir", type=Path)
    args = ap.parse_args(argv)
    try:
        return Rebuild(ProjectPaths.discover(args.root, args.workspace), args.job_dir).run()
    except KeyboardInterrupt:                          # 還沒開始就被停止
        return int(ExitCode.INTERRUPTED)
    except Gs3dError as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return int(e.exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
