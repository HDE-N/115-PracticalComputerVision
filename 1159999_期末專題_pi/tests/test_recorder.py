"""recorder.py：B0397 錄影的片段切換、索引、掉幀、時鐘、停止（等在途影格）、讀回計數、相機重新啟動、
空間不足、寫入失敗、佇列滿、fsync（假 B0397）。

假 B0397 不會自己產生影格：以 emit() 送出指定時間戳的影格，不用等真實時間；segment_s 設成 2 秒（每段 10 張）。
影格的感光元件時間 = T0 + 錄影開始後的秒數（µs 精度），收到時間再晚 LAG 秒（同實機約 0.35 秒）。
Recorder 的時間（now_ns）用 FakeClock 控制；停止時等在途影格的時間預設 0（測試等待的那一項另外設定）。

程式來源：① pytest、OpenCV imencode / imdecode、hashlib ③ 自行撰寫
P5d（2026-12-19）：改成 B0397（quad.mjpeg / quad.csv、感光元件時間的時鐘、每張的讀回計數、停止時等在途影格、
  相機重新啟動）；USB 時代的錄影（cam<i>）在檔案區照樣可讀。
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np
import pytest

from conftest import FakeQuad
from pi_rig import files
from pi_rig.cameras import Frame
from pi_rig.config import quad_controls
from pi_rig.photo import CaptureError
from pi_rig.recorder import (
    CLOCK_MONO,
    CLOCK_SENSOR,
    CSV_COLUMNS,
    Recorder,
    SegFile,
    Writer,
    choose_clock,
    count_drops,
    gap_drops,
    ns,
    read_index,
    segment_frame,
    segment_index,
    sensor_ns,
)

T0 = 1_000_000_000_000          # FakeClock 的起始值（ns，約 1000 秒）
DT = 0.2                        # B0397 的影格時間（5 fps）
OFF = 0.005                     # 影格時間戳的偏移，避免剛好落在片段邊界
LAG = 0.35                      # 收到時間比感光元件時間晚多少（秒）
QUAD_SIDE = 512 // 8 // 2       # 測試畫面 512×384 的 1/8 縮圖：每格 32×24，放在 32×32 的格子（同 test_files）


class FakeClock:
    def __init__(self, t: int = T0):
        self.t = t

    def __call__(self) -> int:
        return self.t

    def at(self, seconds: float) -> None:
        self.t = T0 + round(seconds * 1e9)


def jpegs(n: int = 5) -> list[bytes]:
    """大小不同、可解碼的小 JPEG；第 2 張另在 EOI 後補 0（必須原樣保存）。"""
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
    return cfg


def start(cfg: dict[str, Any], quad: FakeQuad, clock: FakeClock, scene: str = "box_test", **kw: Any) -> Recorder:
    """套用 object 的控制項後開始錄影（讀回比對的設定值 = 這些控制項）。"""
    quad.set_controls(quad_controls(cfg, "object"))
    opts: dict[str, Any] = {"now_ns": clock, "free_gb": lambda: 1000.0, "temp": lambda: 50.0,
                            "throttled": lambda: 0, "stop_wait_s": 0.0}
    opts.update(kw)
    return Recorder.start(cfg, quad, "object", scene, **opts)


def frame(t_s: float, k: int, sensor: bool = True, data: bytes | None = None) -> Frame:
    """錄影開始後 t_s 秒曝光的影格：感光元件時間 = T0 + t_s（µs 精度），收到時間再晚 LAG 秒。"""
    t = round(T0 / 1e9 + t_s, 6)
    return Frame(t + LAG, 0.0, DATA[k % len(DATA)] if data is None else data, True, t if sensor else 0.0)


def t_of(k: int) -> float:
    return OFF + k * DT


def feed(quad: FakeQuad, ks: list[int], **kw: Any) -> None:
    for k in ks:
        quad.emit(frame(t_of(k), k, **kw))


def expected_t(k: int) -> int:
    """第 k 張寫進 CSV 的 t_ns（感光元件時間）。"""
    return sensor_ns(frame(t_of(k), k).t_buf)


def wait_written(rec: Recorder, n: int, timeout: float = 10.0) -> None:
    """等寫入執行緒寫完 n 張。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if rec.writer.frames_total >= n:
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
    T = 1e9 / 5
    assert gap_drops(T, T) == 0
    assert gap_drops(1.5 * T, T) == 0                         # 等於 1.5 T 不算
    assert gap_drops(1.51 * T, T) == 1
    assert gap_drops(3 * T, T) == 2
    assert gap_drops(10 * T, T) == 9
    assert sensor_ns(1000.205) == 1_000_205_000_000           # 先取 µs，沒有浮點誤差


def test_count_drops() -> None:
    T = 1e9 / 5
    ts = [round(k * T) for k in (0, 1, 2, 5, 6, 8)]          # 拿掉 3、4、7
    r = count_drops(ts, T)
    assert r["frames"] == 6 and r["drops"] == 3
    assert r["drop_ratio"] == round(3 / 9, 5)
    assert r["max_gap_ms"] == pytest.approx(600.0, abs=0.1)
    assert r["fps"] == pytest.approx(5 / (8 * T / 1e9), abs=0.01)    # fps 取到小數 2 位（3.125 → 3.12）
    assert r["gap_from_prev_ms"] is None
    r = count_drops([round(10 * T)], T, prev_ns=round(7 * T))   # 和上一段之間掉 2 張
    assert r["drops"] == 2 and r["gap_from_prev_ms"] == pytest.approx(600.0, abs=0.1)
    assert r["fps"] == 0.0 and r["duration_s"] == 0.0
    r = count_drops([5, 5, 4], T)
    assert r["non_increasing"] == 2 and r["drops"] == 0


def test_choose_clock() -> None:
    def frames(lag: float, n: int = 3, zero: bool = False, flat: bool = False) -> list[Frame]:
        out = []
        for k in range(n):
            t = 10.0 + k * DT
            tb = 0.0 if zero else (9.0 if flat else t - lag)
            out.append(Frame(t, 0.0, b"", True, tb))
        return out

    clock, check = choose_clock(frames(0.35), 1000)
    assert clock == CLOCK_SENSOR and check["ok"] and check["reason"] == "" and check["frames"] == 3
    assert check["lag_ms_median"] == pytest.approx(350.0, abs=0.01)
    assert check["lag_ms_range"] == [pytest.approx(350.0, abs=0.01)] * 2
    for bad, reason in [(frames(0.35, zero=True), "讀不到感光元件時間"), (frames(0.35, flat=True), "沒有遞增"),
                        (frames(1.5), "容許 0–1000"), (frames(-0.01), "容許 0–1000"),
                        (frames(0.35, n=1), "影格不足"), ([], "影格不足")]:
        clock, check = choose_clock(bad, 1000)
        assert clock == CLOCK_MONO and not check["ok"]
        assert reason in check["reason"]


# ---------------------------------------------------------------- 錄影
def test_segments_index_and_files(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    assert rec.clock == CLOCK_SENSOR                           # recent() 的感光元件時間比收到時間早 0.35 秒
    assert rec.clock_check["ok"] and rec.clock_check["lag_ms_median"] == pytest.approx(350.0, abs=1.0)
    assert rec.active and len(fake_quad.subs) == 1
    n = 28                                                     # 5.6 秒：3 段（第 3 段不滿）
    feed(fake_quad, list(range(n)))
    clock.at(5.5)                              # 按停止的時間在第 3 段（最後一段 = 停止時間所在的片段）
    summary = rec.stop()
    assert not rec.active and fake_quad.subs == []

    d = rec.session_dir
    sj = load(d / "session.json")
    assert sj["mode"] == "video" and sj["scene"] == "box_test" and sj["profile"] == "object"
    assert sj["clock"] == CLOCK_SENSOR and sj["csv_columns"] == CSV_COLUMNS and sj["t0_ns"] == T0
    assert sj["segment_s"] == 2 and sj["stream"] == "quad" and sj["camera"] == "B0397"
    assert sj["clock_check"]["ok"] and isinstance(sj["quad"], dict) and sj["quad"]["expected_fps"] == 5.0
    assert sorted(p.name for p in d.iterdir()) == ["seg_0001", "seg_0002", "seg_0003", "session.json",
                                                   "session_summary.json"]
    got_t, got_data = [], []
    for s in ("seg_0001", "seg_0002", "seg_0003"):
        sd = d / s
        assert sorted(p.name for p in sd.iterdir()) == ["SHA256SUMS", "quad.csv", "quad.mjpeg", "segment.json"]
        rows = read_index(sd / "quad.csv")
        blob = (sd / "quad.mjpeg").read_bytes()
        assert [r[0] for r in rows] == list(range(len(rows)))        # 片段內從 0 編號
        off = 0
        for r in rows:
            assert r[3] == off                                         # 相接
            assert r[2] - r[1] == pytest.approx(LAG * 1e9, abs=1000)  # t_read_ns − t_ns = 收到比曝光晚的時間
            got_data.append(blob[r[3]:r[3] + r[4]])
            off += r[4]
            assert int((r[1] - T0) // 2_000_000_000) + 1 == int(s[4:])   # 每張都在正確的片段
        assert off == len(blob)
        got_t += [r[1] for r in rows]
    assert got_t == [expected_t(k) for k in range(n)]                  # 不漏不重複
    assert got_data == [DATA[k % len(DATA)] for k in range(n)]         # 原始 bytes（含補 0）

    segs = [load(d / f"seg_000{i}" / "segment.json") for i in (1, 2, 3)]
    assert [s["ended"] for s in segs] == ["segment_end", "segment_end", "stopped"]
    assert [s["cameras"]["quad"]["frames"] for s in segs] == [10, 10, 8]
    assert segs[0]["boundary_s"] == [0.0, 2.0] and segs[0]["clock"] == CLOCK_SENSOR
    for s in segs:
        c = s["cameras"]["quad"]
        assert c["drops"] == 0 and c["drop_ratio"] == 0.0 and c["queue_dropped"] == 0
        assert c["controls_mismatch"] == 0 and c["md_missing"] == 0 and c["restarts"] == 0 and c["t_fallback"] == 0
        assert c["fps"] == pytest.approx(5.0, rel=1e-3)
        assert s["temp_max_c"] in (None, 50.0)
    assert segs[0]["cameras"]["quad"]["gap_from_prev_ms"] is None
    assert segs[1]["cameras"]["quad"]["gap_from_prev_ms"] == pytest.approx(200.0, abs=0.1)

    for i in (1, 2, 3):                                        # SHA256SUMS：路徑相對於片段資料夾
        sd = d / f"seg_000{i}"
        lines = (sd / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        assert [ln.split("  ", 1)[1] for ln in lines] == ["quad.csv", "quad.mjpeg", "segment.json"]
        for ln in lines:
            h, name = ln.split("  ", 1)
            assert hashlib.sha256((sd / name).read_bytes()).hexdigest() == h

    assert summary == load(d / "session_summary.json")
    assert summary["segments"] == 3 and summary["stop_reason"] == "stopped" and summary["camera"] == "B0397"
    q = summary["cameras"]["quad"]
    assert q["frames"] == n and q["drops"] == 0 and q["drop_ratio"] == 0.0 and q["error"] == ""
    assert q["fps_mean"] == pytest.approx(5.0, rel=1e-3)
    assert summary["duration_s"] == 5.5 and summary["camera_disconnects"]["quad"]["restarts"] == 0
    assert rec.stop() == summary                               # 重複呼叫：同一份摘要
    st = rec.status()
    assert st["state"] == "stopped" and not st["active"] and [s["segment"] for s in st["segments"]] == [1, 2, 3]
    assert st["camera"] == "B0397" and st["frame_ms"] == 200.0 and st["cameras"]["quad"]["frames"] == n
    assert st["segments"][1]["cams"]["quad"]["frames"] == 10

    assert segment_frame(d / "seg_0002", "quad", "first") == DATA[10 % len(DATA)]
    assert segment_frame(d / "seg_0003", "quad", "last") == DATA[(n - 1) % len(DATA)]
    with pytest.raises(ValueError):
        segment_frame(d / "seg_0001", "../quad")
    with pytest.raises(FileNotFoundError):
        segment_frame(d / "seg_0001", "cam0")


def test_drops_and_gap_between_segments(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    removed = {3, 4, 10}                                       # 10 是第 2 段的第一張
    feed(fake_quad, [k for k in range(15) if k not in removed])
    clock.at(3.1)
    rec.stop()
    s1 = load(rec.session_dir / "seg_0001" / "segment.json")["cameras"]["quad"]
    s2 = load(rec.session_dir / "seg_0002" / "segment.json")["cameras"]["quad"]
    assert s1["frames"] == 8 and s1["drops"] == 2 and s1["max_gap_ms"] == pytest.approx(600.0, abs=0.1)
    assert s1["drop_ratio"] == round(2 / 10, 5)
    assert s2["frames"] == 4 and s2["drops"] == 1 and s2["gap_from_prev_ms"] == pytest.approx(400.0, abs=0.1)
    assert rec.summary["cameras"]["quad"]["drops"] == 3
    assert rec.summary["cameras"]["quad"]["drop_ratio"] == round(3 / 15, 5)


def test_empty_segment_without_frames(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    """第 2 段完全沒有影格（例：相機重新啟動）：照樣有只有標題列的 CSV 與空的 .mjpeg。"""
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    feed(fake_quad, [k for k in range(25) if not 10 <= k < 20])
    clock.at(5.1)
    rec.stop()
    sd = rec.session_dir / "seg_0002"
    assert (sd / "quad.csv").read_text(encoding="ascii") == CSV_COLUMNS + "\n"
    assert (sd / "quad.mjpeg").stat().st_size == 0
    s2 = load(sd / "segment.json")
    assert s2["cameras"]["quad"]["frames"] == 0 and s2["ended"] == "segment_end"
    s3 = load(rec.session_dir / "seg_0003" / "segment.json")["cameras"]["quad"]
    assert s3["gap_from_prev_ms"] == pytest.approx(11 * DT * 1000, abs=0.1) and s3["drops"] == 10


def test_sensor_clock_fallback_per_frame(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    """感光元件時間的 session 中，個別影格沒有它時改用收到時間，並記錄張數。"""
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    feed(fake_quad, list(range(5)))
    fake_quad.emit(frame(t_of(5), 5, sensor=False))
    clock.at(1.5)
    rec.stop()
    rows = read_index(rec.session_dir / "seg_0001" / "quad.csv")
    assert len(rows) == 6
    for r in rows[:5]:
        assert r[2] - r[1] == pytest.approx(LAG * 1e9, abs=1000)
    assert rows[5][1] == rows[5][2] == ns(frame(t_of(5), 5).t_mono)   # 改用收到時間
    assert load(rec.session_dir / "seg_0001" / "segment.json")["cameras"]["quad"]["t_fallback"] == 1


def test_monotonic_clock_when_sensor_lag_too_big(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    fake_quad.sensor_lag_s = 2.0                               # 比 record.sensor_lag_max_ms（1000）大
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    assert rec.clock == CLOCK_MONO
    assert not rec.clock_check["ok"] and "容許 0–1000" in rec.clock_check["reason"]
    feed(fake_quad, list(range(5)))
    clock.at(1.5)
    rec.stop()
    rows = read_index(rec.session_dir / "seg_0001" / "quad.csv")
    assert len(rows) == 5 and all(r[1] == r[2] for r in rows)   # t_ns = 收到時間
    assert rows[0][1] == ns(frame(t_of(0), 0).t_mono)
    sj = load(rec.session_dir / "session.json")
    assert sj["clock"] == CLOCK_MONO and not sj["clock_check"]["ok"]
    assert load(rec.session_dir / "seg_0001" / "segment.json")["cameras"]["quad"]["t_fallback"] == 0


def test_frames_after_stop_not_written(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    clock.at(0.5)
    rec.t_stop_ns = clock()                    # 按下停止的時間（stop() 會設成同一個值）
    feed(fake_quad, list(range(10)))           # 0.005–1.805 秒
    rec.stop()
    rows = read_index(rec.session_dir / "seg_0001" / "quad.csv")
    assert len(rows) == 3 and all(r[1] <= T0 + 500_000_000 for r in rows)


def test_stop_waits_for_frames_in_flight(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    """按下停止前曝光、停止後才收到的影格要寫入：等到收到時間戳晚於停止時間的影格為止（最多 stop_wait_s）。"""
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock, stop_wait_s=5.0)
    feed(fake_quad, list(range(4)))            # 0.005–0.605 秒
    clock.at(0.95)

    def late() -> None:
        time.sleep(0.1)
        feed(fake_quad, [4, 5])                # 0.805（停止前曝光，要寫入）、1.005（停止後，不寫入）

    th = threading.Thread(target=late)
    th.start()
    t = time.monotonic()
    rec.stop()
    th.join()
    assert time.monotonic() - t < 4.0          # 收到 1.005 的那張就不再等
    rows = read_index(rec.session_dir / "seg_0001" / "quad.csv")
    assert [r[1] for r in rows] == [expected_t(k) for k in range(5)]

    # 沒有在途影格：等到上限（另一個場景：session 名稱是開始的秒數，同一秒內同場景會重複）
    rec2 = start(rcfg, fake_quad, FakeClock(), scene="box_test2", stop_wait_s=0.2)
    t = time.monotonic()
    rec2.stop()
    assert time.monotonic() - t >= 0.2
    assert rec2.summary["cameras"]["quad"]["frames"] == 0


def test_readback_counts(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    """每張的讀回（決定 2）：相差 > 2% 與對不到 metadata 只計數與警告，照樣寫入。"""
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    feed(fake_quad, list(range(3)))                            # 讀回和設定相同
    fake_quad.md_override = {"AnalogueGain": 8.0}              # 設定 6.0
    feed(fake_quad, [3, 4])
    fake_quad.md_override = {}
    fake_quad.md_missing = True
    feed(fake_quad, [5, 6, 7])
    fake_quad.md_missing = False

    def boom(f: Frame) -> dict[str, Any]:
        raise RuntimeError("metadata 讀取錯誤")

    fake_quad.metadata_for = boom  # type: ignore[method-assign]
    feed(fake_quad, [8])                                       # 比對出錯：算對不到，照樣寫入
    wait_written(rec, 9)
    rec.check()
    clock.at(1.9)
    rec.stop()
    seg = load(rec.session_dir / "seg_0001" / "segment.json")["cameras"]["quad"]
    assert seg["frames"] == 9 and seg["controls_mismatch"] == 2 and seg["md_missing"] == 4
    q = rec.summary["cameras"]["quad"]
    assert q["controls_mismatch"] == 2 and q["md_missing"] == 4
    assert rec.segments[0]["cams"]["quad"]["controls_mismatch"] == 2
    assert any("讀回和設定不同：累計 2 張" in w for w in rec.summary["warnings"])
    assert any("metadata）：累計 4 張" in w for w in rec.summary["warnings"])


def test_undervoltage_and_restart(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    clock = FakeClock()
    notes: list[str] = []
    rec = start(rcfg, fake_quad, clock, throttled=lambda: 0x50005, note=notes.append)
    feed(fake_quad, list(range(5)))
    wait_written(rec, 5)                       # 第 1 段已開啟，重新啟動才算在這一段
    fake_quad.restarts = 1
    deadline = time.monotonic() + 5.0
    while not any("重新啟動後讀回" in x for x in notes) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert any("重新啟動後讀回和設定相同" in x for x in notes)
    clock.at(1.0)
    rec.stop()
    seg = load(rec.session_dir / "seg_0001" / "segment.json")
    assert seg["undervoltage_checks"] >= 1 and "目前電壓不足" in seg["throttled_seen"]
    assert any("B0397 重新啟動（第 1 次）" in e for e in seg["events"])
    assert any("重新啟動後讀回和設定相同" in e for e in seg["events"])
    assert seg["cameras"]["quad"]["restarts"] == 1
    assert any("電壓不足" in w for w in rec.summary["warnings"])
    assert any("B0397 重新啟動" in w for w in rec.summary["warnings"])
    assert rec.summary["cameras"]["quad"]["restarts"] == 1


def test_fsync_interval(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    rcfg["record"]["segment_s"] = 60
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    feed(fake_quad, list(range(15)))           # 0.005–2.805 秒：每 1 秒 fsync 一次（2 次）+ 片段結束 1 次
    clock.at(3.0)
    rec.stop()
    assert load(rec.session_dir / "seg_0001" / "segment.json")["cameras"]["quad"]["fsyncs"] == 3


def test_disk_low_stops(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    clock = FakeClock()
    low = [False]
    rec = start(rcfg, fake_quad, clock, free_gb=lambda: -1.0 if low[0] else 1000.0)
    feed(fake_quad, list(range(8)))
    wait_written(rec, 8)
    clock.at(1.7)
    low[0] = True
    wait_stopped(rec)
    assert rec.summary["stop_reason"] == "disk_low" and "剩餘" in rec.summary["stop_text"]
    seg = load(rec.session_dir / "seg_0001" / "segment.json")
    assert seg["ended"] == "disk_low" and seg["cameras"]["quad"]["frames"] == 8
    assert (rec.session_dir / "session_summary.json").is_file()


def test_write_error_stops(rcfg: dict[str, Any], fake_quad: FakeQuad, monkeypatch: pytest.MonkeyPatch) -> None:
    orig = SegFile.write

    def bad(self: SegFile, data: bytes, t_ns: int, t_read_ns: int) -> None:
        if self.stats.frames >= 5:
            raise OSError(5, "Input/output error")
        orig(self, data, t_ns, t_read_ns)

    monkeypatch.setattr(SegFile, "write", bad)
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    feed(fake_quad, list(range(8)))
    clock.at(1.7)
    wait_stopped(rec)
    assert rec.summary["stop_reason"] == "write_error" and "寫入失敗" in rec.summary["stop_text"]
    assert "寫入失敗" in rec.summary["cameras"]["quad"]["error"]
    seg = load(rec.session_dir / "seg_0001" / "segment.json")
    assert seg["ended"] == "write_error" and seg["cameras"]["quad"]["frames"] == 5


def test_queue_full_counts() -> None:
    rec = SimpleNamespace(queue_frames=2, stamp=lambda f: (ns(f.t_buf), ns(f.t_mono), False),
                          readback_state=lambda f: "ok")
    w = Writer(rec)  # type: ignore[arg-type]       # 執行緒沒有啟動：佇列不會被取走
    for k in range(5):
        w.offer(frame(t_of(k), k))
    assert w.q.qsize() == 2 and w.queue_dropped == 3
    assert w.last_offered == ns(frame(t_of(4), 4).t_buf)       # 丟掉的那張也算收到（停止時的等待用）


def test_start_rejected(rcfg: dict[str, Any], fake_quad: FakeQuad, tmp_path: Path) -> None:
    clock = FakeClock()
    with pytest.raises(CaptureError, match="場景名稱"):
        start(rcfg, fake_quad, clock, scene="bad name")
    rcfg["record"]["segment_s"] = 61
    with pytest.raises(CaptureError, match="segment_s"):
        start(rcfg, fake_quad, clock)
    rcfg["record"]["segment_s"] = 2
    fake_quad.latest = lambda: None  # type: ignore[method-assign]
    with pytest.raises(CaptureError, match="沒有影格"):
        start(rcfg, fake_quad, clock)
    rcfg["storage"]["root"] = str(tmp_path / "missing")
    with pytest.raises(CaptureError, match="儲存檢查不通過"):
        start(rcfg, fake_quad, clock)


# ---------------------------------------------------------------- 檔案區
def test_files_video(rcfg: dict[str, Any], fake_quad: FakeQuad) -> None:
    quad_jpeg = fake_quad.latest().data        # 測試畫面 512×384 的 4 合 1
    clock = FakeClock()
    rec = start(rcfg, fake_quad, clock)
    root = rcfg["storage"]["root"]
    open_key = ("video", "box_test", rec.session)
    listing = files.list_sessions(root, open_key)
    assert listing[0]["kind"] == "video" and listing[0]["open"] and not listing[0]["ended"]
    feed(fake_quad, list(range(18)), data=quad_jpeg)
    clock.at(3.5)
    rec.stop()
    d = rec.session_dir

    # 模擬斷電：第 2 段沒有 segment.json、quad.mjpeg 少了最後半張
    (d / "seg_0002" / "segment.json").unlink()
    mj = d / "seg_0002" / "quad.mjpeg"
    rows = read_index(d / "seg_0002" / "quad.csv")
    blob = mj.read_bytes()
    mj.write_bytes(blob[:rows[-1][3] + rows[-1][4] // 2])
    r = rows[-2]
    assert segment_frame(d / "seg_0002", "quad", "last") == blob[r[3]:r[3] + r[4]]   # 最後一張不完整：用前一張

    s = files.list_sessions(root)[0]
    assert s["segments"] == 2 and s["incomplete"] == 1 and s["ended"] and s["duration_s"] == 3.5
    det = files.session_detail(root, "box_test", rec.session, kind="video")
    assert det["camera"] == "B0397"
    assert [g["segment"] for g in det["segments"]] == ["seg_0001", "seg_0002"]
    g1, g2 = det["segments"]
    assert g1["normal"] and g1["ended"] == "segment_end" and g1["cameras"]["quad"]["frames"] == 10
    assert g1["cams"] == ["quad"] and not g2["normal"] and g2["cams"] == ["quad"]
    assert f"video/box_test/{rec.session}/seg_0001/quad.mjpeg" in g1["files"]
    assert files.resolve_file(root, g1["files"][0]).is_file()

    # B0397：依 session.json 的格位置與顯示旋轉合成 2×2（cam 不看）
    th = files.video_frame_thumb(root, "box_test", rec.session, "seg_0001", 0, "last")
    img = cv2.imdecode(np.frombuffer(th, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape == (2 * QUAD_SIDE + 4, 2 * QUAD_SIDE + 4, 3)
    with pytest.raises(ValueError):
        files.video_frame_thumb(root, "box_test", rec.session, "seg_0001", 0, "middle")
    with pytest.raises(ValueError):
        files.video_frame_thumb(root, "box_test", rec.session, "../x", 0)
    with pytest.raises(FileNotFoundError):
        files.video_frame_thumb(root, "box_test", rec.session, "seg_0009", 0)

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


def test_files_old_usb_video(rcfg: dict[str, Any]) -> None:
    """P5d 之前的 USB 錄影（cam<i>.mjpeg / cam<i>.csv、session.json 沒有 format_version 2）照樣可看。"""
    root = Path(rcfg["storage"]["root"])
    sd = root / "video" / "old_usb" / "20261214_120000" / "seg_0001"
    sd.mkdir(parents=True)
    (sd.parent / "session.json").write_text(json.dumps({"mode": "video", "stream": {"fps": 30}}), encoding="utf-8")
    lines, off = [CSV_COLUMNS], 0
    for k, data in enumerate(DATA[:2]):
        lines.append(f"{k},{1000 + k},{1000 + k},{off},{len(data)}")
        off += len(data)
    (sd / "cam1.csv").write_text("\n".join(lines) + "\n", encoding="ascii")
    (sd / "cam1.mjpeg").write_bytes(DATA[0] + DATA[1])
    det = files.session_detail(root, "old_usb", "20261214_120000", kind="video")
    assert det["camera"] == "USB" and det["segments"][0]["cams"] == ["cam1"]
    assert segment_frame(sd, "cam1", "last") == DATA[1]
    th = files.video_frame_thumb(root, "old_usb", "20261214_120000", "seg_0001", 1, "last")
    assert th[:2] == b"\xff\xd8"
    with pytest.raises(FileNotFoundError):
        files.video_frame_thumb(root, "old_usb", "20261214_120000", "seg_0001", 0, "last")
