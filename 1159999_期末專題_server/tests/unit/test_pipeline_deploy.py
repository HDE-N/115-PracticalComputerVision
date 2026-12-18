"""pipeline/deploy.py、gs3d deploy、網頁的部署（M8d，PLAN.md 第 5.18 節的驗收項目）。

- 第一次部署：<target_dir>/<場景>/ 是 site/ 的實際複本（不是硬連結）、首頁與 gs3d_deploy.json、.nojekyll、
  export run 的 deploys.jsonl、印出網址與 git 指令。
- 重新部署：整個 <場景>/ 換成新的、其他場景保留、可指定較舊的 run；試跑不寫任何檔案。
- 拒絕（不寫任何檔案）：target_dir 未設定、不存在、在本專案裡面或包含本專案、在其他 git 儲存庫裡面；
  沒有 latest、run 名稱不合規定、未通過、匯入的 run、沒有 site/ 或不完整；<場景>/ 已存在但不是 gs3d 部署的；
  單檔或整個網站超過上限、剩餘空間不夠；另一個部署正在進行。
- 提醒：不是 git 儲存庫、檔案超過 50 MiB、使用者自己的首頁（不覆蓋）。
- 設定（DeployConfig）、CLI、網頁：GET /api/deploy、POST /api/jobs 的 kind = deploy（不排隊）。

程式來源：
  ① pytest（fixture、monkeypatch、capsys）；Flask test_client；Python 標準函式庫 json、sys、types
  ③ 自行撰寫（M8d，2026-12-16）
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from conftest import SCENE
from gs3d_pipeline.cli import main
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.config.schema import DeployConfig
from gs3d_pipeline.pipeline import deploy as DP
from gs3d_pipeline.runtime.errors import ConfigError, InputError, RunStateError
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.steps.export import build_site
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui.app import create_app

RUN = "run_20261216_100000"
RUN2 = "run_20261216_110000"
NOW = datetime(2026, 12, 16, 12, 0, 0)
URL = "https://user.github.io/pages/"
DESC = "單元測試用的合成場景"
H = {"X-Gs3d": "1"}
VIEWER = '<!DOCTYPE html><html><head><meta name="default-scene" content="box_001"></head><body>viewer</body></html>'


def make_export(project: ProjectPaths, run: str = RUN, *, status: str = "passed", latest: bool = True,
                size: int = 1000, base: Path | None = None, walk: bool = False) -> Path:
    """export run（manifest、.splat、stats.json、build_site 產生的 site/）；base：放在別的資料夾（匯入用）；
    walk：教室場景，site/ 多一個可走範圍（M7e）。"""
    sdir = step_dir(project.runs_dir, "export", SCENE)
    rd = (base or sdir) / run
    rd.mkdir(parents=True)
    (rd / "manifest.json").write_text(json.dumps({"status": status, "exit_code": 0,
                                                  "created": "2026-12-16T10:00:00"}), encoding="utf-8")
    splat = rd / f"{SCENE}.splat"
    splat.write_bytes(b"\1" * size)
    viewer = project.root / "web_index.html"
    viewer.write_text(VIEWER, encoding="utf-8")
    web_cfg: dict[str, Any] = {"scene": SCENE, "description": DESC, "splat": f"{SCENE}.splat"}
    extra: dict[str, Path] = {}
    if walk:
        wf = rd / f"{SCENE}_walkable.json"
        wf.write_text('{"rows": ["01"]}', encoding="utf-8")
        web_cfg |= {"type": "room", "walk": {"file": wf.name}}
        extra[wf.name] = wf
    build_site(viewer, rd, SCENE, splat, web_cfg, extra)
    (rd / "stats.json").write_text(json.dumps({"splat": splat.name, "site": f"workspace/{run}/site"}),
                                   encoding="utf-8")
    if latest:
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "latest.txt").write_text(run + "\n", encoding="utf-8")
    return rd


@pytest.fixture
def target(tmp_path: Path) -> Path:
    t = tmp_path / "pages"
    (t / ".git").mkdir(parents=True)
    return t


def cfg_of(target: Path | None, base_url: str | None = URL) -> DeployConfig:
    return DeployConfig(target_dir=None if target is None else str(target), base_url=base_url)


def listing(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


def run_deploy(project: ProjectPaths, target: Path, run: str | None = None, **kw: Any) -> tuple[Any, list[str]]:
    lines: list[str] = []
    entry = DP.deploy(project, cfg_of(target), SCENE, run, out=lines.append, now=NOW, **kw)
    return entry, lines


# ---------------------------------------------------------------- 第一次部署、重新部署、試跑
def test_first_deploy(project: ProjectPaths, target: Path) -> None:
    rd = make_export(project)
    entry, lines = run_deploy(project, target)
    dest = target / SCENE
    assert listing(dest) == [".nojekyll", "assets", f"assets/{SCENE}.json", f"assets/{SCENE}.splat", "index.html"]
    src_splat = rd / "site" / "assets" / f"{SCENE}.splat"
    dst_splat = dest / "assets" / f"{SCENE}.splat"
    assert dst_splat.read_bytes() == src_splat.read_bytes()
    assert not dst_splat.samefile(src_splat)                                  # 實際複本，不是硬連結
    assert f'<meta name="default-scene" content="{SCENE}">' in (dest / "index.html").read_text(encoding="utf-8")
    assert (target / ".nojekyll").is_file()
    assert not (target / f".{SCENE}.tmp").exists() and not (target / f".{SCENE}.old").exists()
    n = sum(p.stat().st_size for p in (rd / "site").rglob("*") if p.is_file())
    want = {"run": RUN, "deployed": "2026-12-16T12:00:00", "bytes": n, "files": 4, "description": DESC,
            "url": f"{URL}{SCENE}/"}
    assert entry == want
    record = json.loads((target / DP.RECORD_FILE).read_text(encoding="utf-8"))
    assert record == {"schema_version": 1, "scenes": {SCENE: want}}
    index = (target / "index.html").read_text(encoding="utf-8")
    assert DP.INDEX_MARKER in index and f'href="{SCENE}/"' in index and DESC in index and "2026-12-16" in index
    hist = [json.loads(x) for x in (rd / DP.HISTORY_FILE).read_text(encoding="utf-8").splitlines()]
    assert hist == [{"deployed": "2026-12-16T12:00:00", "target_dir": target.as_posix(), "scene": SCENE,
                     "url": f"{URL}{SCENE}/", "bytes": n}]
    text = "\n".join(lines)
    assert "第一次部署這個場景" in text and f"網址：{URL}{SCENE}/" in text
    assert f"git add -A {SCENE} index.html {DP.RECORD_FILE} .nojekyll" in text and "git push" in text
    assert lines[-1].startswith(f"  cd {target}")


def test_deploy_room_site(project: ProjectPaths, target: Path) -> None:
    """M7e：教室場景的 site/ 多一個可走範圍，部署時一起複製；少了它就不部署。"""
    rd = make_export(project, walk=True)
    entry, _ = run_deploy(project, target)
    dest = target / SCENE
    wf = f"assets/{SCENE}_walkable.json"
    assert wf in listing(dest) and entry["files"] == 5
    assert (dest / wf).read_text(encoding="utf-8") == '{"rows": ["01"]}'
    (rd / "site" / wf).unlink()
    with pytest.raises(InputError, match="不完整"):
        run_deploy(project, target)


def test_redeploy(project: ProjectPaths, target: Path) -> None:
    rd1 = make_export(project, RUN, size=1000)
    run_deploy(project, target)
    (target / "other").mkdir()                                     # 另一個 gs3d 部署的場景
    (target / "other" / "index.html").write_text("x", encoding="utf-8")
    record = json.loads((target / DP.RECORD_FILE).read_text(encoding="utf-8"))
    record["scenes"]["other"] = {"run": "run_20261201_000000", "deployed": "2026-12-01T00:00:00",
                                 "description": "另一個"}
    (target / DP.RECORD_FILE).write_text(json.dumps(record), encoding="utf-8")
    (target / SCENE / "stale.txt").write_text("舊的", encoding="utf-8")   # 換掉時一起消失
    rd2 = make_export(project, RUN2, size=3000)
    entry, lines = run_deploy(project, target)
    assert entry["run"] == RUN2 and (target / SCENE / "assets" / f"{SCENE}.splat").stat().st_size == 3000
    assert not (target / SCENE / "stale.txt").exists() and (target / "other" / "index.html").exists()
    assert any(f"換掉目前部署的 {RUN}" in x for x in lines)
    record = json.loads((target / DP.RECORD_FILE).read_text(encoding="utf-8"))
    assert sorted(record["scenes"]) == ["other", SCENE] and record["scenes"][SCENE]["run"] == RUN2
    index = (target / "index.html").read_text(encoding="utf-8")
    assert 'href="other/"' in index and f'href="{SCENE}/"' in index
    entry, _ = run_deploy(project, target, RUN)                    # 指定較舊的 run（不是 latest）
    assert entry["run"] == RUN and (target / SCENE / "assets" / f"{SCENE}.splat").stat().st_size == 1000
    assert len((rd1 / DP.HISTORY_FILE).read_text(encoding="utf-8").splitlines()) == 2
    assert len((rd2 / DP.HISTORY_FILE).read_text(encoding="utf-8").splitlines()) == 1


def test_dry_run_writes_nothing(project: ProjectPaths, target: Path) -> None:
    rd = make_export(project)
    before = listing(target)
    entry, lines = run_deploy(project, target, dry_run=True)
    assert entry is None and listing(target) == before
    assert not (rd / DP.HISTORY_FILE).exists() and not (project.workspace / DP.LOCK_FILE).exists()
    text = "\n".join(lines)
    assert "試跑" in text and f"assets/{SCENE}.splat" in text and "git push" not in text


# ---------------------------------------------------------------- 拒絕
def test_target_refusals(project: ProjectPaths, tmp_path: Path) -> None:
    make_export(project)
    with pytest.raises(ConfigError, match=r"deploy\.target_dir"):
        DP.deploy(project, cfg_of(None), SCENE)
    with pytest.raises(InputError, match="不存在"):
        DP.deploy(project, cfg_of(tmp_path / "nope"), SCENE)
    inside = project.root / "pages"
    inside.mkdir()
    with pytest.raises(InputError, match="不能在本專案裡面"):
        DP.deploy(project, cfg_of(inside), SCENE)
    with pytest.raises(InputError, match="不能包含本專案"):
        DP.deploy(project, cfg_of(tmp_path), SCENE)
    repo = tmp_path / "course"
    (repo / ".git").mkdir(parents=True)
    (repo / "site").mkdir()
    with pytest.raises(InputError, match="git 儲存庫"):
        DP.deploy(project, cfg_of(repo / "site"), SCENE)
    assert listing(inside) == [] and listing(repo / "site") == []
    with pytest.raises(ValidationError):
        DeployConfig(target_dir="pages", base_url=None)                       # 相對路徑
    with pytest.raises(ValidationError):
        DeployConfig(target_dir="/x", base_url="javascript:alert(1)")
    assert DeployConfig(target_dir="~/gs3d-pages", base_url=None).target_dir == "~/gs3d-pages"
    assert load_config(project).model.pipeline.deploy == DeployConfig(target_dir=None, base_url=None)


def test_export_refusals(project: ProjectPaths, target: Path, tmp_path: Path) -> None:
    before = listing(target)
    with pytest.raises(InputError, match="latest"):
        DP.deploy(project, cfg_of(target), SCENE)                             # 還沒有 export
    with pytest.raises(InputError, match="run 名稱"):
        DP.deploy(project, cfg_of(target), SCENE, "../run_20261216_100000")
    with pytest.raises(InputError, match="場景名稱"):
        DP.deploy(project, cfg_of(target), "../x")
    make_export(project, RUN, status="failed")
    with pytest.raises(InputError, match="要 passed"):
        DP.deploy(project, cfg_of(target), SCENE)
    rd = make_export(project, RUN2)
    (rd / "site" / ".nojekyll").unlink()
    with pytest.raises(InputError, match="不完整"):
        DP.deploy(project, cfg_of(target), SCENE)
    (rd / "stats.json").write_text(json.dumps({"splat": f"{SCENE}.splat", "site": None}), encoding="utf-8")
    with pytest.raises(InputError, match="沒有 site/"):
        DP.deploy(project, cfg_of(target), SCENE)
    run3 = "run_20261216_120000"                                             # 匯入的 run：工作區內的符號連結
    real = make_export(project, run3, base=tmp_path / "orig", latest=False)
    (step_dir(project.runs_dir, "export", SCENE) / run3).symlink_to(real)
    with pytest.raises(InputError, match="匯入"):
        DP.deploy(project, cfg_of(target), SCENE, run3)
    assert listing(target) == before and not (real / DP.HISTORY_FILE).exists()


def test_existing_and_size_refusals(project: ProjectPaths, target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_export(project, size=5000)
    (target / SCENE).mkdir()
    (target / SCENE / "mine.txt").write_text("使用者的檔案", encoding="utf-8")
    with pytest.raises(InputError, match="不是 gs3d 部署的"):
        DP.deploy(project, cfg_of(target), SCENE)
    (target / SCENE / "mine.txt").unlink()
    (target / SCENE).rmdir()
    monkeypatch.setattr(DP, "MAX_FILE_BYTES", 4000)
    with pytest.raises(InputError, match="100 MiB"):
        DP.deploy(project, cfg_of(target), SCENE)
    monkeypatch.setattr(DP, "MAX_FILE_BYTES", 10 ** 9)
    (target / "big.bin").write_bytes(b"\0" * 2000)                             # 其他檔案也算進網站大小
    monkeypatch.setattr(DP, "MAX_SITE_BYTES", 6000)
    with pytest.raises(InputError, match="1 GB"):
        DP.deploy(project, cfg_of(target), SCENE)
    (target / ".git" / "pack.bin").write_bytes(b"\0" * 5000)                  # .git 不算進網站大小
    (target / "big.bin").unlink()
    before = listing(target)
    monkeypatch.setattr(DP.shutil, "disk_usage", lambda p: SimpleNamespace(free=100))
    with pytest.raises(InputError, match="剩餘空間"):
        DP.deploy(project, cfg_of(target), SCENE)
    assert listing(target) == before


def test_lock(project: ProjectPaths, target: Path) -> None:
    make_export(project)
    with DP.deploy_lock(project), pytest.raises(RunStateError, match="另一個部署"):
        DP.deploy(project, cfg_of(target), SCENE)
    assert not (target / SCENE).exists()
    run_deploy(project, target)                                                # 鎖釋放後可以部署
    assert (target / SCENE).is_dir()


# ---------------------------------------------------------------- 提醒
def test_warnings(project: ProjectPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_export(project, size=3000)
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "index.html").write_text("<h1>我自己的首頁</h1>", encoding="utf-8")
    monkeypatch.setattr(DP, "WARN_FILE_BYTES", 2000)
    lines: list[str] = []
    DP.deploy(project, cfg_of(plain, base_url=None), SCENE, out=lines.append, now=NOW)
    text = "\n".join(lines)
    assert "不是 git 儲存庫" in text and "50 MiB" in text and "不更新首頁" in text
    assert "git add" not in text and "未設定 deploy.base_url" in text
    assert (plain / "index.html").read_text(encoding="utf-8") == "<h1>我自己的首頁</h1>"
    assert json.loads((plain / DP.RECORD_FILE).read_text(encoding="utf-8"))["scenes"][SCENE]["url"] is None
    plan = DP.plan_deploy(project, cfg_of(plain), SCENE)
    assert not plan.write_index and " index.html " not in plan.git_command()


def test_render_index_escapes() -> None:
    html = DP.render_index({"scenes": {"a_1": {"description": "<script>", "deployed": "2026-12-16T12:00:00"}}})
    assert "&lt;script&gt;" in html and "<script>" not in html and DP.INDEX_MARKER in html
    assert "還沒有場景" in DP.render_index({"scenes": {}})


# ---------------------------------------------------------------- 網頁的部署頁
def test_overview(project: ProjectPaths, target: Path) -> None:
    ov = DP.deploy_overview(project, cfg_of(None))
    assert ov["target"]["ok"] is False and "deploy.target_dir" in ov["target"]["error"] and ov["scenes"] == []
    make_export(project, RUN, status="failed")
    rd = make_export(project, RUN2)
    ov = DP.deploy_overview(project, cfg_of(target))
    assert ov["target"]["ok"] and ov["target"]["is_git"] and ov["target"]["site_bytes"] == 0
    (s,) = ov["scenes"]
    assert s["scene"] == SCENE and s["deployed"] is None
    assert [(r["run"], r["status"], r["is_latest"], r["imported"]) for r in s["runs"]] == \
        [(RUN2, "passed", True, False), (RUN, "failed", False, False)]
    run_deploy(project, target)
    ov = DP.deploy_overview(project, cfg_of(target))
    n = sum(p.stat().st_size for p in (rd / "site").rglob("*") if p.is_file())
    assert ov["scenes"][0]["runs"][0]["bytes"] == n and ov["scenes"][0]["deployed"]["run"] == RUN2
    assert ov["target"]["site_bytes"] > n


# ---------------------------------------------------------------- CLI
def _g(project: ProjectPaths) -> list[str]:
    return ["--root", str(project.root), "--workspace", str(project.workspace)]


def set_target(project: ProjectPaths, target: Path) -> None:
    p = project.config_dir / "pipeline.yaml"
    text = p.read_text(encoding="utf-8")
    assert text.count("  target_dir: null") == 1
    p.write_text(text.replace("  target_dir: null", f"  target_dir: {target}"), encoding="utf-8")


def test_cli_deploy(project: ProjectPaths, target: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_export(project)
    assert main([*_g(project), "deploy", "--scene", SCENE]) == 1
    assert "deploy.target_dir" in capsys.readouterr().err
    set_target(project, target)
    assert main([*_g(project), "deploy", "--scene", SCENE, "--dry-run"]) == 0
    assert "試跑" in capsys.readouterr().out and not (target / SCENE).exists()
    assert main([*_g(project), "deploy", "--scene", SCENE, "--run", RUN]) == 0
    out = capsys.readouterr().out
    assert "已部署" in out and "git push" in out and (target / SCENE / "index.html").is_file()
    assert main([*_g(project), "deploy", "--scene", SCENE, "--run", "run_20990101_000000"]) == 1
    assert "找不到" in capsys.readouterr().err


# ---------------------------------------------------------------- 網頁：工作與路由
def test_build_deploy(project: ProjectPaths) -> None:
    make_export(project)
    spec = JB.build_spec(project, {"kind": "deploy", "scene": SCENE, "run": RUN, "dry_run": True})
    assert spec.args == ("deploy", "--scene", SCENE, "--run", RUN, "--dry-run") and not spec.queued
    spec = JB.build_spec(project, {"kind": "deploy", "scene": SCENE})
    assert spec.command == f"gs3d deploy --scene {SCENE}" and spec.kind == "deploy" and not spec.queued
    with pytest.raises(JB.JobError, match="export 沒有 run"):
        JB.build_deploy(project, {"scene": SCENE, "run": RUN2})
    with pytest.raises(JB.JobError, match="export 沒有 run"):
        JB.build_deploy(project, {"scene": SCENE, "run": "../x"})
    with pytest.raises(JB.JobError, match="--set"):
        JB.build_deploy(project, {"scene": SCENE, "sets": ["a=1"]})
    with pytest.raises(JB.JobError, match="沒有場景設定檔"):
        JB.build_deploy(project, {"scene": "nope"})
    with pytest.raises(JB.JobError, match=re.escape("dry_run 要是 true / false")):
        JB.build_deploy(project, {"scene": SCENE, "dry_run": "yes"})


def test_deploy_routes(project: ProjectPaths) -> None:
    seen: list[list[str]] = []

    def fake(paths: ProjectPaths, args: Any) -> list[str]:
        seen.append(list(args))
        return [sys.executable, "-c", "print('ok')"]

    client = create_app(project, queue=JB.JobQueue(project, command_for=fake)).test_client()
    make_export(project)
    d = client.get("/api/deploy").get_json()
    assert d["target"]["ok"] is False and d["scenes"][0]["scene"] == SCENE
    body = {"kind": "deploy", "scene": SCENE, "run": RUN, "dry_run": True}
    assert client.post("/api/jobs", json=body).status_code == 403                    # 沒有 X-Gs3d
    r = client.post("/api/jobs", json=body, headers=H).get_json()
    assert r["kind"] == "deploy" and r["state"] == "finished" and r["exit_code"] == 0 and r["log"] == ["ok"]
    assert seen == [["deploy", "--scene", SCENE, "--run", RUN, "--dry-run"]] and r["related"] == []
    r = client.post("/api/jobs", json={**body, "dry_run": False}, headers=H).get_json()
    assert r["state"] == "finished" and not r["queued"]                              # 不排隊（決定 6）
    with pytest.raises(JB.JobError, match=r"不能停止|已結束"):
        JB.JobQueue(project).stop_job(r["job"])
