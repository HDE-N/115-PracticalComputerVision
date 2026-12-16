"""runtime/context.py：StepContext 的完整流程（建立 → 上游 → 階段 → 檢查 → 結束）與錯誤處理。

程式來源：
  ① pytest
  ③ 自行撰寫；M6e（2026-12-16）：必要條件（required）
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from conftest import SCENE, make_old_run, read_yaml
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.runtime.context import RunOptions, StepContext
from gs3d_pipeline.runtime.errors import ExitCode, InputError
from gs3d_pipeline.runtime.io import read_json
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import read_latest, set_latest


def _events(run: Path) -> list[dict]:
    return [json.loads(x) for x in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()]


def _ctx(project: ProjectPaths, step: str = "cleanup", **opts: object) -> StepContext:
    cfg = load_config(project, SCENE)
    return StepContext.create(project, step, SCENE, RunOptions(**opts), config=cfg.data, config_meta=cfg.meta())


def _upstream_train(project: ProjectPaths) -> Path:
    sdir = step_dir(project.runs_dir, "train", SCENE)
    run = make_old_run(sdir, "run_20261212_092212")
    set_latest(sdir, run)
    return run


def test_passed_run_updates_latest(project: ProjectPaths) -> None:
    up = _upstream_train(project)
    with _ctx(project) as ctx:
        assert ctx.params["max_scale_m"] == 0.05               # 場景覆寫後的值
        src = ctx.upstream()
        assert src == up
        with ctx.stage("讀取"):
            ctx.progress(0.5, "一半")
        ctx.check("數量", True, "10 顆")
        ctx.check("只警告", False, "x", warn_only=True)
        code = ctx.finish({"input_run": src.name, "n": 10})
    run = ctx.run_dir
    assert code == ExitCode.OK
    assert read_latest(ctx.sdir) == run.name
    assert read_json(run / "stats.json") == {"input_run": "run_20261212_092212", "n": 10}
    checks = read_json(run / "checks.json")
    assert checks["passed"] is True and len(checks["checks"]) == 2 and "error" not in checks
    assert set(read_json(run / "timing.json")["stages_s"]) == {"讀取"}

    man = read_json(run / "manifest.json")
    assert man["schema_version"] == 1 and man["status"] == "passed" and man["exit_code"] == 0
    assert man["latest_updated"] is True and man["finished"] is not None
    assert man["upstream"]["train"]["run"] == "run_20261212_092212"
    assert man["config"]["hash"] and "params" in man["config"]["sources"]
    assert man["code"]["package"] == "gs3d_pipeline"

    st = read_json(run / "status.json")
    assert st["state"] == "passed" and st["exit_code"] == 0 and st["run"] == run.name

    ev = _events(run)
    assert [e["seq"] for e in ev] == list(range(1, len(ev) + 1))
    assert [e["type"] for e in ev] == ["run_start", "upstream", "stage_start", "progress", "stage_end",
                                       "check", "check", "run_end"]
    assert ev[3]["stage"] == "讀取" and ev[3]["fraction"] == 0.5
    assert ev[-1]["latest_updated"] is True

    used = read_yaml(run / "config_used.yaml")
    assert used["step"] == "cleanup" and used["config"]["params"]["cleanup"]["max_scale_m"] == 0.05
    assert "OK] 數量：10 顆" in (run / "run.log").read_text(encoding="utf-8")


def test_failed_check_keeps_latest(project: ProjectPaths) -> None:
    with _ctx(project) as ctx:
        ctx.check("門檻", False, "太少")
        code = ctx.finish({})
    assert code == ExitCode.CHECK_FAILED
    assert read_latest(ctx.sdir) is None
    assert read_json(ctx.run_dir / "manifest.json")["status"] == "failed"


def test_required_check(project: ProjectPaths) -> None:
    """M6e：必要條件的 checks.json 項目與事件多 required: true；其他項目的鍵與原版相同。"""
    with _ctx(project) as ctx:
        ctx.check("必要", False, "壞了", required=True)
        ctx.check("品質", False, "太低")
        ctx.check("提醒", False, "注意", warn_only=True)
        code = ctx.finish({})
    assert code == ExitCode.CHECK_FAILED and read_latest(ctx.sdir) is None      # 單獨執行：結束碼與 latest 不變
    ck = read_json(ctx.run_dir / "checks.json")
    assert ck["passed"] is False
    assert ck["checks"][0] == {"name": "必要", "ok": False, "detail": "壞了", "warn_only": False, "required": True}
    assert ck["checks"][1] == {"name": "品質", "ok": False, "detail": "太低", "warn_only": False}
    assert ctx.checks.failed_required_names() == ["必要"] and ctx.checks.failed_names() == ["必要", "品質"]
    ev = [e for e in _events(ctx.run_dir) if e["type"] == "check"]
    assert ev[0]["required"] is True and "required" not in ev[1]


def test_force_latest_and_no_latest(project: ProjectPaths) -> None:
    with _ctx(project, force_latest=True) as ctx:
        ctx.check("門檻", False, "太少")
        assert ctx.finish({}) == ExitCode.OK                    # 原資料夾：--force-latest 結束碼 0
    assert read_latest(ctx.sdir) == ctx.run_dir.name
    first = ctx.run_dir.name
    with _ctx(project, no_latest=True, force_latest=True) as ctx2:
        ctx2.check("門檻", True)
        assert ctx2.finish({}) == ExitCode.OK
    assert read_latest(ctx2.sdir) == first                     # --no-latest 優先
    with _ctx(project, no_latest=True) as ctx3:
        ctx3.check("門檻", False)
        assert ctx3.finish({}) == ExitCode.CHECK_FAILED


def test_input_run_option(project: ProjectPaths) -> None:
    _upstream_train(project)
    other = make_old_run(step_dir(project.runs_dir, "train", SCENE), "run_20261212_080000")
    with _ctx(project, input_run="run_20261212_080000") as ctx:
        assert ctx.upstream() == other                          # --input-run 套用在主要上游
        with pytest.raises(InputError):
            ctx.upstream("align", primary=False)                # 非主要上游一律讀 latest（align 沒有 latest）
        ctx.finish({})


def test_error_inside_with_is_recorded(project: ProjectPaths) -> None:
    with pytest.raises(InputError), _ctx(project) as ctx:
        ctx.check("先過一個", True)
        ctx.upstream()                                          # 沒有 train 的 latest → InputError
    run = ctx.run_dir
    checks = read_json(run / "checks.json")
    assert checks["passed"] is False and "latest.txt" in checks["error"] and len(checks["checks"]) == 1
    man = read_json(run / "manifest.json")
    assert man["status"] == "error" and man["exit_code"] == 1 and "latest.txt" in man["error"]
    ev = _events(run)
    assert ev[-2]["type"] == "error" and ev[-2]["error_type"] == "InputError"
    assert ev[-1]["type"] == "run_end" and ev[-1]["status"] == "error"
    assert read_latest(ctx.sdir) is None


def test_unexpected_exception_and_interrupt(project: ProjectPaths) -> None:
    with pytest.raises(ZeroDivisionError), _ctx(project) as ctx:
        _ = 1 / 0
    man = read_json(ctx.run_dir / "manifest.json")
    assert man["status"] == "error" and "ZeroDivisionError" in man["error"]
    assert "Traceback" in (ctx.run_dir / "run.log").read_text(encoding="utf-8")

    with pytest.raises(KeyboardInterrupt), _ctx(project) as ctx2:
        raise KeyboardInterrupt
    man = read_json(ctx2.run_dir / "manifest.json")
    assert man["exit_code"] == 130 and man["error"] == "使用者中斷"


def test_missing_finish_is_error(project: ProjectPaths) -> None:
    with _ctx(project) as ctx:
        pass
    assert ctx.exit_code == ExitCode.ERROR
    assert "finish" in read_json(ctx.run_dir / "manifest.json")["error"]


def test_run_command_events_and_log(project: ProjectPaths) -> None:
    with _ctx(project) as ctx:
        res = ctx.run_command([sys.executable, "-c", "print('hello'); print('PSNR 30')"], "py")
        ctx.finish({})
    assert res.code == 0
    log = (ctx.run_dir / "logs" / "py.log").read_text(encoding="utf-8")
    assert "hello" in log and log.startswith("$ ")
    ev = [e for e in _events(ctx.run_dir) if e["type"].startswith("command")]
    assert [e["type"] for e in ev] == ["command_start", "command_end"]
    assert ev[1]["code"] == 0 and ev[0]["cmd"][0] == sys.executable


def test_unknown_step_rejected(project: ProjectPaths) -> None:
    with pytest.raises(KeyError):
        _ctx(project, step="nope")


def test_dry_run_closes_without_latest(project: ProjectPaths) -> None:
    """--dry-run（M2）：結束碼 0、狀態 dry_run，即使檢查未通過也不更新 latest.txt。"""
    with _ctx(project, step="sfm", dry_run=True) as ctx:
        ctx.check("參數名稱", True, "全部存在")
        code = ctx.finish({"dry_run": True})
    run = ctx.run_dir
    assert code == ExitCode.OK
    assert read_latest(ctx.sdir) is None
    man = read_json(run / "manifest.json")
    assert man["status"] == "dry_run" and man["exit_code"] == 0 and man["latest_updated"] is False
    assert read_json(run / "status.json")["state"] == "dry_run"
    ev = _events(run)
    assert ev[-1]["type"] == "run_end" and ev[-1]["status"] == "dry_run"
    assert read_json(run / "stats.json") == {"dry_run": True}
