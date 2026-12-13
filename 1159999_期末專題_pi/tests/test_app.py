"""app.py：Rig 與網址（Flask 測試用戶端，假相機）。

程式來源：① pytest、Flask test_client ③ 自行撰寫
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from conftest import FakeCamera
from pi_rig.app import BusyError, Rig, create_app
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
