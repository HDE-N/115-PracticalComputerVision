"""webui/scenes.py 與資料、場景檔的路由（M8c，PLAN.md 第 5.16 節的驗收項目）。

- 新建：兩種範本；只改 name、description、profile、crop、measured.object_dims_mm，其他內容與註解照範本；
  YAML 會讀成別的型別的名稱加引號；不合規則、已存在、範本格式不符時不寫檔。
- 修改：驗證（同 gs3d config check）、差異、SHA-256 比對、備份（同一秒再存加 _2）、name 不能改；
  box_001 唯讀；場景有排隊或執行中的網頁工作（下載除外）、執行中的 run 或流程時不能存。
- 刪除（第 5.17 節）：移到備份資料夾（_deleted.yaml）、可再建同名場景；已有 run 或流程紀錄、有排隊的工作、
  box_001、範本、名稱不符時拒絕且檔案不動。
- 路由：GET /api/data、/api/pi/sessions（讀不到 Pi 時 200 且 pi.ok = false）、/api/scene-file；
  POST /api/scene-check、/api/scene-file、/api/scene-new、/api/scene-delete（同 M8b 的防護）。

程式來源：
  ① pytest（fixture、parametrize）；Flask test_client；PyYAML safe_load
  ③ 自行撰寫（M8c，2026-12-16；刪除：第 5.17 節，同日）
"""

from __future__ import annotations

import json
import os
import socket
from datetime import datetime
from typing import Any

import pytest
import yaml

from conftest import RIG, SCENE
from gs3d_pipeline.config.loader import list_scenes, load_config, scene_path
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui import scenes as SC
from gs3d_pipeline.webui.app import create_app

TODAY = "2026-12-16"
H = {"X-Gs3d": "1"}
DESK = {"template": "tabletop", "name": "desk_002", "description": "桌上的書", "profile": "object",
        "crop": {"min": [-0.3, -0.01, -0.3], "max": [0.3, 0.3, 0.3]}, "object_dims_mm": [210, 140, 105]}


def text_of(project: ProjectPaths, scene: str) -> str:
    return scene_path(project, scene).read_text(encoding="utf-8")


# ---------------------------------------------------------------- 新建
def test_new_scene_tabletop(project: ProjectPaths) -> None:
    assert SC.new_scene(project, DESK, today=TODAY) == {"scene": "desk_002", "path": "configs/scenes/desk_002.yaml"}
    text = text_of(project, "desk_002")
    lines = text.split("\n")
    assert lines[0] == "# 場景：desk_002（桌上的書）"
    assert lines[1].startswith(f"# 由網頁介面從 _template_tabletop.yaml 建立（{TODAY}")
    assert "# 場景範本" not in text
    name_line = next(ln for ln in lines if ln.startswith("name:"))
    assert name_line.startswith("name: desk_002 ") and "# 必須與檔名相同" in name_line    # 行尾註解保留
    assert next(ln for ln in lines if ln.startswith("crop:")).endswith("cleanup 會檢查邊界上有沒有被切到的高斯")
    assert "# 另一種寫法（M6c）" in text and "#   - {name: 盒子" in text                # 其他註解照範本
    data = yaml.safe_load(text)
    tpl = yaml.safe_load((project.config_dir / "scenes" / "_template_tabletop.yaml").read_text(encoding="utf-8"))
    assert data["description"] == "桌上的書" and data["profile"] == "object" and data["type"] == "object"
    assert data["crop"] == {"min": [-0.3, -0.01, -0.3], "max": [0.3, 0.3, 0.3]}
    assert data["measured"] == {"object_dims_mm": [210.0, 140.0, 105.0]}
    assert data["rig_file"] == "rig_history/rig_20260101.yaml"                       # 標定檔寫明，不是 null
    changed = ("name", "description", "crop", "measured", "rig_file")
    assert {k: v for k, v in data.items() if k not in changed} == {k: v for k, v in tpl.items() if k not in changed}
    assert "desk_002" in list_scenes(project)
    load_config(project, "desk_002")                                                 # 同 gs3d config check


def test_new_scene_room_defaults(project: ProjectPaths) -> None:
    SC.new_scene(project, {"template": "room", "name": "001"}, today=TODAY)
    text = text_of(project, "001")
    assert text.split("\n")[0] == "# 場景：001" and '\nname: "001" ' in text           # YAML 會讀成數字：加引號
    data = yaml.safe_load(text)
    assert data["name"] == "001" and data["crop"] == "auto" and data["profile"] == "room"
    assert data["description"] == "教室（錄影）" and data["measured"]["object_dims_mm"] is None
    SC.new_scene(project, {"template": "tabletop", "name": "desk_auto", "crop": "auto"}, today=TODAY)
    data = yaml.safe_load(text_of(project, "desk_auto"))
    assert data["crop"] == "auto" and data["description"] == "桌上的物體"


def _calibrate(project: ProjectPaths, path: str, when: str) -> None:
    p = project.config_dir / path
    p.parent.mkdir(exist_ok=True)
    profile = {**RIG["profiles"]["object"], "calibrated": when}
    p.write_text(yaml.safe_dump({"profiles": {"object": profile}}), encoding="utf-8")


def _record(project: ProjectPaths, scene: str, session: str, when: str | None) -> None:
    d = project.workspace / "incoming" / scene / session
    d.mkdir(parents=True)
    state = f"已標定（{when}）" if when else None
    (d / "session.json").write_text(json.dumps({"scene": scene, "rig_state": state}), encoding="utf-8")


def _new(project: ProjectPaths, name: str) -> Any:
    SC.new_scene(project, {"template": "tabletop", "name": name}, today=TODAY)
    return yaml.safe_load(text_of(project, name))["rig_file"]


def test_new_scene_pins_calibration(project: ProjectPaths) -> None:
    """之後重新標定，先建立的場景不受影響（PLAN.md 第 5.28 節）。"""
    history = project.config_dir / "rig_history"
    first = (project.config_dir / "rig.yaml").read_text(encoding="utf-8")
    assert _new(project, "a") == _new(project, "b") == "rig_history/rig_20260101.yaml"        # 只留一份
    assert (history / "rig_20260101.yaml").read_text(encoding="utf-8") == first
    _calibrate(project, "rig.yaml", "2026-01-01T09:30:00")                                    # 同一天又標定一次
    assert _new(project, "c") == "rig_history/rig_20260101_093000.yaml"
    assert load_config(project, "a").data["rig"]["profiles"]["object"]["calibrated"] == "2026-01-01T00:00:00"
    (project.config_dir / "rig.yaml").unlink()
    assert _new(project, "d") is None                                                         # 還沒有標定


def test_new_scene_uses_calibration_of_its_recording(project: ProjectPaths) -> None:
    _calibrate(project, "rig_history/old.yaml", "2025-12-01T08:00:00.5")
    _record(project, "old", "s1", "2025-12-01T08:00:00.5")
    _record(project, "old", "s2", None)
    assert _new(project, "old") == "rig_history/old.yaml"                                     # 不是最新的 rig.yaml
    _record(project, "lost", "s1", "2025-11-01T08:00:00")
    with pytest.raises(SC.SceneFileError, match="伺服器上沒有這一份"):
        _new(project, "lost")
    _record(project, "mixed", "s1", "2025-12-01T08:00:00.5")
    _record(project, "mixed", "s2", "2026-01-01T00:00:00")
    with pytest.raises(SC.SceneFileError, match="不同的標定"):
        _new(project, "mixed")
    assert not {"lost", "mixed"} & set(list_scenes(project))


@pytest.mark.parametrize(("body", "msg"), [
    ({"template": "x"}, "範本要是"),
    ({"name": SCENE}, "已經存在"),
    ({"name": "../x"}, "名稱不合規則"),
    ({"name": ""}, "名稱不合規則"),
    ({"description": "兩\n行"}, "一行文字"),
    ({"profile": "a b"}, "設定檔名稱"),
    ({"crop": {"min": [0, 0], "max": [1, 1, 1]}}, "3 個數字"),
    ({"crop": "manual"}, "crop 要是"),
    ({"crop": {"min": [0, None, 0], "max": [1, 1, 1]}}, "要是數字"),
    ({"object_dims_mm": [1, 0, 2]}, "大於 0"),
    ({"object_dims_mm": [1, "a", 2]}, "要是數字"),
])
def test_new_scene_rejects(project: ProjectPaths, body: dict[str, Any], msg: str) -> None:
    before = list_scenes(project)
    with pytest.raises(SC.SceneFileError, match=msg):
        SC.new_scene(project, {**DESK, **body}, today=TODAY)
    assert list_scenes(project) == before


def test_template_format_mismatch() -> None:
    with pytest.raises(SC.SceneFileError, match="找不到唯一的 name"):
        SC.build_scene_text("type: object\n", "t.yaml", {"name": "a"}, TODAY)
    with pytest.raises(SC.SceneFileError, match="找不到唯一的 crop"):
        SC.build_scene_text("name: x\n", "t.yaml", {"name": "a"}, TODAY)


# ---------------------------------------------------------------- 讀取、檢查、存檔
def test_check_and_save(project: ProjectPaths) -> None:
    f = SC.read_scene_file(project, SCENE)
    assert f["editable"] and f["reason"] is None and f["sha256"] == SC.sha256_text(f["text"])
    old = f["text"]
    new = old.replace("單元測試用的合成場景", "改過的說明")
    c = SC.check_text(project, SCENE, new)
    assert c["ok"] and c["error"] is None
    assert "-description: 單元測試用的合成場景" in c["diff"] and "+description: 改過的說明" in c["diff"]
    assert SC.check_text(project, SCENE, old) == {"ok": True, "error": None, "diff": []}
    for bad, msg in ((new.replace(f"name: {SCENE}", "name: other"), "name 要是"), ("a: [", ""),
                     ("- 1\n", ""), (new + "nonsense_key: 1\n", "nonsense_key")):
        c = SC.check_text(project, SCENE, bad)
        assert not c["ok"] and msg in c["error"]
    with pytest.raises(SC.SceneFileError, match="被改過了"):
        SC.save_text(project, SCENE, new, "0" * 64)
    with pytest.raises(SC.SceneFileError, match="nonsense_key"):
        SC.save_text(project, SCENE, new + "nonsense_key: 1\n", f["sha256"])
    assert text_of(project, SCENE) == old and not SC.backup_dir(project, SCENE).exists()
    now = datetime(2026, 12, 16, 10, 0, 0)
    r = SC.save_text(project, SCENE, new, f["sha256"], now=now)
    assert r == {"scene": SCENE, "sha256": SC.sha256_text(new),
                 "backup": f"config_backups/scenes/{SCENE}/20261216_100000.yaml"}
    assert text_of(project, SCENE) == new and (project.workspace / r["backup"]).read_text(encoding="utf-8") == old
    newer = new.replace("改過的說明", "再改一次")
    r2 = SC.save_text(project, SCENE, newer, r["sha256"], now=now)                  # 同一秒再存：_2
    assert r2["backup"].endswith("20261216_100000_2.yaml")
    assert SC.save_text(project, SCENE, newer, r2["sha256"], now=now)["backup"] is None   # 內容沒變：不備份
    assert load_config(project, SCENE).model.scene.description == "再改一次"
    with pytest.raises(SC.SceneFileError, match="沒有場景設定檔"):
        SC.read_scene_file(project, "nope")


def test_readonly_and_busy(project: ProjectPaths) -> None:
    scene_path(project, "box_001").write_text("name: box_001\n", encoding="utf-8")
    f = SC.read_scene_file(project, "box_001")
    assert not f["editable"] and "唯讀" in f["reason"]
    with pytest.raises(SC.SceneFileError, match="唯讀"):
        SC.save_text(project, "box_001", "name: box_001\n", f["sha256"])
    sha = SC.read_scene_file(project, SCENE)["sha256"]
    text = text_of(project, SCENE) + "# 加一行註解\n"
    JB.create_job(project, JB.build_fetch({"scene": SCENE, "session": "20261216_090000"}), ["true"])
    assert SC.read_scene_file(project, SCENE)["editable"]                            # 下載不影響設定
    d = JB.create_job(project, JB.JobSpec("step", SCENE, ("run", "cleanup", "--scene", SCENE), "cleanup"), ["true"])
    reason = SC.read_scene_file(project, SCENE)["reason"]
    assert reason and "排隊或執行中" in reason and d.name in reason
    with pytest.raises(SC.SceneFileError, match="排隊或執行中"):
        SC.save_text(project, SCENE, text, sha)
    (d / JB.CANCELLED_FILE).write_text("{}", encoding="utf-8")
    host = socket.gethostname()
    rd = step_dir(project.runs_dir, "train", SCENE) / "run_20261216_100000"
    rd.mkdir(parents=True)
    (rd / "manifest.json").write_text(json.dumps({"status": "running", "pid": os.getpid(),
                                                  "environment": {"hostname": host}}), encoding="utf-8")
    assert "train 的 run run_20261216_100000 執行中" in str(SC.read_scene_file(project, SCENE)["reason"])
    (rd / "manifest.json").write_text(json.dumps({"status": "passed"}), encoding="utf-8")
    pr = project.pipelines_dir / SCENE / "run_20261216_110000"
    pr.mkdir(parents=True)
    (pr / "pipeline.json").write_text(json.dumps({"state": "running", "pid": os.getpid(), "hostname": host}),
                                      encoding="utf-8")
    assert "流程 run_20261216_110000 執行中" in str(SC.read_scene_file(project, SCENE)["reason"])
    (pr / "pipeline.json").write_text(json.dumps({"state": "passed"}), encoding="utf-8")
    assert SC.save_text(project, SCENE, text, sha)["backup"] is not None


# ---------------------------------------------------------------- 刪除（第 5.17 節）
def test_delete_scene(project: ProjectPaths) -> None:
    SC.new_scene(project, {"template": "room", "name": "tmp_scene"}, today=TODAY)
    text = text_of(project, "tmp_scene")
    f = SC.read_scene_file(project, "tmp_scene")
    assert f["deletable"] and f["delete_reason"] is None
    with pytest.raises(SC.SceneFileError, match="名稱不同"):
        SC.delete_scene(project, "tmp_scene", "tmp_scen")
    assert scene_path(project, "tmp_scene").is_file()
    now = datetime(2026, 12, 16, 10, 0, 0)
    r = SC.delete_scene(project, "tmp_scene", "tmp_scene", now=now)
    assert r == {"scene": "tmp_scene", "backup": "config_backups/scenes/tmp_scene/20261216_100000_deleted.yaml"}
    assert not scene_path(project, "tmp_scene").exists() and "tmp_scene" not in list_scenes(project)
    assert (project.workspace / r["backup"]).read_text(encoding="utf-8") == text      # 可以複製回去復原
    SC.new_scene(project, {"template": "room", "name": "tmp_scene"}, today=TODAY)       # 刪除後可以再建同名的
    r = SC.delete_scene(project, "tmp_scene", "tmp_scene", now=now)
    assert r["backup"].endswith("20261216_100000_deleted_2.yaml")
    with pytest.raises(SC.SceneFileError, match="沒有場景設定檔"):
        SC.delete_scene(project, "tmp_scene", "tmp_scene")


def test_delete_blocked(project: ProjectPaths) -> None:
    def blocked(scene: str, msg: str) -> None:
        assert msg in str(SC.read_scene_file(project, scene)["delete_reason"])
        assert not SC.read_scene_file(project, scene)["deletable"]
        with pytest.raises(SC.SceneFileError, match=msg):
            SC.delete_scene(project, scene, scene)
        assert scene_path(project, scene).is_file()

    rd = step_dir(project.runs_dir, "ingest", SCENE) / "run_20261216_100000"
    rd.mkdir(parents=True)
    (rd / "manifest.json").write_text(json.dumps({"status": "passed"}), encoding="utf-8")
    blocked(SCENE, "已有 1 個 run")                                                     # 有結果的場景（決定 3）
    for name in ("p_scene", "b_scene"):
        SC.new_scene(project, {"template": "room", "name": name}, today=TODAY)
    pr = project.pipelines_dir / "p_scene" / "run_20261216_110000"
    pr.mkdir(parents=True)
    (pr / "pipeline.json").write_text(json.dumps({"state": "passed"}), encoding="utf-8")
    blocked("p_scene", "流程紀錄")
    JB.create_job(project, JB.JobSpec("step", "b_scene", ("run", "ingest", "--scene", "b_scene"), "ingest"), ["true"])
    blocked("b_scene", "現在不能刪")
    scene_path(project, "box_001").write_text("name: box_001\n", encoding="utf-8")
    blocked("box_001", "唯讀")
    assert SC.delete_blocked(project, "_template_room") == "範本不能刪"
    with pytest.raises(SC.SceneFileError, match="沒有場景設定檔"):                     # 範本不在場景清單
        SC.delete_scene(project, "_template_room", "_template_room")
    assert (project.config_dir / "scenes" / "_template_room.yaml").is_file()


def test_rig_profiles(project: ProjectPaths) -> None:
    assert SC.rig_profiles(project) == ["object"]
    (project.config_dir / "rig.yaml").write_text("profiles: [", encoding="utf-8")
    assert SC.rig_profiles(project) == []


# ---------------------------------------------------------------- 路由
@pytest.fixture
def client(project: ProjectPaths) -> Any:
    return create_app(project, queue=JB.JobQueue(project)).test_client()


def test_data_routes(project: ProjectPaths, client: Any) -> None:
    d = client.get("/api/data").get_json()
    assert d == {"sessions": [], "scenes": [SCENE], "templates": ["tabletop", "room"], "profiles": ["object"]}
    r = client.get("/api/pi/sessions")
    assert r.status_code == 200
    pi = r.get_json()
    assert pi["pi"]["ok"] is False and "pi.host" in pi["pi"]["error"] and pi["remote"] == [] and pi["local"] == []


def test_scene_file_routes(project: ProjectPaths, client: Any) -> None:
    f = client.get(f"/api/scene-file/{SCENE}").get_json()
    assert f["editable"] and f["text"] == text_of(project, SCENE)
    assert client.get("/api/scene-file/nope").status_code == 404
    new = f["text"].replace("單元測試用的合成場景", "網頁改的")
    assert client.post("/api/scene-check", json={"scene": SCENE, "text": new}).status_code == 403   # 沒有 X-Gs3d
    c = client.post("/api/scene-check", json={"scene": SCENE, "text": new}, headers=H).get_json()
    assert c["ok"] and len(c["diff"]) > 2
    assert client.post("/api/scene-check", json={"scene": "nope", "text": ""}, headers=H).status_code == 400
    r = client.post(f"/api/scene-file/{SCENE}", json={"text": new, "sha256": f["sha256"]}, headers=H)
    assert r.status_code == 200 and r.get_json()["backup"].startswith(f"config_backups/scenes/{SCENE}/")
    r = client.post(f"/api/scene-file/{SCENE}", json={"text": new, "sha256": f["sha256"]}, headers=H)
    assert r.status_code == 400 and "被改過了" in r.get_json()["error"]
    r = client.post(f"/api/scene-file/{SCENE}", json={"text": 1, "sha256": f["sha256"]}, headers=H)
    assert r.status_code == 400 and "要是字串" in r.get_json()["error"]


def test_scene_new_route(project: ProjectPaths, client: Any) -> None:
    r = client.post("/api/scene-new", json={"template": "room", "name": "room_001"}, headers=H)
    assert r.status_code == 200 and r.get_json() == {"scene": "room_001", "path": "configs/scenes/room_001.yaml"}
    r = client.post("/api/scene-new", json={"template": "room", "name": "room_001"}, headers=H)
    assert r.status_code == 400 and "已經存在" in r.get_json()["error"]
    assert client.get("/api/data").get_json()["scenes"] == ["room_001", SCENE]
    assert client.post("/api/scene-new", json={"template": "room", "name": "x"}).status_code == 403
    f = client.get("/api/scene-file/room_001").get_json()
    assert f["deletable"] and f["delete_reason"] is None
    assert client.post("/api/scene-delete/room_001", json={"confirm": "room_001"}).status_code == 403
    r = client.post("/api/scene-delete/room_001", json={"confirm": "x"}, headers=H)
    assert r.status_code == 400 and "名稱不同" in r.get_json()["error"]
    r = client.post("/api/scene-delete/room_001", json={}, headers=H)
    assert r.status_code == 400 and "confirm" in r.get_json()["error"]
    r = client.post("/api/scene-delete/room_001", json={"confirm": "room_001"}, headers=H)
    assert r.status_code == 200 and r.get_json()["backup"].startswith("config_backups/scenes/room_001/")
    assert client.get("/api/data").get_json()["scenes"] == [SCENE]
