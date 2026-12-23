"""看懂訓練與結果（M11c，PLAN.md 第 5.31 節 O）：訓練曲線、完成時刻、失敗說明、版本比較的路由、品質地圖的計算。

全部只寫入 tmp_path，不碰本專案的 workspace/。

程式來源：
  ① pytest；NumPy；Flask test_client；Python 標準函式庫 json、math
  ② 本專題既有測試：test_webui_next_schedule.py 的 make_all、make_run、make_site、Desk（假的 run 與排程）
  ③ 自行撰寫（M11c，2026-12-23）
"""

from __future__ import annotations

import json
import math
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from test_webui_next_schedule import SIZE, A, B, Desk, make_all, make_run, make_site, plan_of

from conftest import REAL_CONFIGS, SCENE
from gs3d_pipeline.core import colmap_model as CM
from gs3d_pipeline.core.gs_ply import Gaussians, write_ply
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import failures as FL
from gs3d_pipeline.webui import param_help as PH
from gs3d_pipeline.webui import preview as PV
from gs3d_pipeline.webui import progress as PG
from gs3d_pipeline.webui import quality_map as QM
from gs3d_pipeline.webui import rebuild as RB
from gs3d_pipeline.webui import schedule as SD
from gs3d_pipeline.webui.readers import NotFound


@pytest.fixture(autouse=True)
def _params(project: ProjectPaths) -> None:
    shutil.copy(REAL_CONFIGS / PH.HELP_FILE, project.config_dir / PH.HELP_FILE)


# ================================================================ COLMAP 二進位檔
def model() -> CM.Model:
    images = {i: CM.Image(i, np.array([1.0, 0, 0, 0]), np.array([-0.5 * i, -1.0, 0.0]), 1, f"img_{i:02d}.jpg",
                          np.array([[1.0, 2.0], [3.0, 4.0]]), np.array([7, -1])) for i in (1, 2)}
    points = {k: CM.Point3D(k, np.array([k, 0.5, 2.0]), np.array([1, 2, 3]), 0.5, [(1, 0)] * k) for k in (2, 7)}
    return CM.Model({1: CM.Camera(1, "PINHOLE", 64, 48, np.array([50.0, 50, 32, 24]))}, images, points)


def test_colmap_partial_readers(tmp_path: Path) -> None:
    CM.write_model_bin(model(), tmp_path)
    assert CM.read_cameras_bin(tmp_path / "cameras.bin")[1].width == 64
    first, second = CM.iter_images_bin(tmp_path / "images.bin")
    assert (first.name, second.name) == ("img_01.jpg", "img_02.jpg")
    assert first.xys.tolist() == [[1.0, 2.0]] and first.point3D_ids.tolist() == [7]       # 沒有三維點的不留
    assert second.center().tolist() == [1.0, 1.0, 0.0]
    ids, xyz = CM.read_points_xyz_bin(tmp_path / "points3D.bin")
    assert ids.tolist() == [2, 7] and xyz.tolist() == [[2.0, 0.5, 2.0], [7.0, 0.5, 2.0]]


# ================================================================ 訓練曲線與完成時刻
def loss_line(loss: float, step: int, total: int = 30000) -> str:
    return f"loss={loss:.3f}| sh degree=1| :   1%|#  | {step}/{total} [00:10<10:00, 30.0it/s]\r"


def test_log_curve_reads_only_new_lines(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    log.write_text(loss_line(0.5, 300) + "Step 600: Added 10 GSs. Now having 1000 GSs\n" + "loss=0.3", encoding="utf-8")
    c = PG.LogCurve(log)
    c.update()
    assert (c.view()["step"], c.view()["total"], c.view()["count"]) == (300, 30000, [[600, 1000]])
    with open(log, "a", encoding="utf-8") as f:                               # 補完寫到一半的那一行
        f.write(loss_line(0.3, 600).removeprefix("loss=0.3") + "Step 600: Pruned 5 GSs. Now having 995 GSs\n")
    c.update()
    v = c.view()
    assert [x[1] for x in v["loss"]] == [0.5, 0.3] and v["step"] == 600 and v["count"] == [[600, 995]]
    log.write_text(loss_line(0.9, 300), encoding="utf-8")                     # 檔案換掉（變短）：重新讀
    c.update()
    assert [x[1] for x in c.view()["loss"]] == [0.9] and c.view()["count"] == []


def test_training_view(project: ProjectPaths) -> None:
    rd = make_run(project, "train")
    with pytest.raises(NotFound):
        PG.training_view(project, SCENE, A)
    (rd / "logs").mkdir()
    (rd / "logs" / "gsplat_train.log").write_text(loss_line(0.5, 300), encoding="utf-8")
    (rd / "gsplat" / "stats").mkdir(parents=True)
    for step, psnr in ((14999, 25.5), (7499, 22.0)):
        (rd / "gsplat" / "stats" / f"val_step{step}.json").write_text(json.dumps({"psnr": psnr}), encoding="utf-8")
    evals = PG.training_view(project, SCENE, A)["evals"]
    assert [(e["step"], e["psnr"]) for e in evals] == [(7500, 22.0), (15000, 25.5)]
    with pytest.raises(NotFound):
        PG.training_view(project, SCENE, "../x")


def test_step_left() -> None:
    train = {"step": "train", "message": "訓練 3000/30000，已 10:00", "elapsed_s": 700}
    assert PG.step_left(train, None) == 5400                                  # 依目前的速度，不看過去的紀錄
    assert PG.step_left({**train, "message": "訓練 3/30000，已 00:10"}, 1000) == 300      # 剛開始：速度還不穩定
    assert PG.step_left({"step": "sfm", "elapsed_s": 40}, 100) == 60
    assert PG.step_left({"step": "sfm", "elapsed_s": 140}, 100) is None       # 比過去久：不猜
    assert PG.step_left({"step": "sfm", "elapsed_s": 40}, None) is None


def test_finish_time_of_job(project: ProjectPaths) -> None:
    make_all(project)                                                         # 每一步過去都是 60 秒
    now = datetime(2026, 12, 23, 10, 0)
    steps = ["train", "cleanup", "evaluate", "export"]
    job = {"scene": SCENE, "state": "running", "plan": {"steps": steps, "sets": []}}

    def entry(jobs: list[dict[str, Any]]) -> dict[str, Any]:
        q = {"running": [{"scene": SCENE, "step": "train", "message": "訓練 3000/30000，已 10:00", "elapsed_s": 600}]}
        PG.add_finish(project, q, jobs, now)
        return q["running"][0]

    e = entry([job])
    assert (e["finish_ts"], e["job_finish_ts"]) == (now.timestamp() + 5400, now.timestamp() + 5580)
    assert entry([])["job_finish_ts"] is None                                 # 從終端機跑的：只知道這一步
    (step_dir(project.runs_dir, "cleanup", SCENE) / A / "timing.json").unlink()
    e = entry([job])
    assert e["finish_ts"] and e["job_finish_ts"] is None and len(e["unknown"]) == 1


def test_other_users_are_only_a_total(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "11").mkdir()
    system = {"gpus": [], "gpu_apps": [{"pid": 11, "process_name": "x", "memory_used_mib": 900},
                                       {"pid": 12, "process_name": "y", "memory_used_mib": 50}]}     # 12 已經結束
    assert PG.hide_other_users(system, tmp_path) == {"gpus": [], "others_mib": 0.0}
    uid = tmp_path.stat().st_uid
    monkeypatch.setattr(PG.os, "getuid", lambda: uid + 1)
    assert PG.hide_other_users(system, tmp_path)["others_mib"] == 900
    assert PG.hide_other_users({"gpu_apps": None}, tmp_path)["others_mib"] == 0


# ================================================================ 失敗說明
OOM = "torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB"
DEAD = "Step 150000: Relocated 2993002 GSs.\nStep 150000: Added 0 GSs. Now having 3000000 GSs.\n"


def failed_run(project: ProjectPaths, step: str, error: str, log: str = "", code: int = 1,
               status: str = "error") -> None:
    rd = make_run(project, step, latest=False)
    (rd / "manifest.json").write_text(json.dumps({"status": status, "exit_code": code, "error": error,
                                                  "created": "2026-12-22T00:00:00"}), encoding="utf-8")
    (rd / "logs").mkdir()
    (rd / "logs" / "tool.log").write_text(log, encoding="utf-8")


@pytest.mark.parametrize(("step", "error", "log", "what", "changes"), [
    ("train", "外部程式失敗", DEAD + OOM, "模型壞掉了", True),                     # 記憶體用完是結果，不是原因
    ("train", "外部程式失敗", DEAD.replace("2993002", "900000") + OOM, "顯示卡的記憶體不夠", False),
    ("train", "訓練誤差變成無效數值（nan）", "", "訓練發散了", True),
    ("sfm", "外部程式失敗（結束碼 -9）", "", "程式被系統強制結束", False),
    ("sfm", "OSError: No space left on device", "", "硬碟滿了", False),
    ("sfm", "沒看過的錯誤", "", "執行時發生錯誤", False),
])
def test_failure_reasons(project: ProjectPaths, step: str, error: str, log: str, what: str, changes: bool) -> None:
    failed_run(project, step, error, log)
    out = FL.explain_run(project, SCENE, step, A)
    assert out["what"] == what and out["why"] and out["advice"] and error in out["raw"]
    assert out["changes"] == ({RB.PRESET_KEY: FL.SAFE_PRESET} if changes else {})


def test_failure_of_interrupted_and_checks(project: ProjectPaths) -> None:
    failed_run(project, "sfm", "KeyboardInterrupt", code=130)
    assert FL.explain_run(project, SCENE, "sfm", A)["what"] == "中途停止了"
    failed_run(project, "align", "", code=2, status="failed")
    checks = [{"name": "必要的", "ok": False, "required": True, "detail": "3 < 10"}, {"name": "品質", "ok": False},
              {"name": "好的", "ok": True}]
    (step_dir(project.runs_dir, "align", SCENE) / A / "checks.json").write_text(
        json.dumps({"passed": False, "checks": checks}), encoding="utf-8")
    out = FL.explain_run(project, SCENE, "align", A)
    assert [(c["title"], c["detail"]) for c in out["checks"]] == [("必要的", "3 < 10")]
    make_run(project, "cleanup")
    for step, run in (("cleanup", A), ("sfm", B), ("nope", A), ("sfm", "..")):           # 通過的、不存在的
        with pytest.raises(NotFound):
            FL.explain_run(project, SCENE, step, run)


def test_failure_of_job(project: ProjectPaths) -> None:
    failed_run(project, "train", OOM)
    job = {"job": "job_x", "scene": SCENE, "state": "error", "created": "2026-12-22T00:00:00",
           "version": {"message": "停在訓練", "results": {"align": {"status": "passed", "runs": [B]},
                                                      "train": {"status": "error", "runs": [A]}}}}
    out = FL.explain_job(project, job)
    assert (out["job"], out["step"], out["what"]) == ("job_x", "train", "顯示卡的記憶體不夠")
    out = FL.explain_job(project, {**job, "state": "lost", "version": None})             # 還沒開始就結束
    assert out["step"] is None and out["what"] == "中途停止了"


def test_retry_with_suggested_changes(project: ProjectPaths) -> None:
    desk = Desk(project)
    now = next(p["value"] for p in RB.form_view(project, SCENE)["params"] if p["key"] == RB.PRESET_KEY)
    other = "room" if now != "room" else "bilagrid_aa"
    a = str(desk.s.add(plan_of(project, quality="quick"))["job"])
    desk.settle()
    desk.finish(a, 1, "error")
    plan = desk.s.retry(a, {RB.PRESET_KEY: other})["plan"]
    assert plan["from_step"] == "train" and f"{RB.PRESET_KEY}={other}" in plan["sets"]
    assert [(c["key"], c["after"]) for c in plan["changes"]] == [(RB.PRESET_KEY, other)]
    only_export = plan_of(project, {SIZE: 50})
    with pytest.raises(RB.RebuildError, match="新增重建"):                       # 訓練的結果是沿用的，不能改訓練的參數
        RB.change_plan(project, only_export, {RB.PRESET_KEY: other})


# ================================================================ 路由
def test_routes(project: ProjectPaths) -> None:
    make_all(project)
    make_site(project, A)
    make_site(project, B)
    failed_run(project, "sfm", OOM)
    app = PV.create_preview_app(project, viewer_dir=REAL_CONFIGS.parent / "web_next",
                                scheduler=SD.Scheduler(project, busy=lambda p: None))
    client = app.test_client()
    got = client.get(f"/api/next/failure/{SCENE}/sfm/{A}").get_json()
    assert got["what"] == "顯示卡的記憶體不夠" and got["enabled"] is True
    got = client.get(f"/api/next/compare/{SCENE}/{A}/{B}").get_json()
    assert (got["a"]["run"], got["b"]["run"], got["shots"]) == (A, B, 0)
    assert len(client.get("/api/next/queue").get_json()["pipeline"]) == 8
    for url in (f"/api/next/failure/nope/sfm/{A}", "/api/next/failure/job_x", f"/api/next/training/{SCENE}/{A}",
                f"/api/next/compare/{SCENE}/{A}/run_20200101_000000", f"/pair/{SCENE}/{A}/{B}/0/a.jpg"):
        assert client.get(url).status_code == 404, url


# ================================================================ 品質地圖
def test_statistics() -> None:
    got = QM.group_median(np.array([0, 0, 0, 2]), np.array([5.0, 1.0, 3.0, 4.0]), 3)
    assert got[[0, 2]].tolist() == [3.0, 4.0] and math.isnan(got[1])
    assert QM.ranks(np.array([10.0, 20.0, 10.0])).tolist() == [1.5, 3.0, 1.5]
    x = np.arange(12.0)
    assert QM.spearman(x, x**3) == (pytest.approx(1.0), 12)                   # 只看順序，不用是直線
    assert QM.spearman(x, -x)[0] == pytest.approx(-1.0)
    assert QM.spearman(x[:5], x[:5]) == (None, 5) and QM.spearman(x, x * 0)[0] is None
    assert QM.angle_span(np.radians([350, 10])) == pytest.approx(20)          # 跨過 0 度
    assert QM.angle_span(np.radians([0, 90, 180, 270])) == pytest.approx(270)
    assert QM.angle_span(np.array([1.0])) == 0


def test_difference_ignores_brightness_but_not_blur() -> None:
    import cv2

    photo = np.random.default_rng(0).integers(40, 200, (64, 64)).astype(np.uint8)
    diff, detail = QM.difference_maps(photo, photo + 30)
    assert abs(float(np.median(diff))) < 0.01 and float(np.median(detail)) == pytest.approx(1, abs=0.01)
    diff, detail = QM.difference_maps(photo, cv2.GaussianBlur(photo, (9, 9), 2))
    assert float(np.median(diff)) > 0.3 and float(np.median(detail)) < 0.5


def test_grid() -> None:
    xyz = np.array([[-0.2, 0.0, 0.1], [0.7, 0.0, 0.6], [0.1, 9.0, 0.1]])
    g = QM.make_grid(xyz, 0.5, -1.0, 2.0)
    assert (g.nx, g.nz, g.j0, g.i0) == (3, 2, -1, 0)
    assert g.locate(xyz).tolist() == [0, 5, -1]                               # 第三點太高
    assert g.centers()[5].tolist() == [0.75, 0.75]


def test_quality_map(project: ProjectPaths) -> None:
    make_all(project)
    make_site(project, A)
    make_run(project, "train", n_train=5, test_every=2)
    train, align, cleanup = (step_dir(project.runs_dir, s, SCENE) / A for s in ("train", "align", "cleanup"))
    ids = np.arange(1, 31)
    xys = np.c_[ids + 10.0, ids + 5.0]
    qvec, tvec = np.array([1.0, 0, 0, 0]), np.array([-1.025, -1.0, -0.025])
    images = {i: CM.Image(i, qvec, tvec, 1, f"img_{i:02d}.jpg", xys, ids) for i in range(1, 11)}
    # test_every = 2：5 張訓練、5 張測試
    points = {int(k): CM.Point3D(int(k), np.array([0.02, 0.0, 0.02]), np.zeros(3, np.int64), 0.1, []) for k in ids}
    cameras = {1: CM.Camera(1, "PINHOLE", 64, 48, np.array([50.0, 50, 32, 24]))}
    CM.write_model_bin(CM.Model(cameras, images, points), align / "dataset" / "sparse" / "0")
    n = 5
    g = Gaussians(np.full((n, 3), 0.02), np.zeros((n, 3)), np.zeros((n, 45)), np.full(n, 5.0),
                  np.full((n, 3), math.log(0.01)), np.tile([1.0, 0, 0, 0], (n, 1)))
    write_ply(cleanup / "cleaned.ply", g)
    half = np.random.default_rng(0).integers(0, 255, (48, 64, 3)).astype(np.uint8)
    (train / "gsplat" / "renders").mkdir(parents=True)
    for i in range(5):
        imwrite(train / "gsplat" / "renders" / f"val_step99_{i:04d}.png", np.hstack([half, half]))

    out = QM.compute(project, project.root / "web" / "assets", SCENE, A)
    [cell] = out["cells"]
    assert (cell["i"], cell["j"], cell["points"], cell["photos"], cell["samples"]) == (0, 0, 5, 5, 150)
    assert cell["size_mm"] == pytest.approx(10, abs=0.01) and cell["density"] == pytest.approx(2000)
    assert cell["distance_m"] == pytest.approx(1.0) and cell["span_deg"] == pytest.approx(0)
    assert cell["error"] == pytest.approx(0, abs=1e-3) and cell["detail"] == pytest.approx(1, abs=1e-3)
    assert json.loads(QM.cache_path(project, SCENE, A).read_text(encoding="utf-8"))["type"] == "object"
    assert "點的大小" in QM.report(out)
    view = QM.map_view(project, SCENE, A)                                     # 物品場景：不分級、不給建議
    assert view["ready"] and view["levels"] is None and "grade" not in view["cells"][0]
    assert view["cells"][0]["enough"] is False                                # 只有 5 個點


def write_map(project: ProjectPaths, cells: list[tuple[float, float | None, float, float]]) -> None:
    """cells：（點數, 點的大小, 照片數, 離標定板的距離）。"""
    p = QM.cache_path(project, SCENE, A)
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"i": 0, "j": j, "points": n, "size_mm": s, "photos": photos, "board_m": d, "error": 0.1}
            for j, (n, s, photos, d) in enumerate(cells)]
    p.write_text(json.dumps({"schema_version": QM.SCHEMA_VERSION, "type": "room", "grid": {}, "created": "x",
                             "cells": rows}), encoding="utf-8")


def test_grades(project: ProjectPaths) -> None:
    assert QM.map_view(project, SCENE, A) == {"ready": False}
    write_map(project, [(100, 14.9, 10, 0.2), (100, 15.0, 10, 0.3), (100, 30.0, 50, 1.2), (100, 50.0, 49, 1.9),
                        (19, 5.0, 900, 2.5), (0, None, 0, 2.6)])
    view = QM.map_view(project, SCENE, A)
    got = [(c["grade"], c["advice"]) for c in view["cells"]]
    assert got == [("fine", None), ("normal", None), ("rough", "tune"), ("coarse", "shoot"), ("unknown", None),
                   ("unknown", None)]
    assert "error" not in view["cells"][0]                                    # 驗證沒有通過的數字不送到網頁
    assert [x["cells"] for x in view["levels"]] == [1, 1, 1, 1, 2]
    assert [(r["from_m"], r["cells"]["coarse"], r["cells"]["unknown"]) for r in view["rings"]] == [(0, 0, 0), (1, 1, 0),
                                                                                                  (2, 0, 2)]


def test_map_runner(project: ProjectPaths) -> None:
    make_all(project)
    make_site(project, A)
    make_site(project, B)
    calls: list[list[str]] = []

    class Proc:
        code: int | None = None

        def poll(self) -> int | None:
            return self.code

    proc = Proc()

    def launch(cmd: Any, log: Path, cwd: Path) -> Any:
        calls.append(list(cmd))
        log.write_text("相機位置 10 張\n\n", encoding="utf-8")
        return proc

    r = QM.MapRunner(project, launch)
    assert r.state(SCENE, A) is None
    r.start(SCENE, A)
    r.start(SCENE, A)                                                         # 重複按只算一次
    assert len(calls) == 1 and calls[0][3:6] == [SCENE, "--run", A]
    assert r.state(SCENE, A) == {"state": "running", "message": "相機位置 10 張"} and r.state(SCENE, B) is None
    with pytest.raises(QM.JobError, match="另一張"):
        r.start(SCENE, B)
    with pytest.raises(NotFound):
        r.start(SCENE, "../x")
    proc.code = 1
    assert r.state(SCENE, A)["state"] == "failed"
    proc.code = 0
    assert r.state(SCENE, A) is None


def test_quality_route(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    make_all(project)
    make_site(project, A)
    started: list[tuple[str, str]] = []
    monkeypatch.setattr(QM.MapRunner, "start", lambda self, scene, run: started.append((scene, run)))
    client = PV.create_preview_app(project, scheduler=SD.Scheduler(project, busy=lambda p: None)).test_client()
    url = f"/api/next/quality/{SCENE}/{A}"
    assert client.get(url).get_json() == {"ready": False, "job": None, "enabled": True}
    assert client.post(url, json={}).status_code == 403                       # 沒有自訂標頭
    assert client.post(url, json={}, headers={"X-Gs3d": "1"}).status_code == 200 and started == [(SCENE, A)]
    write_map(project, [(100, 60.0, 10, 0.2)])
    assert client.get(url).get_json()["cells"][0]["advice"] == "shoot"
    assert client.get(f"/api/next/quality/{SCENE}/{B}").status_code == 404
