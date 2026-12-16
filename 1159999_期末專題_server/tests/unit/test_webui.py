"""webui/（M8a）：讀取函式、Flask 路由、路徑安全、--host 限制（PLAN.md 第 5.14 節第 7 項）。

不啟動伺服器：路由用 Flask 的 test_client；nvidia-smi、gs3d doctor 用假的 subprocess.run。

程式來源：
  ① pytest（monkeypatch、capsys）；Flask test_client；Python 標準函式庫 json、subprocess
  ③ 自行撰寫（M8a，2026-12-16）
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from conftest import SCENE
from gs3d_pipeline.cli import main
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import import_runs
from gs3d_pipeline.webui import readers as RD
from gs3d_pipeline.webui.app import check_host, create_app

RUN = "run_20261216_100000"


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")


def make_run(project: ProjectPaths, dir_name: str = "12_cleanup", run: str = RUN) -> Path:
    """未過品質門檻的 cleanup run：三種檢查、stats 有 NaN、10 行 log、3 個事件 + 1 行寫到一半、檢查圖與子資料夾的圖。"""
    rd = project.runs_dir / dir_name / SCENE / run
    _write(rd / "manifest.json", {"status": "failed", "exit_code": 2, "created": "2026-12-16T10:00:00"})
    _write(rd / "checks.json", {"passed": False, "checks": [
        {"name": "清理後高斯數", "ok": True, "detail": "1000", "warn_only": False, "required": True},
        {"name": "不透明區域 PSNR", "ok": False, "detail": "19.6 < 25", "warn_only": False},
        {"name": "kNN 抽樣驗證", "ok": False, "detail": "差 1 顆", "warn_only": True}]})
    _write(rd / "stats.json", {"n_input": 10, "n_cleaned": 8, "keep_ratio": float("nan")})   # json.dumps 寫成 NaN
    _write(rd / "status.json", {"state": "running", "stage": "SOR", "progress": 0.5, "message": "清理中"})
    _write(rd / "run.log", "".join(f"第 {i} 行\n" for i in range(1, 11)))
    events = "".join(json.dumps({"seq": i, "type": "check", "name": f"c{i}"}) + "\n" for i in range(1, 4))
    _write(rd / "events.jsonl", events + '{"seq": 4, "type": "che')      # 最後一行還沒寫完
    (rd / "cleanup_check.jpg").write_bytes(b"\xff\xd8jpg")
    (rd / "cleaned.ply").write_bytes(b"ply")
    (rd / "images").mkdir()
    (rd / "images" / "a.jpg").write_bytes(b"\xff\xd8")
    return rd


@pytest.fixture
def client(project: ProjectPaths) -> Any:
    return create_app(project).test_client()


# ---------------------------------------------------------------- 小工具
def test_helpers(tmp_path: Path) -> None:
    assert RD.tail_lines(tmp_path / "none.log", 5) == ([], 0)
    assert RD.clamp_int(None, 300, 0, 5000) == 300 and RD.clamp_int("abc", 7, 0, 10) == 7
    assert RD.clamp_int("99999", 300, 0, 5000) == 5000 and RD.clamp_int("-3", 300, 0, 5000) == 0
    assert RD.json_safe({"a": [float("inf"), 1.5], "b": (float("nan"),)}) == {"a": [None, 1.5], "b": [None]}
    assert RD.events_after(tmp_path / "none.jsonl", 3) == ([], 3)


# ---------------------------------------------------------------- run
def test_run_detail(project: ProjectPaths, client: Any) -> None:
    rd = make_run(project)
    r = client.get(f"/api/run/cleanup/{SCENE}/{RUN}")
    assert r.status_code == 200
    d = r.get_json()
    assert d["status"] == "failed" and d["exit_code"] == 2 and not d["imported"] and not d["is_latest"]
    assert [c["name"] for c in d["checks"]["checks"]] == ["清理後高斯數", "不透明區域 PSNR", "kNN 抽樣驗證"]
    assert d["checks"]["checks"][0]["required"] is True
    assert d["stats"] == {"n_input": 10, "n_cleaned": 8, "keep_ratio": None}         # NaN → null
    assert d["run_status"]["stage"] == "SOR" and d["timing"] is None
    assert d["images"] == [project.ws_rel(rd / "cleanup_check.jpg")]                 # 不列 images/ 子資料夾
    assert {o["kind"] for o in d["outputs"]} >= {"gaussians", "image"}
    assert d["summary_md"] is None
    assert d["adopt_command"] == f"gs3d runs adopt --scene {SCENE} --step cleanup {RUN}"


def test_run_log_and_events(project: ProjectPaths, client: Any) -> None:
    make_run(project)
    base = f"/api/run/cleanup/{SCENE}/{RUN}"
    log = client.get(f"{base}/log?tail=3").get_json()
    assert log == {"lines": ["第 8 行", "第 9 行", "第 10 行"], "total": 10}
    assert len(client.get(f"{base}/log").get_json()["lines"]) == 10
    ev = client.get(f"{base}/events?after=0").get_json()
    assert [e["seq"] for e in ev["events"]] == [1, 2, 3] and ev["next"] == 3       # 寫到一半的行留到下次
    assert [e["seq"] for e in client.get(f"{base}/events?after=2").get_json()["events"]] == [3]
    assert client.get(f"{base}/events?after=abc").get_json()["next"] == 3
    assert RD.events_after(Path(project.runs_dir / "12_cleanup" / SCENE / RUN / "events.jsonl"), 0, limit=2)[1] == 2


def test_summary_md(project: ProjectPaths, client: Any) -> None:
    rd = make_run(project, "11_eval")
    _write(rd / "summary.md", "# 摘要\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
    assert client.get(f"/api/run/evaluate/{SCENE}/{RUN}").get_json()["summary_md"].startswith("# 摘要")


@pytest.mark.parametrize("url", [
    f"/api/run/nostep/{SCENE}/{RUN}",                   # 未知的步驟
    f"/api/run/cleanup/no_scene/{RUN}",                 # 不存在的場景
    f"/api/run/cleanup/{SCENE}/run_20200101_000000",    # 不存在的 run
    f"/api/run/cleanup/{SCENE}/latest.txt",             # 不是 run 名稱
    f"/api/run/cleanup/{SCENE}/{RUN}/log/x",            # 沒有這個路由
    "/api/catalog?scene=no_scene",
    f"/api/pipeline/{SCENE}/{RUN}",                     # 沒有流程紀錄
])
def test_not_found(project: ProjectPaths, client: Any, url: str) -> None:
    make_run(project)
    (project.runs_dir / "12_cleanup" / SCENE / "latest.txt").write_text(RUN + "\n", encoding="utf-8")
    r = client.get(url)
    assert r.status_code == 404


def test_names_checked_in_readers(project: ProjectPaths) -> None:
    make_run(project)
    for step, scene, run in [("cleanup", "../12_cleanup", RUN), ("cleanup", SCENE, "../" + RUN),
                             ("cleanup", SCENE, "run_20261216_100000/..")]:
        with pytest.raises(RD.NotFound):
            RD.run_dir_of(project, step, scene, run)
    assert RD.run_dir_of(project, "cleanup", SCENE, RUN).name == RUN


# ---------------------------------------------------------------- 檔案、檢視器
def test_files(project: ProjectPaths, client: Any, fake_output: Path) -> None:
    rd = make_run(project)
    rel = project.ws_rel(rd)
    assert client.get(f"/files/{rel}/cleanup_check.jpg").data == b"\xff\xd8jpg"
    assert client.get(f"/files/{rel}/cleaned.ply").status_code == 404                # 不提供 PLY（決定 3）
    assert client.get(f"/files/{rel}/missing.jpg").status_code == 404
    (project.root / "secret.txt").write_text("x", encoding="utf-8")                   # 工作區外的檔案
    assert client.get("/files/../secret.txt").status_code == 404
    assert client.get(f"/files/{rel}/../../../../../secret.txt").status_code == 404
    # 由原資料夾匯入的 run：工作區內指向工作區外的符號連結，照常可以讀
    src = fake_output / "10_train" / SCENE / "run_20261212_092212"
    (src / "val_compare.jpg").write_bytes(b"\xff\xd8val")
    import_runs(project, fake_output, SCENE, steps=["train"])
    assert client.get(f"/files/runs/10_train/{SCENE}/run_20261212_092212/val_compare.jpg").data == b"\xff\xd8val"
    d = client.get(f"/api/run/train/{SCENE}/run_20261212_092212").get_json()
    assert d["imported"] and d["images"] == [f"runs/10_train/{SCENE}/run_20261212_092212/val_compare.jpg"]


def test_index_and_viewer(project: ProjectPaths, client: Any) -> None:
    web = project.root / "web"
    _write(web / "index.html", "<html>viewer</html>")
    _write(web / "assets" / f"{SCENE}.json", {"splat": f"{SCENE}.splat"})
    page = client.get("/")
    assert page.status_code == 200 and b"/static/app.js" in page.data
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/viewer/").data == b"<html>viewer</html>"
    assert client.get(f"/viewer/assets/{SCENE}.json").get_json() == {"splat": f"{SCENE}.splat"}
    assert client.get("/viewer/../secret.txt").status_code == 404


def test_catalog(project: ProjectPaths, client: Any) -> None:
    make_run(project)
    cat = client.get("/api/catalog").get_json()
    sc = next(s for s in cat["scenes"] if s["name"] == SCENE)
    assert sc["steps"][0]["step"] == "cleanup"
    assert client.get(f"/api/catalog?scene={SCENE}").get_json()["scenes"][0]["name"] == SCENE


# ---------------------------------------------------------------- 流程
def test_pipeline_detail(project: ProjectPaths, client: Any) -> None:
    rd = make_run(project)
    pdir = project.pipelines_dir / SCENE / RUN
    _write(pdir / "pipeline.json", {"scene": SCENE, "run": RUN, "state": "running", "steps": ["cleanup"],
                                    "results": {"cleanup": {"run": RUN, "status": "running"}}})
    _write(pdir / "status.json", {"state": "running", "current_step": "cleanup", "current_run": RUN,
                                  "current_path": project.ws_rel(rd)})
    _write(pdir / "pipeline.log", "a\nb\n")
    d = client.get(f"/api/pipeline/{SCENE}/{RUN}").get_json()
    assert d["pipeline"]["state"] == "running" and d["log"] == ["a", "b"]
    assert d["current"]["stage"] == "SOR"                                         # 目前步驟 run 的 status.json
    _write(pdir / "pipeline.json", "[]")                                          # 損壞的紀錄只列出錯誤
    assert client.get(f"/api/pipeline/{SCENE}/{RUN}").get_json()["pipeline"]["state"] == "unknown"


# ---------------------------------------------------------------- 系統、doctor
def _fake_run(stdout: dict[str, str], code: int = 0) -> Any:
    calls: list[list[str]] = []

    def run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        key = next((k for k in stdout if any(k in c for c in cmd)), "")
        return subprocess.CompletedProcess(cmd, code, stdout=stdout.get(key, ""), stderr="")

    run.calls = calls        # type: ignore[attr-defined]
    return run


def test_system_info(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(RD.shutil, "which", lambda name: "/usr/bin/nvidia-smi")
    run = _fake_run({"query-gpu": "0, NVIDIA RTX PRO 5000, 37, 1024, 49152, 55\nbad line\n",
                     "query-compute-apps": "1234, python, 900\n"})
    s = RD.system_info(project, run)
    assert s["gpus"] == [{"index": 0, "name": "NVIDIA RTX PRO 5000", "utilization_pct": 37, "memory_used_mib": 1024,
                          "memory_total_mib": 49152, "temperature_c": 55}]
    assert s["gpu_apps"] == [{"pid": 1234, "process_name": "python", "memory_used_mib": 900}]
    assert s["disk"]["total_bytes"] > 0
    assert RD.system_info(project, _fake_run({}, code=9))["gpus"] is None            # nvidia-smi 失敗
    monkeypatch.setattr(RD.shutil, "which", lambda name: None)
    s = RD.system_info(project, run)
    assert s["gpus"] is None and s["gpu_apps"] is None


def test_doctor(project: ProjectPaths) -> None:
    findings = [{"name": "Python", "level": "ok", "detail": "3.12"}]
    run = _fake_run({"doctor": json.dumps(findings)}, code=1)
    d = RD.doctor(project, run)
    assert d == {"exit_code": 1, "findings": findings, "error": None}
    cmd = run.calls[0]
    assert cmd[1:3] == ["-m", "gs3d_pipeline"] and cmd[-2:] == ["doctor", "--json"]   # 子程序：本程序不 import torch
    assert "沒有輸出 JSON" in RD.doctor(project, _fake_run({"doctor": "Traceback"}))["error"]

    def timeout(cmd: list[str], **kw: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd, 60)

    assert "超過" in RD.doctor(project, timeout)["error"]


# ---------------------------------------------------------------- gs3d serve
def test_check_host() -> None:
    for h in ("127.0.0.1", "localhost", "::1"):
        check_host(h)
    with pytest.raises(InputError, match="ssh -L"):
        check_host("0.0.0.0")


def test_cli_serve(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import flask

    started: list[dict[str, Any]] = []
    monkeypatch.setattr(flask.Flask, "run", lambda self, **kw: started.append(kw))
    g = ["--root", str(project.root), "--workspace", str(project.workspace)]
    assert main([*g, "serve", "--host", "0.0.0.0"]) == 1
    assert "ssh -L" in capsys.readouterr().err and not started
    assert main([*g, "serve", "--port", "8123"]) == 0
    assert started == [{"host": "127.0.0.1", "port": 8123, "debug": False, "use_reloader": False, "threaded": True}]
    assert "ssh -L 8123:localhost:8123" in capsys.readouterr().out
