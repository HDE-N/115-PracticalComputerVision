"""app.py：Rig 與網址（Flask 測試用戶端，假相機）。

程式來源：① pytest、Flask test_client ③ 自行撰寫
P5a（2026-12-18）：相機設定、自動調整、儲存、預覽改用假 B0397（FakeQuad）；拍照、標定、錄影仍用假 USB 相機
  （legacy_cams）；沒有 USB 相機時這些 API 回覆尚未改成 B0397。
P5c（2026-12-18）：標定改用假 B0397（ImageQuad 送出合成的 quad.jpg）；只剩錄影用假 USB 相機。
P5d（2026-12-19）：錄影改用假 B0397（emit 送出帶感光元件時間的 4 合 1）；刪除假 USB 相機與 legacy 的測試。
P6（2026-12-23）：錄影前的提醒、錄影附上 rig.yaml、忽略 SIGHUP。
"""

from __future__ import annotations

import json
import signal
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from conftest import QUAD_SENSOR, FakeQuad, ImageQuad
from pi_rig.app import BusyError, Rig, create_app, install_signals
from pi_rig.cameras import Frame
from pi_rig.config import load_config, load_yaml, quad_controls
from synth_calib import QUAD_BASELINE_MM, QUAD_SIZE, QUAD_TILES

pytest.importorskip("flask")   # create_app 在函式內才匯入 Flask；沒有安裝時略過本檔


@pytest.fixture
def rig(cfg: dict[str, Any], pi_yaml: Path, fake_quad: FakeQuad) -> Rig:
    return Rig(cfg, pi_yaml, fake_quad, "object")


@pytest.fixture
def client(rig: Rig) -> Any:
    return create_app(rig).test_client()


def _wait_tune(client: Any, timeout: float = 30.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        s = client.get("/api/status").get_json()
        if not s["tune"]["running"] and s["busy"] is None:
            return s
        time.sleep(0.05)
    raise AssertionError("自動調整沒有結束")


def test_index(client: Any) -> None:
    r = client.get("/")
    assert r.status_code == 200 and "/stream?tab=" in r.get_data(as_text=True)
    assert r.headers["Cache-Control"] == "no-store"


def _rotation(cfg: dict[str, Any]) -> dict[str, int]:
    """設定檔的顯示旋轉（JSON 的鍵是字串）。測試不假設全為 0：pi.yaml 存的是實機調整後的值。"""
    return {str(k): v for k, v in cfg["quadcam"]["display_rotation"].items()}


def test_status(client: Any, cfg: dict[str, Any]) -> None:
    s = client.get("/api/status").get_json()
    assert s["profile"] == "object" and "object" in s["profiles"]
    assert s["busy"] is None
    assert s["storage"]["ok"] is True
    assert s["stream"] == {"tab": None, "open": 0}
    assert {"temp_c", "throttled", "cpu_pct", "threads", "mem_used_mb"} <= set(s["system"])
    assert not {"cameras", "legacy", "not_yet"} & set(s)             # P5d：USB 相機的欄位刪除
    q = s["quad"]
    assert q["stats_paused"] is False and s["recording"] is False and s["record"] is None
    assert q["model"] == "B0397" and q["size"] == QUAD_SENSOR and q["rotation"] == _rotation(cfg)
    assert set(q["tiles"]) == {"0", "1", "2", "3"}
    assert set(q["tiles"]["0"]) == {"brightness", "saturated_pct", "sharpness"}
    assert set(q["peaks"]) == {"0", "1", "2", "3"} and q["peaks"]["0"] > 0
    assert q["ranges"] == {"ExposureTime": [100, 100000], "AnalogueGain": [1.0, 16.0]}


def test_stream_route(client: Any, rig: Rig) -> None:
    rig.stopping = True                       # 讓產生器立刻結束（只檢查回應）
    r = client.get("/stream?tab=abc")
    assert r.status_code == 200 and r.mimetype == "multipart/x-mixed-replace"
    assert r.get_data() == b""                # 產生器已結束
    r.close()
    assert rig.hub.tab == "abc" and rig.hub.open_count == 0


def test_render_preview(rig: Rig) -> None:
    jpg = rig.render_preview()
    assert jpg is not None
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    side = QUAD_SENSOR[0] // 2 // 4             # 每格的長邊（依 quadcam.sensor 與 preview_reduce）
    assert img.shape == (2 * side + 4, 2 * side + 4, 3)
    rig.set_rotation(1, 90)                     # 旋轉後大小不變（正方形格子）
    assert cv2.imdecode(np.frombuffer(rig.render_preview(), np.uint8), cv2.IMREAD_COLOR).shape == img.shape


def test_quad_control(client: Any, fake_quad: FakeQuad) -> None:
    r = client.post("/api/quad/control", json={"name": "ExposureTime", "value": 20000})
    j = r.get_json()
    assert r.status_code == 200 and j["mismatch"] == []
    assert abs(j["readback"]["ExposureTime"] - 19952) <= 1          # 讀回值量化（相差 < 2% 視為相同）
    assert fake_quad.wanted["ExposureTime"] == 20000
    r = client.post("/api/quad/control", json={"name": "AnalogueGain", "value": 2.5})
    assert r.status_code == 200 and fake_quad.wanted["AnalogueGain"] == 2.5
    for body in ({"name": "Sharpness", "value": 1}, {"name": "ExposureTime", "value": 200000},
                 {"name": "ExposureTime", "value": 50}, {"name": "AnalogueGain", "value": 0.5},
                 {"name": "AnalogueGain", "value": "x"}, {}):
        r = client.post("/api/quad/control", json=body)
        assert r.status_code == 400 and r.get_json()["ok"] is False, body


def test_quad_awb_rotation_peaks(client: Any, rig: Rig, fake_quad: FakeQuad, cfg: dict[str, Any]) -> None:
    j = client.post("/api/quad/awb", json={"mode": "lock"}).get_json()
    assert j["ok"] and j["wanted"]["AwbEnable"] is False and j["wanted"]["ColourGains"] == [1.9, 1.5]
    j = client.post("/api/quad/awb", json={"mode": "auto"}).get_json()
    assert j["ok"] and j["wanted"]["AwbEnable"] is True and "ColourGains" not in j["wanted"]
    assert client.post("/api/quad/awb", json={"mode": "x"}).status_code == 400

    old = _rotation(cfg)
    deg = (old["2"] + 90) % 360                                                # 和原值不同
    j = client.post("/api/quad/rotation", json={"rx": 2, "deg": deg}).get_json()
    assert j["ok"] and j["rotation"] == {**old, "2": deg}
    for body in ({"rx": 2, "deg": 45}, {"rx": 7, "deg": 90}, {"rx": 1}):
        assert client.post("/api/quad/rotation", json=body).status_code == 400, body
    assert load_yaml(rig.config_path)["quadcam"]["display_rotation"][2] == old["2"]   # 按儲存前不寫入

    rig.quad_stats()
    assert set(rig.peaks) == {0, 1, 2, 3}
    assert client.post("/api/quad/peaks/reset").get_json()["ok"] and rig.peaks == {}


def test_busy_rejects(client: Any, rig: Rig) -> None:
    rig.begin("錄影")
    try:
        r = client.post("/api/quad/control", json={"name": "AnalogueGain", "value": 2})
        assert r.status_code == 409 and "錄影" in r.get_json()["error"]
        assert client.post("/api/quad/awb", json={"mode": "auto"}).status_code == 409
        assert client.post("/api/tune").status_code == 409
        assert client.post("/api/save").status_code == 409
        with pytest.raises(BusyError):
            rig.apply_profile("object")
    finally:
        rig.end()


def test_apply_profile(client: Any, rig: Rig, fake_quad: FakeQuad) -> None:
    r = client.post("/api/profile", json={"profile": "room"})     # room 沒有設定值：用 quadcam 的預設
    assert r.status_code == 200 and r.get_json()["result"]["mismatch"] == []
    assert fake_quad.set_log[-1] == quad_controls(rig.cfg, "room")
    assert fake_quad.wanted["AnalogueGain"] == 1.0 and fake_quad.wanted["AwbEnable"] is True
    assert rig.profile == "room"
    assert client.post("/api/profile", json={"profile": "object"}).status_code == 200
    assert fake_quad.wanted["AnalogueGain"] == rig.cfg["profiles"]["object"]["controls"]["AnalogueGain"]
    assert client.post("/api/profile", json={"profile": "nope"}).status_code == 400


def test_tune_and_save(client: Any, rig: Rig, pi_yaml: Path, cfg: dict[str, Any]) -> None:
    assert client.post("/api/profile", json={"profile": "object"}).get_json()["ok"]
    before = load_yaml(pi_yaml)
    assert client.post("/api/tune").get_json()["ok"] is True
    s = _wait_tune(client)
    t = s["tune"]
    assert t["error"] is None, t["error"]
    res = t["result"]
    assert res["gain"] == 3.0 and res["colour_gains"] == [1.9, 1.5] and res["warnings"] == []
    # 掃描紀錄存在資料根目錄的 tuning/ 下
    rec = Path(t["record"])
    assert rec.parent.resolve() == Path(cfg["storage"]["root"]).resolve() / "tuning" and rec.exists()
    assert json.loads(rec.read_text(encoding="utf-8"))["result"]["gain"] == 3.0
    assert s["quad"]["wanted"]["AnalogueGain"] == 3.0 and s["quad"]["wanted"]["AwbEnable"] is False

    deg3 = (before["quadcam"]["display_rotation"][3] + 90) % 360                     # 和原值不同
    assert client.post("/api/quad/rotation", json={"rx": 3, "deg": deg3}).get_json()["ok"]
    r = client.post("/api/save")
    assert r.status_code == 200, r.get_json()
    after = load_yaml(pi_yaml)
    exposure = before["profiles"]["object"]["controls"]["ExposureTime"]          # 自動調整不改曝光
    assert after["profiles"]["object"]["controls"] == {"ExposureTime": exposure, "AnalogueGain": 3.0,
                                                       "ColourGains": [1.9, 1.5]}
    assert after["quadcam"]["display_rotation"] == {**before["quadcam"]["display_rotation"], 3: deg3}
    assert after["profiles"]["room"] == before["profiles"]["room"]                     # 其他設定檔不動
    assert "# 每個 RX 在 4 合 1 畫面的位置" in pi_yaml.read_text(encoding="utf-8")                 # 註解保留
    assert rig.cfg["profiles"]["object"]["controls"]["AnalogueGain"] == 3.0                         # 重新讀入
    assert quad_controls(load_config(pi_yaml), "object")["AwbEnable"] is False
    assert client.get("/api/status").get_json()["tune"]["saved"] is True

    # 白平衡改回自動後儲存：不寫 ColourGains
    assert client.post("/api/quad/awb", json={"mode": "auto"}).get_json()["ok"]
    assert client.post("/api/save").status_code == 200
    assert "ColourGains" not in load_yaml(pi_yaml)["profiles"]["object"]["controls"]


def test_save_requires_exposure_and_gain(client: Any, rig: Rig, pi_yaml: Path) -> None:
    before = pi_yaml.read_text(encoding="utf-8")
    r = client.post("/api/save")                # 還沒套用設定檔：沒有曝光與增益的設定值
    assert r.status_code == 400 and "不寫入" in r.get_json()["error"]
    assert pi_yaml.read_text(encoding="utf-8") == before


def test_tune_record_skipped_when_storage_bad(client: Any, rig: Rig, tmp_path: Path) -> None:
    rig.cfg["storage"]["root"] = str(tmp_path / "missing")
    client.post("/api/tune")
    s = _wait_tune(client)
    assert s["tune"]["error"] is None and s["tune"]["record"] is None
    assert any("沒有存檔" in m for m in s["messages"])


# ---------------------------------------------------------------- 拍照與檔案（P1；P5b 起拍照用 B0397）
def test_photo_and_files_flow(client: Any, rig: Rig, fake_quad: FakeQuad, cfg: dict[str, Any]) -> None:
    assert client.post("/api/profile", json={"profile": "object"}).get_json()["ok"]
    assert client.post("/api/photo/capture").status_code == 400            # 還沒開始
    assert client.post("/api/photo/start", json={"scene": "bad name"}).status_code == 400
    deg = (rig.rotation[0] + 90) % 360
    assert client.post("/api/quad/rotation", json={"rx": 0, "deg": deg}).get_json()["ok"]
    r = client.post("/api/photo/start", json={"scene": "box_test"}).get_json()
    assert r["ok"] and r["path"].startswith("photo/box_test/")
    sess = r["session"]
    assert client.post("/api/photo/start", json={"scene": "box_test"}).status_code == 409
    sj = json.loads((Path(cfg["storage"]["root"]).resolve() / r["path"] / "session.json").read_text(encoding="utf-8"))
    assert sj["format_version"] == 2 and sj["quad"]["display_rotation"]["0"] == deg   # 目前畫面用的旋轉

    # session 開著時鎖定相機設定；顯示旋轉照樣可改（只影響畫面）
    assert client.post("/api/tune").status_code == 409
    assert client.post("/api/profile", json={"profile": "room"}).status_code == 409
    r = client.post("/api/quad/control", json={"name": "AnalogueGain", "value": 2})
    assert r.status_code == 409 and "拍照 session" in r.get_json()["error"]
    assert client.post("/api/quad/awb", json={"mode": "auto"}).status_code == 409
    assert client.post("/api/quad/rotation", json={"rx": 0, "deg": 0}).get_json()["ok"]

    shots = [client.post("/api/photo/capture").get_json() for _ in range(2)]
    assert all(s["ok"] and not s["retake"] and s["readback"] for s in shots), shots
    assert all(s["files"] == [f"photo/box_test/{sess}/{s['group']}/quad.jpg"] for s in shots)
    fake_quad.md_override = {"AnalogueGain": 99.0}                           # 讀回不同 → 待重拍
    bad = client.post("/api/photo/capture").get_json()
    assert bad["ok"] and bad["retake"] and "相機設定讀回不同" in bad["reasons"][0]
    assert any("待重拍" in m for m in client.get("/api/status").get_json()["messages"])
    fake_quad.md_override = {}
    st = client.get("/api/status").get_json()
    assert st["photo"]["groups"] == 3 and st["photo"]["groups_ok"] == 2 and st["photo"]["groups_retake"] == 1
    assert st["photo"]["session"] == sess
    listing = client.get("/api/files").get_json()
    assert listing["sessions"][0]["open"] is True
    r = client.post("/api/files/delete", json={"scene": "box_test", "session": sess, "confirm": sess})
    assert r.status_code == 400 and "正在拍攝" in r.get_json()["error"]

    r = client.post("/api/photo/end").get_json()
    assert r["ok"] and r["summary"]["groups_total"] == 3
    assert client.get("/api/status").get_json()["photo"] is None
    assert client.post("/api/photo/end").status_code == 400

    d = client.get("/api/files/session", query_string={"scene": "box_test", "session": sess}).get_json()
    assert d["ok"] and len(d["groups"]) == 3 and not d["open"] and d["camera"] == "B0397"
    assert d["groups"][0]["readback"] and d["groups"][2]["retake"]
    assert d["rsync"].startswith("rsync -av --progress ") and f"/photo/box_test/{sess}/ " in d["rsync"]
    assert client.get("/api/files/session", query_string={"scene": "box_test", "session": "20000101_000000"}
                      ).status_code == 404

    f = shots[0]["files"][0]
    r = client.get("/files/thumb", query_string={"path": f, "scale": "8"})
    assert r.status_code == 200 and r.mimetype == "image/jpeg"
    side = QUAD_SENSOR[0] // 8 // 2                                         # 4 格合成（files.quad_thumbnail）
    assert cv2.imdecode(np.frombuffer(r.data, np.uint8), cv2.IMREAD_COLOR).shape == (2 * side + 4, 2 * side + 4, 3)
    r = client.get("/files/download", query_string={"path": f})
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    assert r.data == (Path(cfg["storage"]["root"]).resolve() / f).read_bytes()
    r.close()
    assert client.get("/files/download", query_string={"path": "photo/../pi.yaml"}).status_code == 400
    assert client.get("/files/thumb", query_string={"path": f, "scale": "x"}).status_code == 400

    assert client.post("/api/files/notes", json={"scene": "box_test", "session": sess, "text": "測試"}).get_json()["ok"]

    assert client.post("/api/photo/resume", json={"scene": "box_test"}).status_code == 400   # 沒給 session
    r = client.post("/api/photo/resume", json={"scene": "box_test", "session": sess}).get_json()
    assert r["ok"] and r["groups"] == 3
    assert client.post("/api/photo/capture").get_json()["group"] == "group_00004"
    assert client.post("/api/photo/end").get_json()["ok"]

    r = client.post("/api/files/delete", json={"scene": "box_test", "session": sess, "confirm": "x"})
    assert r.status_code == 400
    assert client.post("/api/files/delete", json={"scene": "box_test", "session": sess, "confirm": sess}
                       ).get_json()["ok"]
    assert client.get("/api/files").get_json()["sessions"] == []


def _wait_calib(client: Any, timeout: float = 300.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        s = client.get("/api/status").get_json()
        if not s["calib"]["running"] and s["busy"] is None:
            return s
        time.sleep(0.1)
    raise AssertionError("標定計算沒有結束")


def test_calib_flow(cfg: dict[str, Any], pi_yaml: Path, synth_quad: Any) -> None:
    """標定（B0397）：開始 → 拍合成的 quad.jpg → 計算 → 圖 → 寫入 rig.yaml（備份）→ 排除後重算 →
    重新標定 → 結束。"""
    cfg["quadcam"]["sensor"] = list(QUAD_SIZE)
    cfg["quadcam"]["tiles"] = {k: list(v) for k, v in QUAD_TILES.items()}
    rig = Rig(cfg, pi_yaml, ImageQuad(cfg, synth_quad.groups), "object")
    client = create_app(rig).test_client()

    s = client.get("/api/status").get_json()
    assert s["rig"]["state"] == "mismatch" and "USB" in s["rig"]["text"]       # 測試用的 rig.yaml 是 USB 的標定
    assert s["calib"]["session"] is None and s["calib"]["baseline_mm"] == {"1": None, "2": None, "3": None}
    assert client.post("/api/calib/capture").status_code == 400                        # 還沒開始
    assert client.post("/api/calib/run", json={}).status_code == 400
    assert client.post("/api/calib/save").status_code == 400                           # 沒有結果

    r = client.post("/api/calib/start").get_json()
    assert r["ok"] and r["path"].startswith("calib/object/") and r["scene"] == "calib_object"
    sess = r["session"]
    sdir = Path(cfg["storage"]["root"]).resolve() / r["path"]
    assert client.post("/api/photo/start", json={"scene": "box"}).status_code == 409   # 同時只能開一個 session
    assert client.post("/api/photo/capture").status_code == 400
    r = client.post("/api/quad/control", json={"name": "AnalogueGain", "value": 2})
    assert r.status_code == 409 and "標定 session" in r.get_json()["error"]
    st = client.get("/api/status").get_json()
    assert st["photo"] is None and st["calib"]["session"]["session"] == sess
    sj = json.loads((sdir / "session.json").read_text(encoding="utf-8"))
    assert sj["format_version"] == 2 and sj["quad"]["display_rotation"] == {str(k): v for k, v in rig.rotation.items()}

    for i in range(len(synth_quad.groups)):
        r = client.post("/api/calib/capture").get_json()
        assert r["ok"] and r["group"] == f"group_{i + 1:05d}" and r["retake"] is False, r
        assert set(r["corners"]) == {"cam0", "cam1", "cam2", "cam3"} and r["files"][0].endswith("/quad.jpg"), r

    assert client.post("/api/calib/run", json={"baseline_mm": {"1": "abc"}}).status_code == 400
    assert client.post("/api/calib/run", json={"baseline_mm": 141.4}).status_code == 400      # 要 3 個值
    bl = {str(b): round(v, 1) for b, v in QUAD_BASELINE_MM.items()}
    assert client.post("/api/calib/run", json={"baseline_mm": bl}).get_json()["ok"]
    st = _wait_calib(client)
    assert st["calib"]["error"] is None, st["calib"]["error"]
    assert st["calib"]["result"]["passed"], st["calib"]["result"]
    assert st["calib"]["baseline_mm"] == bl
    j = client.get("/api/calib/summary").get_json()
    assert j["summary"]["passed"] and j["summary"]["session"] == sess and j["summary"]["camera"] == "B0397"
    assert set(j["summary"]["extrinsic"]) == {"1", "2", "3"} and set(j["summary"]["intrinsic"]) == {"0", "1", "2", "3"}
    assert len(j["scp"]) == 2 and j["scp"][0].startswith("scp ") and "/rig.yaml " in j["scp"][0]
    assert "/pi.yaml " in j["scp"][1]

    r = client.get("/calib/image", query_string={"kind": "coverage", "cam": "3"})
    assert r.status_code == 200 and r.mimetype == "image/png"
    r = client.get("/calib/image", query_string={"kind": "group", "group": "group_00002", "cam": "1"})
    assert r.status_code == 200 and r.mimetype == "image/jpeg"
    h, w = cv2.imdecode(np.frombuffer(r.data, np.uint8), cv2.IMREAD_COLOR).shape[:2]   # 切出的一格，依顯示旋轉轉正
    assert (h > w) == (rig.rotation[1] in (90, 270)) and max(h, w) == 640
    assert client.get("/calib/image", query_string={"kind": "group", "group": "../x", "cam": "0"}).status_code == 400
    assert client.get("/calib/image", query_string={"kind": "group", "group": "group_09999", "cam": "0"}
                      ).status_code == 404
    assert client.get("/calib/image", query_string={"kind": "group", "group": "group_00002", "cam": "4"}
                      ).status_code == 400
    assert client.get("/calib/image", query_string={"kind": "x", "cam": "0"}).status_code == 400

    # 寫入 rig.yaml：先備份；寫入後是 B0397 的標定（4 顆、格的大小、tiles、顯示旋轉）
    rig_yaml = pi_yaml.parent / "rig.yaml"
    before = rig_yaml.read_bytes()
    r = client.post("/api/calib/save").get_json()
    assert r["ok"] and r["profile"] == "object", r
    backups = list((pi_yaml.parent / "rig_history").iterdir())
    assert len(backups) == 1 and backups[0].read_bytes() == before and Path(r["backup"]).name == backups[0].name
    prof = load_yaml(rig_yaml)["profiles"]["object"]
    assert prof["camera"] == "B0397" and set(prof["cameras"]) == {0, 1, 2, 3}
    assert prof["image_size"] == [1280, 960] and prof["source"]["session"] == str(sdir)
    assert prof["tiles"] == {k: list(v) for k, v in QUAD_TILES.items()}
    assert prof["cameras"][1]["display_rotation"] == rig.rotation[1]
    assert prof["cameras"][1]["suggested_display_rotation"] == (rig.rotation[0] - 90) % 360   # cam1 滾轉 90°
    st = client.get("/api/status").get_json()
    assert st["rig"]["state"] == "ok" and st["calib"]["saved"] is True

    # 排除一組 → 自動重算
    assert client.post("/api/calib/exclude", json={"group": "group_09999"}).status_code == 404
    r = client.post("/api/calib/exclude", json={"group": "group_00001", "exclude": True}).get_json()
    assert r["ok"] and r["excluded"] == ["group_00001"]
    _wait_calib(client)
    assert client.get("/api/calib/summary").get_json()["summary"]["excluded"] == ["group_00001"]

    # 檔案區看得到標定 session（種類 calib）
    listing = client.get("/api/files").get_json()["sessions"]
    assert [(x["kind"], x["scene"], x["session"], x["open"]) for x in listing] == [("calib", "object", sess, True)]
    d = client.get("/api/files/session", query_string={"kind": "calib", "scene": "object", "session": sess}).get_json()
    assert d["ok"] and d["open"] and len(d["groups"]) == len(synth_quad.groups) and d["results"]
    assert f"/calib/object/{sess}/ " in d["rsync"]
    r = client.post("/api/files/delete", json={"kind": "calib", "scene": "object", "session": sess, "confirm": sess})
    assert r.status_code == 400 and "正在拍攝" in r.get_json()["error"]

    # 重新標定：確認文字不符時不刪；符合時刪除整個 session 並開新的
    assert client.post("/api/calib/restart", json={"confirm": "x"}).status_code == 400
    assert (sdir / "group_00001").is_dir()
    r = client.post("/api/calib/restart", json={"confirm": sess}).get_json()
    assert r["ok"] and r["deleted"] == f"calib/object/{sess}" and r["groups"] == 0
    assert not (sdir / "group_00001").exists()
    st = client.get("/api/status").get_json()
    assert st["calib"]["result"] is None and st["calib"]["session"]["path"] == r["path"]
    assert st["rig"]["state"] == "ok"                                                   # rig.yaml 不受影響

    r = client.post("/api/calib/end").get_json()
    assert r["ok"] and r["path"].startswith("calib/object/")
    assert client.get("/api/status").get_json()["calib"]["session"] is None
    assert client.post("/api/calib/end").status_code == 400


def test_calib_save_rejected_when_not_passed(rig: Rig, client: Any) -> None:
    rig.calib["summary"] = {"passed": False, "run": "run_x", "session": "s", "problems": ["x"], "warnings": []}
    r = client.post("/api/calib/save")
    assert r.status_code == 400 and "未通過" in r.get_json()["error"]
    assert not (rig.config_path.parent / "rig_history").exists()


def test_calib_resume_other_profile(rig: Rig, client: Any, cfg: dict[str, Any]) -> None:
    sess = client.post("/api/calib/start").get_json()["session"]
    assert client.post("/api/calib/end").get_json()["ok"]
    r = client.post("/api/calib/resume", json={"scene": "room", "session": sess})
    assert r.status_code == 400 and "屬於設定檔 room" in r.get_json()["error"]
    r = client.post("/api/calib/resume", json={"scene": "object", "session": sess}).get_json()
    assert r["ok"] and r["kind"] == "calib" and r["session"] == sess
    assert client.post("/api/calib/end").get_json()["ok"]


def test_stop_ends_open_session(rig: Rig, cfg: dict[str, Any]) -> None:
    info = rig.photo_start("box_test")
    rig.photo_capture()
    rig.stop()
    d = Path(cfg["storage"]["root"]).resolve() / info["path"]
    summary = (d / "session_summary.json").read_text(encoding="utf-8")
    assert "程式結束" in summary and (d / "SHA256SUMS").is_file()
    assert rig.photo is None and rig.quad.stopped


# ---------------------------------------------------------------- 錄影（P3；P5d 起 B0397）
REC_T0 = 10**12     # 錄影的假時鐘起點（ns，1000 秒）


def _rec_setup(rig: Rig, cfg: dict[str, Any]) -> list[int]:
    """套用 object；片段 2 秒、監看 0.05 秒；Recorder 的時間、剩餘空間、溫度、電壓改用假的，停止時不等在途影格。
    回傳可改的時鐘。"""
    rig.apply_profile("object")
    cfg["record"].update(segment_s=2, queue_frames=100000, check_every_s=0.05)
    now = [REC_T0]
    rig.recorder_kw = {"now_ns": lambda: now[0], "free_gb": lambda: 1000.0, "temp": lambda: 50.0,
                       "throttled": lambda: 0, "stop_wait_s": 0.0}
    return now


def _rec_frame(k: int, data: bytes) -> Frame:
    """錄影開始後第 k 張（5 fps）：感光元件時間 = 起點 + 0.005 + 0.2 k 秒，收到時間再晚 0.35 秒。"""
    t = round(REC_T0 / 1e9 + 0.005 + 0.2 * k, 6)
    return Frame(t + 0.35, 0.0, data, True, t)


def test_record_flow(client: Any, rig: Rig, fake_quad: FakeQuad, cfg: dict[str, Any]) -> None:
    now = _rec_setup(rig, cfg)
    assert client.post("/api/record/stop").status_code == 400            # 沒有在錄影
    assert client.post("/api/record/start", json={"scene": "bad name"}).status_code == 400
    r = client.post("/api/record/start", json={"scene": "desk_rec"}).get_json()
    assert r["ok"] and r["active"] and r["path"].startswith("video/desk_rec/")
    assert r["camera"] == "B0397" and r["clock"] == "sensor" and r["frame_ms"] == 200.0
    sess = r["session"]
    s = client.get("/api/status").get_json()
    assert s["recording"] and s["record"]["state"] == "recording" and s["busy"] is None
    assert s["quad"]["stats_paused"] is True and s["quad"]["tiles"] == {}   # 錄影中不算 4 格統計（決定 3）
    assert rig.preview_fps() == float(cfg["record"]["preview_fps"]) == 2.0
    assert client.post("/api/record/start", json={"scene": "desk_rec"}).status_code == 409

    # 錄影中不能拍照、標定、改相機設定、自動調整
    for url, js in [("/api/photo/start", {"scene": "x"}), ("/api/calib/start", {}), ("/api/tune", {}),
                    ("/api/profile", {"profile": "object"}),
                    ("/api/quad/control", {"name": "AnalogueGain", "value": 3}),
                    ("/api/quad/awb", {"mode": "auto"})]:
        resp = client.post(url, json=js)
        assert resp.status_code == 409 and "正在錄影" in resp.get_json()["error"], url
    q = {"kind": "video", "scene": "desk_rec", "session": sess}
    r = client.post("/api/files/delete", json={**q, "confirm": sess})
    assert r.status_code == 400 and "正在錄影" in r.get_json()["error"]

    data = fake_quad.latest().data                                        # 測試畫面的 4 合 1
    for k in range(13):                                                   # 2.6 秒：2 段（10 + 3 張）
        fake_quad.emit(_rec_frame(k, data))
    now[0] = REC_T0 + 3 * 10**9
    r = client.post("/api/record/stop").get_json()
    assert r["ok"] and r["summary"]["segments"] == 2 and r["summary"]["cameras"]["quad"]["frames"] == 13
    assert r["summary"]["cameras"]["quad"]["drops"] == 0 and r["summary"]["camera"] == "B0397"
    s = client.get("/api/status").get_json()
    assert not s["recording"] and s["record"]["state"] == "stopped" and s["quad"]["stats_paused"] is False
    assert rig.preview_fps() == float(cfg["web"]["preview_fps"])
    assert client.post("/api/record/stop").status_code == 400

    v = next(x for x in client.get("/api/files").get_json()["sessions"] if x["kind"] == "video")
    assert v["segments"] == 2 and v["ended"] and not v["open"]
    d = client.get("/api/files/session", query_string=q).get_json()
    assert d["ok"] and [g["segment"] for g in d["segments"]] == ["seg_0001", "seg_0002"]
    assert d["camera"] == "B0397" and d["segments"][0]["cams"] == ["quad"]
    assert f"/video/desk_rec/{sess}/ " in d["rsync"]
    r = client.get("/files/frame", query_string={**q, "seg": "seg_0001", "which": "last"})   # 不用 cam
    assert r.status_code == 200 and r.mimetype == "image/jpeg"
    side = QUAD_SENSOR[0] // 8 // 2                                         # 4 格合成（files.quad_thumbnail）
    assert cv2.imdecode(np.frombuffer(r.data, np.uint8), cv2.IMREAD_COLOR).shape == (2 * side + 4, 2 * side + 4, 3)
    assert client.get("/files/frame", query_string={**q, "seg": "seg_0001", "which": "x"}).status_code == 400
    assert client.get("/files/frame", query_string={**q, "seg": "seg_0009"}).status_code == 404
    assert client.get("/files/frame", query_string={**q, "kind": "photo", "seg": "seg_0001"}).status_code == 400
    r = client.get("/files/download", query_string={"path": f"video/desk_rec/{sess}/seg_0001/quad.csv"})
    assert r.status_code == 200 and r.data.startswith(b"frame,t_ns,t_read_ns,offset,bytes\n")
    r.close()

    b = {"scene": "desk_rec", "session": sess, "seg": "seg_0002"}
    assert client.post("/api/files/delete_segment", json={**b, "confirm": "x"}).status_code == 400
    assert client.post("/api/files/delete_segment", json={**b, "confirm": "seg_0002"}).get_json()["ok"]
    d = client.get("/api/files/session", query_string=q).get_json()
    assert [g["segment"] for g in d["segments"]] == ["seg_0001"]


def test_record_monotonic_clock_warns(client: Any, rig: Rig, fake_quad: FakeQuad, cfg: dict[str, Any]) -> None:
    """感光元件時間不可用（決定 1）：改用收到時間，網頁警告、session.json 記錄原因。"""
    now = _rec_setup(rig, cfg)
    fake_quad.sensor_lag_s = 2.0                       # 比 record.sensor_lag_max_ms（1000）大
    r = client.post("/api/record/start", json={"scene": "desk_rec"}).get_json()
    assert r["ok"] and r["clock"] == "monotonic" and not r["clock_check"]["ok"]
    assert any("感光元件時間不可用" in w for w in r["warnings"])
    assert any("感光元件時間不可用" in m for m in client.get("/api/status").get_json()["messages"])
    now[0] = REC_T0 + 10**9
    assert client.post("/api/record/stop").get_json()["ok"]
    sj = json.loads((Path(cfg["storage"]["root"]).resolve() / r["path"] / "session.json").read_text(encoding="utf-8"))
    assert sj["clock"] == "monotonic" and "容許 0–1000" in sj["clock_check"]["reason"]


def _record_check(client: Any, rig: Rig) -> list[str]:
    """重新計算亮度後的提醒（統計最多每 1 秒算一次，測試要清掉上次的結果）。"""
    rig._quad_stats = (0.0, 0.0, None)
    return client.get("/api/status").get_json()["record_check"]


def test_record_check(client: Any, rig: Rig, fake_quad: FakeQuad, cfg: dict[str, Any]) -> None:
    """錄影前的提醒（PLAN.md 第 11.3 節）：白平衡沒鎖定、太暗、太亮；只提醒，照樣可以錄影並寫進紀錄。"""
    now = _rec_setup(rig, cfg)                         # object：白平衡鎖定、增益 6 → 測試畫面約 170
    chk = _record_check(client, rig)
    assert len(chk) == 1 and "太亮" in chk[0] and "100–150" in chk[0]
    fake_quad.set_controls({"AnalogueGain": 3.0})      # 約 112
    assert _record_check(client, rig) == []

    rig.apply_profile("room")                          # 沒有設定值：增益 1、白平衡自動 → 約 37
    chk = _record_check(client, rig)
    assert len(chk) == 2 and "白平衡是自動" in chk[0] and "太暗" in chk[1]
    r = client.post("/api/record/start", json={"scene": "desk_rec"}).get_json()
    assert r["ok"] and r["active"]
    assert any("白平衡是自動" in w for w in r["warnings"]) and any("太暗" in w for w in r["warnings"])
    s = client.get("/api/status").get_json()
    assert s["record_check"] == [] and any("太暗" in m for m in s["messages"])          # 錄影中不計算
    now[0] = REC_T0 + 10**9
    summary = client.post("/api/record/stop").get_json()["summary"]
    assert any("白平衡是自動" in w for w in summary["warnings"]) and any("太暗" in w for w in summary["warnings"])


def test_record_keeps_rig_yaml(client: Any, rig: Rig, pi_yaml: Path, cfg: dict[str, Any]) -> None:
    """錄影附上當時的 rig.yaml（PLAN.md 第 11.4 節）：bytes 相同；沒有 rig.yaml 時照樣錄影並提醒。"""
    now = _rec_setup(rig, cfg)
    root = Path(cfg["storage"]["root"]).resolve()
    src = pi_yaml.parent / "rig.yaml"
    r = client.post("/api/record/start", json={"scene": "desk_rec"}).get_json()
    now[0] = REC_T0 + 10**9
    assert client.post("/api/record/stop").get_json()["ok"]
    d = root / r["path"]
    assert (d / "rig.yaml").read_bytes() == src.read_bytes()
    assert json.loads((d / "session.json").read_text(encoding="utf-8"))["rig_file"] == "rig.yaml"

    src.unlink()
    now[0] = REC_T0
    r = client.post("/api/record/start", json={"scene": "desk_rec2"}).get_json()   # 另一個場景：同一秒內不能重複
    assert r["ok"] and any("沒有附上標定" in w for w in r["warnings"])
    now[0] = REC_T0 + 10**9
    assert client.post("/api/record/stop").get_json()["ok"]
    d = root / r["path"]
    assert not (d / "rig.yaml").exists()
    assert json.loads((d / "session.json").read_text(encoding="utf-8"))["rig_file"] is None


def test_install_signals() -> None:
    """SSH 斷線（SIGHUP）時程式不結束；SIGTERM 照舊轉成 KeyboardInterrupt（PLAN.md 第 11.2 節）。"""
    old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        install_signals()
        assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
        signal.raise_signal(signal.SIGHUP)             # 沒有忽略的話，測試程式會在這裡結束
        with pytest.raises(KeyboardInterrupt):
            signal.raise_signal(signal.SIGTERM)
    finally:
        for s, h in old.items():
            signal.signal(s, h)


def test_record_rejected_while_photo_open(client: Any, rig: Rig, cfg: dict[str, Any]) -> None:
    _rec_setup(rig, cfg)
    assert client.post("/api/photo/start", json={"scene": "box_test"}).get_json()["ok"]
    r = client.post("/api/record/start", json={"scene": "desk_rec"})
    assert r.status_code == 409 and "開著" in r.get_json()["error"]
    assert client.post("/api/photo/end").get_json()["ok"]


def test_stop_ends_recording(rig: Rig, cfg: dict[str, Any]) -> None:
    _rec_setup(rig, cfg)
    info = rig.record_start("desk_rec")
    assert rig.recording and rig.open_key == ("video", "desk_rec", info["session"])
    rig.stop()
    d = Path(cfg["storage"]["root"]).resolve() / info["path"]
    summary = json.loads((d / "session_summary.json").read_text(encoding="utf-8"))
    assert summary["stop_reason"] == "stopped" and summary["stop_text"] == "程式結束"
    assert (d / "seg_0001" / "segment.json").is_file()
    assert not rig.recording and rig.open_key is None and rig.quad.stopped
