"""files.py：照片與標定 session 的列表、內容、路徑限制、縮圖、備註、刪除。

程式來源：① pytest、OpenCV ③ 自行撰寫
P5b（2026-12-18）：B0397 照片的 4 格合成縮圖（格位置與旋轉）、session_detail 的讀回欄位。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from conftest import FakeCamera, FakeQuad
from pi_rig import files
from pi_rig.config import quad_controls, wanted_controls
from pi_rig.photo import QUAD_FILE, CaptureError, PhotoSession


@pytest.fixture
def session(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> PhotoSession:
    """拍 2 組並結束的 session（photo/box_test/<時間>）。"""
    for c in fake_cams:
        c.set_controls(wanted_controls(cfg, "object", c.cam_id))
    s = PhotoSession.start(cfg, fake_cams, "object", "box_test", throttled=lambda: 0, temp=lambda: 40.0)
    s.capture()
    s.capture()
    s.end()
    return s


def _root(cfg: dict[str, Any]) -> Path:
    return Path(cfg["storage"]["root"])


def test_list_and_detail(cfg: dict[str, Any], session: PhotoSession) -> None:
    root = _root(cfg)
    # 不屬於照片 session 的資料夾都不列出
    (root / "box_001" / "20261202_175718").mkdir(parents=True)          # 原資料夾 S5 的舊位置
    (root / "photo" / "box_test" / "not_a_session").mkdir()
    (root / "photo" / "_tmpl" / "20260101_000000").mkdir(parents=True)
    out = files.list_sessions(root)
    assert [(s["scene"], s["session"]) for s in out] == [("box_test", session.session)]
    s = out[0]
    assert s["groups"] == 2 and s["retake"] == 0 and s["ended"] and not s["open"] and s["bytes"] > 0
    assert s["profile"] == "object"
    assert files.list_sessions(root, ("photo", "box_test", session.session))[0]["open"] is True
    assert files.list_sessions(root, ("calib", "box_test", session.session))[0]["open"] is False
    assert s["kind"] == "photo"

    d = files.session_detail(root, "box_test", session.session)
    assert d["path"] == f"photo/box_test/{session.session}" and len(d["groups"]) == 2
    g = d["groups"][0]
    assert g["group"] == "group_00001" and g["images"] == [f"{d['path']}/group_00001/cam0.jpg",
                                                           f"{d['path']}/group_00001/cam1.jpg"]
    assert f"{d['path']}/session.json" in d["files"] and f"{d['path']}/SHA256SUMS" in d["files"]
    assert d["summary"]["groups_total"] == 2


def test_list_without_photo_dir(tmp_path: Path) -> None:
    assert files.list_sessions(tmp_path) == []


def test_resolve_file(cfg: dict[str, Any], session: PhotoSession, tmp_path: Path) -> None:
    root = _root(cfg)
    rel = f"photo/box_test/{session.session}/group_00001/cam0.jpg"
    assert files.resolve_file(root, rel) == (session.session_dir / "group_00001" / "cam0.jpg")
    outside = tmp_path / "secret.jpg"
    outside.write_bytes(b"x")
    (session.session_dir / "group_00001" / "evil.jpg").symlink_to(outside)
    link_dir = root / "photo" / "box_test" / "20990101_000000"
    link_dir.symlink_to(tmp_path)
    bad = ["", "photo", f"photo/box_test/{session.session}", "/etc/passwd", "photo/../../etc/passwd",
           f"photo/box_test/{session.session}/../../../x", f"other/box_test/{session.session}/session.json",
           f"photo/box_test/{session.session}/group_00001/evil.jpg",
           "photo/box_test/20990101_000000/secret.jpg",
           f"photo/box_test/{session.session}/group_00001/nope.jpg",
           f"photo/box_test/{session.session}/group_00001"]
    for b in bad:
        with pytest.raises((ValueError, FileNotFoundError, CaptureError)):
            files.resolve_file(root, b)


def test_thumbnail(cfg: dict[str, Any], session: PhotoSession) -> None:
    p = session.session_dir / "group_00001" / "cam0.jpg"
    img = cv2.imdecode(np.frombuffer(files.thumbnail(p, 8), np.uint8), cv2.IMREAD_COLOR)
    assert img.shape == (192 // 8, 256 // 8, 3)
    with pytest.raises(ValueError):
        files.thumbnail(p, 4)
    with pytest.raises(ValueError):
        files.thumbnail(session.session_dir / "session.json", 8)


# ---------------------------------------------------------------- B0397（P5b）
def test_quad_thumbnail_layout() -> None:
    """4 合 1 → 2×2：每格依 tiles 取對的位置、依顯示旋轉轉正（每格上半塗色、下半黑色，看塗色的一半轉到哪裡）。"""
    colors = {(0, 0): (0, 0, 255), (0, 1): (0, 255, 0), (1, 0): (255, 0, 0), (1, 1): (0, 255, 255)}
    img = np.zeros((384, 512, 3), np.uint8)                  # 每格 256×192
    for (r, c), col in colors.items():
        img[r * 192:r * 192 + 96, c * 256:(c + 1) * 256] = col
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    assert ok
    quad = {"tiles": {"0": [1, 1], "1": [0, 0], "2": [1, 0], "3": [0, 1]},
            "display_rotation": {"0": 0, "1": 180, "2": 90, "3": 270}}
    out = cv2.imdecode(np.frombuffer(files.quad_thumbnail(buf.tobytes(), quad, 2), np.uint8), cv2.IMREAD_COLOR)
    side = 128                                               # 1/2 尺寸：每格 128×96，放在 128×128 的格子
    assert out.shape == (2 * side + 4, 2 * side + 4, 3)
    o = side + 4                                             # 第二列 / 第二行的起點（中間 4 px 白線）

    def near(y: int, x: int, col: tuple[int, int, int]) -> bool:
        return int(np.abs(out[y, x].astype(int) - np.array(col)).max()) < 60

    black = (0, 0, 0)
    # RX0（位置 [1,1]，不轉）：塗色在上半
    assert near(40, 100, colors[(1, 1)]) and near(90, 100, black)
    # RX1（[0,0]，180°）：塗色轉到下半
    assert near(90, o + 100, colors[(0, 0)]) and near(40, o + 100, black)
    # RX2（[1,0]，順時針 90°）：上半轉到右半
    assert near(o + 64, 100, colors[(1, 0)]) and near(o + 64, 40, black)
    # RX3（[0,1]，270°）：上半轉到左半
    assert near(o + 64, o + 40, colors[(0, 1)]) and near(o + 64, o + 100, black)


def test_quad_session_detail_and_thumbnail(cfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    fake_quad.set_controls(quad_controls(cfg, "object"))
    s = PhotoSession.start(cfg, fake_quad, "object", "box_quad", rotation={0: 90, 1: 0, 2: 0, 3: 0},
                           throttled=lambda: 0, temp=lambda: 40.0)
    s.capture()
    s.end()
    d = files.session_detail(_root(cfg), "box_quad", s.session)
    g = d["groups"][0]
    assert d["camera"] == "B0397" and g["images"] == [f"{d['path']}/group_00001/{QUAD_FILE}"]
    assert g["readback"]["AnalogueGain"] == quad_controls(cfg, "object")["AnalogueGain"] and g["skew_ms"] is None

    p = s.session_dir / "group_00001" / QUAD_FILE
    thumb = cv2.imdecode(np.frombuffer(files.thumbnail(p, 8), np.uint8), cv2.IMREAD_COLOR)
    side = 512 // 8 // 2                                     # 1/8 尺寸：每格 32×24，放在 32×32 的格子
    assert thumb.shape == (2 * side + 4, 2 * side + 4, 3)   # 合成的 2×2（不是原圖縮小的 64×48）

    # session.json 不是 B0397 格式時，quad.jpg 照一般圖片縮小
    (s.session_dir / "session.json").write_text("{}", encoding="utf-8")
    plain = cv2.imdecode(np.frombuffer(files.thumbnail(p, 8), np.uint8), cv2.IMREAD_COLOR)
    assert plain.shape == (384 // 8, 512 // 8, 3)


def test_notes(cfg: dict[str, Any], session: PhotoSession) -> None:
    root = _root(cfg)
    assert files.write_notes(root, "box_test", session.session, "第一行\r\n第二行") > 0
    assert (session.session_dir / "notes.txt").read_text(encoding="utf-8") == "第一行\n第二行"
    assert files.list_sessions(root)[0]["notes"] == "第一行"
    with pytest.raises(ValueError, match="太長"):
        files.write_notes(root, "box_test", session.session, "x" * (files.NOTES_MAX_BYTES + 1))
    with pytest.raises(FileNotFoundError):
        files.write_notes(root, "box_test", "20000101_000000", "x")


def test_delete(cfg: dict[str, Any], session: PhotoSession, fake_cams: list[FakeCamera]) -> None:
    root = _root(cfg)
    name = session.session
    with pytest.raises(ValueError, match="確認"):
        files.delete_session(root, "box_test", name, "wrong")
    with pytest.raises(CaptureError, match="正在拍攝"):
        files.delete_session(root, "box_test", name, name, open_key=("photo", "box_test", name))
    with pytest.raises(CaptureError):
        files.delete_session(root, "..", name, name)
    assert session.session_dir.is_dir()
    files.delete_session(root, "box_test", name, name)
    assert not session.session_dir.exists()
    assert not (root / "photo" / "box_test").exists()           # 場景資料夾空了一起刪
    assert (root / "photo").is_dir()


def test_rsync_command(tmp_path: Path) -> None:
    cmd = files.rsync_command("piuser", "192.0.2.20", tmp_path, "box_test", "20261213_101500")
    assert cmd == (f"rsync -av --progress piuser@192.0.2.20:{tmp_path.resolve().as_posix()}"
                   f"/photo/box_test/20261213_101500/ <伺服器資料夾>/box_test/20261213_101500/")
    cmd = files.rsync_command("piuser", "pi", tmp_path, "object", "20261213_101500", kind="calib")
    assert "/calib/object/20261213_101500/ <伺服器資料夾>/object/20261213_101500/" in cmd
    cmd = files.rsync_command("piuser", "pi", tmp_path, "box_test", "20261213_101500", kind="video")
    assert "/video/box_test/20261213_101500/ <伺服器資料夾>/box_test/20261213_101500/" in cmd
    with pytest.raises(CaptureError):
        files.rsync_command("piuser", "pi", tmp_path, "object", "20261213_101500", kind="bad")


# ---------------------------------------------------------------- 標定 session（P2）
@pytest.fixture
def calib_session(cfg: dict[str, Any], fake_cams: list[FakeCamera]) -> PhotoSession:
    """標定 session（calib/object/<時間>），拍 1 組、有計算結果的檔案、已結束。"""
    for c in fake_cams:
        c.set_controls(wanted_controls(cfg, "object", c.cam_id))
    s = PhotoSession.start(cfg, fake_cams, "object", "", kind="calib", throttled=lambda: 0, temp=lambda: 40.0)
    s.capture()
    run = s.session_dir / "calib" / "run_20261213_120000"
    run.mkdir(parents=True)
    (run / "summary.json").write_text("{}", encoding="utf-8")
    s.end()
    return s


def test_calib_sessions(cfg: dict[str, Any], session: PhotoSession, calib_session: PhotoSession) -> None:
    root = _root(cfg)
    (root / "calib_object" / "20261202_172847").mkdir(parents=True)     # 原資料夾 S5 的舊標定位置：不列出
    out = files.list_sessions(root)
    assert sorted((s["kind"], s["scene"]) for s in out) == [("calib", "object"), ("photo", "box_test")]
    c = next(s for s in out if s["kind"] == "calib")
    assert c["session"] == calib_session.session and c["groups"] == 1 and c["retake"] == 0
    assert next(s for s in files.list_sessions(root, ("calib", "object", calib_session.session))
                if s["kind"] == "calib")["open"] is True

    d = files.session_detail(root, "object", calib_session.session, kind="calib")
    assert d["path"] == f"calib/object/{calib_session.session}" and d["kind"] == "calib"
    assert d["session_json"]["mode"] == "calib" and d["session_json"]["scene"] == "calib_object"
    assert d["groups"][0]["corners"] is None                    # 沒有計數器（fake_cams 不是 ChArUco）
    assert d["results"] == [f"{d['path']}/calib/run_20261213_120000/summary.json"]
    assert files.resolve_file(root, d["results"][0]).name == "summary.json"
    assert files.resolve_file(root, d["groups"][0]["images"][0]).suffix == ".jpg"
    with pytest.raises(FileNotFoundError):
        files.session_detail(root, "object", calib_session.session)            # 種類預設 photo：找不到
    with pytest.raises(FileNotFoundError):
        files.session_detail(root, "object", calib_session.session, kind="video")      # 錄影沒有這個 session
    with pytest.raises(CaptureError):
        files.session_detail(root, "object", calib_session.session, kind="bad")

    assert files.write_notes(root, "object", calib_session.session, "標定", kind="calib") > 0
    with pytest.raises(CaptureError, match="正在拍攝"):
        files.delete_session(root, "object", calib_session.session, calib_session.session,
                             open_key=("calib", "object", calib_session.session), kind="calib")
    files.delete_session(root, "object", calib_session.session, calib_session.session, kind="calib")
    assert not (root / "calib" / "object").exists() and (root / "calib").is_dir()
    assert [s["kind"] for s in files.list_sessions(root)] == ["photo"]
