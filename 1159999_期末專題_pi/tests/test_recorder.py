"""recorder.py：片段切換、索引、掉幀、時鐘、停止、空間不足、寫入失敗、佇列滿、fsync、重新連線（假相機）。

假相機不會自己產生影格：以 emit() 送出指定時間戳的影格，不用等真實時間；segment_s 設成 2 秒。
Recorder 的時間（now_ns）用 FakeClock 控制。

程式來源：① pytest、OpenCV imencode、hashlib ③ 自行撰寫
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np
import pytest

from conftest import FakeCamera
from pi_rig import files
from pi_rig.cameras import Frame
from pi_rig.config import wanted_controls
from pi_rig.photo import CaptureError
from pi_rig.recorder import (
    CLOCK_BUFFER,
    CLOCK_MONO,
    CSV_COLUMNS,
    CamWriter,
    Recorder,
    SegFile,
    choose_clock,
    count_drops,
    gap_drops,
    read_index,
    segment_frame,
    segment_index,
)

T0 = 1_000_000_000_000          # FakeClock 的起始值（ns，約 1000 秒）
DT = 1.0 / 30.0
OFF = 0.005                     # 影格時間戳的偏移，避免剛好落在片段邊界


class FakeClock:
    def __init__(self, t: int = T0):
        self.t = t

    def __call__(self) -> int:
        return self.t

    def at(self, seconds: float) -> None:
        self.t = T0 + round(seconds * 1e9)


def jpegs(n: int = 5) -> list[bytes]:
    """大小不同、可解碼的小 JPEG；第 2 張另在 EOI 後補 0（同相機的 4 KB 對齊，必須原樣保存）。"""
    rng = np.random.default_rng(0)
    out = []
    for k in range(n):
        img = rng.integers(0, 255, (48 + 8 * k, 64, 3), dtype=np.uint8)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        assert ok
        out.append(buf.tobytes() + (b"\x00" * 1000 if k == 2 else b""))
    return out


DATA = jpegs()


@pytest.fixture
def rcfg(cfg: dict[str, Any]) -> dict[str, Any]:
    cfg["record"].update(segment_s=2, queue_frames=100000, fsync_every_s=1, check_every_s=0.05)
    cfg["camera"]["settle_before_controls_s"] = 0.0
    return cfg


def start(cfg: dict[str, Any], cams: list[Any], clock: FakeClock, scene: str = "box_test", **kw: Any) -> Recorder:
    opts: dict[str, Any] = {"now_ns": clock, "free_gb": lambda: 1000.0, "temp": lambda: 50.0, "throttled": lambda: 0}
    opts.update(kw)
    return Recorder.start(cfg, cams, "object", scene, **opts)


def frame(t_s: float, k: int, t_buf: float = 0.0) -> Frame:
    """錄影開始後 t_s 秒的影格（t_mono 以 FakeClock 的起點為準）。"""
    return Frame(T0 / 1e9 + t_s, 0.0, DATA[k % len(DATA)], True, t_buf)


def feed(cams: list[FakeCamera], ks: list[int], t_buf_lag: float | None = None) -> None:
    for k in ks:
        t = OFF + k * DT
        for c in cams:
            c.emit(frame(t, k, (T0 / 1e9 + t - t_buf_lag) if t_buf_lag is not None else 0.0))


def wait_written(rec: Recorder, n: int, timeout: float = 10.0) -> None:
    """等每台的寫入執行緒都寫完 n 張。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all(w.frames_total >= n for w in rec.writers):
            return
        time.sleep(0.02)
    raise AssertionError("寫入執行緒沒有寫完")


def wait_stopped(rec: Recorder, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if rec.state == "stopped":
            return
        time.sleep(0.02)
    raise AssertionError(f"錄影沒有停止（{rec.state}）")


def load(p: Path) -> dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 計算
def test_segment_index_and_gap_drops() -> None:
    seg = 2_000_000_000
    assert segment_index(T0 - 5, T0, seg) == 1                # 早於開始：第 1 段
    assert segment_index(T0, T0, seg) == 1
    assert segment_index(T0 + seg - 1, T0, seg) == 1
    assert segment_index(T0 + seg, T0, seg) == 2              # 剛好在邊界：下一段
    T = 1e9 / 30
    assert gap_drops(T, T) == 0
    assert gap_drops(1.5 * T, T) == 0                         # 等於 1.5 T 不算
    assert gap_drops(1.51 * T, T) == 1
    assert gap_drops(3 * T, T) == 2
    assert gap_drops(10 * T, T) == 9


def test_count_drops() -> None:
    T = 1e9 / 30
    ts = [round(k * T) for k in (0, 1, 2, 5, 6, 8)]          # 拿掉 3、4、7
    r = count_drops(ts, T)
    assert r["frames"] == 6 and r["drops"] == 3
    assert r["drop_ratio"] == round(3 / 9, 5)
    assert r["max_gap_ms"] == pytest.approx(100.0, abs=0.1)
    assert r["fps"] == pytest.approx(5 / (8 * T / 1e9), rel=1e-3)
    assert r["gap_from_prev_ms"] is None
    r = count_drops([round(10 * T)], T, prev_ns=round(7 * T))   # 和上一段之間掉 2 張
    assert r["drops"] == 2 and r["gap_from_prev_ms"] == pytest.approx(100.0, abs=0.1)
    assert r["fps"] == 0.0 and r["duration_s"] == 0.0
    r = count_drops([5, 5, 4], T)
    assert r["non_increasing"] == 2 and r["drops"] == 0


def test_choose_clock() -> None:
    def frames(lag: float, n: int = 4, zero: bool = False, flat: bool = False) -> list[Frame]:
        out = []
        for k in range(n):
            t = 10.0 + k * DT
            tb = 0.0 if zero else (10.0 if flat else t - lag)
            out.append(Frame(t, 0.0, b"", True, tb))
        return out

    clock, check = choose_clock({0: frames(0.02), 1: frames(0.03)}, 200)
    assert clock == CLOCK_BUFFER
    assert check["cam0"]["ok"] and check["cam0"]["lag_ms_median"] == pytest.approx(20.0, abs=0.01)
    assert check["cam1"]["lag_ms_median"] == pytest.approx(30.0, abs=0.01)
    for bad, reason in [(frames(0.02, zero=True), "讀不到緩衝時間"), (frames(0.02, flat=True), "沒有遞增"),
                        (frames(0.5), "容許 0–200"), (frames(-0.01), "容許 0–200"), (frames(0.02, n=1), "影格不足")]:
        clock, check = choose_clock({0: frames(0.02), 1: bad}, 200)
        assert clock == CLOCK_MONO and check["cam0"]["ok"] and not check["cam1"]["ok"]
        assert reason in check["cam1"]["reason"]
    assert choose_clock({}, 200)[0] == CLOCK_MONO


# ---------------------------------------------------------------- 錄影
def test_segments_index_and_files(rcfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    clock = FakeClock()
    rec = start(rcfg, fake_cams, clock)
    assert rec.clock == CLOCK_MONO                            # 假相機沒有緩衝時間
    assert rec.active and all(len(c.subs) == 1 for c in fake_cams)
    n = 165                                                    # 5.5 秒：3 段（第 3 段不滿）
    feed(fake_cams, list(range(n)))
    clock.at(5.5)                              # 按停止的時間在第 3 段（最後一段 = 停止時間所在的片段）
    summary = rec.stop()
    assert not rec.active and all(c.subs == [] for c in fake_cams)

    d = rec.session_dir
    sj = load(d / "session.json")
    assert sj["mode"] == "video" and sj["scene"] == "box_test" and sj["profile"] == "object"
    assert sj["clock"] == CLOCK_MONO and sj["csv_columns"] == CSV_COLUMNS and sj["t0_ns"] == T0
    assert sj["segment_s"] == 2 and set(sj["controls"]) == {"cam0", "cam1"}
    assert sorted(p.name for p in d.iterdir()) == ["seg_0001", "seg_0002", "seg_0003", "session.json",
                                                   "session_summary.json"]
    for c in fake_cams:
        got_t, got_data = [], []
        for s in ("seg_0001", "seg_0002", "seg_0003"):
            sd = d / s
            rows = read_index(sd / f"cam{c.cam_id}.csv")
            blob = (sd / f"cam{c.cam_id}.mjpeg").read_bytes()
            assert [r[0] for r in rows] == list(range(len(rows)))        # 片段內從 0 編號
            off = 0
            for r in rows:
                assert r[3] == off and r[1] == r[2]                       # 相接；monotonic 時 t_ns = t_read_ns
                got_data.append(blob[r[3]:r[3] + r[4]])
                off += r[4]
                assert int((r[1] - T0) // 2_000_000_000) + 1 == int(s[4:])   # 每張都在正確的片段
            assert off == len(blob)
            got_t += [r[1] for r in rows]
        assert len(got_t) == n                                             # 不漏不重複
        assert got_t == [round((T0 / 1e9 + (OFF + k * DT)) * 1e9) for k in range(n)]   # 同 feed 的算法
        assert got_data == [DATA[k % len(DATA)] for k in range(n)]         # 原始 bytes（含補 0）

    segs = [load(d / f"seg_000{i}" / "segment.json") for i in (1, 2, 3)]
    assert [s["ended"] for s in segs] == ["segment_end", "segment_end", "stopped"]
    assert [s["cameras"]["cam0"]["frames"] for s in segs] == [60, 60, 45]
    assert segs[0]["boundary_s"] == [0.0, 2.0]
    for s in segs:
        for cam in ("cam0", "cam1"):
            c = s["cameras"][cam]
            assert c["drops"] == 0 and c["drop_ratio"] == 0.0 and c["queue_dropped"] == 0
            assert c["fps"] == pytest.approx(30.0, rel=1e-3)
        assert s["temp_max_c"] in (None, 50.0)
    assert segs[0]["cameras"]["cam0"]["gap_from_prev_ms"] is None
    assert segs[1]["cameras"]["cam1"]["gap_from_prev_ms"] == pytest.approx(33.3, abs=0.1)

    for i in (1, 2, 3):                                        # SHA256SUMS：路徑相對於片段資料夾
        sd = d / f"seg_000{i}"
        lines = (sd / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        names = [ln.split("  ", 1)[1] for ln in lines]
        assert names == ["cam0.csv", "cam0.mjpeg", "cam1.csv", "cam1.mjpeg", "segment.json"]
        for ln in lines:
            h, name = ln.split("  ", 1)
            assert hashlib.sha256((sd / name).read_bytes()).hexdigest() == h

    assert summary == load(d / "session_summary.json")
    assert summary["segments"] == 3 and summary["stop_reason"] == "stopped"
    assert summary["cameras"]["cam0"]["frames"] == n and summary["cameras"]["cam1"]["drops"] == 0
    assert summary["duration_s"] == 5.5
    assert rec.stop() == summary                               # 重複呼叫：同一份摘要
    st = rec.status()
    assert st["state"] == "stopped" and not st["active"] and [s["segment"] for s in st["segments"]] == [1, 2, 3]

    assert segment_frame(d / "seg_0002", 1, "first") == DATA[60 % len(DATA)]
    assert segment_frame(d / "seg_0003", 0, "last") == DATA[(n - 1) % len(DATA)]


def test_drops_and_gap_between_segments(rcfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    clock = FakeClock()
    rec = start(rcfg, fake_cams, clock)
    removed = {10, 11, 40, 60}                                 # 60 是第 2 段的第一張
    feed(fake_cams, [k for k in range(90) if k not in removed])
    clock.at(3.1)
    rec.stop()
    s1 = load(rec.session_dir / "seg_0001" / "segment.json")["cameras"]["cam0"]
    s2 = load(rec.session_dir / "seg_0002" / "segment.json")["cameras"]["cam1"]
    assert s1["frames"] == 57 and s1["drops"] == 3 and s1["max_gap_ms"] == pytest.approx(100.0, abs=0.1)
    assert s1["drop_ratio"] == round(3 / 60, 5)
    assert s2["frames"] == 29 and s2["drops"] == 1 and s2["gap_from_prev_ms"] == pytest.approx(66.7, abs=0.1)
    assert rec.summary["cameras"]["cam0"]["drops"] == 4


def test_empty_segment_for_silent_camera(rcfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    """cam1 在第 2 段完全沒有影格（例：斷線）：照樣有只有標題列的 CSV 與空的 .mjpeg。"""
    clock = FakeClock()
    rec = start(rcfg, fake_cams, clock)
    for k in range(150):
        t = OFF + k * DT
        for c in fake_cams:
            if c.cam_id == 0 or not 60 <= k < 120:
                c.emit(frame(t, k))
    clock.at(5.1)
    rec.stop()
    sd = rec.session_dir / "seg_0002"
    assert (sd / "cam1.csv").read_text(encoding="ascii") == CSV_COLUMNS + "\n"
    assert (sd / "cam1.mjpeg").stat().st_size == 0
    s2 = load(sd / "segment.json")["cameras"]
    assert s2["cam1"]["frames"] == 0 and s2["cam0"]["frames"] == 60
    s3 = load(rec.session_dir / "seg_0003" / "segment.json")["cameras"]["cam1"]
    assert s3["gap_from_prev_ms"] == pytest.approx(61 * DT * 1000, abs=0.1) and s3["drops"] == 60


def test_buffer_clock_and_fallback(rcfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    for c in fake_cams:
        c.buf_lag_s = 0.012
    clock = FakeClock()
    rec = start(rcfg, fake_cams, clock)
    assert rec.clock == CLOCK_BUFFER
    assert rec.clock_check["cam0"]["lag_ms_median"] == pytest.approx(12.0, abs=0.01)
    feed(fake_cams, list(range(10)), t_buf_lag=0.012)
    fake_cams[0].emit(frame(OFF + 10 * DT, 10, 0.0))           # 讀不到緩衝時間的一張
    clock.at(1.0)
    rec.stop()
    rows = read_index(rec.session_dir / "seg_0001" / "cam0.csv")
    assert len(rows) == 11
    for r in rows[:10]:
        assert r[2] - r[1] == 12_000_000                       # t_read_ns − t_ns = 緩衝時間的延遲
    assert rows[10][1] == rows[10][2]                          # 改用讀到時間
    cam0 = load(rec.session_dir / "seg_0001" / "segment.json")["cameras"]["cam0"]
    assert cam0["t_fallback"] == 1
    assert load(rec.session_dir / "session.json")["clock"] == CLOCK_BUFFER


def test_frames_after_stop_not_written(rcfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    clock = FakeClock()
    rec = start(rcfg, fake_cams, clock)
    clock.at(0.5)
    rec.t_stop_ns = clock()                    # 按下停止的時間（stop() 會設成同一個值）
    feed(fake_cams, list(range(30)))           # 0.005–0.972 秒
    rec.stop()
    rows = read_index(rec.session_dir / "seg_0001" / "cam0.csv")
    assert len(rows) == 15 and all(r[1] <= T0 + 500_000_000 for r in rows)


def test_fsync_interval(rcfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    rcfg["record"]["segment_s"] = 60
    clock = FakeClock()
    rec = start(rcfg, fake_cams, clock)
    feed(fake_cams, list(range(90)))           # 約 3 秒：每 1 秒 fsync 一次（2 次）+ 片段結束 1 次
    clock.at(3.0)
    rec.stop()
    cams = load(rec.session_dir / "seg_0001" / "segment.json")["cameras"]
    assert cams["cam0"]["fsyncs"] == 3 and cams["cam1"]["fsyncs"] == 3


def test_disk_low_stops(rcfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    clock = FakeClock()
    low = [False]
    rec = start(rcfg, fake_cams, clock, free_gb=lambda: -1.0 if low[0] else 1000.0)
    feed(fake_cams, list(range(20)))
    clock.at(1.0)
    low[0] = True
    wait_stopped(rec)
    assert rec.summary["stop_reason"] == "disk_low" and "剩餘" in rec.summary["stop_text"]
    seg = load(rec.session_dir / "seg_0001" / "segment.json")
    assert seg["ended"] == "disk_low" and seg["cameras"]["cam0"]["frames"] == 20
    assert (rec.session_dir / "session_summary.json").is_file()


def test_write_error_stops(rcfg: dict[str, Any], fake_cams: list[FakeCamera], monkeypatch: pytest.MonkeyPatch) -> None:
    orig = SegFile.write

    def bad(self: SegFile, data: bytes, t_ns: int, t_read_ns: int) -> None:
        if self.stats.frames >= 5:
            raise OSError(5, "Input/output error")
        orig(self, data, t_ns, t_read_ns)

    monkeypatch.setattr(SegFile, "write", bad)
    clock = FakeClock()
    rec = start(rcfg, fake_cams, clock)
    feed(fake_cams, list(range(20)))
    clock.at(1.0)
    wait_stopped(rec)
    assert rec.summary["stop_reason"] == "write_error" and "寫入失敗" in rec.summary["stop_text"]
    assert all("寫入失敗" in rec.summary["cameras"][k]["error"] for k in ("cam0", "cam1"))
    seg = load(rec.session_dir / "seg_0001" / "segment.json")
    assert seg["ended"] == "write_error" and seg["cameras"]["cam0"]["frames"] == 5


def test_queue_full_counts() -> None:
    cam = FakeCamera(0)
    w = CamWriter(SimpleNamespace(queue_frames=2), cam)        # 執行緒沒有啟動：佇列不會被取走
    for k in range(5):
        w.offer(frame(k * DT, k))
    assert w.q.qsize() == 2 and w.queue_dropped == 3


def test_undervoltage_and_reconnect(rcfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    clock = FakeClock()
    rec = start(rcfg, fake_cams, clock, throttled=lambda: 0x50005)
    feed(fake_cams, list(range(10)))
    wait_written(rec, 10)                      # 第 1 段已開啟，重新連線才算在這一段
    n_set = len(fake_cams[0].set_log)
    fake_cams[0].reconnects = 1
    deadline = time.monotonic() + 5.0
    while len(fake_cams[0].set_log) == n_set and time.monotonic() < deadline:
        time.sleep(0.02)
    want = {k: v for k, v in wanted_controls(rcfg, "object", 0).items() if v is not None}
    assert fake_cams[0].set_log[-1] == want                     # 重新連線後重新套用控制項
    time.sleep(0.15)
    clock.at(1.0)
    rec.stop()
    assert rec.active is False
    seg = load(rec.session_dir / "seg_0001" / "segment.json")
    assert seg["undervoltage_checks"] >= 1 and "目前電壓不足" in seg["throttled_seen"]
    assert any("重新連線" in e for e in seg["events"]) and any("重新套用" in e for e in seg["events"])
    assert any("電壓不足" in w for w in rec.summary["warnings"])
    assert rec.summary["cameras"]["cam0"]["reconnects"] == 1 and rec.summary["cameras"]["cam1"]["reconnects"] == 0
    assert seg["cameras"]["cam0"]["reconnects"] == 1


def test_start_rejected(rcfg: dict[str, Any], fake_cams: list[FakeCamera], tmp_path: Path) -> None:
    clock = FakeClock()
    with pytest.raises(CaptureError, match="場景名稱"):
        start(rcfg, fake_cams, clock, scene="bad name")
    rcfg["record"]["segment_s"] = 61
    with pytest.raises(CaptureError, match="segment_s"):
        start(rcfg, fake_cams, clock)
    rcfg["record"]["segment_s"] = 2
    raw = fake_cams[1].latest
    fake_cams[1].latest = lambda: raw()._replace(raw=False)  # type: ignore[method-assign]
    with pytest.raises(CaptureError, match="不是原始 MJPEG"):
        start(rcfg, fake_cams, clock)
    fake_cams[1].latest = lambda: None  # type: ignore[method-assign]
    with pytest.raises(CaptureError, match="沒有影格"):
        start(rcfg, fake_cams, clock)
    rcfg["storage"]["root"] = str(tmp_path / "missing")
    with pytest.raises(CaptureError, match="儲存檢查不通過"):
        start(rcfg, fake_cams, clock)


# ---------------------------------------------------------------- 檔案區
def test_files_video(rcfg: dict[str, Any], fake_cams: list[FakeCamera]) -> None:
    clock = FakeClock()
    rec = start(rcfg, fake_cams, clock)
    root = rcfg["storage"]["root"]
    open_key = ("video", "box_test", rec.session)
    listing = files.list_sessions(root, open_key)
    assert listing[0]["kind"] == "video" and listing[0]["open"] and not listing[0]["ended"]
    feed(fake_cams, list(range(100)))
    clock.at(3.5)
    rec.stop()
    d = rec.session_dir

    # 模擬斷電：第 2 段沒有 segment.json、cam0.mjpeg 少了最後半張
    (d / "seg_0002" / "segment.json").unlink()
    mj = d / "seg_0002" / "cam0.mjpeg"
    rows = read_index(d / "seg_0002" / "cam0.csv")
    mj.write_bytes(mj.read_bytes()[:rows[-1][3] + rows[-1][4] // 2])
    assert segment_frame(d / "seg_0002", 0, "last") == DATA[98 % len(DATA)]   # 最後一張不完整：用前一張

    s = files.list_sessions(root)[0]
    assert s["segments"] == 2 and s["incomplete"] == 1 and s["ended"] and s["duration_s"] == 3.5
    det = files.session_detail(root, "box_test", rec.session, kind="video")
    assert [g["segment"] for g in det["segments"]] == ["seg_0001", "seg_0002"]
    g1, g2 = det["segments"]
    assert g1["normal"] and g1["ended"] == "segment_end" and g1["cameras"]["cam0"]["frames"] == 60
    assert not g2["normal"] and g2["cams"] == ["cam0", "cam1"]
    assert f"video/box_test/{rec.session}/seg_0001/cam0.mjpeg" in g1["files"]
    assert files.resolve_file(root, g1["files"][0]).is_file()

    th = files.video_frame_thumb(root, "box_test", rec.session, "seg_0001", 1, "last")
    assert th[:2] == b"\xff\xd8"
    with pytest.raises(ValueError):
        files.video_frame_thumb(root, "box_test", rec.session, "seg_0001", 1, "middle")
    with pytest.raises(ValueError):
        files.video_frame_thumb(root, "box_test", rec.session, "../x", 1)
    with pytest.raises(FileNotFoundError):
        files.video_frame_thumb(root, "box_test", rec.session, "seg_0009", 1)
    with pytest.raises(FileNotFoundError):
        files.video_frame_thumb(root, "box_test", rec.session, "seg_0001", 7)

    cmd = files.rsync_command("piuser", "pi", root, "box_test", rec.session, kind="video")
    assert f"/video/box_test/{rec.session}/ <伺服器資料夾>/box_test/{rec.session}/" in cmd

    with pytest.raises(ValueError, match="確認文字"):
        files.delete_segment(root, "box_test", rec.session, "seg_0002", "seg_0001")
    with pytest.raises(CaptureError, match="正在錄影"):
        files.delete_segment(root, "box_test", rec.session, "seg_0002", "seg_0002", open_key=open_key)
    with pytest.raises(CaptureError, match="正在錄影"):
        files.delete_session(root, "box_test", rec.session, rec.session, open_key=open_key, kind="video")
    files.delete_segment(root, "box_test", rec.session, "seg_0002", "seg_0002")
    assert not (d / "seg_0002").exists() and (d / "seg_0001").is_dir()
    assert files.list_sessions(root)[0]["segments"] == 1
