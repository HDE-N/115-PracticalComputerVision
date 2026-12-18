"""photo.py：同步挑影格（對照原版）、拍照 session 的檔案格式、待重拍、接續、SHA256SUMS；標定 session（P2）。

USB 相機（UsbShot）的測試保留到 P5d；B0397（QuadShot，P5b）的測試在檔案後段。

程式來源：① pytest、Python 標準函式庫 importlib、random ③ 自行撰寫
P5b（2026-12-18）：新增 B0397 的拍照測試（quad.jpg、讀回檢查、接續條件、session.json 的格式）。
"""

from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path
from typing import Any

import pytest

from conftest import QUAD_SENSOR, FakeCamera, FakeQuad, ImageCamera
from pi_rig.calib import BoardCounter
from pi_rig.cameras import Frame
from pi_rig.config import load_yaml, quad_controls, wanted_controls
from pi_rig.photo import (
    QUAD_FILE,
    QUAD_FORMAT,
    SUMS_NAME,
    CaptureError,
    PhotoSession,
    check_scene_name,
    controls_differ,
    pick_synchronized,
    sha256_file,
)
from synth_calib import BOARD_YAML

ORIG_PI_COMMON = Path(__file__).resolve().parents[2] / "1159999_期末專題" / "common" / "pi_common.py"


def _load_original() -> Any:
    """以檔案路徑唯讀載入原資料夾的 pi_common.py（不寫 .pyc，不改原資料夾）。"""
    if not ORIG_PI_COMMON.is_file():
        pytest.skip(f"找不到原資料夾 {ORIG_PI_COMMON}")
    spec = importlib.util.spec_from_file_location("orig_pi_common", ORIG_PI_COMMON)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = old
    return mod


def test_pick_synchronized_matches_original() -> None:
    orig = _load_original()
    rng = random.Random(0)
    for _ in range(500):
        n_cams = rng.choice([2, 2, 3])
        cands = {cid: [Frame(rng.uniform(0, 0.2), 0.0, b"", True) for _ in range(rng.randint(1, 4))]
                 for cid in range(n_cams)}
        mine, s1 = pick_synchronized(cands)
        ref, s2 = orig.pick_synchronized(cands)
        assert s1 == s2
        assert {k: id(v) for k, v in mine.items()} == {k: id(v) for k, v in ref.items()}


def test_pick_synchronized_example() -> None:
    def f(t: float) -> Frame:
        return Frame(t, 0.0, b"", True)

    frames, skew = pick_synchronized({0: [f(1.000), f(1.033)], 1: [f(1.030), f(1.063)]})
    assert frames[0].t_mono == 1.033 and frames[1].t_mono == 1.030
    assert skew == pytest.approx(3.0)


@pytest.mark.parametrize("name", ["box_001", "A", "desk-2", "x" * 64])
def test_scene_name_ok(name: str) -> None:
    assert check_scene_name(name) == name


@pytest.mark.parametrize("name", ["", "_tmpl", "-a", "a/b", "..", "中文", "a b", "x" * 65])
def test_scene_name_rejected(name: str) -> None:
    with pytest.raises(CaptureError):
        check_scene_name(name)


# ---------------------------------------------------------------- session
def _apply(cfg: dict[str, Any], cams: list[FakeCamera], profile: str = "object") -> None:
    for c in cams:
        c.set_controls(wanted_controls(cfg, profile, c.cam_id))


def _focus(cfg: dict[str, Any]) -> dict[str, int]:
    """pi.yaml 的 object 對焦值（實機標定後會變，不寫死；2026-12-17）。"""
    return {f"cam{i}": wanted_controls(cfg, "object", i)["focus_absolute"] for i in (0, 1)}


def _start(cfg: dict[str, Any], cams: list[FakeCamera], thr: list[int] | None = None,
           scene: str = "box_test") -> PhotoSession:
    _apply(cfg, cams)
    seq = iter(thr or [])
    return PhotoSession.start(cfg, cams, "object", scene, throttled=lambda: next(seq, 0), temp=lambda: 45.0)


def test_session_files(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    s = _start(cfg, fake_cams)
    d = s.session_dir
    assert d.parent.parent == Path(cfg["storage"]["root"]).resolve() / "photo" and d.parent.name == "box_test"
    for _ in range(3):
        r = s.capture()
        assert r["ok"] and not r["retake"] and r["skew_ms"] < 20, r
    summary = s.end()
    assert summary["groups_total"] == 3 and summary["groups_ok_this_run"] == 3
    assert s.end() == {}                                   # 重複結束不再寫

    # session.json：伺服器 ingest 讀取的欄位
    sj = json.loads((d / "session.json").read_text(encoding="utf-8"))
    assert sj["mode"] == "scene" and sj["scene"] == "box_test" and sj["session"] == d.name
    assert sj["profile"] == "object" and sj["stream"]["width"] == 2048
    assert [c["id"] for c in sj["cameras"]] == [0, 1]
    assert sj["controls"]["cam0"]["readback"]["focus_absolute"] == 130 and not sj["controls"]["cam0"]["mismatch"]

    # group.json：大小一致、欄位同 S5
    for g in ("group_00001", "group_00002", "group_00003"):
        gj = json.loads((d / g / "group.json").read_text(encoding="utf-8"))
        assert gj["group"] == g and gj["retake"] is False and gj["retake_reasons"] == []
        assert gj["focus_readback"] == _focus(cfg)
        assert gj["throttled"] == 0 and gj["temp_c"] == 45.0
        for fr in gj["frames"]:
            assert (d / g / fr["file"]).stat().st_size == fr["bytes"] and fr["raw_mjpeg"] is True
        assert [fr["cam"] for fr in gj["frames"]] == [0, 1]

    # SHA256SUMS：列出所有檔案（不含本身與 notes.txt），雜湊正確
    lines = (d / SUMS_NAME).read_text(encoding="utf-8").splitlines()
    listed = {ln.split("  ", 1)[1]: ln.split("  ", 1)[0] for ln in lines}
    expect = {p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file() and p.name != SUMS_NAME}
    assert set(listed) == expect and "session_summary.json" in listed
    assert all(sha256_file(d / k) == v for k, v in listed.items())


def test_retake_reasons(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    s = _start(cfg, fake_cams)
    fake_cams[1].t_offset = 0.05                            # 50 ms 時間差
    r = s.capture()
    assert r["retake"] and any("時間差" in x for x in r["reasons"])
    fake_cams[1].t_offset = 0.0
    fake_cams[0].controls["focus_absolute"] = 131           # 對焦被改
    r = s.capture()
    assert r["retake"] and any("對焦" in x and "cam0 讀回 131" in x for x in r["reasons"])
    assert s.info()["groups_retake"] == 2 and s.info()["groups_ok"] == 0
    gj = json.loads((s.session_dir / "group_00002" / "group.json").read_text(encoding="utf-8"))
    assert gj["retake"] is True and gj["focus_wanted"] == _focus(cfg)


def test_undervoltage_stops(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    s = _start(cfg, fake_cams, thr=[0x1, 0x0, 0x1, 0x1, 0x1])
    assert "電壓不足" in s.capture()["reasons"]
    assert not s.capture()["reasons"]                      # 中斷連續
    s.capture()
    s.capture()
    r = s.capture()
    assert r["stopped"] and "連續 3 組" in r["stopped"]
    with pytest.raises(CaptureError, match="已停止拍攝"):
        s.capture()
    assert s.end()["stopped_reason"].startswith("連續 3 組")


def test_missing_frames_not_saved(cfg: dict[str, Any], fake_cams: list[FakeCamera],
                                  monkeypatch: pytest.MonkeyPatch) -> None:
    s = _start(cfg, fake_cams)
    monkeypatch.setattr(fake_cams[1], "frames_after", lambda t, n, timeout: [])
    with pytest.raises(CaptureError, match=r"相機 \[1\] 沒有影格"):
        s.capture()
    assert s.group_idx == 0 and not list(s.session_dir.glob("group_*"))


def test_resume(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    s = _start(cfg, fake_cams)
    s.capture()
    s.capture()
    s.end()
    r = PhotoSession.resume(cfg, fake_cams, "object", "box_test", s.session, temp=lambda: None)
    assert r.group_idx == 2 and list(s.session_dir.glob("session_resume_*.json"))
    assert r.capture()["group"] == "group_00003"
    assert r.end()["groups_total"] == 3
    first = json.loads((s.session_dir / "session.json").read_text(encoding="utf-8"))
    assert first["session"] == s.session                    # 第一次的紀錄保留


def test_resume_rejected(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    s = _start(cfg, fake_cams)
    s.end()
    with pytest.raises(CaptureError, match="設定檔"):
        PhotoSession.resume(cfg, fake_cams, "room", "box_test", s.session)
    cfg["profiles"]["object"]["cameras"][0]["focus_absolute"] = 200       # 之後又改了對焦
    with pytest.raises(CaptureError, match="cam0 130 → 200"):
        PhotoSession.resume(cfg, fake_cams, "object", "box_test", s.session)
    with pytest.raises(CaptureError, match="沒有"):
        PhotoSession.resume(cfg, fake_cams, "object", "box_test", "20000101_000000")
    with pytest.raises(CaptureError, match="不合規則"):
        PhotoSession.resume(cfg, fake_cams, "object", "box_test", "../x")


def test_start_requires_storage(cfg: dict[str, Any], fake_cams: list[FakeCamera], tmp_path: Path) -> None:
    cfg["storage"]["root"] = str(tmp_path / "missing")
    with pytest.raises(CaptureError, match="儲存檢查不通過"):
        _start(cfg, fake_cams)
    assert not (tmp_path / "missing").exists()


def test_capture_after_end(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    s = _start(cfg, fake_cams)
    s.end()
    with pytest.raises(CaptureError, match="已結束"):
        s.capture()


# ---------------------------------------------------------------- 標定 session（P2）
def test_calib_session_counts_corners(cfg: dict[str, Any], synth: Any) -> None:
    """標定：calib/<profile>/<session>、mode calib、每組數角點；角點不足只列原因，不標記待重拍（同 S5）。"""
    counter = BoardCounter(load_yaml(BOARD_YAML))
    cams = [ImageCamera(0, [synth.near, b"not a jpeg"]), ImageCamera(1, [synth.near, b"not a jpeg"])]
    _apply(cfg, cams)
    s = PhotoSession.start(cfg, cams, "object", "ignored", kind="calib", counter=counter, min_corners=6,
                           throttled=lambda: 0, temp=lambda: 40.0)
    d = s.session_dir
    assert d.parent.parent == Path(cfg["storage"]["root"]).resolve() / "calib" and d.parent.name == "object"
    assert s.rel == f"calib/object/{s.session}" and s.info()["kind"] == "calib"
    sj = json.loads((d / "session.json").read_text(encoding="utf-8"))
    assert sj["mode"] == "calib" and sj["scene"] == "calib_object" and sj["profile"] == "object"

    r = s.capture()                                       # 板子在畫面中
    assert r["corners"]["cam0"] >= 6 and r["corners"]["cam1"] >= 6 and not r["reasons"]
    assert r["files"] == [f"{s.rel}/group_00001/cam0.jpg", f"{s.rel}/group_00001/cam1.jpg"]
    r = s.capture()                                       # 解不開的影像：角點 0
    assert r["corners"] == {"cam0": 0, "cam1": 0} and r["retake"] is False
    assert any("ChArUco 角點不足" in x for x in r["reasons"])
    gj = json.loads((d / "group_00002" / "group.json").read_text(encoding="utf-8"))
    assert gj["charuco_corners"] == {"cam0": 0, "cam1": 0} and gj["retake"] is False and gj["retake_reasons"]
    assert s.info()["groups"] == 2 and s.info()["groups_ok"] == 1 and s.info()["groups_retake"] == 0
    s.end()

    # 接續：同一個設定檔的標定 session；用拍照的種類找不到
    r2 = PhotoSession.resume(cfg, cams, "object", "", s.session, kind="calib", counter=counter)
    assert r2.group_idx == 2 and r2.capture()["group"] == "group_00003"
    r2.end()
    with pytest.raises(CaptureError, match="沒有 photo/object"):
        PhotoSession.resume(cfg, cams, "object", "object", s.session)


def test_calib_session_needs_profile(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    with pytest.raises(CaptureError, match="沒有套用設定檔"):
        PhotoSession.start(cfg, fake_cams, None, "", kind="calib")
    with pytest.raises(CaptureError, match="種類"):
        PhotoSession.start(cfg, fake_cams, "object", "box", kind="video")


def test_resume_rejects_other_mode(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    """標定 session 的資料夾被搬到 photo/ 之下時，不能當成拍照 session 接續（mode 不同）。"""
    s = PhotoSession.start(cfg, fake_cams, "object", "", kind="calib", throttled=lambda: 0, temp=lambda: None)
    s.end()
    dst = Path(cfg["storage"]["root"]) / "photo" / "object" / s.session
    dst.parent.mkdir(parents=True)
    s.session_dir.rename(dst)
    with pytest.raises(CaptureError, match="mode"):
        PhotoSession.resume(cfg, fake_cams, "object", "object", s.session)


# ---------------------------------------------------------------- B0397（P5b，PLAN.md 第 10.13 節）
ROT = {0: 90, 1: 180, 2: 270, 3: 0}
# 測試用的固定設定（不依賴 pi.yaml 實機存的值）：白平衡鎖定
Q0 = {"AwbEnable": False, "ColourGains": (2.0, 1.8), "ExposureTime": 8333, "AnalogueGain": 4.0}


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

    # session.json：format_version、quad、4 顆邏輯相機的切格位置、共用的控制項
    sj = json.loads((d / "session.json").read_text(encoding="utf-8"))
    assert sj["format_version"] == QUAD_FORMAT and sj["camera"] == "B0397" and "stream" not in sj
    assert sj["mode"] == "scene" and sj["scene"] == "box_quad" and sj["profile"] == "object"
    tw, th = QUAD_SENSOR[0] // 2, QUAD_SENSOR[1] // 2
    assert sj["quad"]["size"] == QUAD_SENSOR and sj["quad"]["tile"] == [tw, th]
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
        assert "skew_ms" not in gj and "focus_readback" not in gj

    listed = {ln.split("  ", 1)[1] for ln in (d / SUMS_NAME).read_text(encoding="utf-8").splitlines()}
    assert f"group_00001/{QUAD_FILE}" in listed and "session.json" in listed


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


def test_quad_resume(cfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    s = _qstart(cfg, fake_quad)
    s.capture()
    s.end()
    r = PhotoSession.resume(cfg, fake_quad, "object", "box_quad", s.session, temp=lambda: None)
    assert r.group_idx == 1 and r.capture()["group"] == "group_00002"
    r.end()
    assert list(s.session_dir.glob("session_resume_*.json"))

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


def test_resume_across_camera_types(cfg: dict[str, Any], fake_quad: FakeQuad, fake_cams: list[FakeCamera]) -> None:
    """USB 的 session 不能用 B0397 接續，反之亦然（檔案格式不同）。"""
    q = _qstart(cfg, fake_quad, scene="quad_only")
    q.end()
    with pytest.raises(CaptureError, match="B0397 的 session"):
        PhotoSession.resume(cfg, fake_cams, "object", "quad_only", q.session)
    u = _start(cfg, fake_cams, scene="usb_only")
    u.end()
    with pytest.raises(CaptureError, match="USB 相機的 session"):
        PhotoSession.resume(cfg, fake_quad, "object", "usb_only", u.session)


def test_controls_differ() -> None:
    a = {"AwbEnable": False, "ExposureTime": 8333, "AnalogueGain": 6.0, "ColourGains": [2.47, 2.21]}
    assert controls_differ(a, {**a, "ExposureTime": 8317, "ColourGains": (2.47, 2.21)}) == []
    assert controls_differ(a, {**a, "AnalogueGain": 4.0}) == ["AnalogueGain 6.0 → 4.0"]
    assert controls_differ(a, {"AwbEnable": True, "ExposureTime": 8333, "AnalogueGain": 6.0}) == [
        "白平衡 鎖定 → 自動", "ColourGains [2.47, 2.21] → None"]
