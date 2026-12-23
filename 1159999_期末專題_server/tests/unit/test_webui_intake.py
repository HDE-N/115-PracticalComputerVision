"""新網站「用錄影建立場景」（M11b，PLAN.md 第 5.31 節 N）：檢查錄影、建立場景檔、從 Pi 下載、路由。

- 檢查：合成的 B0397 錄影；鏡頭移位用已知角度投影出的標定板角點。
- 建立：同名與換名稱（硬連結、原本的錄影不變）、依相機與標定板高度帶入的設定、不能建立的情況。
- 下載：假的啟動函式，不連線、不執行 rsync。
全部只寫入 tmp_path，不碰本專案的 workspace/。

程式來源：
  ① pytest；NumPy；OpenCV（cv2.Rodrigues、cv2.projectPoints 產生已知姿態的角點）；Flask test_client
  ② 本專題既有測試：test_steps_quad_video.py（合成錄影）、test_webui_next_schedule.py（合成的 run）
  ③ 自行撰寫（M11b，2026-12-23）
"""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
import yaml
from test_steps_quad_video import S1, make_quad_video
from test_webui_next_schedule import make_all

from conftest import BOARD, REAL_CONFIGS, SCENE
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.core.charuco import CharucoBoard
from gs3d_pipeline.core.rig import moved_lenses
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import fetching as FT
from gs3d_pipeline.webui import intake as IN
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui import preview as PV
from gs3d_pipeline.webui import rebuild as RB
from gs3d_pipeline.webui import schedule as SD

CAL, OTHER = "2026-01-01T00:00:00", "2026-02-02T00:00:00"          # CAL = conftest 的 rig.yaml
A, B = "20261216_090000", "20261216_093000"
HEADERS = {"X-Gs3d": "1"}


def incoming(project: ProjectPaths, scene: str) -> Path:
    return project.workspace / "incoming" / scene


def record(project: ProjectPaths, scene: str, session: str, when: str | None = CAL, **info: Any) -> Path:
    d = incoming(project, scene) / session
    (d / "seg_0001").mkdir(parents=True)
    (d / "seg_0001" / "cam0.mjpeg").write_bytes(b"x" * 100)
    data = {"scene": scene, "session": session, "mode": "video", "profile": "object",
            "created": "2026-12-16T09:00:00", "cameras": [{"id": 0}],
            "rig_state": f"已標定（{when}）" if when else None, **info}
    (d / "session.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return d


def scene_yaml(project: ProjectPaths, name: str) -> dict[str, Any]:
    return yaml.safe_load((project.config_dir / "scenes" / f"{name}.yaml").read_text(encoding="utf-8"))


def body(source: str, name: str, *sessions: str, **more: Any) -> dict[str, Any]:
    return {"source": source, "name": name, "sessions": list(sessions or (A,)), "kind": "object", **more}


# ---------------------------------------------------------------- 檢查
def test_check_recording(project: ProjectPaths, tmp_path: Path) -> None:
    src = make_quad_video(tmp_path)
    shutil.copytree(src, incoming(project, SCENE) / S1)
    seen: list[float] = []
    r = IN.check_recording(project, SCENE, S1, progress=seen.append)
    items = {i["key"]: i for i in r["items"]}
    assert (len(seen), seen[-1]) == (21, 1.0)                                  # 21 張 4 合 1，全部檢查
    assert list(items) == ["recording", "calibration", "board", "light", "sharp"]
    assert items["recording"]["state"] == "ok"
    assert items["calibration"]["state"] == items["board"]["state"] == "warn"  # 沒有標定紀錄；畫面裡沒有標定板
    assert items["light"]["state"] == items["sharp"]["state"] == "info"        # 沒有定過標準：只列數字
    sheet = cv2.imread(str(project.workspace / r["sheet"]))
    assert sheet.shape == (4 * IN.SHEET_CELL, 4 * IN.SHEET_CELL, 3)            # 4 個時間 × 4 顆鏡頭

    [g] = IN.recordings_view(project, IN.Checker(project))["groups"]
    assert g["has_config"] is True and g["sessions"][0]["check"] == r
    (incoming(project, SCENE) / S1 / "notes.txt").write_text("多了一個檔案", encoding="utf-8")
    [g] = IN.recordings_view(project, IN.Checker(project))["groups"]
    assert g["sessions"][0]["check"] is None                                   # 內容變了：之前的結果不算數


def test_check_missing_calibration(project: ProjectPaths, tmp_path: Path) -> None:
    d = incoming(project, SCENE) / S1
    shutil.copytree(make_quad_video(tmp_path), d)
    info = json.loads((d / "session.json").read_text(encoding="utf-8"))
    (d / "session.json").write_text(json.dumps({**info, "rig_state": f"已標定（{OTHER}）"}), encoding="utf-8")
    summary = {"warnings": ["偵測到電壓不足"], "cameras": {"quad": {"drop_ratio": 0.05}}}
    (d / "session_summary.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    items = {i["key"]: i for i in IN.check_recording(project, SCENE, S1, samples=4)["items"]}
    assert items["calibration"]["state"] == "bad" and OTHER in items["calibration"]["value"]
    assert items["recording"]["state"] == "warn"
    assert "5.0%" in items["recording"]["value"] and "供電" in items["recording"]["advice"]


@pytest.mark.parametrize(("deg", "n", "moved"), [(3.0, 25, True), (0.5, 25, False), (3.0, 10, False)])
def test_lens_drift(deg: float, n: int, moved: bool) -> None:
    """cam1 比標定多轉了 deg 度：由標定板算出相同的角度；組數不夠時不判斷。"""
    board = CharucoBoard(BOARD)
    params = [1500.0, 1500.0, 1000.0, 750.0, *([0.0] * 8)]
    eye = {"R": np.eye(3).tolist(), "t": [0.0, 0.0, 0.0]}
    prof = {"cameras": {c: {"params": params, "cam_from_rig": eye} for c in (0, 1)}}
    K = np.array([[1500.0, 0, 1000], [0, 1500, 750], [0, 0, 1]])
    turn = cv2.Rodrigues(np.radians([0.0, deg, 0.0]))[0]
    ids = np.arange(board.n_corners)
    rows = []
    for i in range(n):
        R0, t0 = cv2.Rodrigues(np.array([0.5, 0.1 + 0.01 * i, 0.0]))[0], np.array([-180.0, -135.0, 1200.0 + 10 * i])
        for cam, (R, t) in {0: (R0, t0), 1: (turn @ R0, turn @ t0)}.items():
            px, _ = cv2.projectPoints(board.obj_all, cv2.Rodrigues(R)[0], t, K, np.zeros(8))
            rows.append({"shot": i, "cam": cam, "ids": ids, "corners": px.reshape(-1, 2)})
    line = {"shot": 99, "cam": 0, "ids": ids[:11], "corners": np.zeros((11, 2))}      # 一直線上的角點：不使用
    [r] = IN.lens_drift([*rows, line], prof, [0, 1], board, 8)
    assert (r["cam"], r["n"]) == (1, n) and r["offset_deg"] == pytest.approx(deg, abs=0.05)
    assert bool(moved_lenses([r], 1.5)) is moved
    state = IN._lens_item([r], 1.5)["state"]
    assert state == ("warn" if moved else "ok" if n >= 20 else "info")
    assert IN._lens_item([], 1.5)["state"] == "info"


def test_checker(project: ProjectPaths) -> None:
    record(project, "new_place", A)
    record(project, "new_place", B)
    gate, started = threading.Event(), threading.Event()

    def run(paths: ProjectPaths, scene: str, session: str, progress: Any) -> None:
        progress(0.5)
        started.set()
        assert gate.wait(10)
        if session == B:
            raise IN.IntakeError("讀不到")

    c = IN.Checker(project, run)
    with pytest.raises(IN.IntakeError):
        c.submit("new_place", "20200101_000000")
    c.submit("new_place", A)
    c.submit("new_place", B)
    assert started.wait(10)
    worker = c._thread
    assert worker is not None
    assert c.state("new_place", A) == {"state": "running", "progress": 0.5, "error": None}
    assert (c.state("new_place", B) or {})["state"] == "waiting"                # 一次一份
    gate.set()
    worker.join(10)
    assert c.state("new_place", A) is None                                     # 結果在快取檔
    assert c.state("new_place", B) == {"state": "error", "progress": 0.5, "error": "讀不到"}


# ---------------------------------------------------------------- 建立場景
def test_create_same_name(project: ProjectPaths) -> None:
    """還沒有場景的錄影資料夾：直接用原本的錄影。教室帶入地板高度。"""
    record(project, "room_a", A)
    out = IN.create_scene(project, body("room_a", "room_a", kind="room", board_height_cm=50, description="教室"))
    assert out == {"scene": "room_a", "sessions": [A], "copied": False}
    d = scene_yaml(project, "room_a")
    assert (d["type"], d["description"], d["crop"], d["profile"]) == ("room", "教室", "auto", "object")
    assert d["rig_file"] == "rig_history/rig_20260101.yaml"                    # 拍攝當時的標定
    p = load_config(project, "room_a").model.params
    assert p.evaluate.table_y_m == pytest.approx(-0.5024)                      # 50 公分 + 板厚 2.4 mm
    assert p.crop_auto.room_y_min_m == pytest.approx(-0.6824)
    assert "preprocess" not in d["params_override"] and d["params_override"]["sfm"] == {"use_rig": False}
    record(project, "room_b", A)
    IN.create_scene(project, body("room_b", "room_b", kind="room"))
    assert "evaluate" not in scene_yaml(project, "room_b")["params_override"]  # 放在地板上：用預設值


def test_create_new_name(project: ProjectPaths) -> None:
    """錄影已經屬於別的場景：硬連結到新名稱，原本的錄影不變；只帶選到的那幾份。"""
    src = record(project, SCENE, A, format_version=2, camera="B0397")
    record(project, SCENE, B, OTHER)
    before = (src / "session.json").read_bytes()
    out = IN.create_scene(project, body(SCENE, "second", object_dims_mm=[210, 140, 105]))
    assert out["copied"] is True and JB.incoming_sessions(project, "second") == [A]
    new = incoming(project, "second") / A
    assert (new / "seg_0001" / "cam0.mjpeg").samefile(src / "seg_0001" / "cam0.mjpeg")
    info = json.loads((new / "session.json").read_text(encoding="utf-8"))
    assert (info["scene"], info["copied_from"], info["profile"]) == ("second", f"{SCENE}/{A}", "object")
    assert (src / "session.json").read_bytes() == before
    d = scene_yaml(project, "second")
    assert d["params_override"]["preprocess"] == {"video": {"max_per_cam": 500}}
    assert d["measured"]["object_dims_mm"] == [210, 140, 105]


def test_create_photo_sums(project: ProjectPaths) -> None:
    """照片的 SHA256SUMS 包含 session.json：換成新檔的，其他照原樣。"""
    src = record(project, SCENE, A, None, mode="scene")
    (src / "SHA256SUMS").write_text(f"{'0' * 64}  session.json\n{'a' * 64}  group_00001/cam0.jpg\n", encoding="utf-8")
    IN.create_scene(project, body(SCENE, "photos"))
    new = incoming(project, "photos") / A
    want = hashlib.sha256((new / "session.json").read_bytes()).hexdigest()
    assert (new / "SHA256SUMS").read_text(encoding="utf-8").splitlines() == [
        f"{want}  session.json", f"{'a' * 64}  group_00001/cam0.jpg"]
    assert (src / "SHA256SUMS").read_text(encoding="utf-8").startswith("0" * 64)


def test_create_rejects(project: ProjectPaths) -> None:
    record(project, "mix", A)
    record(project, "mix", B, OTHER)
    record(project, "taken", A)
    cases = [(body("mix", "x", A, B), "不同的標定"), (body("mix", "mix", A), "換一個場景名稱"),
             (body("mix", "x", "20200101_000000"), "沒有這份錄影"), (body("../mix", "x"), "沒有這份錄影"),
             (body("mix", SCENE), "已經有名稱"), (body("mix", "taken"), "錄影資料夾"), (body("mix", "a b"), "英文"),
             (body("mix", "x\n"), "英文"), (body("mix", "x", kind="city"), "物品還是房間"),
             ({**body("mix", "x"), "sessions": []}, "至少選一份"),
             (body("mix", "x", kind="room", board_height_cm=900), "標定板的高度"),
             (body("mix", "x", object_dims_mm=[1, 2, -3]), "大於 0"),
             (body("mix", "x", B), "伺服器上沒有這一份")]
    for data, text in cases:
        with pytest.raises(IN.IntakeError, match=text):
            IN.create_scene(project, data)
    assert not incoming(project, "x").exists()                                 # 沒有建立成功時，連結也清掉
    assert not (project.config_dir / "scenes" / "x.yaml").exists()
    assert JB.incoming_sessions(project, "mix") == [A, B] and JB.incoming_sessions(project, "taken") == [A]


def test_first_estimate(project: ProjectPaths) -> None:
    """第一次重建沒有紀錄：列出同類型場景實際花的時間，不推估。"""
    make_all(project)                                                          # SCENE：每一步 60 秒
    record(project, "fresh", A)
    IN.create_scene(project, body("fresh", "fresh"))
    record(project, "hall", A)
    IN.create_scene(project, body("hall", "hall", kind="room"))
    shutil.copy(REAL_CONFIGS / "param_help.yaml", project.config_dir / "param_help.yaml")
    plan = RB.make_plan(project, {"scene": "fresh", "sessions": [A], "quality": "quick"})
    assert plan["steps"] == list(PIPELINE_ORDER)
    e = RB.estimate(project, plan)
    assert e["seconds"] is None
    assert e["reference"] == {"title": "單元測試用的合成場景", "seconds": 60.0 * len(PIPELINE_ORDER), "n_images": None}
    assert RB.reference_time(project, "hall", "room") is None                  # 沒有同類型的


# ---------------------------------------------------------------- 從 Pi 下載
class FakeProc:
    def poll(self) -> None:
        return None


def test_fetcher(project: ProjectPaths) -> None:
    dirs: list[Path] = []

    def launch(d: Path) -> Any:
        dirs.append(d)
        (d / JB.STARTED_FILE).write_text(json.dumps({"pid": 1, "started": "2026-12-23T10:00:00"}), encoding="utf-8")
        return FakeProc()

    f = FT.Fetcher(project, launcher=launch, alive=lambda pid, d: True)
    assert f.view() is None
    want = {"scene": "room_b", "session": A, "kind_on_pi": "video"}
    with pytest.raises(JB.JobError):
        f.start({**want, "session": "../x"})
    f.start(want)
    cmd = json.loads((dirs[0] / "job.json").read_text(encoding="utf-8"))["cmd"]
    assert cmd[-8:] == ["pi", "fetch", "--scene", "room_b", "--session", A, "--kind", "video"]
    assert dirs[0].parent == project.workspace / "fetch" and JB.list_jobs(project) == []      # 舊網站看不到
    assert (f.view() or {})["progress"] is None
    log = dirs[0] / "output.log"
    log.write_text("下載 video\n  已傳 1.2G（43%）、30MB/s、預估剩餘 0:01:00\n", encoding="utf-8")
    v = f.view() or {}
    assert (v["scene"], v["session"], v["state"], v["progress"]) == ("room_b", A, "running", 0.43)
    with pytest.raises(JB.JobError, match="正在下載"):
        f.start(want)
    (dirs[0] / "result.json").write_text(json.dumps({"exit_code": 1}), encoding="utf-8")
    assert (f.view() or {})["state"] == "failed"
    (dirs[0] / "result.json").write_text(json.dumps({"exit_code": 0}), encoding="utf-8")
    assert (f.view() or {})["state"] == "done"


def test_pi_view(project: ProjectPaths) -> None:
    v = FT.pi_view(project)
    assert (v["configured"], v["ok"], v["sessions"]) == (False, False, [])
    p = project.config_dir / "pipeline.yaml"
    text = p.read_text(encoding="utf-8")
    cfg = yaml.safe_load(text)
    cfg["pi"]["host"] = "pi.test"
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    record(project, "room_a", A)
    base = {"scene": "room_a", "ended": True, "open": False, "bytes": 5}
    sessions = [{**base, "kind": "video", "session": A}, {**base, "kind": "video", "session": B},
                {**base, "kind": "calib", "session": B}]
    reply = json.dumps({"ok": True, "root": cfg["pi"]["data_root"], "sessions": sessions}).encode()
    v = FT.pi_view(project, get=lambda url, timeout: reply)
    assert [(s["session"], s["local"], s["downloadable"]) for s in v["sessions"]] == [(A, True, True), (B, False, True)]


# ---------------------------------------------------------------- 路由
def test_routes(project: ProjectPaths) -> None:
    record(project, "room_a", A)
    viewer = REAL_CONFIGS.parent / "web_next"
    read_only = PV.create_preview_app(project, viewer_dir=viewer).test_client()
    got = read_only.get("/api/next/recordings").get_json()
    assert got["enabled"] is False and got["fetch"] is None and got["free_bytes"] > 0
    assert [(g["scene"], g["has_config"]) for g in got["groups"]] == [("room_a", False)]
    for url in ("check", "fetch", "scenes"):
        assert read_only.post(f"/api/next/{url}", json={}, headers=HEADERS).status_code in (404, 405)

    s = SD.Scheduler(project, busy=lambda p: None)
    c = PV.create_preview_app(project, viewer_dir=viewer, scheduler=s).test_client()
    assert c.get("/api/next/recordings").get_json()["enabled"] is True
    assert c.get("/api/next/pi").get_json()["configured"] is False
    assert c.post("/api/next/scenes", json=body("room_a", "room_a")).status_code == 403          # 沒有標頭
    assert c.post("/api/next/check", json={"scene": "room_a", "session": "x"}, headers=HEADERS).status_code == 400
    bad = c.post("/api/next/scenes", json=body("room_a", "room_a", description="x" * 300), headers=HEADERS)
    assert bad.status_code == 400 and "說明" in bad.get_json()["error"]
    made = c.post("/api/next/scenes", json=body("room_a", "room_a"), headers=HEADERS)
    assert made.get_json() == {"scene": "room_a", "sessions": [A], "copied": False}
    assert "room_a" in [x["scene"] for x in c.get("/api/next/rebuild").get_json()["scenes"]]
