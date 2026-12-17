"""app.py：Rig 與網址（Flask 測試用戶端，假相機）。

程式來源：① pytest、Flask test_client ③ 自行撰寫
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from conftest import FakeCamera, ImageCamera
from pi_rig.app import BusyError, Rig, create_app
from pi_rig.cameras import Frame
from pi_rig.config import load_yaml, wanted_controls

pytest.importorskip("flask")   # create_app 在函式內才匯入 Flask；沒有安裝時略過本檔


@pytest.fixture
def rig(cfg: dict[str, Any], pi_yaml: Path, fake_cams: list[FakeCamera]) -> Rig:
    return Rig(cfg, pi_yaml, fake_cams, "object")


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


def test_status(client: Any) -> None:
    s = client.get("/api/status").get_json()
    assert s["profile"] == "object" and "object" in s["profiles"]
    assert s["busy"] is None
    assert s["storage"]["ok"] is True
    assert s["stream"] == {"tab": None, "open": 0}
    assert {"temp_c", "throttled", "cpu_pct", "threads", "mem_used_mb"} <= set(s["system"])
    assert [c["id"] for c in s["cameras"]] == [0, 1]
    st = s["cameras"][0]["stats"]
    assert {"brightness", "saturated_pct", "sharpness"} == set(st)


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
    w, h = 2048 // 4, 1536 // 4                 # 依 pi.yaml 的解析度與 preview_reduce
    assert img.shape == (h, 2 * w + 4, 3)


def test_control(client: Any, fake_cams: list[FakeCamera]) -> None:
    r = client.post("/api/control", json={"cam": 1, "name": "gain", "value": 32})
    assert r.status_code == 200 and r.get_json()["readback"]["gain"] == 32
    assert fake_cams[1].controls["gain"] == 32
    for body in ({"cam": 0, "name": "sharpness", "value": 1}, {"cam": 0, "name": "gain", "value": 999},
                 {"cam": 5, "name": "gain", "value": 1}, {"cam": 0}):
        r = client.post("/api/control", json=body)
        assert r.status_code == 400 and r.get_json()["ok"] is False, body


def test_busy_rejects(client: Any, rig: Rig) -> None:
    rig.begin("錄影")
    try:
        r = client.post("/api/control", json={"cam": 0, "name": "gain", "value": 1})
        assert r.status_code == 409 and "錄影" in r.get_json()["error"]
        assert client.post("/api/tune").status_code == 409
        assert client.post("/api/save").status_code == 409
        with pytest.raises(BusyError):
            rig.apply_profile("object")
    finally:
        rig.end()


def test_apply_profile(client: Any, rig: Rig, fake_cams: list[FakeCamera]) -> None:
    r = client.post("/api/profile", json={"profile": "room"})
    assert r.status_code == 200
    for c in fake_cams:
        want = {k: int(v) for k, v in wanted_controls(rig.cfg, "room", c.cam_id).items() if v is not None}
        assert want["focus_absolute"] == 100
        assert all(c.controls[k] == v for k, v in want.items())
    assert rig.profile == "room"
    assert client.post("/api/profile", json={"profile": "nope"}).status_code == 400


def test_tune_and_save(client: Any, rig: Rig, pi_yaml: Path, cfg: dict[str, Any]) -> None:
    assert client.post("/api/tune").get_json()["ok"] is True
    s = _wait_tune(client)
    t = s["tune"]
    assert t["error"] is None, t["error"]
    res = t["result"]
    assert res["0"]["gain"]["best"] == 48 and abs(res["0"]["focus"]["best"] - 437) <= 5
    assert res["1"]["gain"]["best"] == 16 and abs(res["1"]["focus"]["best"] - 612) <= 5
    # 掃描紀錄存在資料根目錄的 tuning/ 下
    rec = Path(t["record"])
    assert rec.parent.resolve() == Path(cfg["storage"]["root"]).resolve() / "tuning" and rec.exists()
    # 狀態列的讀回值已更新
    assert s["cameras"][0]["controls"] == {"focus_absolute": res["0"]["focus"]["best"], "gain": 48}

    r = client.post("/api/save")
    assert r.status_code == 200, r.get_json()
    cams = load_yaml(pi_yaml)["profiles"]["object"]["cameras"]
    assert cams[0] == {"focus_absolute": res["0"]["focus"]["best"], "gain": 48}
    assert cams[1] == {"focus_absolute": res["1"]["focus"]["best"], "gain": 16}
    assert client.get("/api/status").get_json()["tune"]["saved"] is True


def test_tune_record_skipped_when_storage_bad(client: Any, rig: Rig, tmp_path: Path) -> None:
    rig.cfg["storage"]["root"] = str(tmp_path / "missing")
    client.post("/api/tune")
    s = _wait_tune(client)
    assert s["tune"]["error"] is None and s["tune"]["record"] is None
    assert any("沒有存檔" in m for m in s["messages"])


# ---------------------------------------------------------------- 拍照與檔案（P1）
def test_photo_and_files_flow(client: Any, rig: Rig, fake_cams: list[FakeCamera], cfg: dict[str, Any]) -> None:
    for c in fake_cams:
        c.set_controls(wanted_controls(cfg, "object", c.cam_id))
    assert client.post("/api/photo/capture").status_code == 400            # 還沒開始
    assert client.post("/api/photo/start", json={"scene": "bad name"}).status_code == 400
    r = client.post("/api/photo/start", json={"scene": "box_test"}).get_json()
    assert r["ok"] and r["path"].startswith("photo/box_test/")
    sess = r["session"]
    assert client.post("/api/photo/start", json={"scene": "box_test"}).status_code == 409

    # session 開著時鎖定相機設定
    assert client.post("/api/tune").status_code == 409
    assert client.post("/api/profile", json={"profile": "room"}).status_code == 409
    r = client.post("/api/control", json={"cam": 0, "name": "gain", "value": 5})
    assert r.status_code == 409 and "拍照 session" in r.get_json()["error"]

    shots = [client.post("/api/photo/capture").get_json() for _ in range(2)]
    assert all(s["ok"] and not s["retake"] for s in shots), shots
    st = client.get("/api/status").get_json()
    assert st["photo"]["groups"] == 2 and st["photo"]["groups_ok"] == 2 and st["photo"]["session"] == sess
    listing = client.get("/api/files").get_json()
    assert listing["sessions"][0]["open"] is True
    r = client.post("/api/files/delete", json={"scene": "box_test", "session": sess, "confirm": sess})
    assert r.status_code == 400 and "正在拍攝" in r.get_json()["error"]

    r = client.post("/api/photo/end").get_json()
    assert r["ok"] and r["summary"]["groups_total"] == 2
    assert client.get("/api/status").get_json()["photo"] is None
    assert client.post("/api/photo/end").status_code == 400

    d = client.get("/api/files/session", query_string={"scene": "box_test", "session": sess}).get_json()
    assert d["ok"] and len(d["groups"]) == 2 and not d["open"]
    assert d["rsync"].startswith("rsync -av --progress ") and f"/photo/box_test/{sess}/ " in d["rsync"]
    assert client.get("/api/files/session", query_string={"scene": "box_test", "session": "20000101_000000"}
                      ).status_code == 404

    f = shots[0]["files"][0]
    r = client.get("/files/thumb", query_string={"path": f, "scale": "8"})
    assert r.status_code == 200 and r.mimetype == "image/jpeg"
    r = client.get("/files/download", query_string={"path": f})
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    assert r.data == (Path(cfg["storage"]["root"]).resolve() / f).read_bytes()
    r.close()
    assert client.get("/files/download", query_string={"path": "photo/../pi.yaml"}).status_code == 400
    assert client.get("/files/thumb", query_string={"path": f, "scale": "x"}).status_code == 400

    assert client.post("/api/files/notes", json={"scene": "box_test", "session": sess, "text": "測試"}).get_json()["ok"]

    assert client.post("/api/photo/resume", json={"scene": "box_test"}).status_code == 400   # 沒給 session
    r = client.post("/api/photo/resume", json={"scene": "box_test", "session": sess}).get_json()
    assert r["ok"] and r["groups"] == 2
    assert client.post("/api/photo/capture").get_json()["group"] == "group_00003"
    assert client.post("/api/photo/end").get_json()["ok"]

    r = client.post("/api/files/delete", json={"scene": "box_test", "session": sess, "confirm": "x"})
    assert r.status_code == 400
    assert client.post("/api/files/delete", json={"scene": "box_test", "session": sess, "confirm": sess}
                       ).get_json()["ok"]
    assert client.get("/api/files").get_json()["sessions"] == []


def _wait_calib(client: Any, timeout: float = 120.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        s = client.get("/api/status").get_json()
        if not s["calib"]["running"] and s["busy"] is None:
            return s
        time.sleep(0.1)
    raise AssertionError("標定計算沒有結束")


def test_calib_flow(cfg: dict[str, Any], pi_yaml: Path, synth: Any) -> None:
    """標定：開始 → 拍合成的 ChArUco 組 → 計算 → 圖 → 寫入 rig.yaml（備份）→ 排除後重算 → 重新標定 → 結束。"""
    cams = [ImageCamera(0, [g[0] for g in synth.groups]), ImageCamera(1, [g[1] for g in synth.groups])]
    for c in cams:
        c.set_controls(wanted_controls(cfg, "object", c.cam_id))
    rig = Rig(cfg, pi_yaml, cams, "object")
    client = create_app(rig).test_client()

    s = client.get("/api/status").get_json()
    assert s["rig"]["state"] == "mismatch" and "cam0 130 ≠ 150" in s["rig"]["text"]   # 原資料夾的標定（對焦 150）
    assert s["calib"]["session"] is None and s["calib"]["baseline_mm"] == 341.0
    assert client.post("/api/calib/capture").status_code == 400                        # 還沒開始
    assert client.post("/api/calib/run", json={}).status_code == 400
    assert client.post("/api/calib/save").status_code == 400                           # 沒有結果

    r = client.post("/api/calib/start").get_json()
    assert r["ok"] and r["path"].startswith("calib/object/") and r["scene"] == "calib_object"
    sess = r["session"]
    sdir = Path(cfg["storage"]["root"]).resolve() / r["path"]
    assert client.post("/api/photo/start", json={"scene": "box"}).status_code == 409   # 同時只能開一個 session
    assert client.post("/api/photo/capture").status_code == 400
    r = client.post("/api/control", json={"cam": 0, "name": "gain", "value": 5})
    assert r.status_code == 409 and "標定 session" in r.get_json()["error"]
    st = client.get("/api/status").get_json()
    assert st["photo"] is None and st["calib"]["session"]["session"] == sess

    for i in range(len(synth.groups)):
        r = client.post("/api/calib/capture").get_json()
        assert r["ok"] and r["group"] == f"group_{i + 1:05d}" and r["retake"] is False and "corners" in r, r

    assert client.post("/api/calib/run", json={"baseline_mm": "abc"}).status_code == 400
    assert client.post("/api/calib/run", json={"baseline_mm": 341.0}).get_json()["ok"]
    st = _wait_calib(client)
    assert st["calib"]["error"] is None, st["calib"]["error"]
    assert st["calib"]["result"]["passed"], st["calib"]["result"]
    j = client.get("/api/calib/summary").get_json()
    assert j["summary"]["passed"] and j["summary"]["session"] == sess
    assert len(j["scp"]) == 2 and j["scp"][0].startswith("scp ") and "/rig.yaml " in j["scp"][0]
    assert "/pi.yaml " in j["scp"][1]

    r = client.get("/calib/image", query_string={"kind": "coverage", "cam": "1"})
    assert r.status_code == 200 and r.mimetype == "image/png"
    r = client.get("/calib/image", query_string={"kind": "group", "group": "group_00002", "cam": "0"})
    assert r.status_code == 200 and r.mimetype == "image/jpeg"
    assert client.get("/calib/image", query_string={"kind": "group", "group": "../x", "cam": "0"}).status_code == 400
    assert client.get("/calib/image", query_string={"kind": "group", "group": "group_09999", "cam": "0"}
                      ).status_code == 404
    assert client.get("/calib/image", query_string={"kind": "x", "cam": "0"}).status_code == 400

    # 寫入 rig.yaml：先備份，寫入後對焦一致
    rig_yaml = pi_yaml.parent / "rig.yaml"
    before = rig_yaml.read_bytes()
    r = client.post("/api/calib/save").get_json()
    assert r["ok"] and r["profile"] == "object", r
    backups = list((pi_yaml.parent / "rig_history").iterdir())
    assert len(backups) == 1 and backups[0].read_bytes() == before and Path(r["backup"]).name == backups[0].name
    prof = load_yaml(rig_yaml)["profiles"]["object"]
    want = {i: wanted_controls(cfg, "object", i)["focus_absolute"] for i in (0, 1)}  # pi.yaml 的值（實機標定後會變）
    assert prof["cameras"][0]["focus_absolute"] == want[0] and prof["cameras"][1]["focus_absolute"] == want[1]
    assert prof["image_size"] == [1280, 960] and prof["source"]["session"] == str(sdir)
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
    assert d["ok"] and d["open"] and len(d["groups"]) == len(synth.groups) and d["results"]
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


def test_calib_resume_other_profile(rig: Rig, client: Any, fake_cams: list[FakeCamera], cfg: dict[str, Any]) -> None:
    for c in fake_cams:
        c.set_controls(wanted_controls(cfg, "object", c.cam_id))
    sess = client.post("/api/calib/start").get_json()["session"]
    assert client.post("/api/calib/end").get_json()["ok"]
    r = client.post("/api/calib/resume", json={"scene": "room", "session": sess})
    assert r.status_code == 400 and "屬於設定檔 room" in r.get_json()["error"]
    r = client.post("/api/calib/resume", json={"scene": "object", "session": sess}).get_json()
    assert r["ok"] and r["kind"] == "calib" and r["session"] == sess
    assert client.post("/api/calib/end").get_json()["ok"]


def test_stop_ends_open_session(rig: Rig, fake_cams: list[FakeCamera], cfg: dict[str, Any]) -> None:
    for c in fake_cams:
        c.set_controls(wanted_controls(cfg, "object", c.cam_id))
    info = rig.photo_start("box_test")
    rig.photo_capture()
    rig.stop()
    d = Path(cfg["storage"]["root"]).resolve() / info["path"]
    summary = (d / "session_summary.json").read_text(encoding="utf-8")
    assert "程式結束" in summary and (d / "SHA256SUMS").is_file()
    assert rig.photo is None and all(c.stopped for c in fake_cams)


# ---------------------------------------------------------------- 錄影（P3）
REC_T0 = 10**12     # 錄影的假時鐘起點（ns，1000 秒）


def _rec_setup(rig: Rig, fake_cams: list[FakeCamera], cfg: dict[str, Any]) -> list[int]:
    """片段 2 秒、監看 0.05 秒；Recorder 的時間、剩餘空間、溫度、電壓改用假的。回傳可改的時鐘。"""
    for c in fake_cams:
        c.set_controls(wanted_controls(cfg, "object", c.cam_id))
    cfg["record"].update(segment_s=2, queue_frames=100000, check_every_s=0.05)
    now = [REC_T0]
    rig.recorder_kw = {"now_ns": lambda: now[0], "free_gb": lambda: 1000.0, "temp": lambda: 50.0,
                       "throttled": lambda: 0}
    return now


def test_record_flow(client: Any, rig: Rig, fake_cams: list[FakeCamera], cfg: dict[str, Any]) -> None:
    now = _rec_setup(rig, fake_cams, cfg)
    assert client.post("/api/record/stop").status_code == 400            # 沒有在錄影
    assert client.post("/api/record/start", json={"scene": "bad name"}).status_code == 400
    r = client.post("/api/record/start", json={"scene": "desk_rec"}).get_json()
    assert r["ok"] and r["active"] and r["path"].startswith("video/desk_rec/")
    sess = r["session"]
    s = client.get("/api/status").get_json()
    assert s["recording"] and s["record"]["state"] == "recording" and s["busy"] is None
    assert rig.preview_fps() == 5.0
    assert client.post("/api/record/start", json={"scene": "desk_rec"}).status_code == 409

    # 錄影中不能拍照、標定、改相機設定、自動調整
    for url, js in [("/api/photo/start", {"scene": "x"}), ("/api/calib/start", {}), ("/api/tune", {}),
                    ("/api/profile", {"profile": "object"}),
                    ("/api/control", {"cam": 0, "name": "gain", "value": 3})]:
        resp = client.post(url, json=js)
        assert resp.status_code == 409 and "正在錄影" in resp.get_json()["error"], url
    q = {"kind": "video", "scene": "desk_rec", "session": sess}
    r = client.post("/api/files/delete", json={**q, "confirm": sess})
    assert r.status_code == 400 and "正在錄影" in r.get_json()["error"]

    ok, buf = cv2.imencode(".jpg", np.zeros((48, 64, 3), np.uint8))
    assert ok
    for k in range(75):                                                   # 2.5 秒：2 段
        for c in fake_cams:
            c.emit(Frame(REC_T0 / 1e9 + 0.005 + k / 30.0, 0.0, buf.tobytes(), True))
    now[0] = REC_T0 + 3 * 10**9
    r = client.post("/api/record/stop").get_json()
    assert r["ok"] and r["summary"]["segments"] == 2 and r["summary"]["cameras"]["cam0"]["frames"] == 75
    s = client.get("/api/status").get_json()
    assert not s["recording"] and s["record"]["state"] == "stopped"
    assert rig.preview_fps() == 10.0
    assert client.post("/api/record/stop").status_code == 400

    v = next(x for x in client.get("/api/files").get_json()["sessions"] if x["kind"] == "video")
    assert v["segments"] == 2 and v["ended"] and not v["open"]
    d = client.get("/api/files/session", query_string=q).get_json()
    assert d["ok"] and [g["segment"] for g in d["segments"]] == ["seg_0001", "seg_0002"]
    assert f"/video/desk_rec/{sess}/ " in d["rsync"]
    r = client.get("/files/frame", query_string={**q, "seg": "seg_0001", "cam": "1", "which": "last"})
    assert r.status_code == 200 and r.mimetype == "image/jpeg"
    assert client.get("/files/frame", query_string={**q, "seg": "seg_0001", "which": "x"}).status_code == 400
    assert client.get("/files/frame", query_string={**q, "seg": "seg_0009"}).status_code == 404
    assert client.get("/files/frame", query_string={**q, "kind": "photo", "seg": "seg_0001"}).status_code == 400
    r = client.get("/files/download", query_string={"path": f"video/desk_rec/{sess}/seg_0001/cam0.csv"})
    assert r.status_code == 200 and r.data.startswith(b"frame,t_ns,t_read_ns,offset,bytes\n")
    r.close()

    b = {"scene": "desk_rec", "session": sess, "seg": "seg_0002"}
    assert client.post("/api/files/delete_segment", json={**b, "confirm": "x"}).status_code == 400
    assert client.post("/api/files/delete_segment", json={**b, "confirm": "seg_0002"}).get_json()["ok"]
    d = client.get("/api/files/session", query_string=q).get_json()
    assert [g["segment"] for g in d["segments"]] == ["seg_0001"]


def test_record_rejected_while_photo_open(client: Any, rig: Rig, fake_cams: list[FakeCamera],
                                          cfg: dict[str, Any]) -> None:
    _rec_setup(rig, fake_cams, cfg)
    assert client.post("/api/photo/start", json={"scene": "box_test"}).get_json()["ok"]
    r = client.post("/api/record/start", json={"scene": "desk_rec"})
    assert r.status_code == 409 and "開著" in r.get_json()["error"]
    assert client.post("/api/photo/end").get_json()["ok"]


def test_stop_ends_recording(rig: Rig, fake_cams: list[FakeCamera], cfg: dict[str, Any]) -> None:
    _rec_setup(rig, fake_cams, cfg)
    info = rig.record_start("desk_rec")
    assert rig.recording and rig.open_key == ("video", "desk_rec", info["session"])
    rig.stop()
    d = Path(cfg["storage"]["root"]).resolve() / info["path"]
    summary = json.loads((d / "session_summary.json").read_text(encoding="utf-8"))
    assert summary["stop_reason"] == "stopped" and summary["stop_text"] == "程式結束"
    assert (d / "seg_0001" / "segment.json").is_file()
    assert not rig.recording and rig.open_key is None and all(c.stopped for c in fake_cams)
