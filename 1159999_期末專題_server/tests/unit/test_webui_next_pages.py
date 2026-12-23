"""新網站的排程、結果、資料、參數說明（M10b，PLAN.md 第 5.27 節 H）。

- 參數說明檔和 schema.py 的可調參數完全一致：新增參數而沒有寫說明時，這裡會失敗。
- 排程、結果、資料的內容以 tmp_path 裡的假 run 測試，不碰本專案的 workspace/。

程式來源：
  ① pytest；Flask test_client；Python 標準函式庫 json、os、re
  ③ 自行撰寫（M10b，2026-12-20）
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from conftest import REAL_CONFIGS, SCENE
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, STEPS
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import list_runs
from gs3d_pipeline.webui import overview as OV
from gs3d_pipeline.webui import param_help as PH
from gs3d_pipeline.webui import phrases as PR
from gs3d_pipeline.webui import preview as PV
from gs3d_pipeline.webui import readers as RD

A, B = "run_20261216_100000", "run_20261217_100000"
REAL = ProjectPaths.discover(REAL_CONFIGS.parent)


def _json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def make_run(project: ProjectPaths, step: str, run: str = A, *, latest: bool = True, status: str = "passed",
             upstream: dict[str, str] | None = None, checks: list[dict[str, Any]] | None = None,
             stats: dict[str, Any] | None = None, scene: str = SCENE) -> Path:
    info = next(s for s in STEPS if s.name == step)
    rd = project.runs_dir / info.dir_name / scene / run
    created = datetime.strptime(run[4:], "%Y%m%d_%H%M%S").isoformat()
    _json(rd / "manifest.json", {"status": status, "exit_code": 0, "created": created, "pid": os.getpid(),
                                 "environment": {"hostname": os.uname().nodename},
                                 "upstream": {k: {"run": v} for k, v in (upstream or {}).items()}})
    _json(rd / "checks.json", {"passed": True, "checks": checks or []})
    _json(rd / "stats.json", stats or {})
    _json(rd / "timing.json", {"total_s": 60.0})
    if latest:
        (rd.parent / "latest.txt").write_text(run + "\n", encoding="utf-8")
    return rd


@pytest.fixture
def client(project: ProjectPaths) -> Any:
    shutil.copy(REAL_CONFIGS / PH.HELP_FILE, project.config_dir / PH.HELP_FILE)
    return PV.create_preview_app(project).test_client()


# ---------------------------------------------------------------- 參數說明
def test_every_parameter_has_help() -> None:
    assert PH.help_errors(PH.load_help(REAL), PH.schema_fields()) == []


def test_schema_fields() -> None:
    f = PH.schema_fields()
    assert f["params.preprocess.video.max_per_cam"] == PH.FieldSpec("int", minimum=0)
    assert f["params.sfm.min_registered_ratio"] == PH.FieldSpec("float", 0.0, 1.0)
    assert f["pipeline.colmap.use_gpu"].choices == ("auto", "true", "false")
    assert f["scene.train_preset"].optional and f["scene.train_preset"].kind == "text"
    assert f["scene.crop"].kind == "structure"
    assert f["scene.viewer.fov_deg"].maximum == 110.0
    assert f["pipeline.trainer.command"].kind == f["params.evaluate.dim_percentile"].kind == "list"
    assert not [k for k in f if k.startswith(("pipeline.pi", "pipeline.deploy")) or k == "scene.name"]


def test_help_errors_found() -> None:
    fields, good = PH.schema_fields(), PH.load_help(REAL)
    key = "params.sfm.use_rig"

    def errors(change: Any) -> str:
        data = copy.deepcopy(good)
        change(data["params"])
        return "\n".join(PH.help_errors(data, fields))

    assert f"缺少說明：{key}" in errors(lambda p: p.pop(key))
    assert "schema 沒有這個參數：params.sfm.nope" in errors(lambda p: p.update({"params.sfm.nope": p[key]}))
    assert "enabled 與 disabled" in errors(lambda p: p[key].pop("enabled"))
    assert "不認得的欄位 typo" in errors(lambda p: p[key].update(typo="x"))
    assert "沒有這個步驟" in errors(lambda p: p[key].update(rerun="nope"))
    assert "options" in errors(lambda p: p["scene.type"]["options"].pop("room"))


def test_params_api(client: Any) -> None:
    sections = client.get("/api/next/params").get_json()["sections"]
    params = {p["key"]: p for s in sections for p in s["params"]}
    assert set(params) == set(PH.schema_fields())
    p = params["params.train.max_steps_scaler"]
    assert (p["level"], p["rerun"], p["rerun_title"], p["has_default"]) == ("common", "train", "訓練 3D 模型", True)
    assert isinstance(p["default"], (int, float))
    assert params["scene.crop"]["rerun"] == "cleanup"             # 改保留範圍不用重新訓練
    assert not params["scene.crop"]["has_default"]
    assert 5 <= sum(p["level"] == "common" for p in params.values()) <= 20


# ---------------------------------------------------------------- 白話說明
def test_phrases() -> None:
    assert {s.name for s in STEPS} == set(PR.STEP_TEXT)
    assert PR.check_text("測試視角 PSNR").title == "畫面還原度（PSNR）"
    assert PR.check_text("相機間距尺度 cam0–cam2（獨立檢查）").title == "相機間距"
    assert PR.check_text("沒有寫到的檢查") == PR.CheckText("沒有寫到的檢查", "")
    images = [p for s in STEPS if s.name in PIPELINE_ORDER for p, kind in s.outputs if kind == "image"]
    assert not [p for p in images if PR.image_text(p) == p]       # 每一種檢查圖都有標題


# ---------------------------------------------------------------- 排程
def make_mapper(project: ProjectPaths, use_rig: str = "false") -> Path:
    rd = make_run(project, "sfm", latest=False, status="running")
    _json(rd / "status.json", {"state": "running", "stage": OV.MAPPER_STAGE, "progress": None, "message": ""})
    (rd / "config_used.yaml").write_text(                          # 格式同 runtime/context.py：設定在 config 底下
        f"step: sfm\nconfig:\n  params:\n    sfm:\n      use_rig: {use_rig}\n", encoding="utf-8")
    (rd / "input_images.csv").write_text("name\n" + "x\n" * 8, encoding="utf-8")
    (rd / "logs").mkdir()
    (rd / "logs" / "mapper.log").write_text(
        "a] Registering image #3 (num_reg_frames=5)\nb] Registering image #9 (num_reg_frames=6)\n"
        "c] => Image sees 9\n", encoding="utf-8")
    return rd


def test_mapper_progress(project: ProjectPaths) -> None:
    def progress(rd: Path) -> tuple[Any, Any]:
        p = OV.mapper_progress(rd)
        assert p is not None
        return p["done"], p["total"]

    rd = make_mapper(project)
    assert progress(rd) == (6, 8)
    (rd / "logs" / "mapper.log").write_text("開始\n", encoding="utf-8")
    assert OV.mapper_progress(rd) is None
    shutil.rmtree(project.runs_dir / "08_sfm")
    assert progress(make_mapper(project, use_rig="true")) == (6, None)      # rig：一個 frame 是一組，不是一張


def test_mapper_idle_note(project: ProjectPaths) -> None:
    """整體校正時張數會停很久：說明原因，不要讓人以為當掉。"""
    rd = make_mapper(project)
    now = datetime.now()
    [r] = [x for x in list_runs(project) if x.step == "sfm"]
    assert "整體校正" not in OV.running_entry(project, r, now)["note"]
    old = now.timestamp() - 1800
    os.utime(rd / "logs" / "mapper.log", (old, old))
    assert "30 分鐘沒有增加" in OV.running_entry(project, r, now)["note"]


def test_queue_api(project: ProjectPaths, client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    info = {"gpus": None, "gpu_apps": None, "disk": {"free_bytes": 1}, "time": ""}
    monkeypatch.setattr(RD, "system_info", lambda paths: info)     # 不執行 nvidia-smi
    make_mapper(project)
    make_run(project, "ingest", status="failed")
    _json(project.workspace / "jobs" / "job_20261218_100000" / "job.json",
          {"kind": "pipeline", "scene": SCENE, "created": "2026-12-18T10:00:00"})
    q = client.get("/api/next/queue").get_json()
    [r] = q["running"]
    assert (r["scene"], r["index"], r["n_steps"]) == (SCENE, 3, 8)
    assert r["progress"] == 0.75 and r["message"] == "已完成 6 / 8 張"
    assert [(x["step"], x["status_text"], x["seconds"]) for x in q["recent"]] == [("ingest", "有項目未達標", 60.0)]
    assert [(x["title"], x["state"]) for x in q["queued"]] == [("重建", "queued")]
    assert q["titles"][SCENE] == "單元測試用的合成場景"


def test_running_scripts(project: ProjectPaths, tmp_path: Path) -> None:
    ws = project.workspace
    (ws / "x_logs").mkdir(parents=True)
    (ws / "x_run.sh").write_text("#!/usr/bin/env bash\n# 測試腳本（PLAN.md 第 1 節）\n# workspace/x_logs/\n",
                                 encoding="utf-8")
    (ws / "x_logs" / "summary.txt").write_text("[2026-12-18 10:00:00] 開始\n[2026-12-18 11:00:00] 等待別的工作\n",
                                               encoding="utf-8")

    def proc(pid: int, *argv: str) -> None:
        d = tmp_path / "proc" / str(pid)
        d.mkdir(parents=True)
        (d / "cmdline").write_bytes("\0".join(argv).encode() + b"\0")
        (d / "cwd").symlink_to(project.root)

    script = "workspace/x_run.sh"
    proc(10, "bash", script, "all")
    proc(11, "bash", script, "all")                                # | tee 的子程序：只列一次
    proc(12, "tmux", "new", "bash", script)
    proc(13, "bash", "/somewhere/else.sh")
    proc(14, "vim", script)
    (tmp_path / "proc" / "15").mkdir()                             # 讀不到 cmdline
    assert OV.running_scripts(project, tmp_path / "proc") == [
        {"name": "x_run.sh", "title": "測試腳本", "last": "等待別的工作", "when": "2026-12-18 11:00:00",
         "waiting": True}]


# ---------------------------------------------------------------- 結果
def make_results(project: ProjectPaths) -> None:
    """A 是目前採用的一條；B 的 sfm 比較新、也是 latest，但網頁模型不是用它做的。"""
    checks = [{"name": "測試視角 PSNR", "ok": False, "detail": "24 dB"},
              {"name": "訓練時間", "ok": False, "warn_only": True, "detail": "461 分鐘"}]
    make_run(project, "ingest", A, checks=[{"name": "時間戳遞增", "ok": True}])
    make_run(project, "ingest", B, checks=[{"name": "時間戳遞增", "ok": False, "detail": "第 3 張"}])
    make_run(project, "preprocess", A, upstream={"ingest": f"{A},{B}"})
    make_run(project, "sfm", A, upstream={"preprocess": A},
             stats={"n_registered": 9, "n_input_images": 10, "mean_reproj_px": 1.122})
    make_run(project, "sfm", B, upstream={"preprocess": A}, stats={"n_registered": 1, "n_input_images": 10})
    make_run(project, "align", A, upstream={"sfm": A}, stats={"square_err_pct": 0.01})
    rd = make_run(project, "train", A, upstream={"align": A}, checks=checks, status="failed",
                  stats={"psnr": 24.49, "ssim": 0.85, "lpips": 0.4, "n_images": 10, "train_minutes": 461.0})
    (rd / "val_compare.jpg").write_bytes(b"\xff\xd8jpg")
    make_run(project, "train", B, latest=False, stats={"psnr": 25.0, "n_images": 20})
    make_run(project, "train", "run_20261218_100000", latest=False, stats={"dry_run": True})
    make_run(project, "cleanup", A, upstream={"train": A, "align": A})
    make_run(project, "evaluate", A, upstream={"cleanup": A},
             stats={"object": {"length_mm": 301.3, "width_mm": 225.1, "height_mm": 60.3}})
    make_run(project, "export", A, upstream={"cleanup": A})


def test_results_api(project: ProjectPaths, client: Any) -> None:
    make_results(project)
    assert client.get("/api/next/results").get_json()["scenes"] == [
        {"scene": SCENE, "title": "單元測試用的合成場景"}]
    r = client.get(f"/api/next/results/{SCENE}").get_json()
    steps = {s["step"]: s for s in r["steps"]}
    assert list(steps) == list(PIPELINE_ORDER) and r["missing"] == []
    assert steps["sfm"]["runs"] == [A]                             # 跟著上游紀錄，不是 latest
    assert steps["ingest"]["runs"] == [A, B] and steps["ingest"]["seconds"] == 120.0
    assert [(c["state"], c["detail"]) for c in steps["ingest"]["checks"]] == [("fail", "第 3 張")]   # 留下最差的
    assert [c["state"] for c in steps["train"]["checks"]] == ["fail", "warn"]
    assert [i["title"] for i in steps["train"]["images"]] == ["實拍（左）與模型畫面（右）"]
    assert {x["title"]: (x["value"], x["state"]) for x in r["highlights"]} == {
        "畫面還原度": ("24.5 dB", "fail"), "找到位置的影像": ("90%", "none"), "相機位置誤差": ("1.12 像素", "none"),
        "尺寸誤差": ("0.01%", "none"), "最大物品的大小": ("30.1 × 22.5 × 6.0 公分", "none")}
    assert [(t["run"], t["current"]) for t in r["trainings"]] == [(B, False), (A, True)]
    image = steps["train"]["images"][0]["path"]
    assert client.get(f"/files/{image}").status_code == 200
    assert client.get("/files/runs/10_train/x.ply").status_code == 404
    assert client.get("/files/../secret.txt").status_code == 404
    for name in ("nope", ".."):
        assert client.get(f"/api/next/results/{name}").status_code == 404


def test_results_incomplete(project: ProjectPaths, client: Any) -> None:
    make_run(project, "ingest")
    r = client.get(f"/api/next/results/{SCENE}").get_json()
    assert (len(r["steps"]), len(r["missing"]), r["highlights"], r["trainings"]) == (1, 7, [], [])


# ---------------------------------------------------------------- 資料
def test_data_api(project: ProjectPaths, client: Any) -> None:
    assert client.get("/api/next/data").get_json() == {"scenes": []}
    for name, created in (("20261216_100000", "2026-12-16T10:00:00"), ("20261217_100000", "2026-12-17T10:00:00")):
        d = project.workspace / "incoming" / SCENE / name
        _json(d / "session.json", {"scene": SCENE, "mode": "video", "created": created, "cameras": [0, 1, 2, 3]})
    _json(d / "session_summary.json", {"duration_s": 90.0})
    rd = make_run(project, "ingest", stats={"scene": SCENE, "session": "20261216_100000"})
    (rd / "contact_sheet_p01.jpg").write_bytes(b"\xff\xd8jpg")
    [g] = client.get("/api/next/data").get_json()["scenes"]
    assert (g["scene"], g["title"]) == (SCENE, "單元測試用的合成場景")
    got = [(s["session"], s["duration_s"], s["ended"], s["ingested"], bool(s["contact_sheet"])) for s in g["sessions"]]
    assert got == [("20261217_100000", 90.0, True, False, False), ("20261216_100000", None, False, True, True)]


# ---------------------------------------------------------------- 網頁檔案
def test_page_scripts() -> None:
    """import 的檔案與名稱都存在；用到的 id 都在 index.html；選單的每一頁都有對應的程式。"""
    html = (PV.APP_DIR / "index.html").read_text(encoding="utf-8")
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    for f in PV.APP_DIR.glob("*.js"):
        src = f.read_text(encoding="utf-8")
        assert set(re.findall(r'getElementById\("([^"]+)"\)', src)) <= ids, f.name
        for names, rel in re.findall(r'import \{([^}]+)\} from "(\./[^"]+)"', src):
            target = (f.parent / rel).read_text(encoding="utf-8")
            for n in (x.strip() for x in names.split(",")):
                pattern = rf"export (?:async )?(?:function|const|class) {re.escape(n)}\b"
                assert re.search(pattern, target), f"{f.name}：{n}"
        assert "innerHTML" not in re.sub(r"//.*", "", src), f.name          # 內容一律以文字放入
    app = (PV.APP_DIR / "app.js").read_text(encoding="utf-8")
    pages = set(re.findall(r"^  (\w+): \{ title:", app, re.MULTILINE))
    assert pages == set(re.findall(r'data-page="(\w+)"', html))
