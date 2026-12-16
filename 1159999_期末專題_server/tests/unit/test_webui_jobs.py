"""webui/jobs.py、jobrun.py 與工作的路由（M8b，PLAN.md 第 5.15 節的驗收項目）。

- 欄位檢查：場景、--set、session、上游 run、試跑、接續。
- 排隊：用真的包裝程式（webui/jobrun.py）執行假的指令（`python -c …`），檢查一次一個、依送出順序、
  結束碼、輸出、停止（SIGINT → 130；不理 SIGINT 的程序 30 秒後 SIGTERM → 143，時間用假的時鐘）、取消、
  工作程序消失、重新啟動後繼續、等待終端機啟動的 run 或流程。
- 路由：POST 的防護（403）、預覽、試跑、排隊、停止、表單選項、設定檢查、採用。
- M8c：從 Pi 下載（kind = fetch）的欄位檢查與自己的佇列：和 GPU 工作同時執行；
  要下載的 session 正被 GPU 工作使用時等待，GPU 工作要用的 session 正在下載時也等待。

程式來源：
  ① pytest（monkeypatch、fixture）；Flask test_client；Python 標準函式庫 os、signal、socket、subprocess、time
  ③ 自行撰寫（M8b、M8c，2026-12-16）
"""

from __future__ import annotations

import json
import os
import signal
import socket
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from conftest import REPO_ROOT, SCENE
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui.app import create_app, host_name
from gs3d_pipeline.webui.jobrun import exit_code_of, run_job
from gs3d_pipeline.webui.readers import read_json_safe

RUN = "run_20261216_100000"
RUN2 = "run_20261216_110000"
OK = "print('a')"
SLEEPER = "import time; print('ready', flush=True); time.sleep(60)"
STUBBORN = ("import signal, time; signal.signal(signal.SIGINT, signal.SIG_IGN); print('ready', flush=True); "
            "time.sleep(60)")


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def make_run(project: ProjectPaths, step: str, run: str = RUN, status: str = "passed", **man: Any) -> Path:
    rd = step_dir(project.runs_dir, step, SCENE) / run
    _write(rd / "manifest.json", {"status": status, "exit_code": 0, "created": "2026-12-16T10:00:00", **man})
    return rd


def wait_for(cond: Callable[[], bool], timeout: float = 30.0) -> None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if cond():
            return
        time.sleep(0.05)
    raise AssertionError("等待逾時")


class FakeCommands:
    """command_for：依建立順序給每個工作一段 `python -c` 程式，並記下原本的 gs3d 參數。"""

    def __init__(self, *scripts: str) -> None:
        self.scripts = list(scripts)
        self.seen: list[list[str]] = []

    def __call__(self, paths: ProjectPaths, args: Sequence[str]) -> list[str]:
        self.seen.append(list(args))
        return [sys.executable, "-c", self.scripts.pop(0) if self.scripts else OK]


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture(autouse=True)
def _wrapper_env(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """包裝程式（子程序）要能 import gs3d_pipeline；測試結束時結束還在跑的工作程序。"""
    monkeypatch.setenv("PYTHONPATH", str(REPO_ROOT / "src"))
    yield
    for d in JB.jobs_dir(project).glob("job_*"):
        started = read_json_safe(d / JB.STARTED_FILE)
        if isinstance(started, dict) and JB.pid_alive(started.get("pid"), d):
            os.killpg(started["pid"], signal.SIGKILL)


def step_spec(step: str = "cleanup") -> JB.JobSpec:
    return JB.JobSpec("step", SCENE, ("run", step, "--scene", SCENE), step)


def state(project: ProjectPaths, name: str) -> dict[str, Any]:
    return JB.read_job(JB.jobs_dir(project) / name)


def incoming(project: ProjectPaths, *names: str) -> None:
    for n in names:
        (JB.incoming_dir(project, SCENE) / n).mkdir(parents=True)


# ---------------------------------------------------------------- 欄位檢查
def test_build_pipeline_spec(project: ProjectPaths) -> None:
    incoming(project, "20261216_090000", "20261216_093000")
    spec = JB.build_spec(project, {"kind": "pipeline", "scene": SCENE,
                                   "sources": ["20261216_090000", "20261216_093000"],
                                   "from": "ingest", "to": "train", "sets": ["params.train.psnr_min=27", " "],
                                   "dry_run": True})
    src = JB.incoming_dir(project, SCENE)
    assert spec.args == ("pipeline", "run", "--scene", SCENE, "--source", (src / "20261216_090000").as_posix(),
                         "--source", (src / "20261216_093000").as_posix(), "--from", "ingest", "--to", "train",
                         "--set", "params.train.psnr_min=27", "--dry-run")
    assert spec.dry_run and not spec.queued and spec.command.startswith("gs3d pipeline run --scene unit_scene")
    assert JB.build_spec(project, {"kind": "pipeline", "scene": SCENE}).queued


def test_build_resume_and_step_spec(project: ProjectPaths) -> None:
    _write(project.pipelines_dir / SCENE / RUN / "pipeline.json", {"state": "interrupted"})
    spec = JB.build_spec(project, {"kind": "resume", "scene": SCENE, "run": RUN, "dry_run": True})
    assert spec.args == ("pipeline", "run", "--scene", SCENE, "--resume", RUN, "--dry-run")
    assert JB.build_spec(project, {"kind": "resume", "scene": SCENE}).args[-1] == "--resume"
    make_run(project, "ingest", RUN)
    make_run(project, "ingest", RUN2)
    spec = JB.build_spec(project, {"kind": "step", "scene": SCENE, "step": "preprocess", "input_runs": [RUN, RUN2],
                                   "latest": "no"})
    assert spec.args == ("run", "preprocess", "--scene", SCENE, "--input-run", RUN, "--input-run", RUN2, "--no-latest")
    assert spec.step == "preprocess" and spec.queued
    incoming(project, "s1")
    spec = JB.build_spec(project, {"kind": "step", "scene": SCENE, "step": "ingest", "source": "s1", "latest": "force"})
    assert spec.args[-3:] == ("--source", (JB.incoming_dir(project, SCENE) / "s1").as_posix(), "--force-latest")
    spec = JB.build_spec(project, {"kind": "step", "scene": SCENE, "step": "train_sweep", "presets": "a,b_2"})
    assert spec.args[-2:] == ("--presets", "a,b_2")
    spec = JB.build_spec(project, {"kind": "step", "scene": SCENE, "step": "sfm", "dry_run": True})
    assert spec.args[-1] == "--dry-run"


@pytest.mark.parametrize("body, msg", [
    ({"kind": "pipeline", "scene": "nope"}, "沒有場景"),
    ({"kind": "pipeline", "scene": "_template_tabletop"}, "沒有場景"),
    ({"kind": "other", "scene": SCENE}, "kind"),
    ({"kind": "pipeline", "scene": SCENE, "sets": ["nope.x=1"]}, "--set 不合法"),
    ({"kind": "pipeline", "scene": SCENE, "sets": "params.train.psnr_min=1"}, "清單"),
    ({"kind": "pipeline", "scene": SCENE, "sources": ["../../etc"]}, "--source"),
    ({"kind": "pipeline", "scene": SCENE, "sources": ["/tmp"]}, "--source"),
    ({"kind": "pipeline", "scene": SCENE, "from": "dense"}, "流程的步驟"),
    ({"kind": "pipeline", "scene": SCENE, "dry_run": "yes"}, "dry_run"),
    ({"kind": "resume", "scene": SCENE, "sets": ["params.train.psnr_min=27"]}, "不能加 --set"),
    ({"kind": "resume", "scene": SCENE, "run": RUN}, "沒有流程 run"),
    ({"kind": "step", "scene": SCENE, "step": "rm"}, "未知的步驟"),
    ({"kind": "step", "scene": SCENE, "step": "sfm", "input_runs": ["run_20990101_000000"]}, "沒有 run"),
    ({"kind": "step", "scene": SCENE, "step": "sfm", "input_runs": ["../x"]}, "沒有 run"),
    ({"kind": "step", "scene": SCENE, "step": "sfm", "input_runs": [RUN, RUN]}, "只有 preprocess"),
    ({"kind": "step", "scene": SCENE, "step": "ingest"}, "要選 incoming"),
    ({"kind": "step", "scene": SCENE, "step": "ingest", "input_runs": [RUN]}, "沒有上游"),
    ({"kind": "step", "scene": SCENE, "step": "sfm", "source": "s1"}, "只有 ingest"),
    ({"kind": "step", "scene": SCENE, "step": "sfm", "latest": "maybe"}, "latest"),
    ({"kind": "step", "scene": SCENE, "step": "sfm", "presets": "a"}, "只有 sfm_sweep"),
    ({"kind": "step", "scene": SCENE, "step": "sfm_sweep", "presets": "a;rm"}, "設定組"),
    ({"kind": "step", "scene": SCENE, "step": "cleanup", "dry_run": True}, "不支援試跑"),
])
def test_build_spec_rejects(project: ProjectPaths, body: dict[str, Any], msg: str) -> None:
    make_run(project, "preprocess", RUN)
    with pytest.raises(JB.JobError, match=msg):
        JB.build_spec(project, body)


def test_build_adopt(project: ProjectPaths) -> None:
    make_run(project, "train", RUN, status="failed")
    spec = JB.build_adopt(project, {"scene": SCENE, "step": "train", "run": RUN})
    assert spec.args == ("runs", "adopt", "--scene", SCENE, "--step", "train", RUN) and not spec.queued
    with pytest.raises(JB.JobError, match="沒有 run"):
        JB.build_adopt(project, {"scene": SCENE, "step": "train", "run": RUN2})
    with pytest.raises(JB.JobError, match="未知的步驟"):
        JB.build_adopt(project, {"scene": SCENE, "step": "x", "run": RUN})


def test_form_options(project: ProjectPaths) -> None:
    make_run(project, "ingest", RUN)
    make_run(project, "ingest", RUN2)
    (step_dir(project.runs_dir, "ingest", SCENE) / "latest.txt").write_text(RUN + "\n", encoding="utf-8")
    _write(project.pipelines_dir / SCENE / RUN / "pipeline.json", {"state": "passed"})
    incoming(project, "b", "a", ".hidden")
    f = JB.form_options(project, SCENE)
    assert f["runs"]["ingest"] == [RUN2, RUN] and f["latest"]["ingest"] == RUN and f["latest"]["sfm"] is None
    assert f["pipelines"] == [RUN] and f["sessions"] == ["a", "b"]
    steps = {s["name"]: s for s in f["steps"]}
    assert steps["sfm"]["dry_run"] and not steps["cleanup"]["dry_run"] and steps["preprocess"]["upstream"] == "ingest"
    assert f["pipeline_order"][0] == "ingest"


# ---------------------------------------------------------------- 包裝程式
def test_jobrun(tmp_path: Path) -> None:
    assert exit_code_of(-2) == 130 and exit_code_of(-15) == 143 and exit_code_of(2) == 2
    d = tmp_path / "job_20261216_120000"
    _write(d / "job.json", {"cmd": [str(tmp_path / "沒有這個程式")], "cwd": str(tmp_path)})
    assert run_job(d) == 1
    assert "無法執行" in (d / "output.log").read_text(encoding="utf-8")
    assert json.loads((d / "result.json").read_text(encoding="utf-8"))["exit_code"] == 1


# ---------------------------------------------------------------- 排隊與執行
def test_queue_runs_one_at_a_time(project: ProjectPaths) -> None:
    fake = FakeCommands("import time; print('a'); time.sleep(0.5)", "import sys; sys.exit(2)", "raise SystemExit(1)")
    q = JB.JobQueue(project, command_for=fake)
    names = [q.submit(step_spec())["job"] for _ in range(3)]
    assert [state(project, n)["state"] for n in names] == ["queued"] * 3
    job = json.loads((JB.jobs_dir(project) / names[0] / "job.json").read_text(encoding="utf-8"))
    assert job["cmd"][:2] == [sys.executable, "-c"] and job["cwd"] == str(project.root)
    assert job["command"] == f"gs3d run cleanup --scene {SCENE}" and job["kind"] == "step" and job["queued"]
    q.tick()
    assert [state(project, n)["state"] for n in names] == ["running", "queued", "queued"]
    q.tick()                                             # 第一個還在跑：不開始下一個
    assert state(project, names[1])["state"] == "queued" and q.busy and names[0] in q.busy
    for i, n in enumerate(names):
        wait_for(lambda n=n: state(project, n)["state"] == "finished")
        if i + 1 < len(names):
            q.tick()
    codes = [(state(project, n)["exit_code"], state(project, n)["exit_text"]) for n in names]
    assert codes == [(0, "完成"), (2, "未達門檻"), (1, "錯誤")]
    assert (JB.jobs_dir(project) / names[0] / "output.log").read_text(encoding="utf-8").strip() == "a"
    q.tick()
    assert q.busy is None
    listed = JB.list_jobs(project)
    assert [j["job"] for j in listed] == names                    # 舊的在前（_2、_3 依數字排）


def test_sync_jobs_run_immediately(project: ProjectPaths) -> None:
    fake = FakeCommands("print('plan')", "import sys; sys.exit(2)")
    q = JB.JobQueue(project, command_for=fake)
    d = q.submit(JB.JobSpec("step", SCENE, ("run", "sfm", "--scene", SCENE, "--dry-run"), "sfm", True))
    assert d["state"] == "finished" and d["exit_code"] == 0 and d["log"] == ["plan"] and not d["queued"]
    d = q.submit(JB.JobSpec("adopt", SCENE, ("runs", "adopt"), "train"))
    assert d["state"] == "finished" and d["exit_code"] == 2
    with pytest.raises(JB.JobError, match="已結束"):
        q.stop_job(d["job"])


def test_stop_sends_sigint(project: ProjectPaths) -> None:
    q = JB.JobQueue(project, command_for=FakeCommands(SLEEPER))
    name = q.submit(step_spec())["job"]
    q.tick()
    log = JB.jobs_dir(project) / name / "output.log"
    wait_for(lambda: log.exists() and "ready" in log.read_text(encoding="utf-8"))
    j = q.stop_job(name)
    assert j["stop_requested"] is not None
    wait_for(lambda: state(project, name)["state"] == "finished")
    assert state(project, name)["exit_code"] == 130 and state(project, name)["exit_text"] == "中斷"


def test_stop_escalates_to_sigterm(project: ProjectPaths) -> None:
    clock = Clock()
    q = JB.JobQueue(project, command_for=FakeCommands(STUBBORN), clock=clock)
    name = q.submit(step_spec())["job"]
    q.tick()
    log = JB.jobs_dir(project) / name / "output.log"
    wait_for(lambda: log.exists() and "ready" in log.read_text(encoding="utf-8"))
    q.stop_job(name)
    q.stop_job(name)                                     # 已要求停止：不重送
    clock.t += JB.STOP_GRACE_S - 1
    q.tick()
    time.sleep(0.3)
    assert state(project, name)["state"] == "running"   # 不理 SIGINT，還沒到 30 秒
    stop = json.loads((JB.jobs_dir(project) / name / JB.STOP_FILE).read_text(encoding="utf-8"))
    assert stop["sigterm"] is None
    clock.t += 2
    q.tick()
    wait_for(lambda: state(project, name)["state"] == "finished")
    assert state(project, name)["exit_code"] == 143
    stop = json.loads((JB.jobs_dir(project) / name / JB.STOP_FILE).read_text(encoding="utf-8"))
    assert stop["sigterm"] is not None


def test_cancel_queued_job(project: ProjectPaths) -> None:
    q = JB.JobQueue(project, command_for=FakeCommands())
    name = q.submit(step_spec())["job"]
    assert q.stop_job(name)["state"] == "cancelled"
    q.tick()
    assert not (JB.jobs_dir(project) / name / JB.STARTED_FILE).exists()
    with pytest.raises(JB.JobError, match="已結束"):
        q.stop_job(name)
    with pytest.raises(JB.JobError, match="沒有工作"):
        q.stop_job("job_20990101_000000")


def test_lost_and_restart(project: ProjectPaths) -> None:
    q1 = JB.JobQueue(project, command_for=FakeCommands())
    lost = q1.submit(step_spec())["job"]
    _write(JB.jobs_dir(project) / lost / JB.STARTED_FILE, {"pid": os.getpid(), "started": "2026-12-16T10:00:00"})
    assert state(project, lost)["state"] == "lost"       # pid 存在但不是這個工作的程序
    queued = q1.submit(step_spec())["job"]
    q2 = JB.JobQueue(project)                            # 網頁伺服器重新啟動：排隊中的工作照常開始
    q2.tick()
    wait_for(lambda: state(project, queued)["state"] == "finished")
    assert state(project, lost)["state"] == "lost"


def test_waits_for_runs_started_elsewhere(project: ProjectPaths) -> None:
    host = socket.gethostname()
    rd = make_run(project, "train", RUN, status="running", pid=os.getpid(), environment={"hostname": host})
    q = JB.JobQueue(project, command_for=FakeCommands())
    name = q.submit(step_spec())["job"]
    q.tick()
    assert state(project, name)["state"] == "queued" and q.busy and "train" in q.busy
    _write(rd / "manifest.json", {"status": "passed", "exit_code": 0})
    pr = project.pipelines_dir / SCENE / RUN2
    _write(pr / "pipeline.json", {"state": "running", "pid": os.getpid(), "hostname": host})
    q.tick()
    assert state(project, name)["state"] == "queued" and q.busy and "流程" in q.busy
    _write(pr / "pipeline.json", {"state": "interrupted"})
    q.tick()
    assert q.busy is None
    wait_for(lambda: state(project, name)["state"] == "finished")


def test_job_detail_related(project: ProjectPaths) -> None:
    q = JB.JobQueue(project, command_for=FakeCommands())
    name = q.submit(step_spec())["job"]
    d = JB.jobs_dir(project) / name
    _write(d / JB.STARTED_FILE, {"pid": 0, "started": "2026-12-16T10:00:00"})
    _write(d / JB.RESULT_FILE, {"exit_code": 0, "finished": "2026-12-16T11:30:00", "seconds": 5400})
    make_run(project, "train", RUN, created="2026-12-16T10:00:05")
    make_run(project, "train", "run_20261216_120000", created="2026-12-16T12:00:00")
    _write(project.pipelines_dir / SCENE / RUN2 / "pipeline.json", {"state": "passed"})
    detail = JB.job_detail(project, name)
    assert [(r["kind"], r["run"]) for r in detail["related"]] == [("run", RUN), ("pipeline", RUN2)]
    assert detail["state"] == "finished" and detail["seconds"] == 5400 and detail["log"] == []


# ---------------------------------------------------------------- 路由
@pytest.fixture
def client(project: ProjectPaths) -> Any:
    q = JB.JobQueue(project, command_for=FakeCommands("print('plan')"))
    return create_app(project, queue=q).test_client()


H = {"X-Gs3d": "1"}


def test_host_name() -> None:
    assert host_name("localhost:8090") == "localhost" and host_name("127.0.0.1") == "127.0.0.1"
    assert host_name("[::1]:8090") == "::1" and host_name("evil.com:80") == "evil.com"


def test_post_guard(project: ProjectPaths, client: Any) -> None:
    body = {"kind": "pipeline", "scene": SCENE}
    assert client.post("/api/jobs", json=body).status_code == 403                    # 沒有 X-Gs3d
    assert client.post("/api/jobs", json=body, headers={"X-Gs3d": "0"}).status_code == 403
    r = client.post("/api/jobs", data=json.dumps(body), headers=H, content_type="text/plain")
    assert r.status_code == 403                                                         # 不是 JSON（簡單請求）
    assert client.post("/api/jobs", json=body, headers=H, base_url="http://evil.example:8090").status_code == 403
    assert client.post("/api/adopt", json={}, base_url="http://localhost:8090").status_code == 403
    assert not JB.jobs_dir(project).exists()
    assert client.get("/api/jobs").status_code == 200
    assert client.post("/api/jobs", json=["x"], headers=H).status_code == 400


def test_job_routes(project: ProjectPaths, client: Any) -> None:
    r = client.post("/api/jobs", json={"kind": "pipeline", "scene": SCENE, "preview": True}, headers=H)
    assert r.status_code == 200 and r.get_json()["command"] == f"gs3d pipeline run --scene {SCENE}"
    assert not JB.jobs_dir(project).exists()                                            # 預覽不建立工作
    r = client.post("/api/jobs", json={"kind": "step", "scene": SCENE, "step": "rm"}, headers=H)
    assert r.status_code == 400 and "未知的步驟" in r.get_json()["error"]
    r = client.post("/api/jobs", json={"kind": "step", "scene": SCENE, "step": "sfm", "dry_run": True}, headers=H)
    dry = r.get_json()
    assert dry["state"] == "finished" and dry["exit_code"] == 0 and dry["log"] == ["plan"]
    r = client.post("/api/jobs", json={"kind": "pipeline", "scene": SCENE, "from": "cleanup"}, headers=H)
    job = r.get_json()
    assert job["state"] == "queued" and job["command"].endswith("--from cleanup")
    jobs = client.get("/api/jobs").get_json()
    assert [j["job"] for j in jobs["jobs"]] == [job["job"], dry["job"]]                 # 新的在前
    d = client.get(f"/api/jobs/{job['job']}").get_json()
    assert d["state"] == "queued" and d["log"] == [] and d["related"] == []
    assert client.get("/api/jobs/job_20990101_000000").status_code == 404
    assert client.get("/api/jobs/..").status_code == 404
    r = client.post(f"/api/jobs/{job['job']}/stop", json={}, headers=H)
    assert r.get_json()["state"] == "cancelled"
    r = client.post(f"/api/jobs/{job['job']}/stop", json={}, headers=H)
    assert r.status_code == 400


def test_form_and_check_routes(project: ProjectPaths, client: Any) -> None:
    incoming(project, "s1")
    assert client.get(f"/api/incoming/{SCENE}").get_json()["sessions"] == ["s1"]
    assert client.get(f"/api/form/{SCENE}").get_json()["sessions"] == ["s1"]
    assert client.get("/api/form/nope").status_code == 404
    assert client.get("/api/incoming/nope").status_code == 404
    r = client.post("/api/config-check", json={"scene": SCENE, "sets": ["params.train.psnr_min=27"]}, headers=H)
    assert r.get_json() == {"ok": True, "error": None}
    r = client.post("/api/config-check", json={"scene": SCENE, "sets": ["nope.x=1"]}, headers=H)
    assert r.get_json()["ok"] is False and "--set" in r.get_json()["error"]
    r = client.post("/api/config-check", json={"scene": "nope", "sets": []}, headers=H)
    assert r.status_code == 400


def test_adopt_route(project: ProjectPaths, client: Any) -> None:
    make_run(project, "train", RUN, status="failed")
    r = client.post("/api/adopt", json={"scene": SCENE, "step": "train", "run": RUN2}, headers=H)
    assert r.status_code == 400
    r = client.post("/api/adopt", json={"scene": SCENE, "step": "train", "run": RUN}, headers=H)
    d = r.get_json()
    assert d["kind"] == "adopt" and d["state"] == "finished" and d["exit_code"] == 0
    assert d["command"] == f"gs3d runs adopt --scene {SCENE} --step train {RUN}"


# ---------------------------------------------------------------- 從 Pi 下載（M8c）
SESSION = "20261216_090000"


def fetch_spec(session: str = SESSION, scene: str = SCENE) -> JB.JobSpec:
    return JB.build_fetch({"kind": "fetch", "scene": scene, "session": session})


def ingest_spec(project: ProjectPaths, session: str = SESSION) -> JB.JobSpec:
    src = (JB.incoming_dir(project, SCENE) / session).as_posix()
    return JB.JobSpec("step", SCENE, ("run", "ingest", "--scene", SCENE, "--source", src), "ingest")


def test_build_fetch_spec(project: ProjectPaths) -> None:
    spec = JB.build_spec(project, {"kind": "fetch", "scene": "new_room", "session": SESSION})   # 場景可以還沒有設定檔
    assert spec.args == ("pi", "fetch", "--scene", "new_room", "--session", SESSION, "--kind", "video")
    assert spec.kind == "fetch" and spec.queued and spec.step is None and JB.lane_of({"kind": "fetch"}) == "fetch"
    spec = JB.build_spec(project, {"kind": "fetch", "scene": SCENE, "session": SESSION, "kind_on_pi": "photo"})
    assert spec.command == f"gs3d pi fetch --scene {SCENE} --session {SESSION} --kind photo"
    for body, msg in (({"dry_run": True}, "試跑"), ({"sets": ["a=1"]}, "--set"), ({"session": "../x"}, "session"),
                      ({"scene": "a/b"}, "場景"), ({"kind_on_pi": "calib"}, "--kind")):
        with pytest.raises(JB.JobError, match=msg):
            JB.build_spec(project, {"kind": "fetch", "scene": SCENE, "session": SESSION, **body})
    assert JB.lane_of({"kind": "step"}) == "gpu"


def test_fetch_lane_waits_for_gpu_job_using_session(project: ProjectPaths) -> None:
    incoming(project, SESSION)
    q = JB.JobQueue(project, command_for=FakeCommands(SLEEPER, OK, OK))
    gpu = q.submit(ingest_spec(project))["job"]
    f1 = q.submit(fetch_spec())["job"]                                      # 同一個 session：等 gpu 結束
    f2 = q.submit(fetch_spec("20261216_100000"))["job"]                     # 依送出順序，排在 f1 後面
    q.tick()
    assert [state(project, n)["state"] for n in (gpu, f1, f2)] == ["running", "queued", "queued"]
    assert q.busy and "下載等待工作" in q.busy and gpu in q.busy
    log = JB.jobs_dir(project) / gpu / "output.log"
    wait_for(lambda: log.exists() and "ready" in log.read_text(encoding="utf-8"))
    q.stop_job(gpu)
    wait_for(lambda: state(project, gpu)["state"] == "finished")
    q.tick()
    wait_for(lambda: state(project, f1)["state"] == "finished")
    q.tick()
    wait_for(lambda: state(project, f2)["state"] == "finished")
    assert state(project, f1)["exit_code"] == 0 and state(project, f1)["args"][:2] == ["pi", "fetch"]
    assert JB.job_detail(project, f1)["related"] == []                       # 下載不建立 run
    q.tick()
    assert q.busy is None


def test_gpu_lane_runs_beside_fetch_but_waits_for_its_session(project: ProjectPaths) -> None:
    incoming(project, SESSION)
    q = JB.JobQueue(project, command_for=FakeCommands(SLEEPER, OK, OK))
    f = q.submit(fetch_spec())["job"]
    q.tick()
    other = q.submit(step_spec())["job"]                                    # 不用這個 session：同時執行
    q.tick()
    wait_for(lambda: state(project, other)["state"] == "finished")
    assert state(project, f)["state"] == "running"
    g = q.submit(ingest_spec(project))["job"]                               # 用正在下載的 session：等待
    q.tick()
    assert state(project, g)["state"] == "queued" and q.busy and "等待下載" in q.busy and f in q.busy
    log = JB.jobs_dir(project) / f / "output.log"
    wait_for(lambda: log.exists() and "ready" in log.read_text(encoding="utf-8"))
    q.stop_job(f)
    wait_for(lambda: state(project, f)["state"] == "finished")
    assert state(project, f)["exit_code"] == 130
    q.tick()
    wait_for(lambda: state(project, g)["state"] == "finished")


def test_fetch_preview_route(client: Any) -> None:
    r = client.post("/api/jobs", json={"kind": "fetch", "scene": SCENE, "session": SESSION, "preview": True}, headers=H)
    assert r.get_json() == {"command": f"gs3d pi fetch --scene {SCENE} --session {SESSION} --kind video",
                            "queued": True, "dry_run": False}
    r = client.post("/api/jobs", json={"kind": "fetch", "scene": SCENE, "session": "x", "preview": True}, headers=H)
    assert r.status_code == 400
