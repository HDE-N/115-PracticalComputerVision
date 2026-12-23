"""photo.py：拍照與標定 session 的檔案格式、待重拍、接續、SHA256SUMS（B0397）。

程式來源：① pytest ③ 自行撰寫
P5b（2026-12-18）：新增 B0397 的拍照測試（quad.jpg、讀回檢查、接續條件、session.json 的格式）。
P5c（2026-12-18）：UsbShot 刪除，USB 相機的測試（同步挑影格對照原版、時間差、對焦讀回）一起刪除；
  標定 session 改用 B0397（quad.jpg 切成 4 格各數角點）；USB 相機的 session 不能接續。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from conftest import QUAD_SENSOR, FakeQuad, ImageQuad
from pi_rig.calib import BoardCounter
from pi_rig.cameras import Frame
from pi_rig.config import load_yaml, quad_controls
from pi_rig.photo import (
    QUAD_FILE,
    QUAD_FORMAT,
    SUMS_NAME,
    CaptureError,
    PhotoSession,
    check_scene_name,
    controls_differ,
    sha256_file,
)
from synth_calib import BOARD_YAML, QUAD_SIZE

ROT = {0: 90, 1: 180, 2: 270, 3: 0}
# 測試用的固定設定（不依賴 pi.yaml 實機存的值）：白平衡鎖定
Q0 = {"AwbEnable": False, "ColourGains": (2.0, 1.8), "ExposureTime": 8333, "AnalogueGain": 4.0}


@pytest.mark.parametrize("name", ["box_001", "A", "desk-2", "x" * 64])
def test_scene_name_ok(name: str) -> None:
    assert check_scene_name(name) == name


@pytest.mark.parametrize("name", ["", "_tmpl", "-a", "a/b", "..", "中文", "a b", "x" * 65])
def test_scene_name_rejected(name: str) -> None:
    with pytest.raises(CaptureError):
        check_scene_name(name)


# ---------------------------------------------------------------- 拍照（B0397，P5b，PLAN.md 第 10.13 節）
def _qstart(cfg: dict[str, Any], quad: FakeQuad, thr: list[int] | None = None,
            scene: str = "box_quad") -> PhotoSession:
    quad.set_controls(quad_controls(cfg, "object"))
    quad.set_controls(Q0)
    seq = iter(thr or [])
    return PhotoSession.start(cfg, quad, "object", scene, rotation=ROT, throttled=lambda: next(seq, 0),
                              temp=lambda: 45.0)


def test_quad_session_files(cfg: dict[str, Any], fake_quad: FakeQuad, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _qstart(cfg, fake_quad)
    d = s.session_dir
    made: list[Frame] = []
    frame = fake_quad._frame

    def spy() -> Frame:
        f = frame()
        made.append(f)
        return f

    monkeypatch.setattr(fake_quad, "_frame", spy)
    for _ in range(3):
        r = s.capture()
        assert r["ok"] and not r["retake"] and r["reasons"] == [], r
        assert r["files"] == [f"{s.rel}/{r['group']}/{QUAD_FILE}"] and r["skew_ms"] is None
        assert r["readback"]["AnalogueGain"] == 4.0 and abs(r["readback"]["ExposureTime"] - 8333) <= 0.02 * 8333
    summary = s.end()
    assert summary["groups_total"] == 3 and summary["groups_ok_this_run"] == 3
    assert summary["camera_disconnects"] == {"quad": {"start_retries": 0, "restarts": 0, "events": []}}
    assert s.end() == {}                                   # 重複結束不再寫

    # session.json：format_version、quad、4 顆邏輯相機的切格位置、共用的控制項
    sj = json.loads((d / "session.json").read_text(encoding="utf-8"))
    assert sj["format_version"] == QUAD_FORMAT and sj["camera"] == "B0397" and "stream" not in sj
    assert sj["mode"] == "scene" and sj["scene"] == "box_quad" and sj["profile"] == "object"
    tw, th = QUAD_SENSOR[0] // 2, QUAD_SENSOR[1] // 2
    assert sj["quad"]["size"] == QUAD_SENSOR and sj["quad"]["tile"] == [tw, th]
    assert sj["quad"]["colour_space"] == "sYCC"             # P6：亮度 0–255（沒有這個欄位 = 修正前拍的）
    assert sj["quad"]["display_rotation"] == {str(k): v for k, v in ROT.items()}
    assert sj["quad"]["tiles"] == {str(k): list(v) for k, v in cfg["quadcam"]["tiles"].items()}
    assert [c["name"] for c in sj["cameras"]] == ["RX0", "RX1", "RX2", "RX3"]
    for c in sj["cameras"]:
        row, col = c["tile"]
        assert c["rect"] == [col * tw, row * th, tw, th]
    assert sj["controls"]["wanted"]["AnalogueGain"] == 4.0 and sj["controls"]["mismatch"] == []

    # group.json 與 quad.jpg：原始 bytes 不變
    assert len(made) == 3
    for i, f in enumerate(made, 1):
        g = d / f"group_{i:05d}"
        assert (g / QUAD_FILE).read_bytes() == f.data
        gj = json.loads((g / "group.json").read_text(encoding="utf-8"))
        assert gj["frames"] == [{"cam": "quad", "file": QUAD_FILE, "t_mono": f.t_mono, "t_wall": f.t_wall,
                                 "t_sensor": f.t_buf, "bytes": len(f.data), "raw_mjpeg": True}]
        assert gj["controls_wanted"] == {"AwbEnable": False, "ExposureTime": 8333, "AnalogueGain": 4.0,
                                         "ColourGains": [2.0, 1.8]}
        assert gj["controls_readback"]["ColourGains"] == [2.0, 1.8]
        assert gj["retake"] is False and gj["throttled"] == 0 and gj["temp_c"] == 45.0
        assert "skew_ms" not in gj and "focus_readback" not in gj and "charuco_corners" not in gj

    # SHA256SUMS：列出所有檔案（不含本身與 notes.txt），雜湊正確
    lines = (d / SUMS_NAME).read_text(encoding="utf-8").splitlines()
    listed = {ln.split("  ", 1)[1]: ln.split("  ", 1)[0] for ln in lines}
    expect = {p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file() and p.name != SUMS_NAME}
    assert set(listed) == expect and "session_summary.json" in listed and f"group_00001/{QUAD_FILE}" in listed
    assert all(sha256_file(d / k) == v for k, v in listed.items())


def test_quad_retake_reasons(cfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    s = _qstart(cfg, fake_quad)
    fake_quad.md_override = {"AnalogueGain": 3.0}                  # 讀回和設定不同
    r = s.capture()
    assert r["retake"] and any("相機設定讀回不同" in x and "AnalogueGain 讀回 3.0" in x for x in r["reasons"])
    fake_quad.md_override = {"ExposureTime": 8400}                 # 差 0.8% < 2%：通過
    assert s.capture()["reasons"] == []
    fake_quad.md_override = {}
    fake_quad.md_missing = True                                     # 對不到 metadata
    r = s.capture()
    assert r["retake"] and r["reasons"] == ["讀不到這張的相機設定（metadata）"] and r["readback"] is None
    gj = json.loads((s.session_dir / "group_00003" / "group.json").read_text(encoding="utf-8"))
    assert gj["controls_readback"] is None and gj["retake"] is True
    fake_quad.md_missing = False
    cfg["capture"]["controls_check"] = False                        # 關閉讀回檢查
    fake_quad.md_override = {"AnalogueGain": 3.0}
    assert s.capture()["reasons"] == []
    assert s.info()["groups_retake"] == 2 and s.info()["groups_ok"] == 2


def test_quad_no_frame_and_undervoltage(cfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    s = _qstart(cfg, fake_quad, thr=[0x1, 0x1, 0x1])
    fake_quad.no_frames = True
    with pytest.raises(CaptureError, match="B0397 2 秒內沒有影格"):
        s.capture()
    assert s.group_idx == 0 and not list(s.session_dir.glob("group_*"))
    fake_quad.no_frames = False
    for _ in range(3):
        r = s.capture()
        assert "電壓不足" in r["reasons"] and r["retake"]
    assert r["stopped"] and "連續 3 組" in r["stopped"]
    with pytest.raises(CaptureError, match="已停止拍攝"):
        s.capture()
    assert s.end()["stopped_reason"].startswith("連續 3 組")


def test_quad_resume(cfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    s = _qstart(cfg, fake_quad)
    s.capture()
    s.end()
    r = PhotoSession.resume(cfg, fake_quad, "object", "box_quad", s.session, temp=lambda: None)
    assert r.group_idx == 1 and r.capture()["group"] == "group_00002"
    r.end()
    assert list(s.session_dir.glob("session_resume_*.json"))
    first = json.loads((s.session_dir / "session.json").read_text(encoding="utf-8"))
    assert first["session"] == s.session                    # 第一次的紀錄保留

    fake_quad.set_controls({"AnalogueGain": 8.0})                  # 增益不同：拒絕
    with pytest.raises(CaptureError, match=r"相機設定和這個 session 不同（AnalogueGain 4\.0 → 8\.0）"):
        PhotoSession.resume(cfg, fake_quad, "object", "box_quad", s.session)
    fake_quad.set_controls({"AnalogueGain": 4.0, "ExposureTime": 8300})   # 差 < 2%：可以
    PhotoSession.resume(cfg, fake_quad, "object", "box_quad", s.session).end()
    fake_quad.set_controls({"AwbEnable": True})                    # 白平衡改成自動：拒絕
    with pytest.raises(CaptureError, match="白平衡 鎖定 → 自動"):
        PhotoSession.resume(cfg, fake_quad, "object", "box_quad", s.session)
    with pytest.raises(CaptureError, match="設定檔"):
        PhotoSession.resume(cfg, fake_quad, "room", "box_quad", s.session)
    with pytest.raises(CaptureError, match="沒有"):
        PhotoSession.resume(cfg, fake_quad, "object", "box_quad", "20000101_000000")
    with pytest.raises(CaptureError, match="不合規則"):
        PhotoSession.resume(cfg, fake_quad, "object", "box_quad", "../x")


def test_resume_rejects_usb_session(cfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    """USB 相機時代的 session（session.json 沒有 format_version）不能用 B0397 接續（檔案格式不同）。"""
    for kind, folder, mode in (("photo", "usb_only", "scene"), ("calib", "object", "calib")):
        d = Path(cfg["storage"]["root"]) / kind / folder / "20261214_134705"
        d.mkdir(parents=True)
        sj = {"mode": mode, "profile": "object", "session": d.name, "cameras": [{"id": 0}, {"id": 1}]}
        (d / "session.json").write_text(json.dumps(sj), encoding="utf-8")
        with pytest.raises(CaptureError, match="USB 相機的 session"):
            PhotoSession.resume(cfg, fake_quad, "object", folder, d.name, kind=kind)
        assert not list(d.glob("session_resume_*.json"))


def test_start_requires_storage(cfg: dict[str, Any], fake_quad: FakeQuad, tmp_path: Path) -> None:
    cfg["storage"]["root"] = str(tmp_path / "missing")
    with pytest.raises(CaptureError, match="儲存檢查不通過"):
        _qstart(cfg, fake_quad)
    assert not (tmp_path / "missing").exists()


def test_capture_after_end(cfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    s = _qstart(cfg, fake_quad)
    s.end()
    with pytest.raises(CaptureError, match="已結束"):
        s.capture()


def test_controls_differ() -> None:
    a = {"AwbEnable": False, "ExposureTime": 8333, "AnalogueGain": 6.0, "ColourGains": [2.47, 2.21]}
    assert controls_differ(a, {**a, "ExposureTime": 8317, "ColourGains": (2.47, 2.21)}) == []
    assert controls_differ(a, {**a, "AnalogueGain": 4.0}) == ["AnalogueGain 6.0 → 4.0"]
    assert controls_differ(a, {"AwbEnable": True, "ExposureTime": 8333, "AnalogueGain": 6.0}) == [
        "白平衡 鎖定 → 自動", "ColourGains [2.47, 2.21] → None"]


# ---------------------------------------------------------------- 標定 session（P2；B0397 P5c）
def test_calib_session_counts_corners(cfg: dict[str, Any], synth_quad: Any) -> None:
    """標定：calib/<profile>/<session>、mode calib、format_version 2；每組的 quad.jpg 切成 4 格各數角點；
    角點不足只列原因，不標記待重拍（同 S5）。"""
    cfg["quadcam"]["sensor"] = list(QUAD_SIZE)
    quad = ImageQuad(cfg, [synth_quad.near, b"not a jpeg", synth_quad.near])
    quad.set_controls(Q0)
    counter = BoardCounter(load_yaml(BOARD_YAML))
    s = PhotoSession.start(cfg, quad, "object", "ignored", kind="calib", counter=counter, min_corners=6,
                           rotation=ROT, throttled=lambda: 0, temp=lambda: 40.0)
    d = s.session_dir
    assert d.parent.parent == Path(cfg["storage"]["root"]).resolve() / "calib" and d.parent.name == "object"
    assert s.rel == f"calib/object/{s.session}" and s.info()["kind"] == "calib"
    sj = json.loads((d / "session.json").read_text(encoding="utf-8"))
    assert sj["mode"] == "calib" and sj["scene"] == "calib_object" and sj["profile"] == "object"
    assert sj["format_version"] == QUAD_FORMAT and sj["quad"]["size"] == list(QUAD_SIZE)
    assert sj["quad"]["display_rotation"] == {str(k): v for k, v in ROT.items()}

    r = s.capture()                                       # 4 格都看到板子
    assert set(r["corners"]) == {"cam0", "cam1", "cam2", "cam3"}, r
    assert min(r["corners"].values()) >= 6 and not r["reasons"], r
    assert r["files"] == [f"{s.rel}/group_00001/{QUAD_FILE}"]
    r = s.capture()                                       # 解不開的影像：每格角點 0
    assert r["corners"] == {f"cam{i}": 0 for i in range(4)} and r["retake"] is False
    assert r["reasons"] == ["ChArUco 角點不足（< 6）：cam0 0、cam1 0、cam2 0、cam3 0"]
    gj = json.loads((d / "group_00002" / "group.json").read_text(encoding="utf-8"))
    assert gj["charuco_corners"] == {f"cam{i}": 0 for i in range(4)} and gj["retake"] is False
    assert gj["retake_reasons"]
    assert s.info()["groups"] == 2 and s.info()["groups_ok"] == 1 and s.info()["groups_retake"] == 0
    s.end()

    # 接續：同一個設定檔的標定 session；用拍照的種類找不到
    r2 = PhotoSession.resume(cfg, quad, "object", "", s.session, kind="calib", counter=counter)
    assert r2.group_idx == 2 and r2.capture()["group"] == "group_00003"
    r2.end()
    with pytest.raises(CaptureError, match="沒有 photo/object"):
        PhotoSession.resume(cfg, quad, "object", "object", s.session)


def test_calib_session_needs_profile(cfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    with pytest.raises(CaptureError, match="沒有套用設定檔"):
        PhotoSession.start(cfg, fake_quad, None, "", kind="calib")
    with pytest.raises(CaptureError, match="種類"):
        PhotoSession.start(cfg, fake_quad, "object", "box", kind="video")


def test_resume_rejects_other_mode(cfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    """標定 session 的資料夾被搬到 photo/ 之下時，不能當成拍照 session 接續（mode 不同）。"""
    s = PhotoSession.start(cfg, fake_quad, "object", "", kind="calib", throttled=lambda: 0, temp=lambda: None)
    s.end()
    dst = Path(cfg["storage"]["root"]) / "photo" / "object" / s.session
    dst.parent.mkdir(parents=True)
    s.session_dir.rename(dst)
    with pytest.raises(CaptureError, match="mode"):
        PhotoSession.resume(cfg, fake_quad, "object", "object", s.session)
