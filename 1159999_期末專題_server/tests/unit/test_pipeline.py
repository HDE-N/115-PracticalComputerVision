"""流程執行、接續、採用、流程鎖、catalog（M4）。

- 大部分測試用假的步驟（測試注入 registry）：不執行真的步驟，但經過真的 execute_step / StepContext，
  run 資料夾、latest、manifest、結束碼都和真的步驟相同。每個假步驟讀主要上游（ctx.upstream()），
  依 BEHAVIOR 決定通過 / 未過品質門檻（fail）/ 未過必要條件（fail_required，M6e）/ 錯誤 / Ctrl+C / 程式錯誤。
- 外部工具檢查（COLMAP、gsplat、CUDA）以 check_tools=False 關掉。
- 最後一組以真的 ingest、preprocess（M2 的合成 session）經 CLI 執行 `pipeline run --to preprocess`。
所有輸出都在 tmp_path。

程式來源：
  ① pytest；Python 標準函式庫 json、socket、subprocess、sys
  ③ 自行撰寫；M6d（2026-12-15）：多個 --source（每個各 ingest、preprocess 合併、接續）；
     M6e（2026-12-16）：品質門檻未過時自動採用並繼續、必要條件未過時停止、passed_with_warnings
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_steps_front import FAST, RIG2, _make_session  # 同資料夾的測試：M2 的合成 session

from conftest import SCENE, write_yaml
from gs3d_pipeline.cli import main
from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.gpu import release_cuda_cache
from gs3d_pipeline.pipeline import record as R
from gs3d_pipeline.pipeline import runner as RN
from gs3d_pipeline.pipeline.catalog import build_catalog, catalog_lines, get_path
from gs3d_pipeline.pipeline.runner import PipelineRequest, completed_steps, resume_pipeline, run_pipeline, select_steps
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import ExitCode, InputError, RunStateError
from gs3d_pipeline.runtime.io import read_json, to_builtin, write_json_atomic
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, step_dir, step_info
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import adopt_run, adopted_by, import_runs, list_runs, read_latest, run_status, set_latest
from gs3d_pipeline.steps.base import StepDef, default_args

STATS: dict[str, dict[str, Any]] = {
    "train": {"preset": "bilagrid_aa", "psnr": 22.5, "num_gaussians": 1000},
    "evaluate": {"object": {"length_mm": 213.2, "width_mm": 141.4}},
    "export": {"splat_mb": 0.1},
}
OUTPUTS = {"train": "point_cloud.ply", "export": f"{SCENE}.splat"}


# ---------------------------------------------------------------- 假的步驟
class Fake:
    """假的步驟註冊表：behavior[步驟] 是每次呼叫的結果（pass / fail / fail_required / error / interrupt / crash），
    用完後一律 pass。fail = 品質門檻「測試檢查」未過；fail_required = 必要條件「必要測試」未過（M6e）。"""

    def __init__(self, behavior: dict[str, list[str]] | None = None) -> None:
        self.behavior = {k: list(v) for k, v in (behavior or {}).items()}
        self.calls: list[tuple[str, str | None, str | None]] = []      # (步驟, --input-run, 實際讀到的上游 run)
        self.registry = {name: self._make(name) for name in PIPELINE_ORDER}

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]

    def _make(self, name: str) -> StepDef:
        def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
            up = None
            if name == "preprocess":                 # 同真的 preprocess：多個 ingest run（M6d）
                up = ",".join(p.name for p in ctx.upstreams())
            elif step_info(name).upstream:
                up = ctx.upstream().name
            self.calls.append((name, ctx.options.input_run, up))
            seq = self.behavior.get(name, [])
            act = seq.pop(0) if seq else "pass"
            if act == "error":
                raise InputError(f"{name} 測試用錯誤")
            if act == "interrupt":
                raise KeyboardInterrupt
            if act == "crash":
                raise RuntimeError(f"{name} 測試用的程式錯誤")
            if name in OUTPUTS:
                (ctx.run_dir / OUTPUTS[name]).write_bytes(b"x" * 10)
            ctx.check("必要測試", act != "fail_required", act, required=True)
            ctx.check("測試檢查", act != "fail", act)
            ctx.check("只是警告", False, "warn", warn_only=True)
            return {"input_run": up, "source": getattr(args, "source", None), **STATS.get(name, {})}

        def add_source(p: argparse.ArgumentParser) -> None:
            p.add_argument("--source")

        return StepDef(name, run, add_arguments=add_source if name == "ingest" else None)


@pytest.fixture
def session(tmp_path: Path) -> Path:
    d = tmp_path / "session"
    d.mkdir()
    (d / "session.json").write_text("{}", encoding="utf-8")
    return d


def _req(source: Path | None = None, **kw: Any) -> PipelineRequest:
    return PipelineRequest(SCENE, source=str(source) if source else None, **kw)


def _run(project: ProjectPaths, fake: Fake, session: Path | None, **kw: Any) -> Any:
    return run_pipeline(project, _req(session, **kw), registry=fake.registry, check_tools=False)


def _resume(project: ProjectPaths, fake: Fake, **kw: Any) -> Any:
    return resume_pipeline(project, SCENE, registry=fake.registry, check_tools=False, **kw)


def _latest_name(project: ProjectPaths, step: str) -> str | None:
    return read_latest(step_dir(project.runs_dir, step, SCENE))


def _events(run_dir: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]


def _dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


# ---------------------------------------------------------------- 範圍與開始前檢查
def test_select_steps() -> None:
    assert select_steps("ingest", "export") == list(PIPELINE_ORDER)
    assert select_steps("cleanup", "evaluate") == ["cleanup", "evaluate"]
    with pytest.raises(InputError, match="之後"):
        select_steps("export", "ingest")
    with pytest.raises(InputError, match="不在流程中"):
        select_steps("dense", "export")


def test_default_args() -> None:
    fake = Fake()
    ns = default_args(fake.registry["ingest"], source="x", scene=SCENE)
    assert (ns.source, ns.scene) == ("x", SCENE)
    assert not hasattr(default_args(fake.registry["sfm"]), "source")


def test_plan_problems_listed_together_and_nothing_created(project: ProjectPaths, tmp_path: Path) -> None:
    fake = Fake()
    out = _run(project, fake, None)                                     # 缺 --source
    assert out.code == ExitCode.ERROR and out.record_dir is None
    assert any("--source" in p for p in out.plan.problems)
    out = _run(project, fake, tmp_path, from_step="ingest")             # 沒有 session.json
    assert any("session.json" in p for p in out.plan.problems)
    out = _run(project, fake, None, from_step="cleanup", to_step="export")
    assert out.code == ExitCode.ERROR
    assert [p for p in out.plan.problems if "train 沒有 latest" in p]
    assert fake.calls == []
    assert not project.runs_dir.exists() and not project.pipelines_dir.exists()


def test_dry_run_creates_nothing(project: ProjectPaths, session: Path) -> None:
    fake = Fake()
    out = run_pipeline(project, _req(session), registry=fake.registry, check_tools=False, dry_run=True)
    assert out.code == ExitCode.OK and out.state == "dry_run" and out.plan.steps == list(PIPELINE_ORDER)
    assert out.plan.inputs["preprocess"] == "ingest：本次產生的 run"
    assert str(session.resolve()) in out.plan.inputs["ingest"]
    assert fake.calls == [] and not project.workspace.exists()


# ---------------------------------------------------------------- 執行
def test_full_run_chains_runs_of_this_pipeline(project: ProjectPaths, session: Path) -> None:
    fake = Fake()
    out = _run(project, fake, session)
    assert (out.code, out.state) == (ExitCode.OK, "passed")
    assert fake.names() == list(PIPELINE_ORDER)
    data = read_json(out.record_dir / R.PIPELINE_FILE)
    res = data["results"]
    assert data["state"] == "passed" and data["exit_code"] == 0 and data["stopped_at"] is None
    assert data["request"]["source"] == str(session.resolve())
    for name, input_run, up in fake.calls:                             # 主要上游 = 本次流程產生的 run
        info = step_info(name)
        expect = res[info.upstream]["run"] if info.upstream else None
        assert input_run == expect and up == expect, name
        assert res[name]["status"] == "passed" and _latest_name(project, name) == res[name]["run"]
        man = read_json(step_dir(project.runs_dir, name, SCENE) / res[name]["run"] / "manifest.json")
        assert man["options"]["input_run"] == expect and man["pid"] > 0 and man["adopted"] is None
    ingest_stats = read_json(step_dir(project.runs_dir, "ingest", SCENE) / res["ingest"]["run"] / "stats.json")
    assert ingest_stats["source"] == str(session.resolve())

    st = read_json(out.record_dir / "status.json")
    assert (st["step"], st["state"], st["steps_done"], st["steps_total"], st["progress"]) == \
        ("pipeline", "passed", 8, 8, 1.0)
    assert st["current_step"] is None
    ev = _events(out.record_dir)
    assert [e["seq"] for e in ev] == list(range(1, len(ev) + 1))
    assert ev[0]["type"] == "pipeline_start" and ev[0]["from"] == "ingest" and ev[-1]["type"] == "pipeline_end"
    starts = [e for e in ev if e["type"] == "step_start"]
    assert [e["step"] for e in starts] == list(PIPELINE_ORDER)
    assert starts[1]["path"] == f"runs/07_preprocess/{SCENE}/{res['preprocess']['run']}"
    assert (out.record_dir / R.LOG_FILE).read_text(encoding="utf-8").count("===== 流程") >= 8
    assert not (R.scene_dir(project, SCENE) / R.LOCK_FILE).exists()


def test_check_failure_stops_then_adopt_and_resume(project: ProjectPaths, session: Path) -> None:
    fake = Fake({"train": ["fail_required"]})                           # 必要條件未過才停止（M6e）
    out = _run(project, fake, session)
    assert (out.code, out.state) == (ExitCode.CHECK_FAILED, "failed")
    assert fake.names() == ["ingest", "preprocess", "sfm", "align", "train"]
    data = read_json(out.record_dir / R.PIPELINE_FILE)
    tr = data["results"]["train"]
    assert data["stopped_at"] == "train" and tr["status"] == "failed" and tr["exit_code"] == 2
    assert tr["failed_checks"] == ["必要測試"]                          # warn_only 不列
    assert _latest_name(project, "train") is None and "cleanup" not in data["results"]
    checks = read_json(step_dir(project.runs_dir, "train", SCENE) / tr["run"] / "checks.json")["checks"]
    assert [c.get("required", False) for c in checks] == [True, False, False]   # 只有必要條件有 required 鍵

    res = adopt_run(project, SCENE, "train", tr["run"])
    assert res.changed and res.status == "failed" and res.previous_latest is None and not res.imported
    man = read_json(step_dir(project.runs_dir, "train", SCENE) / tr["run"] / "manifest.json")
    assert man["adopted"]["previous_latest"] is None
    assert "by" not in man["adopted"] and "failed_checks" not in man["adopted"]   # 使用者採用：同 M6e 之前

    fake.calls.clear()
    out2 = _resume(project, fake)
    assert (out2.code, out2.state, out2.record_dir) == (ExitCode.OK, "passed", out.record_dir)
    assert fake.names() == ["cleanup", "evaluate", "export"]
    assert fake.calls[0][1] == tr["run"]                                # cleanup 讀採用的 train run
    data = read_json(out.record_dir / R.PIPELINE_FILE)
    assert len(data["attempts"]) == 2 and data["state"] == "passed"
    assert data["attempts"][0]["state"] == "failed"
    assert data["attempts"][1]["skipped"] == ["ingest", "preprocess", "sfm", "align", "train"]
    assert data["attempts"][1]["start_step"] == "cleanup" and data["results"]["cleanup"]["attempt"] == 2
    ev = _events(out.record_dir)
    assert [e["seq"] for e in ev] == list(range(1, len(ev) + 1))       # 接續時 seq 接著往下編
    assert [e["type"] for e in ev].count("resume") == 1
    assert read_json(out.record_dir / "status.json")["steps_done"] == 8


def test_resume_without_adopt_reruns_failed_step(project: ProjectPaths, session: Path) -> None:
    fake = Fake({"train": ["fail_required"]})
    first = _run(project, fake, session)
    old = read_json(first.record_dir / R.PIPELINE_FILE)["results"]["train"]["run"]
    fake.calls.clear()
    out = _resume(project, fake)
    assert out.code == ExitCode.OK and fake.names() == ["train", "cleanup", "evaluate", "export"]
    new = read_json(out.record_dir / R.PIPELINE_FILE)["results"]["train"]
    assert new["run"] != old and new["attempt"] == 2 and _latest_name(project, "train") == new["run"]


def test_quality_failure_warns_adopts_and_continues(project: ProjectPaths, session: Path,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    """M6e：只有品質門檻未過 → 警告、自動採用為 latest、繼續；全部跑完 passed_with_warnings、結束碼 0。"""
    fake = Fake({"sfm": ["fail"], "train": ["fail"]})
    out = _run(project, fake, session)
    assert (out.code, out.state) == (ExitCode.OK, "passed_with_warnings")
    assert fake.names() == list(PIPELINE_ORDER)
    data = read_json(out.record_dir / R.PIPELINE_FILE)
    assert data["state"] == "passed_with_warnings" and data["exit_code"] == 0 and data["stopped_at"] is None
    res = data["results"]
    for name in ("sfm", "train"):
        r = res[name]
        assert (r["status"], r["exit_code"], r["failed_checks"]) == ("warned", 2, ["測試檢查"]), name
        assert _latest_name(project, name) == r["run"]
        sdir = step_dir(project.runs_dir, name, SCENE)
        man = read_json(sdir / r["run"] / "manifest.json")
        assert man["status"] == "failed" and man["exit_code"] == 2                      # run 本身照舊是未過門檻
        assert man["adopted"]["by"] == "pipeline" and man["adopted"]["failed_checks"] == ["測試檢查"]
        assert adopted_by(sdir / r["run"]) == "pipeline"
    assert res["align"]["status"] == "passed" and adopted_by(
        step_dir(project.runs_dir, "align", SCENE) / res["align"]["run"]) is None
    assert fake.calls[PIPELINE_ORDER.index("cleanup")][1] == res["train"]["run"]      # 下一步讀採用的 run
    assert read_json(out.record_dir / "status.json")["steps_done"] == 8
    ev = _events(out.record_dir)
    assert [e["status"] for e in ev if e["type"] == "step_end" and e["step"] == "sfm"] == ["warned"]
    warns = [e["message"] for e in ev if e["type"] == "warning"]
    assert sum("流程自動採用" in w for w in warns) == 2
    log = (out.record_dir / R.LOG_FILE).read_text(encoding="utf-8")
    assert "未過的品質門檻" in log and f"train {res['train']['run']}：測試檢查" in log

    g = ["--root", str(project.root), "--workspace", str(project.workspace)]
    capsys.readouterr()
    assert main([*g, "pipeline", "status", "--scene", SCENE]) == 0
    text = capsys.readouterr().out
    assert "passed_with_warnings" in text and "未過的品質門檻 sfm：測試檢查（已自動採用）" in text

    fake.calls.clear()
    out2 = _resume(project, fake)                                       # 採用的 run 是 latest → 全部略過
    assert (out2.code, out2.state) == (ExitCode.OK, "passed_with_warnings") and fake.calls == []


def test_required_failure_after_quality_failure(project: ProjectPaths, session: Path) -> None:
    """M6e：前面的品質門檻已採用，後面的必要條件未過時停止（結束碼 2）；修正後接續只重跑停下的步驟。"""
    fake = Fake({"sfm": ["fail"], "train": ["fail_required"]})
    out = _run(project, fake, session)
    assert (out.code, out.state) == (ExitCode.CHECK_FAILED, "failed")
    data = read_json(out.record_dir / R.PIPELINE_FILE)
    assert data["stopped_at"] == "train" and data["results"]["sfm"]["status"] == "warned"
    assert data["results"]["train"]["status"] == "failed" and _latest_name(project, "train") is None
    assert any("必要條件未通過：必要測試" in e["message"] for e in _events(out.record_dir) if e["type"] == "warning")
    fake.calls.clear()
    out = _resume(project, fake)
    assert (out.code, out.state) == (ExitCode.OK, "passed_with_warnings")          # sfm 的警告仍在紀錄中
    assert fake.names() == ["train", "cleanup", "evaluate", "export"]


def test_multi_source_quality_failure_continues(project: ProjectPaths, session: Path, session2: Path) -> None:
    """M6e：多段錄影的第 1 段只有品質門檻未過 → 採用後繼續第 2 段；failed_checks 前面加該段的 run。"""
    fake = Fake({"ingest": ["fail", "pass"]})
    out = run_pipeline(project, _req(session, extra_sources=(str(session2),), to_step="preprocess"),
                       registry=fake.registry, check_tools=False)
    assert (out.code, out.state) == (ExitCode.OK, "passed_with_warnings")
    assert fake.names() == ["ingest", "ingest", "preprocess"]
    data = read_json(out.record_dir / R.PIPELINE_FILE)
    ing = data["results"]["ingest"]
    runs = ing["run"].split(",")
    assert ing["status"] == "warned" and ing["failed_checks"] == [f"{runs[0]}：測試檢查"]
    assert _latest_name(project, "ingest") == runs[1] and fake.calls[2][2] == ing["run"]
    assert adopted_by(step_dir(project.runs_dir, "ingest", SCENE) / runs[0]) == "pipeline"
    assert completed_steps(project, SCENE, data)[1] == []


def test_check_failures(tmp_path: Path) -> None:
    write_json_atomic(tmp_path / "checks.json", {"passed": False, "checks": [
        {"name": "a", "ok": False, "detail": "", "warn_only": False, "required": True},
        {"name": "b", "ok": False, "detail": "", "warn_only": False},
        {"name": "c", "ok": False, "detail": "", "warn_only": True},
        {"name": "d", "ok": True, "detail": "", "warn_only": False, "required": True}]})
    assert RN.check_failures(tmp_path) == (["a", "b"], ["a"])
    assert RN.check_failures(tmp_path / "沒有") == ([], [])


def test_failed_run_without_failed_checks_stops(project: ProjectPaths, session: Path,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    """M6e：結束碼 2 但讀不到未過的檢查（不應發生）→ 不採用、停止。"""
    monkeypatch.setattr(RN, "check_failures", lambda run_dir: ([], []))
    fake = Fake({"sfm": ["fail"]})
    out = _run(project, fake, session, to_step="align")
    assert (out.code, out.state) == (ExitCode.CHECK_FAILED, "failed") and fake.names()[-1] == "sfm"
    assert _latest_name(project, "sfm") is None


def test_error_and_interrupt_stop(project: ProjectPaths, session: Path) -> None:
    fake = Fake({"preprocess": ["error"], "sfm": ["interrupt"]})
    out = _run(project, fake, session)
    assert (out.code, out.state) == (ExitCode.ERROR, "error")
    pre = read_json(out.record_dir / R.PIPELINE_FILE)["results"]["preprocess"]
    assert pre["status"] == "error" and "測試用錯誤" in pre["error"]

    out = _resume(project, fake)
    assert (out.code, out.state) == (ExitCode.INTERRUPTED, "interrupted")
    data = read_json(out.record_dir / R.PIPELINE_FILE)
    sfm = data["results"]["sfm"]
    assert sfm["status"] == "interrupted" and sfm["exit_code"] == 130 and data["stopped_at"] == "sfm"
    man = read_json(step_dir(project.runs_dir, "sfm", SCENE) / sfm["run"] / "manifest.json")
    assert man["status"] == "error" and man["exit_code"] == 130
    assert not (R.scene_dir(project, SCENE) / R.LOCK_FILE).exists()

    fake.calls.clear()
    out = _resume(project, fake)                                        # 中斷的 sfm 從頭重跑
    assert out.code == ExitCode.OK and fake.names()[0] == "sfm"


def test_unexpected_error_is_recorded_and_raised(project: ProjectPaths, session: Path) -> None:
    fake = Fake({"align": ["crash"]})
    with pytest.raises(RuntimeError, match="程式錯誤"):
        _run(project, fake, session)
    rec = R.find_pipeline(project, SCENE)
    data = read_json(rec / R.PIPELINE_FILE)
    assert data["state"] == "error" and data["stopped_at"] == "align"
    assert data["results"]["align"]["status"] == "error"
    assert not (R.scene_dir(project, SCENE) / R.LOCK_FILE).exists()


def test_resume_from_step_whose_latest_changed(project: ProjectPaths, session: Path) -> None:
    fake = Fake()
    _run(project, fake, session)
    sdir = step_dir(project.runs_dir, "align", SCENE)
    other = sdir / "run_20200101_000000"
    other.mkdir()
    set_latest(sdir, other)                                             # 使用者手動改了 align 的 latest
    fake.calls.clear()
    out = _resume(project, fake)
    assert out.code == ExitCode.OK and fake.names() == ["align", "train", "cleanup", "evaluate", "export"]
    assert fake.calls[0][1] == read_json(out.record_dir / R.PIPELINE_FILE)["results"]["sfm"]["run"]


def test_resume_when_everything_is_done(project: ProjectPaths, session: Path) -> None:
    fake = Fake()
    first = _run(project, fake, session)
    done, todo = completed_steps(project, SCENE, read_json(first.record_dir / R.PIPELINE_FILE))
    assert list(done) == list(PIPELINE_ORDER) and todo == []
    fake.calls.clear()
    out = _resume(project, fake)
    assert out.code == ExitCode.OK and fake.calls == [] and out.plan.steps == []
    assert len(read_json(first.record_dir / R.PIPELINE_FILE)["attempts"]) == 2


def test_resume_without_record(project: ProjectPaths) -> None:
    with pytest.raises(InputError, match="沒有流程紀錄"):
        _resume(project, Fake())


def test_partial_range_reads_latest_before_from(project: ProjectPaths, session: Path) -> None:
    fake = Fake()
    _run(project, fake, session, to_step="align")
    assert fake.names() == ["ingest", "preprocess", "sfm", "align"]
    align = _latest_name(project, "align")
    fake.calls.clear()
    out = _run(project, fake, None, from_step="train", to_step="cleanup")
    assert out.code == ExitCode.OK and fake.names() == ["train", "cleanup"]
    assert fake.calls[0][1:] == (None, align)                           # 範圍外的上游：讀 latest
    assert out.plan.inputs["train"] == f"align：latest = {align}"
    assert len(R.list_pipelines(project, SCENE)) == 2


def test_config_change_warns_on_resume(project: ProjectPaths, session: Path) -> None:
    fake = Fake({"sfm": ["fail_required"]})
    first = _run(project, fake, session)
    p = project.config_dir / "scenes" / f"{SCENE}.yaml"
    text = p.read_text(encoding="utf-8")
    assert "description:" in text
    p.write_text(text.replace("description:", "description: 改過 ", 1), encoding="utf-8")
    assert _resume(project, fake).code == ExitCode.OK
    warns = [e["message"] for e in _events(first.record_dir) if e["type"] == "warning"]
    assert any("設定雜湊不同" in w for w in warns)
    att = read_json(first.record_dir / R.PIPELINE_FILE)["attempts"]
    assert att[0]["config_hash"] != att[1]["config_hash"]


# ---------------------------------------------------------------- 多個 --source（M6d）
@pytest.fixture
def session2(tmp_path: Path) -> Path:
    d = tmp_path / "session2"
    d.mkdir()
    (d / "session.json").write_text("{}", encoding="utf-8")
    return d


def test_multi_source_ingests_each_then_preprocess_merges(project: ProjectPaths, session: Path,
                                                          session2: Path) -> None:
    fake = Fake()
    req = _req(session, extra_sources=(str(session2),), to_step="sfm")
    out = run_pipeline(project, req, registry=fake.registry, check_tools=False, dry_run=True)
    assert out.plan.inputs["preprocess"] == "ingest：本次產生的 2 個 run（合併多段錄影）"
    assert str(session.resolve()) in out.plan.inputs["ingest"] and str(session2.resolve()) in out.plan.inputs["ingest"]

    out = run_pipeline(project, req, registry=fake.registry, check_tools=False)
    assert out.code == ExitCode.OK and fake.names() == ["ingest", "ingest", "preprocess", "sfm"]
    data = read_json(out.record_dir / R.PIPELINE_FILE)
    assert data["request"]["source"] == str(session.resolve())
    assert data["request"]["sources"] == [str(session.resolve()), str(session2.resolve())]
    runs = data["results"]["ingest"]["run"].split(",")
    assert len(runs) == 2 and _latest_name(project, "ingest") == runs[1]
    sdir = step_dir(project.runs_dir, "ingest", SCENE)
    assert [read_json(sdir / r / "stats.json")["source"] for r in runs] == [str(session.resolve()),
                                                                           str(session2.resolve())]
    assert fake.calls[2][1:] == (",".join(runs), ",".join(runs))          # preprocess 讀兩個 ingest run
    assert fake.calls[3][1] == data["results"]["preprocess"]["run"]
    assert PipelineRequest.from_record(SCENE, data["request"]) == replace(req, source=str(session.resolve()),
                                                                          extra_sources=(str(session2.resolve()),))
    done, todo = completed_steps(project, SCENE, data)
    assert list(done) == ["ingest", "preprocess", "sfm"] and todo == []
    set_latest(sdir, sdir / runs[0])                                     # 最後一個不是 latest → ingest 要重跑
    assert completed_steps(project, SCENE, data)[1][0] == "ingest"
    # 只有一個 --source 時紀錄沒有 sources（同 M6d 之前）
    assert "sources" not in _req(session).to_record()


def test_multi_source_second_ingest_fails_then_resume(project: ProjectPaths, session: Path, session2: Path) -> None:
    fake = Fake({"ingest": ["pass", "fail_required"]})
    out = run_pipeline(project, _req(session, extra_sources=(str(session2),), to_step="preprocess"),
                       registry=fake.registry, check_tools=False)
    assert (out.code, out.state) == (ExitCode.CHECK_FAILED, "failed") and fake.names() == ["ingest", "ingest"]
    ing = read_json(out.record_dir / R.PIPELINE_FILE)["results"]["ingest"]
    assert ing["status"] == "failed" and len(ing["run"].split(",")) == 2 and ing["failed_checks"] == ["必要測試"]
    fake.calls.clear()
    out = _resume(project, fake)                                         # 兩個來源都重新 ingest
    assert out.code == ExitCode.OK and fake.names() == ["ingest", "ingest", "preprocess"]


def test_multi_source_plan_problems(project: ProjectPaths, session: Path, session2: Path) -> None:
    fake = Fake()
    out = _run(project, fake, session, extra_sources=(str(session),))
    assert any("重複" in p for p in out.plan.problems)
    out = _run(project, fake, session, extra_sources=(str(session2),), from_step="preprocess")
    assert any("--input-run" in p for p in out.plan.problems) and fake.calls == []


def test_cli_multi_input_run_only_for_preprocess(project: ProjectPaths, capsys: pytest.CaptureFixture[str]) -> None:
    g = ["--root", str(project.root), "--workspace", str(project.workspace)]
    assert main([*g, "run", "align", "--scene", SCENE, "--input-run", "a", "--input-run", "b"]) == 1
    assert "只有 preprocess" in capsys.readouterr().err
    assert main([*g, "run", "preprocess", "--scene", SCENE, "--input-run", "a,b"]) == 1
    assert "逗號" in capsys.readouterr().err


# ---------------------------------------------------------------- 鎖
def test_lock_blocks_second_pipeline_and_stale_lock_is_removed(project: ProjectPaths, session: Path) -> None:
    lock, stale = R.PipelineLock.acquire(project, SCENE)
    assert stale is None and R.active_lock(project, SCENE) is not None
    with pytest.raises(RunStateError, match="已有流程在執行"):
        _run(project, Fake(), session)
    lock.release()
    assert R.active_lock(project, SCENE) is None

    path = R.scene_dir(project, SCENE) / R.LOCK_FILE
    path.write_text(json.dumps({"pid": _dead_pid(), "hostname": socket.gethostname(), "started": "x"}), "utf-8")
    assert R.active_lock(project, SCENE) is None
    out = _run(project, Fake(), session)
    assert out.code == ExitCode.OK and not path.exists()
    assert any("過期的流程鎖" in e["message"] for e in _events(out.record_dir) if e["type"] == "warning")

    path.write_text(json.dumps({"pid": 1, "hostname": "other-host", "started": "x"}), "utf-8")
    with pytest.raises(RunStateError, match="其他主機"):
        R.PipelineLock.acquire(project, SCENE)
    path.write_text("損壞", "utf-8")
    lock, stale = R.PipelineLock.acquire(project, SCENE)
    assert stale == {}
    lock.release()


def test_stale_running_record_reads_as_interrupted(project: ProjectPaths, session: Path) -> None:
    fake = Fake()
    out = _run(project, fake, session, to_step="preprocess")
    p = out.record_dir / R.PIPELINE_FILE
    data = read_json(p)
    data.update(state="running", pid=_dead_pid(), hostname=socket.gethostname())
    write_json_atomic(p, data)
    assert R.read_pipeline(out.record_dir)["state"] == "interrupted"
    assert R.pipeline_status(project, SCENE)["pipeline"]["state"] == "interrupted"


# ---------------------------------------------------------------- 採用與 interrupted 的 run
def test_adopt_rules(project: ProjectPaths, session: Path, fake_output: Path) -> None:
    fake = Fake({"align": ["fail_required"]})
    _run(project, fake, session, to_step="align")
    sdir = step_dir(project.runs_dir, "align", SCENE)
    failed = sorted(d.name for d in sdir.iterdir() if d.is_dir())[-1]
    assert adopt_run(project, SCENE, "align", failed).changed
    again = adopt_run(project, SCENE, "align", failed)
    assert not again.changed and again.previous_latest == failed

    run = sdir / "run_20200101_000000"
    run.mkdir()
    write_json_atomic(run / "manifest.json", {"status": "running", "pid": _dead_pid(),
                                              "environment": {"hostname": socket.gethostname()}})
    assert run_status(run)[0] == "interrupted"
    with pytest.raises(RunStateError, match="interrupted"):
        adopt_run(project, SCENE, "align", run.name)
    write_json_atomic(run / "manifest.json", {"status": "dry_run"})
    with pytest.raises(RunStateError, match="dry_run"):
        adopt_run(project, SCENE, "align", run.name)
    with pytest.raises(InputError):
        adopt_run(project, SCENE, "align", "latest")

    # 匯入的 run：只改 latest.txt，紀錄在 imports.json
    import_runs(project, fake_output, SCENE, steps=["train"])
    res = adopt_run(project, SCENE, "train", "run_20261212_080000")
    assert res.imported and res.status == "failed"
    rec = read_json(project.imports_file)
    assert rec["adoptions"][0]["run"] == "run_20261212_080000" and rec["imports"]
    recs = {r.run: r for r in list_runs(project, SCENE, "train")}
    assert recs["run_20261212_080000"].adopted and recs["run_20261212_080000"].is_latest
    assert not recs["run_20261212_092212"].adopted


def test_cli_runs_adopt(project: ProjectPaths, session: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fake = Fake({"ingest": ["fail_required"]})
    _run(project, fake, session, to_step="ingest")
    run = sorted(step_dir(project.runs_dir, "ingest", SCENE).iterdir())[-1].name
    g = ["--root", str(project.root), "--workspace", str(project.workspace)]
    assert main([*g, "runs", "adopt", "--scene", SCENE, "--step", "ingest", run]) == 0
    assert "使用者採用" in capsys.readouterr().out
    assert main([*g, "runs", "list", "--scene", SCENE]) == 0
    assert "採用" in capsys.readouterr().out
    assert main([*g, "runs", "adopt", "--scene", SCENE, "--step", "ingest", "run_19990101_000000"]) == 1


# ---------------------------------------------------------------- catalog
def test_catalog(project: ProjectPaths, session: Path, fake_output: Path) -> None:
    fake = Fake({"train": ["fail_required"]})
    out = _run(project, fake, session)
    train_run = read_json(out.record_dir / R.PIPELINE_FILE)["results"]["train"]["run"]
    adopt_run(project, SCENE, "train", train_run)
    _resume(project, fake)
    import_runs(project, fake_output, SCENE, steps=["train"])
    ghost = project.runs_dir / "10_train" / "ghost" / "run_20200101_000000"
    ghost.mkdir(parents=True)
    assets = project.root / "web" / "assets"
    assets.mkdir(parents=True)
    (assets / f"{SCENE}.splat").write_bytes(b"\0" * 64)
    (assets / f"{SCENE}.json").write_text(json.dumps({"export_run": "run_x", "created": "t"}), encoding="utf-8")

    cat = build_catalog(project)
    json.dumps(to_builtin(cat), allow_nan=False)                         # 可以序列化
    assert cat["schema_version"] == 1
    scenes = {s["name"]: s for s in cat["scenes"]}
    assert set(scenes) == {SCENE, "ghost"} and not scenes["ghost"]["has_config"]
    sc = scenes[SCENE]
    assert sc["has_config"] and sc["config_error"] is None and sc["type"] == "object"
    assert sc["measured"]["object_dims_mm"] == [210, 140, 105]
    steps = {s["step"]: s for s in sc["steps"]}
    # layout 的順序（evaluate 在 cleanup 前面，同資料夾編號），沒有 run 的步驟（dense、實驗工具）不列
    assert list(steps) == ["ingest", "preprocess", "sfm", "align", "train", "evaluate", "cleanup", "export"]
    tr = steps["train"]
    assert tr["latest"] == train_run and tr["title"] == "3DGS 訓練"
    runs = {r["run"]: r for r in tr["runs"]}
    mine = runs[train_run]
    assert mine["status"] == "failed" and mine["adopted"] and mine["is_latest"] and not mine["imported"]
    assert mine["failed_checks"] == ["必要測試"] and mine["error"] is None
    assert mine["metrics"] == {"preset": "bilagrid_aa", "psnr": 22.5, "num_gaussians": 1000}
    assert mine["outputs"] == [{"path": f"runs/10_train/{SCENE}/{train_run}/point_cloud.ply", "kind": "gaussians",
                                "bytes": 10}]
    assert runs["run_20261212_092212"]["imported"]
    assert runs["run_20261212_092212"]["path"] == f"runs/10_train/{SCENE}/run_20261212_092212"
    ev = steps["evaluate"]["runs"][-1]
    assert ev["metrics"] == {"object.length_mm": 213.2, "object.width_mm": 141.4}
    ex = steps["export"]["runs"][-1]
    assert ex["outputs"][0]["kind"] == "web" and ex["outputs"][0]["path"].endswith(f"{SCENE}.splat")
    assert sc["web_model"] == {"splat": f"web/assets/{SCENE}.splat", "splat_bytes": 64,
                               "config": f"web/assets/{SCENE}.json", "export_run": "run_x", "created": "t"}
    assert [p["state"] for p in sc["pipelines"]] == ["passed"]
    assert build_catalog(project, SCENE)["scenes"][0]["name"] == SCENE

    text = "\n".join(catalog_lines(cat))
    assert f"網頁模型：web/assets/{SCENE}.splat" in text and "採用" in text and "（沒有設定檔）" in text


def test_catalog_config_error_and_get_path(project: ProjectPaths) -> None:
    assert get_path({"a": {"b": 1}}, "a.b") == 1 and get_path({"a": 1}, "a.b") is None
    p = project.config_dir / "scenes" / f"{SCENE}.yaml"
    p.write_text(p.read_text(encoding="utf-8") + "\nunknown_key: 1\n", encoding="utf-8")
    sc = build_catalog(project, SCENE)["scenes"][0]
    assert sc["config_error"] and "unknown_key" in sc["config_error"]
    assert sc["type"] == "object" and sc["steps"] == [] and sc["web_model"] is None


def test_cli_catalog_output(project: ProjectPaths, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    g = ["--root", str(project.root), "--workspace", str(project.workspace)]
    target = tmp_path / "out" / "catalog.json"
    assert main([*g, "catalog", "--output", str(target)]) == 0
    assert read_json(target)["scenes"][0]["name"] == SCENE
    assert "已寫入" in capsys.readouterr().out
    assert main([*g, "catalog", "--scene", SCENE, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["scenes"][0]["name"] == SCENE


# ---------------------------------------------------------------- 其他
def test_release_cuda_cache_without_torch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    assert release_cuda_cache() is False


def test_cli_run_warns_when_pipeline_holds_lock(project: ProjectPaths, capsys: pytest.CaptureFixture[str]) -> None:
    lock, _ = R.PipelineLock.acquire(project, SCENE)
    try:
        g = ["--root", str(project.root), "--workspace", str(project.workspace)]
        assert main([*g, "run", "preprocess", "--scene", SCENE]) == 1     # 沒有上游：錯誤，但先印警告
        assert "有流程正在執行" in capsys.readouterr().err
    finally:
        lock.release()


# ---------------------------------------------------------------- 真的步驟（CLI）：ingest → preprocess
def test_cli_pipeline_with_real_steps(project: ProjectPaths, tmp_path: Path,
                                      capsys: pytest.CaptureFixture[str]) -> None:
    write_yaml(project.root / "configs" / "rig.yaml", RIG2)
    src = _make_session(tmp_path)
    g = ["--root", str(project.root), "--workspace", str(project.workspace)]

    def cmd(*a: str) -> list[str]:
        return [*g, "pipeline", "run", "--scene", SCENE, *a]

    assert main(cmd("--to", "preprocess", "--dry-run")) == 1                 # 缺 --source
    assert "開始前檢查未通過" in capsys.readouterr().out and not project.workspace.exists()
    assert main(cmd("--to", "preprocess", "--source", str(src), "--dry-run", *FAST)) == 0
    assert "dry-run" in capsys.readouterr().out and not project.workspace.exists()

    assert main(cmd("--to", "preprocess", "--source", str(src), *FAST)) == 0
    pre = _latest_name(project, "preprocess")
    st = read_json(step_dir(project.runs_dir, "preprocess", SCENE) / str(pre) / "stats.json")
    assert st["n_kept"] == 8 and st["input_run"] == _latest_name(project, "ingest")
    capsys.readouterr()

    assert main([*g, "pipeline", "status", "--scene", SCENE]) == 0
    out = capsys.readouterr().out
    assert "passed" in out and str(pre) in out
    assert main([*g, "pipeline", "status", "--scene", SCENE, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["pipeline"]["state"] == "passed"

    assert main(cmd("--resume")) == 0                                       # 全部完成：不建立新的 run
    assert len(list(step_dir(project.runs_dir, "preprocess", SCENE).glob("run_*"))) == 1
    assert main(cmd("--resume", "--from", "sfm")) == 1
    assert "--from" in capsys.readouterr().err

    assert main([*g, "catalog", "--scene", SCENE]) == 0
    text = capsys.readouterr().out
    assert "preprocess" in text and "n_kept=8" in text
