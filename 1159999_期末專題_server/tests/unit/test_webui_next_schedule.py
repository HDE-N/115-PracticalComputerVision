"""新網站的建立重建、排程、版本（M10c-1，PLAN.md 第 5.27 節 I）。

- 計劃：可以改的參數、從哪一步開始、沿用哪些 run、預估時間。
- 執行：用假的步驟（test_pipeline.Fake）經過真的 execute_step，檢查不更新 latest、指定輸入、停止的規則、接著跑。
- 排程：假的啟動函式與假的時鐘，檢查順序、暫停、開始時間、等待空閒、取消；另有一個用真的包裝程式執行的測試。
- 版本：列出、採用；路由的防護。
全部只寫入 tmp_path，不碰本專案的 workspace/。

程式來源：
  ① pytest；Flask test_client；Python 標準函式庫 json、os、time
  ② 本專題既有測試：test_pipeline.py 的 Fake（假的步驟註冊表）
  ③ 自行撰寫（M10c-1，2026-12-22）
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from test_pipeline import Fake

from conftest import REAL_CONFIGS, SCENE
from gs3d_pipeline.pipeline.record import PipelineLock
from gs3d_pipeline.runtime.errors import RunStateError
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import read_latest
from gs3d_pipeline.steps import export as EX
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui import param_help as PH
from gs3d_pipeline.webui import preview as PV
from gs3d_pipeline.webui import rebuild as RB
from gs3d_pipeline.webui import schedule as SD
from gs3d_pipeline.webui import versions as VS
from gs3d_pipeline.webui.readers import NotFound
from gs3d_pipeline.webui.rebuild_run import VERSION_FILE, Rebuild

A, B = "run_20261216_100000", "run_20261217_100000"
SIZE, SCALER = "params.export.max_size_mb", "params.train.max_steps_scaler"
UPSTREAM = {"preprocess": "ingest", "sfm": "preprocess", "align": "sfm", "train": "align", "cleanup": "train",
            "evaluate": "cleanup", "export": "cleanup"}
S1, S2 = "20261216_090000", "20261216_093000"


def _json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def make_run(project: ProjectPaths, step: str, run: str = A, *, latest: bool = True, seconds: float = 60.0,
             upstream: str | None = None, **stats: Any) -> Path:
    rd = step_dir(project.runs_dir, step, SCENE) / run
    up = {UPSTREAM[step]: {"run": upstream or run}} if step in UPSTREAM else {}
    _json(rd / "manifest.json", {"status": "passed", "exit_code": 0, "created": f"2026-12-{run[10:12]}T10:00:00",
                                 "upstream": up})
    _json(rd / "stats.json", {"scene": SCENE, **stats})
    _json(rd / "timing.json", {"total_s": seconds})
    if latest:
        (rd.parent / "latest.txt").write_text(run + "\n", encoding="utf-8")
    return rd


def make_all(project: ProjectPaths, run: str = A, **kw: Any) -> None:
    for step in PIPELINE_ORDER:
        extra = {"train": {"n_train": 100, "max_steps_effective": 30000}, "ingest": {"session": S1}}.get(step, {})
        make_run(project, step, run, **extra, **kw)


def make_session(project: ProjectPaths, name: str, mode: str = "video") -> None:
    d = project.workspace / "incoming" / SCENE / name
    _json(d / "session.json", {"scene": SCENE, "mode": mode, "created": "2026-12-16T09:00:00"})


def make_site(project: ProjectPaths, run: str, data: bytes = b"\0" * 64) -> Path:
    """匯出的 run：site/ 與 export 產生的相同。"""
    rd = make_run(project, "export", run, latest=False)
    splat = rd / f"{SCENE}.splat"
    splat.write_bytes(data)
    index = project.root / "web" / "index.html"
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text('<meta name="default-scene" content="">', encoding="utf-8")
    EX.build_site(index, rd, SCENE, splat, {"scene": SCENE, "splat": splat.name, "export_run": run, "n_gaussians": 2,
                                            "size_mb": 0.1})
    return rd


def latest_of(project: ProjectPaths, step: str) -> str | None:
    return read_latest(step_dir(project.runs_dir, step, SCENE))


@pytest.fixture(autouse=True)
def _help(project: ProjectPaths) -> None:
    shutil.copy(REAL_CONFIGS / PH.HELP_FILE, project.config_dir / PH.HELP_FILE)


def plan_of(project: ProjectPaths, changes: dict[str, Any] | None = None, **body: Any) -> dict[str, Any]:
    return RB.make_plan(project, {"scene": SCENE, "changes": changes or {}, **body})


# ================================================================ 計劃
def test_editable_params(project: ProjectPaths) -> None:
    params = {p["key"]: p for p in RB.form_view(project, SCENE)["params"]}
    assert params["params.cleanup.max_scale_m"]["value"] == 0.05              # 場景檔的覆寫，不是共用的預設值
    assert params["params.sfm.use_rig"]["value"] is False
    preset = params[RB.PRESET_KEY]
    assert preset["kind"] == "choice" and {"bilagrid_aa", "room"} <= set(preset["options"])
    for key in ("params.train.psnr_min", "params.export.site", "scene.type", "scene.crop", "scene.train_preset",
                "pipeline.colmap.bin", "pipeline.trainer.gsplat_dir", "pipeline.trainer.command",
                "params.sfm_sweep.compare_latest", "params.dense.compare_views"):
        assert key not in params, key
    assert all(p["rerun"] in PIPELINE_ORDER for p in params.values())


def test_plan_starts_at_first_affected_step(project: ProjectPaths) -> None:
    make_all(project)
    with pytest.raises(RB.RebuildError, match="還沒有任何改變"):
        plan_of(project)
    p = plan_of(project, {SIZE: 50})
    assert (p["from_step"], p["steps"], p["sets"]) == ("export", ["export"], [f"{SIZE}=50.0"])
    assert p["inputs"]["cleanup"] == p["inputs"]["evaluate"] == A
    p = plan_of(project, {SIZE: 50, SCALER: 2})
    assert p["from_step"] == "train" and p["inputs"]["align"] == A and "train" not in p["inputs"]
    p = plan_of(project, quality="quick")
    assert p["from_step"] == "train" and p["sets"] == [f"{SCALER}=1"]
    assert plan_of(project, {SCALER: 3}, quality="quick")["sets"] == [f"{SCALER}=3.0"]     # 使用者填的優先
    assert plan_of(project, {SIZE: 50}, from_step="align")["from_step"] == "align"
    with pytest.raises(RB.RebuildError, match="要從「訓練 3D 模型」開始"):
        plan_of(project, {SCALER: 2}, from_step="export")


def test_plan_goes_back_when_results_are_missing(project: ProjectPaths) -> None:
    for step in ("ingest", "preprocess", "sfm", "align"):
        make_run(project, step)
    p = plan_of(project)                                                      # 還沒訓練過：不用改任何東西
    assert p["from_step"] == "train" and p["reasons"][0]["text"] == "這一步還沒有完成過"
    for step in ("train", "cleanup", "export"):
        make_run(project, step)
    assert plan_of(project, {SIZE: 50})["from_step"] == "evaluate"            # 匯出要用同一次重建的量測


@pytest.mark.parametrize(("body", "message"), [
    ({"changes": {"params.train.psnr_min": 1}}, "不能從網頁修改"),
    ({"changes": {"pipeline.colmap.bin": "/bin/sh"}}, "不能從網頁修改"),
    ({"changes": {SIZE: "大"}}, "要是數字"),
    ({"changes": {SIZE: None}}, "不能空白"),
    ({"changes": {SIZE: -5}}, "不合法"),
    ({"changes": {"params.sfm.use_rig": 1}}, "要是開或關"),
    ({"changes": {RB.PRESET_KEY: "nope"}}, "沒有這個選項"),
    ({"changes": []}, "還沒有任何改變"),
    ({"changes": [1]}, "對照表"),
    ({"quality": "best"}, "沒有這種品質"),
    ({"from_step": "nope"}, "沒有這個步驟"),
    ({"sessions": ["nope"]}, "沒有這份錄影"),
    ({"scene": "nope"}, "沒有場景設定檔"),
])
def test_plan_rejects(project: ProjectPaths, body: dict[str, Any], message: str) -> None:
    make_all(project)
    with pytest.raises(JB.JobError, match=message):
        RB.make_plan(project, {"scene": SCENE, **body})


def test_plan_sessions(project: ProjectPaths) -> None:
    make_all(project)
    make_session(project, S1)
    make_session(project, S2)
    form = RB.form_view(project, SCENE)["sessions"]
    assert [(s["session"], s["used"], s["run"]) for s in form] == [(S1, True, A), (S2, False, None)]
    p = plan_of(project, sessions=[S2, S1])                                   # S2 還沒匯入：只匯入 S2
    assert p["from_step"] == "ingest"
    assert p["ingest"] == [{"session": S1, "run": A}, {"session": S2, "run": None}]
    make_run(project, "ingest", B, latest=False, session=S2)
    p = plan_of(project, sessions=[S2, S1])
    assert p["from_step"] == "preprocess" and p["inputs"]["ingest"] == f"{A},{B}"
    with pytest.raises(RB.RebuildError, match="至少選一份"):
        plan_of(project, sessions=[])
    make_session(project, S2, mode="photo")
    with pytest.raises(RB.RebuildError, match="只有錄影可以合併"):
        plan_of(project, sessions=[S1, S2])


RIG_TIME = "2026-01-01T00:00:00"                    # conftest.py 的 RIG


def test_each_dataset_uses_its_own_calibration(project: ProjectPaths) -> None:
    make_all(project)
    for name, state in ((S1, f"已標定（{RIG_TIME}）"), (S2, "已標定，對焦一致（2026-02-02T10:00:00.5）")):
        make_session(project, name)
        path = project.workspace / "incoming" / SCENE / name / "session.json"
        _json(path, {**json.loads(path.read_text(encoding="utf-8")), "rig_state": state})
    form = RB.form_view(project, SCENE)
    assert form["calibration"]["calibrated"] == RIG_TIME and form["calibration"]["file"].endswith("rig.yaml")
    assert [(s["calibrated"], s["calibration_ok"]) for s in form["sessions"]] == [
        (RIG_TIME, True), ("2026-02-02T10:00:00.5", False)]
    with pytest.raises(RB.RebuildError, match=r"2026-02-02T10:00:00\.5 的標定拍的"):
        plan_of(project, sessions=[S1, S2])
    assert plan_of(project, sessions=[S1], from_step="sfm")["warnings"] == []
    make_session(project, S1)                                                 # 沒有 rig_state 的錄影：可以用，但提醒
    p = plan_of(project, from_step="sfm")
    assert "沒有記錄拍攝當時的標定" in p["warnings"][0]
    assert plan_of(project, {SIZE: 50})["warnings"] == []                     # 只重跑匯出：和標定無關


def test_results_from_another_calibration_are_not_mixed(project: ProjectPaths) -> None:
    make_all(project)
    sha = RB.form_view(project, SCENE)["calibration"]["sha256"]

    def used(step: str, value: str) -> None:
        path = step_dir(project.runs_dir, step, SCENE) / A / "manifest.json"
        _json(path, {**json.loads(path.read_text(encoding="utf-8")), "config": {"sources": {"rig": {"sha256": value}}}})

    for step in ("sfm", "align"):
        used(step, sha)
    assert plan_of(project, {SIZE: 50})["from_step"] == "export"
    used("sfm", "0" * 64)
    p = plan_of(project, {SIZE: 50})
    assert p["from_step"] == "sfm" and "標定檔換過" in p["reasons"][0]["text"]


def test_rig_changed_while_waiting(project: ProjectPaths) -> None:
    make_all(project)
    d = start_job(project, plan_of(project, {SIZE: 50}))
    with open(project.config_dir / "rig.yaml", "a", encoding="utf-8") as f:
        f.write("# 重新標定\n")
    fake = Fake()
    code, v = run_job(project, d, fake)
    assert code == 1 and "標定檔在加入排程之後換過" in v["message"] and fake.names() == []


def test_estimate(project: ProjectPaths) -> None:
    make_all(project, seconds=100.0)
    assert RB.estimate(project, plan_of(project, {SIZE: 50})) == {"seconds": 100.0, "unknown": [], "rough": False}
    p = plan_of(project, {"pipeline.trainer.max_steps": 60000, "params.train.steps_per_image": 0})
    assert RB.estimate(project, p)["seconds"] == pytest.approx(200 + 300)     # 訓練步數 2 倍，其他三步不變
    (step_dir(project.runs_dir, "cleanup", SCENE) / A / "timing.json").unlink()
    assert RB.estimate(project, p)["unknown"] == ["清除雜點"]
    assert RB.estimate(project, plan_of(project, from_step="preprocess"))["rough"]


def test_small_numbers_stay_numbers() -> None:
    import yaml
    assert yaml.safe_load(RB._yaml_value(1e-05)) == 1e-05
    assert yaml.safe_load(RB._yaml_value(None)) is None and yaml.safe_load(RB._yaml_value(True)) is True


# ================================================================ 執行
def start_job(project: ProjectPaths, plan: dict[str, Any]) -> Path:
    return project.workspace / "schedule" / SD.Scheduler(project).add(plan)["job"]


def run_job(project: ProjectPaths, d: Path, fake: Fake) -> tuple[int, dict[str, Any]]:
    code = Rebuild(project, d, registry=fake.registry, check_tools=False).run()
    return code, json.loads((d / VERSION_FILE).read_text(encoding="utf-8"))


def test_rebuild_keeps_current_version(project: ProjectPaths) -> None:
    make_all(project)
    d, fake = start_job(project, plan_of(project, quality="quick")), Fake({"train": ["fail"]})
    code, v = run_job(project, d, fake)
    assert code == 0 and v["state"] == "passed_with_warnings"
    assert [r["status"] for r in v["results"].values()] == ["warned", "passed", "passed", "passed"]
    assert fake.names() == ["train", "cleanup", "evaluate", "export"]
    assert fake.calls[0][2] == A and fake.calls[1][2] == v["runs"]["train"] != A
    assert all(latest_of(project, s) == A for s in PIPELINE_ORDER)            # 目前的版本不變
    import yaml
    used = yaml.safe_load((step_dir(project.runs_dir, "export", SCENE) / v["runs"]["export"]
                           / "config_used.yaml").read_text(encoding="utf-8"))
    assert used["config"]["params"]["export"]["evaluate_run"] == v["runs"]["evaluate"]
    PipelineLock.acquire(project, SCENE)[0].release()                         # 鎖已經放開


def test_rebuild_merges_sessions(project: ProjectPaths) -> None:
    make_all(project)
    make_session(project, S1)
    make_session(project, S2)
    d, fake = start_job(project, plan_of(project, sessions=[S1, S2])), Fake()
    code, v = run_job(project, d, fake)
    assert code == 0 and fake.names() == list(PIPELINE_ORDER)                 # 匯入只有 S2 一次
    first, second = v["runs"]["ingest"].split(",")
    assert first == A != second and fake.calls[1][2] == f"{A},{second}"


@pytest.mark.parametrize(("act", "code", "state"), [
    ("fail_required", 2, "failed"), ("error", 1, "error"), ("crash", 1, "error"), ("interrupt", 130, "interrupted")])
def test_rebuild_stops_and_retry_continues(project: ProjectPaths, act: str, code: int, state: str) -> None:
    make_all(project)
    d = start_job(project, plan_of(project, quality="quick"))
    got, v = run_job(project, d, Fake({"cleanup": [act]}))
    assert (got, v["state"], v["results"]["cleanup"]["status"]) == (code, state, state)
    assert "evaluate" not in v["results"] and all(latest_of(project, s) == A for s in PIPELINE_ORDER)
    _json(d / "result.json", {"exit_code": code, "finished": "2026-12-22T10:00:00", "seconds": 5})
    again = SD.Scheduler(project).retry(d.name)["plan"]
    assert again["steps"] == ["cleanup", "evaluate", "export"] and again["from_step"] == "cleanup"
    assert again["inputs"]["train"] == v["runs"]["train"] and again["sets"] == [f"{SCALER}=1"]


def test_rebuild_waits_for_scene_lock(project: ProjectPaths) -> None:
    make_all(project)
    d = start_job(project, plan_of(project, {SIZE: 50}))
    lock, _ = PipelineLock.acquire(project, SCENE)
    try:
        code, v = run_job(project, d, Fake())
        assert code == 1 and "已有流程在執行" in v["message"]
    finally:
        lock.release()


# ================================================================ 排程
class Desk:
    """排程 + 假的時鐘、假的啟動（只記下工作名稱）。"""

    def __init__(self, project: ProjectPaths) -> None:
        make_all(project)
        self.project, self.t, self.reason = project, 1_800_000_000.0, None
        self.started: list[str] = []
        self.s = SD.Scheduler(project, busy=lambda p: self.reason, launcher=self._launch, clock=lambda: self.t,
                              alive=lambda pid, d: pid == 1)

    def _launch(self, d: Path) -> Any:
        self.started.append(d.name)
        _json(d / JB.STARTED_FILE, {"pid": 1, "started": "2026-12-22T10:00:00"})

        class Proc:
            @staticmethod
            def poll() -> None:
                return None
        return Proc()

    def add(self, name: str, **kw: Any) -> str:
        return str(self.s.add(plan_of(self.project, {SIZE: 50}, name=name), **kw)["job"])

    def finish(self, job: str, code: int = 0, state: str = "passed") -> None:
        d = self.s.base / job
        _json(d / VERSION_FILE, {"state": state, "runs": {}, "results": {}, "message": ""})
        _json(d / "result.json", {"exit_code": code, "finished": "2026-12-22T10:10:00", "seconds": 600})

    def settle(self) -> None:
        self.s.tick()
        self.t += SD.SETTLE_S
        self.s.tick()

    def queued(self) -> list[str]:
        return [j["name"] for j in self.s.view()["queued"]]


@pytest.fixture
def desk(project: ProjectPaths) -> Desk:
    return Desk(project)


def test_queue_order_and_one_at_a_time(desk: Desk) -> None:
    a, b, c = desk.add("甲"), desk.add("乙"), desk.add("丙")                   # 同一秒加入：名稱不重複
    assert len({a, b, c}) == 3 and desk.queued() == ["甲", "乙", "丙"]
    desk.s.move(c, up=True)
    desk.s.move(a, up=True)                                                   # 已經在最前面：不變
    assert desk.queued() == ["甲", "丙", "乙"]
    desk.s.tick()
    assert desk.started == [] and "即將開始" in str(desk.s.waiting)            # 要先持續空閒一段時間
    desk.settle()
    assert desk.started == [a]
    desk.settle()
    assert desk.started == [a] and desk.s.waiting == "等待「甲」完成"
    with pytest.raises(RB.RebuildError, match="不能調整順序"):
        desk.s.move(a, up=False)
    desk.finish(a)
    desk.settle()
    assert desk.started == [a, c]
    assert [h["state_text"] for h in desk.s.view()["history"]] == ["完成"]


def test_queue_waits_until_idle(desk: Desk) -> None:
    a = desk.add("甲")
    desk.reason = "等待別的工作"
    desk.settle()
    assert desk.started == [] and desk.s.waiting == "等待別的工作"
    desk.reason = None
    desk.s.tick()
    desk.reason = "兩步之間的空檔結束，又忙了"
    desk.t += SD.SETTLE_S
    desk.s.tick()
    desk.reason = None
    desk.s.tick()
    assert desk.started == []                                                 # 空檔不算空閒，重新計時
    desk.t += SD.SETTLE_S
    desk.s.tick()
    assert desk.started == [a]


def test_queue_pause_and_start_time(desk: Desk) -> None:
    desk.add("晚上", not_before=desk.t + 3600)
    desk.settle()
    assert desk.started == [] and "開始時間" in str(desk.s.waiting)
    b = desk.add("現在")
    desk.s.set_paused(True)
    desk.settle()
    assert desk.started == [] and desk.s.view()["paused"]
    desk.s.set_paused(False)
    desk.settle()
    assert desk.started == [b]                                                # 時間沒到的不擋後面的
    desk.finish(b)
    desk.t += 3600
    desk.settle()
    assert len(desk.started) == 2


def test_cancel_and_stop(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []
    monkeypatch.setattr(JB, "_signal_group", lambda pid, sig: sent.append((pid, sig)))
    a, b = desk.add("甲"), desk.add("乙")
    desk.s.stop_job(b)
    assert desk.queued() == ["甲"] and desk.s.view()["history"][0]["state_text"] == "已取消"
    desk.settle()
    desk.s.stop_job(a)
    desk.s.stop_job(a)                                                        # 重複按只送一次
    assert sent == [(1, signal.SIGINT)] and desk.s.view()["running"][0]["stopping"]
    desk.t += JB.STOP_GRACE_S
    desk.s.tick()
    desk.s.tick()
    assert sent[1:] == [(1, signal.SIGTERM)]
    desk.finish(a, 143, "running")                                            # 被強制結束，來不及寫結果
    assert [h["state"] for h in desk.s.view()["history"]] == ["cancelled", "interrupted"]        # 依加入的時間
    assert desk.s.retry(b)["plan"]["name"] == "乙"
    desk.finish(desk.s.jobs()[-1]["job"])
    with pytest.raises(RB.RebuildError, match="沒有完成的工作"):
        desk.s.retry(desk.s.jobs()[-1]["job"])
    with pytest.raises(RB.RebuildError, match="沒有這個工作"):
        desk.s.stop_job("../x")


def test_only_one_leader(project: ProjectPaths) -> None:
    a, b = SD.Scheduler(project), SD.Scheduler(project)
    assert a.lead() and not b.lead()
    a.close()
    assert b.lead()
    b.close()


def test_real_wrapper(project: ProjectPaths) -> None:
    """真的包裝程式：執行、輸出、結束碼。"""
    make_all(project)
    s = SD.Scheduler(project, busy=lambda p: None,
                     command_for=lambda p, d: [sys.executable, "-c", "print('hi'); exit(1)"])
    d = s.base / str(s.add(plan_of(project, {SIZE: 50}))["job"])
    s.tick()
    s._idle_since = 0.0
    s.tick()
    t0 = time.monotonic()
    while s.read(d)["state"] in ("queued", "running") and time.monotonic() - t0 < 30:
        time.sleep(0.05)
    job = s.read(d)
    assert (job["state"], job["exit_code"]) == ("error", 1)
    assert (d / "output.log").read_text(encoding="utf-8").strip() == "hi"


def _proc(root: Path, pid: int, *argv: str) -> None:
    (root / str(pid)).mkdir(parents=True)
    (root / str(pid) / "cmdline").write_bytes("\0".join(argv).encode() + b"\0")


def test_busy_reason(project: ProjectPaths, tmp_path: Path) -> None:
    proc = tmp_path / "proc"
    _proc(proc, 10, "python3.12", "/env/bin/gs3d", "runs", "adopt", "--scene", "x")
    _proc(proc, 11, "python3.12", "/env/bin/gs3d", "serve")
    _proc(proc, 12, "tmux", "new", "-s", "x", "gs3d pipeline run --scene x")
    _proc(proc, 13, "python3.12", "-m", "gs3d_pipeline.webui.rebuild_run", "--root", "run")
    assert SD.busy_reason(project, proc) is None
    _proc(proc, 14, "python3.12", "/env/bin/gs3d", "pipeline", "run", "--scene", "x")
    assert "終端機" in str(SD.busy_reason(project, proc))
    shutil.rmtree(proc / "14")
    _json(step_dir(project.runs_dir, "train", SCENE) / B / "manifest.json",
          {"status": "running", "pid": os.getpid(), "environment": {"hostname": os.uname().nodename}})
    assert "train" in str(SD.busy_reason(project, proc))


# ================================================================ 版本
def test_versions(project: ProjectPaths) -> None:
    assets = project.root / "web" / "assets"
    make_all(project, A)
    make_site(project, A)
    make_all(project, B, latest=False)
    make_site(project, B, b"\1" * 96)
    make_run(project, "export", "run_20261218_100000", latest=False)          # 沒有 site/：不是版本
    _json(assets / f"{SCENE}.json", {"export_run": A})
    got = VS.list_versions(project, assets, SCENE)
    assert [(v["run"], v["current"], v["steps"]) for v in got] == [(B, False, 30000), (A, True, 30000)]

    out = VS.adopt_version(project, assets, SCENE, B)
    assert out["adopted"] == dict.fromkeys(PIPELINE_ORDER, B)
    assert all(latest_of(project, s) == B for s in PIPELINE_ORDER)
    assert (assets / f"{SCENE}.splat").read_bytes() == b"\1" * 96
    assert VS.current_export(assets, SCENE) == B
    VS.adopt_version(project, assets, SCENE, A)                               # 可以換回去
    assert latest_of(project, "train") == A and VS.current_export(assets, SCENE) == A
    with pytest.raises(NotFound):
        VS.export_dir(project, SCENE, "../x")


def test_adopt_changes_nothing_on_error(project: ProjectPaths) -> None:
    assets = project.root / "web" / "assets"
    make_all(project, A)
    make_all(project, B, latest=False)
    make_site(project, B)
    shutil.rmtree(step_dir(project.runs_dir, "align", SCENE) / B)
    with pytest.raises(RB.RebuildError, match="align"):
        VS.adopt_version(project, assets, SCENE, B)
    make_run(project, "align", B, latest=False)
    lock, _ = PipelineLock.acquire(project, SCENE)
    try:
        with pytest.raises(RunStateError):
            VS.adopt_version(project, assets, SCENE, B)
    finally:
        lock.release()
    assert all(latest_of(project, s) == A for s in PIPELINE_ORDER) and not (assets / f"{SCENE}.json").exists()


# ================================================================ 路由
HEADERS = {"X-Gs3d": "1"}


@pytest.fixture
def client(project: ProjectPaths) -> Any:
    make_all(project)
    make_site(project, A)
    s = SD.Scheduler(project, busy=lambda p: None)
    return PV.create_preview_app(project, viewer_dir=REAL_CONFIGS.parent / "web_next", scheduler=s).test_client()


def test_routes(client: Any) -> None:
    assert client.get("/api/next/rebuild").get_json()["enabled"] is True
    assert client.get(f"/api/next/rebuild/{SCENE}").get_json()["scene"] == SCENE
    assert client.get("/api/next/rebuild/nope").status_code == 404
    body = {"scene": SCENE, "changes": {SIZE: 50}, "name": "小一點"}
    plan = client.post("/api/next/plan", json=body, headers=HEADERS).get_json()
    assert plan["step_titles"] == ["匯出網頁模型"] and plan["estimate"]["seconds"] == 60.0
    bad = client.post("/api/next/plan", json={"scene": SCENE}, headers=HEADERS)
    assert bad.status_code == 400 and "還沒有任何改變" in bad.get_json()["error"]

    job = client.post("/api/next/schedule", json={**body, "not_before": 4e9}, headers=HEADERS).get_json()["job"]
    view = client.get("/api/next/queue").get_json()["schedule"]
    assert [(j["job"], j["name"], j["not_before"]) for j in view["queued"]] == [(job, "小一點", 4e9)]
    assert client.post("/api/next/schedule/pause", json={"paused": True}, headers=HEADERS).status_code == 200
    assert client.post(f"/api/next/schedule/{job}/up", json={}, headers=HEADERS).status_code == 200
    assert client.post(f"/api/next/schedule/{job}/nope", json={}, headers=HEADERS).status_code == 404
    assert client.post(f"/api/next/schedule/{job}/stop", json={}, headers=HEADERS).status_code == 200
    view = client.get("/api/next/queue").get_json()["schedule"]
    assert view["paused"] and not view["queued"] and view["history"][0]["can_retry"]
    assert client.post("/api/next/schedule", json={**body, "not_before": "今晚"}, headers=HEADERS).status_code == 400


def test_version_routes(client: Any) -> None:
    assert [v["run"] for v in client.get(f"/api/next/versions/{SCENE}").get_json()["versions"]] == [A]
    base = f"/version/{SCENE}/{A}"
    for path in ("/", "/js/main.js", f"/assets/{SCENE}.json", f"/assets/{SCENE}.splat"):
        assert client.get(base + path).status_code == 200, path
    assert client.get(f"/version/{SCENE}/{B}/").status_code == 404
    assert client.get(f"/version/nope/{A}/assets/x.json").status_code == 404
    assert client.get(f"{base}/assets/../../manifest.json").status_code == 404
    ok = client.post(f"/api/next/versions/{SCENE}/{A}/adopt", json={}, headers=HEADERS)
    assert ok.status_code == 200 and client.get(f"/api/next/versions/{SCENE}").get_json()["versions"][0]["current"]


def test_post_is_guarded(client: Any, project: ProjectPaths) -> None:
    body = {"scene": SCENE, "changes": {SIZE: 50}}
    url, evil = "/api/next/schedule", {**HEADERS, "Host": "evil.example"}
    assert client.post(url, json=body).status_code == 403                     # 沒有自訂標頭
    assert client.post(url, data="{}", headers=HEADERS).status_code == 403    # 不是 JSON
    assert client.post(url, json=body, headers=evil).status_code == 403
    assert not (project.workspace / "schedule").exists()
