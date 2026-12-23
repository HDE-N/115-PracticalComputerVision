"""錄影（PLAN.md 第 8、10.15 節）：B0397 的 4 合 1 JPEG 依序相接，每個片段最多 1 分鐘。

<storage.root>/video/<scene>/<session>/
  session.json
  rig.yaml      開始錄影時 config/rig.yaml 的原樣副本（當時的內外參；沒有 rig.yaml 時沒有這個檔）
  seg_0001/{quad.mjpeg, quad.csv, segment.json, SHA256SUMS}
  seg_0002/ …
  notes.txt、session_summary.json

- 影格來源：QuadCamera.subscribe() 的回呼（編碼器的輸出執行緒）以不等待的方式放進寫入佇列（record.queue_frames 張）；
  佇列滿時丟掉這張並計數。錄影不從 ring 取影格，所以不會漏。只有一個來源，所以只有一個寫入執行緒。
- 時鐘（choose_clock）：開始時用 ring 裡最近的影格判斷感光元件時間（SensorTimestamp，和 time.monotonic() 同一個時鐘）
  是否可用：都 > 0、遞增、比收到時間早 0–record.sensor_lag_max_ms。可用時 t_ns = 感光元件時間（sensor），
  否則用收到時間（monotonic），整個 session 不換。採用感光元件時間時，個別影格沒有它就改用收到時間，
  記錄張數（t_fallback）。
- 每張的讀回（決定 2）：收到影格時用這張的 metadata 比對曝光、增益、白平衡（鎖定時），相差 > 2% 或對不到 metadata
  只計數（controls_mismatch、md_missing）與警告，照樣寫入。
- 片段：編號 = ⌊(t − t0) / segment_s⌋ + 1，由影格的時間戳決定（不看系統時間）；中間沒有影格的片段照樣建立空檔。
- 掉幀：相鄰兩張間隔 > 1.5 T（T = 1 / quadcam.expected_fps）時，掉幀數 = round(間隔 / T) − 1；
  比例 = 掉幀數 / (影格數 + 掉幀數)。片段的第一張和上一段最後一張的間隔算在新的片段。
- 寫入：一般緩衝寫入；影格時間每經過 record.fsync_every_s 秒 flush + fsync 一次，片段結束時再一次；
  寫入時同時計算 SHA-256，片段結束時寫 SHA256SUMS（路徑相對於片段資料夾）。
- 監看執行緒每 record.check_every_s 秒：剩餘空間（低於 storage.min_free_gb 就停止）、溫度、電壓旗標
  （電壓不足只記錄與警告）、相機重新啟動（記錄事件，新影格到了再比對讀回）、佇列滿與讀回不同（警告）、寫入錯誤（停止）。
- 停止：收到影格比曝光晚約 0.35 秒，所以先等收到一張時間戳晚於停止時間的影格（最多 STOP_WAIT_S 秒）再停止接收；
  時間戳晚於按下停止的影格不寫入；寫完佇列裡的影格，結束最後一段，寫 session_summary.json。
- 讀取已錄的片段（segment_frame）：依檔名主幹（quad，或 USB 時代的 cam<i>）讀 CSV 與 .mjpeg，舊的 USB 錄影照樣可讀。

程式來源：
  ① Python 標準函式庫 hashlib、queue、threading、itertools.pairwise、statistics、shutil.disk_usage、os.fsync；
     picamera2 / libcamera 的 SensorTimestamp（在 quadcam.py 讀取）
  ② pi_rig.quadcam（subscribe、metadata_for、readback、controls_mismatch）、pi_rig.photo（QuadShot.session_fields、
     名稱規則、SHA256SUMS 檔名）、pi_rig.storage（檢查、fsync）、pi_rig.system（溫度、電壓旗標）；
     「保存原始 JPEG、不重新壓縮」的規則來自原資料夾 REFACTOR_PLAN.md 第 4 節
  ③ 自行撰寫（原資料夾沒有錄影程式）
P5d（2026-12-19）：改成 B0397（PLAN.md 第 10.15 節）：一個寫入執行緒、quad.mjpeg / quad.csv、感光元件時間的時鐘、
  每張的讀回計數、停止時等在途的影格、相機重新啟動的事件；刪除 USB 的 V4L2 緩衝時鐘與每台一個執行緒的寫法。
P6（2026-12-23）：session 附上當時的 rig.yaml，session.json 加 rig_file（PLAN.md 第 11.4 節）。
"""

from __future__ import annotations

import contextlib
import hashlib
import itertools
import json
import logging
import os
import queue
import re
import shutil
import statistics
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from pi_rig import __version__
from pi_rig.cameras import Frame, now_iso
from pi_rig.photo import CHECK_KEYS, SUMMARY_NAME, SUMS_NAME, VIDEO_DIR, CaptureError, QuadShot, check_scene_name
from pi_rig.quadcam import MODEL, controls_mismatch
from pi_rig.storage import check_storage, fsync_dir, safe_path, write_bytes_fsync, write_json_fsync
from pi_rig.system import decode_throttled, get_throttled, read_temp_c, undervoltage_now

log = logging.getLogger("pi_rig")

SEG_RE = re.compile(r"^seg_(\d{4,})$")
STREAM = "quad"                          # 片段的檔名主幹（quad.mjpeg、quad.csv）
STREAM_RE = re.compile(r"^(quad|cam\d+)$")   # 可讀的檔名主幹：B0397 的 quad，或 USB 時代的 cam<i>
SEGMENT_NAME = "segment.json"
RIG_NAME = "rig.yaml"                    # session 裡的標定副本
CSV_COLUMNS = "frame,t_ns,t_read_ns,offset,bytes"
CLOCK_SENSOR = "sensor"
CLOCK_MONO = "monotonic"
SEGMENT_END = "segment_end"            # 片段的結束原因：時間到
STOPPED = "stopped"                    # 按停止（程式結束也是）
DISK_LOW = "disk_low"
WRITE_ERROR = "write_error"
MAX_SEGMENT_S = 60.0
STOP_WAIT_S = 2.0                      # 停止時等在途影格的上限（收到比曝光晚約 0.35 秒）
RB_OK, RB_MISMATCH, RB_MISSING = "ok", "mismatch", "missing"   # 每張的讀回結果

Item = tuple[Frame, int, int, bool, str]   # (影格, t_ns, t_read_ns, 是否改用收到時間, 讀回結果)


# ---------------------------------------------------------------- 計算
def ns(t_s: float) -> int:
    return round(t_s * 1e9)


def sensor_ns(t_s: float) -> int:
    """感光元件時間（秒，µs 精度）→ ns 整數（先取 µs，避免浮點誤差）。"""
    return round(t_s * 1e6) * 1000


def seg_name(n: int) -> str:
    return f"seg_{n:04d}"


def segment_index(t_ns: int, t0_ns: int, seg_ns: int) -> int:
    """時間戳所在的片段編號（從 1 開始）；早於 t0 的影格算第 1 段。"""
    return max(0, (t_ns - t0_ns) // seg_ns) + 1


def gap_drops(gap_ns: float, period_ns: float) -> int:
    """一個間隔的掉幀數：間隔 > 1.5 T 時 round(間隔 / T) − 1，否則 0（PLAN.md 第 8.4 節）。"""
    return round(gap_ns / period_ns) - 1 if gap_ns > 1.5 * period_ns else 0


class GapStats:
    """一個片段的影格數、掉幀、最大間隔；prev_ns 是上一段最後一張的時間戳。"""

    def __init__(self, period_ns: float, prev_ns: int | None = None):
        self.period_ns = period_ns
        self.prev_ns = prev_ns
        self.last = prev_ns
        self.first: int | None = None
        self.frames = 0
        self.drops = 0
        self.max_gap_ns = 0
        self.non_increasing = 0
        self.gap_from_prev_ns: int | None = None

    def add(self, t_ns: int) -> None:
        if self.first is None:
            self.first = t_ns
            if self.prev_ns is not None:
                self.gap_from_prev_ns = t_ns - self.prev_ns
        if self.last is not None:
            gap = t_ns - self.last
            if gap <= 0:
                self.non_increasing += 1
            else:
                self.drops += gap_drops(gap, self.period_ns)
                self.max_gap_ns = max(self.max_gap_ns, gap)
        self.last = t_ns
        self.frames += 1

    def result(self) -> dict[str, Any]:
        n, first, last = self.frames, self.first, self.last
        dur = (last - first) / 1e9 if n >= 2 and first is not None and last is not None else 0.0
        total = n + self.drops
        return {"frames": n, "first_t_ns": first, "last_t_ns": last if n else None,
                "duration_s": round(dur, 3), "fps": round((n - 1) / dur, 2) if dur > 0 else 0.0,
                "drops": self.drops, "drop_ratio": round(self.drops / total, 5) if total else 0.0,
                "max_gap_ms": round(self.max_gap_ns / 1e6, 1),
                "gap_from_prev_ms": None if self.gap_from_prev_ns is None else round(self.gap_from_prev_ns / 1e6, 1),
                "non_increasing": self.non_increasing}


def count_drops(ts_ns: list[int], period_ns: float, prev_ns: int | None = None) -> dict[str, Any]:
    """一串時間戳的掉幀統計（同錄影中的算法；測試與檢查用）。"""
    s = GapStats(period_ns, prev_ns)
    for t in ts_ns:
        s.add(t)
    return s.result()


def choose_clock(frames: list[Frame], max_lag_ms: float) -> tuple[str, dict[str, Any]]:
    """依最近的影格判斷感光元件時間是否可用（決定 1）。

    要：至少 2 張、感光元件時間都 > 0、遞增、比收到時間早 0–max_lag_ms ms。可用時 sensor，否則 monotonic。
    回傳 (時鐘, 檢查結果)。
    """
    reason = ""
    have = bool(frames) and all(f.t_buf > 0 for f in frames)
    lags = [(f.t_mono - f.t_buf) * 1000.0 for f in frames] if have else []
    if len(frames) < 2:
        reason = f"影格不足（{len(frames)} 張）"
    elif not have:
        reason = "讀不到感光元件時間"
    elif any(b.t_buf <= a.t_buf for a, b in itertools.pairwise(frames)):
        reason = "感光元件時間沒有遞增"
    elif any(not 0.0 <= x <= max_lag_ms for x in lags):
        reason = f"感光元件時間比收到時間早 {min(lags):.1f}–{max(lags):.1f} ms（容許 0–{max_lag_ms:g}）"
    check = {"frames": len(frames), "ok": not reason, "reason": reason,
             "lag_ms_median": round(statistics.median(lags), 2) if lags else None,
             "lag_ms_range": [round(min(lags), 2), round(max(lags), 2)] if lags else None}
    return (CLOCK_MONO if reason else CLOCK_SENSOR), check


# ---------------------------------------------------------------- 讀取已錄的片段
def read_index(csv_path: Path) -> list[tuple[int, int, int, int, int]]:
    """<主幹>.csv → [(frame, t_ns, t_read_ns, offset, bytes)]；遇到不完整的列（例：斷電）就停止。"""
    rows = []
    with open(csv_path, encoding="ascii", errors="replace") as f:
        header = f.readline().strip()
        if header != CSV_COLUMNS:
            raise ValueError(f"{csv_path.name} 的標題列不是 {CSV_COLUMNS}")
        for line in f:
            if not line.endswith("\n"):
                break
            try:
                v = [int(x) for x in line.strip().split(",")]
            except ValueError:
                break
            if len(v) != 5:
                break
            rows.append((v[0], v[1], v[2], v[3], v[4]))
    return rows


def segment_frame(seg_dir: Path, stem: str, which: str = "first") -> bytes:
    """片段第一張或最後一張影格的原始 bytes（只用 offset + bytes 不超過檔案長度的列）。

    stem：檔名主幹，B0397 是 quad，USB 時代是 cam<i>。
    """
    if which not in ("first", "last"):
        raise ValueError("which 只能是 first 或 last")
    if not STREAM_RE.match(str(stem)):
        raise ValueError(f"影格來源 {stem!r} 不合規則（quad 或 cam<i>）")
    csv_path, mjpeg = seg_dir / f"{stem}.csv", seg_dir / f"{stem}.mjpeg"
    if not csv_path.is_file() or not mjpeg.is_file() or csv_path.is_symlink() or mjpeg.is_symlink():
        raise FileNotFoundError(f"{seg_dir.name} 沒有 {stem} 的影格")
    size = mjpeg.stat().st_size
    rows = [r for r in read_index(csv_path) if r[3] + r[4] <= size]
    if not rows:
        raise FileNotFoundError(f"{seg_dir.name} 的 {stem} 沒有影格")
    r = rows[0] if which == "first" else rows[-1]
    with open(mjpeg, "rb") as f:
        f.seek(r[3])
        return f.read(r[4])


# ---------------------------------------------------------------- 一個片段的檔案
class SegFile:
    """<主幹>.mjpeg 與 <主幹>.csv：寫入、定期 fsync、同時計算 SHA-256。"""

    def __init__(self, seg_dir: Path, stem: str, period_ns: float, prev_ns: int | None, fsync_every_ns: int):
        self.names = (f"{stem}.mjpeg", f"{stem}.csv")
        # 檔案在整個片段期間開著，片段結束時由 close() 關閉（不能用 with）
        self.fm = open(seg_dir / self.names[0], "xb")  # noqa: SIM115
        try:
            self.fc = open(seg_dir / self.names[1], "xb")  # noqa: SIM115
        except OSError:
            self.fm.close()
            raise
        # [引用] Python hashlib：SHA-256，寫入時逐段更新
        self.hm, self.hc = hashlib.sha256(), hashlib.sha256()
        self.offset = 0
        self.stats = GapStats(period_ns, prev_ns)
        self.fsync_every_ns = fsync_every_ns
        self.last_sync_t: int | None = None
        self.n_sync = 0
        self._csv((CSV_COLUMNS + "\n").encode("ascii"))

    def _csv(self, line: bytes) -> None:
        self.fc.write(line)
        self.hc.update(line)

    def write(self, data: bytes, t_ns: int, t_read_ns: int) -> None:
        self.fm.write(data)       # 原始 bytes，不改
        self.hm.update(data)
        self._csv(f"{self.stats.frames},{t_ns},{t_read_ns},{self.offset},{len(data)}\n".encode("ascii"))
        self.offset += len(data)
        self.stats.add(t_ns)
        if self.last_sync_t is None:
            self.last_sync_t = t_ns
        elif t_ns - self.last_sync_t >= self.fsync_every_ns:
            self.sync()
            self.last_sync_t = t_ns

    def sync(self) -> None:
        for fh in (self.fm, self.fc):
            fh.flush()
            os.fsync(fh.fileno())
        self.n_sync += 1

    def result(self) -> dict[str, Any]:
        return {**self.stats.result(), "bytes": self.offset, "fsyncs": self.n_sync,
                "sha256": {self.names[0]: self.hm.hexdigest(), self.names[1]: self.hc.hexdigest()}}

    def close(self) -> dict[str, Any]:
        try:
            self.sync()
        finally:
            for fh in (self.fm, self.fc):
                with contextlib.suppress(OSError):
                    fh.close()
        return self.result()


# ---------------------------------------------------------------- 寫入執行緒
class Writer(threading.Thread):
    """從佇列取影格，依時間戳寫到對應的片段。佇列中的 None 表示停止。"""

    def __init__(self, rec: Recorder):
        super().__init__(daemon=True, name="rec-quad")
        self.rec = rec
        self.q: queue.Queue[Item | None] = queue.Queue(maxsize=max(1, rec.queue_frames))
        self.queue_dropped = 0
        self.last_offered: int | None = None   # 最後收到的影格的時間戳（停止時等在途影格用）
        self.seg = 0                      # 目前的片段編號（0 = 還沒有）
        self.file: SegFile | None = None
        self.last_t: int | None = None
        self.failed = ""
        self.frames_total = 0
        self.drops_closed = 0
        self.bytes_closed = 0
        self.first_t: int | None = None
        self.mismatch_total = 0
        self.md_missing_total = 0
        self._q0 = 0
        self._rs0 = 0
        self._fallback = 0
        self._mismatch = 0
        self._md_missing = 0

    # -- 相機的輸出執行緒呼叫（不可等待）
    def offer(self, f: Frame) -> None:
        item = (f, *self.rec.stamp(f), self.rec.readback_state(f))
        self.last_offered = item[1]
        try:
            self.q.put_nowait(item)
        except queue.Full:
            self.queue_dropped += 1

    # -- 狀態
    @property
    def drops_total(self) -> int:
        f = self.file
        return self.drops_closed + (f.stats.drops if f is not None else 0)

    @property
    def bytes_total(self) -> int:
        f = self.file
        return self.bytes_closed + (f.offset if f is not None else 0)

    # -- 執行緒
    def run(self) -> None:
        while True:
            item = self.q.get()
            if item is None:
                break
            if self.failed:
                continue              # 已經寫入失敗：只清空佇列，等停止
            try:
                self._write(item)
            except Exception as e:    # 主要是 OSError（SSD 拔掉、I/O 錯誤）；其他錯誤也停止寫入，不讓執行緒結束
                self._fail(e)
        if not self.failed:
            try:
                self._finish()
            except Exception as e:
                self._fail(e)

    def _write(self, item: Item) -> None:
        f, t, t_read, fallback, rb = item
        rec = self.rec
        stop = rec.t_stop_ns
        if stop is not None and t > stop:
            return                    # 按下停止之後的影格
        n = max(segment_index(t, rec.t0_ns, rec.seg_ns), self.seg)   # 時間戳倒退時留在目前片段
        if n != self.seg:
            self._advance(n)
        assert self.file is not None
        self.file.write(f.data, t, t_read)
        self._fallback += int(fallback)
        if rb == RB_MISMATCH:
            self._mismatch += 1
            self.mismatch_total += 1
        elif rb == RB_MISSING:
            self._md_missing += 1
            self.md_missing_total += 1
        self.frames_total += 1
        if self.first_t is None:
            self.first_t = t
        self.last_t = t

    def _open(self, n: int) -> None:
        d = self.rec.segment_dir(n)
        self.file = SegFile(d, STREAM, self.rec.period_ns, self.last_t, self.rec.fsync_every_ns)
        self.seg = n
        self._q0 = self.queue_dropped
        self._rs0 = self.rec.restarts_now()
        self._fallback = self._mismatch = self._md_missing = 0

    def _close(self, ended: str) -> None:
        f = self.file
        if f is None:
            return
        self.file = None
        stats = f.close()
        self._report(stats, ended)

    def _report(self, stats: dict[str, Any], ended: str) -> None:
        stats.update(queue_dropped=self.queue_dropped - self._q0, restarts=self.rec.restarts_now() - self._rs0,
                     t_fallback=self._fallback, controls_mismatch=self._mismatch, md_missing=self._md_missing)
        self.drops_closed += int(stats["drops"])
        self.bytes_closed += int(stats["bytes"])
        self.rec.segment_done(self.seg, stats, ended)

    def _advance(self, n: int) -> None:
        """關閉目前的片段，補上中間沒有影格的片段（空檔），開啟第 n 段。"""
        self._close(SEGMENT_END)
        for k in range(self.seg + 1, n):
            self._open(k)
            self._close(SEGMENT_END)
        self._open(n)

    def _finish(self) -> None:
        final = max(self.rec.stop_seg, 1)
        if self.seg < final:
            self._advance(final)
        self._close(self.rec.stop_reason or STOPPED)

    def _fail(self, e: Exception) -> None:
        self.failed = f"寫入失敗：{type(e).__name__}: {e}"
        if not isinstance(e, OSError):
            log.exception("錄影寫入執行緒錯誤")
        f, self.file = self.file, None
        if f is not None:
            try:
                stats = f.close()
            except OSError:
                stats = f.result()
            self._report(stats, WRITE_ERROR)
        self.rec.writer_error(self.failed)


# ---------------------------------------------------------------- 錄影
class Recorder:
    """一次錄影（一個 session）：start() 建立並開始；stop() 停止；status() 給網頁。

    quad：QuadCamera（測試時用假的）。rotation：目前畫面的顯示旋轉（記在 session.json）。
    rig_yaml：當時 config/rig.yaml 的內容，原樣寫進 session（None = 沒有，不寫）。
    now_ns、free_gb、temp、throttled、stop_wait_s 可替換（測試用）。
    """

    def __init__(self, cfg: dict[str, Any], quad: Any, profile: str | None, session_dir: Path, scene: str,
                 clock: str, clock_check: dict[str, Any], *, rotation: Mapping[int, int] | None = None,
                 rig_text: str = "", rig_yaml: bytes | None = None, note: Callable[[str], None] | None = None,
                 now_ns: Callable[[], int] = time.monotonic_ns,
                 free_gb: Callable[[], float | None] | None = None,
                 temp: Callable[[], float | None] = read_temp_c,
                 throttled: Callable[[], int | None] = get_throttled,
                 stop_wait_s: float = STOP_WAIT_S):
        rc = cfg["record"]
        self.cfg = cfg
        self.quad = quad
        self.profile = profile
        self.session_dir = session_dir
        self.scene = scene
        self.session = session_dir.name
        self.folder = scene
        self.rel = f"{VIDEO_DIR}/{scene}/{self.session}"
        self.seg_s = float(rc["segment_s"])
        self.seg_ns = round(self.seg_s * 1e9)
        self.queue_frames = int(rc["queue_frames"])
        self.fsync_every_ns = round(float(rc["fsync_every_s"]) * 1e9)
        self.check_every_s = float(rc["check_every_s"])
        self.period_ns = 1e9 / float(cfg["quadcam"]["expected_fps"])
        self.min_free_gb = float(cfg["storage"]["min_free_gb"])
        self.clock = clock
        self.clock_check = clock_check
        self.rotation = rotation
        self.rig_text = rig_text
        self.rig_yaml = rig_yaml
        self.stop_wait_s = float(stop_wait_s)
        # 讀回比對的設定值（錄影中相機設定鎖定，不會改變）
        self.wanted = {k: v for k, v in quad.wanted.items() if k in CHECK_KEYS}
        self._note = note or log.info
        self._now = now_ns
        self._free = free_gb or (lambda: shutil.disk_usage(self.session_dir).free / 1e9)
        self._temp = temp
        self._throttled = throttled
        self._lock = threading.Lock()
        self.state = "idle"               # idle → recording → stopping → stopped
        self.t0_ns = 0
        self.t_stop_ns: int | None = None
        self.stop_seg = 0
        self.stop_reason = ""
        self.stop_text = ""
        self.error = ""
        self.started = now_iso()
        self.summary: dict[str, Any] = {}
        self.segments: list[dict[str, Any]] = []         # 已結束的片段（網頁的片段表）
        self.warnings: deque[str] = deque(maxlen=20)
        self.free_gb: float | None = None
        self.temp_c: float | None = None
        self.throttled: int | None = None
        self._env: dict[int, dict[str, Any]] = {}
        self._start_restarts = self.restarts_now()
        self._restarts = self._start_restarts
        self._reapply_t: float | None = None       # 相機重新啟動的時間（等新影格再比對讀回）
        self._warned = {"queue": 0, "mismatch": 0, "md_missing": 0}
        self._uv_warned = False
        self._rb_error_logged = False
        self.writer = Writer(self)
        self._stop_evt = threading.Event()
        self._done = threading.Event()
        self._monitor = threading.Thread(target=self._monitor_loop, name="rec-monitor", daemon=True)

    # -- 建立
    @classmethod
    def start(cls, cfg: dict[str, Any], quad: Any, profile: str | None, scene: str, **kw: Any) -> Recorder:
        """檢查 → 決定時鐘 → 建立 session 資料夾、session.json、rig.yaml → 開始接收影格。被拒絕時丟出 CaptureError。"""
        seg_s = float(cfg["record"]["segment_s"])
        if not 0 < seg_s <= MAX_SEGMENT_S:
            raise CaptureError(f"record.segment_s = {seg_s:g} 不合規則（0–{MAX_SEGMENT_S:g} 秒）")
        scene = check_scene_name(scene)
        st = check_storage(cfg["storage"], write_test=True)
        if not st.ok:
            raise CaptureError(f"儲存檢查不通過：{st.message}")
        if quad.latest() is None:
            raise CaptureError("B0397 沒有影格，不能錄影")
        clock, check = choose_clock(quad.recent(), float(cfg["record"]["sensor_lag_max_ms"]))
        d = safe_path(cfg["storage"]["root"], VIDEO_DIR, scene, time.strftime("%Y%m%d_%H%M%S"))
        if d.exists():
            raise CaptureError(f"{d.name} 已存在（同一秒內重複開始？），請再按一次")
        d.mkdir(parents=True)
        rec = cls(cfg, quad, profile, d, scene, clock, check, **kw)
        rec.t0_ns = rec._now()
        write_json_fsync(d / "session.json", rec._session_info())
        if rec.rig_yaml is not None:
            write_bytes_fsync(d / RIG_NAME, rec.rig_yaml)
        fsync_dir(d)
        fsync_dir(d.parent)
        rec._run()
        return rec

    def _session_info(self) -> dict[str, Any]:
        # format_version、camera、quad、cameras（切格位置）、controls：同拍照（QuadShot.session_fields）
        fields = QuadShot(self.cfg, self.quad, self.rotation).session_fields()
        return {"created": self.started, "mode": "video", "scene": self.scene, "profile": self.profile,
                "session": self.session, **fields, "segment_s": self.seg_s, "t0_ns": self.t0_ns,
                "clock": self.clock, "clock_check": self.clock_check, "csv_columns": CSV_COLUMNS, "stream": STREAM,
                "rig_state": self.rig_text, "rig_file": RIG_NAME if self.rig_yaml is not None else None,
                "record": self.cfg["record"], "pi_config": self.cfg,
                "program": f"pi_rig {__version__}"}

    def _run(self) -> None:
        self.state = "recording"
        self.writer.start()
        self.quad.subscribe(self.writer.offer)
        self._monitor.start()

    @property
    def active(self) -> bool:
        return self.state in ("recording", "stopping")

    def restarts_now(self) -> int:
        return int(getattr(self.quad, "restarts", 0))

    # -- 相機的輸出執行緒呼叫（Writer.offer）
    def stamp(self, f: Frame) -> tuple[int, int, bool]:
        """(t_ns, t_read_ns, 是否改用收到時間)。"""
        t_read = ns(f.t_mono)
        if self.clock == CLOCK_SENSOR:
            if f.t_buf > 0:
                return sensor_ns(f.t_buf), t_read, False
            return t_read, t_read, True
        return t_read, t_read, False

    def readback_state(self, f: Frame) -> str:
        """這張的 metadata 和設定比對（決定 2）；出錯時算對不到（不能讓相機的輸出執行緒中斷）。"""
        try:
            md = self.quad.metadata_for(f)
            if md is None:
                return RB_MISSING
            return RB_MISMATCH if controls_mismatch(self.wanted, self.quad.readback(md)) else RB_OK
        except Exception:
            if not self._rb_error_logged:
                self._rb_error_logged = True
                log.exception("錄影：讀回比對失敗")
            return RB_MISSING

    # -- 寫入執行緒呼叫
    def segment_dir(self, n: int) -> Path:
        with self._lock:
            d = self.session_dir / seg_name(n)
            if not d.is_dir():
                d.mkdir()
                fsync_dir(self.session_dir)
            return d

    def writer_error(self, msg: str) -> None:
        with self._lock:
            if not self.error:
                self.error = msg
        self._warn(msg)

    def segment_done(self, n: int, stats: dict[str, Any], ended: str) -> None:
        """一個片段結束：寫 segment.json 與 SHA256SUMS，加到片段表。"""
        with self._lock:
            env = self._env.pop(n, {})
        rep = {k: v for k, v in stats.items() if k != "sha256"} | {"ended": ended}
        sums = dict(stats.get("sha256", {}))
        thr = env.get("throttled_or")
        info = {"segment": n, "name": seg_name(n), "boundary_s": [(n - 1) * self.seg_s, n * self.seg_s],
                "written": now_iso(), "ended": ended, "clock": self.clock, "cameras": {STREAM: rep},
                "temp_max_c": env.get("temp_max"),
                "throttled_seen_hex": None if thr is None else hex(thr),
                "throttled_seen": [] if thr is None else decode_throttled(thr),
                "undervoltage_checks": env.get("undervoltage", 0), "free_gb_end": env.get("free_gb"),
                "events": env.get("events", [])}
        d = self.session_dir / seg_name(n)
        try:
            data = json.dumps(info, ensure_ascii=False, indent=2).encode("utf-8")
            write_bytes_fsync(d / SEGMENT_NAME, data)
            sums[SEGMENT_NAME] = hashlib.sha256(data).hexdigest()
            # [引用] GNU coreutils sha256sum 的格式：「<hash>  <路徑>」（路徑相對於片段資料夾）
            text = "".join(f"{h}  {name}\n" for name, h in sorted(sums.items()))
            write_bytes_fsync(d / SUMS_NAME, text.encode("utf-8"))
            fsync_dir(d)
        except OSError as e:
            self._warn(f"{seg_name(n)} 的 segment.json 寫入失敗：{type(e).__name__}: {e}")
        row = {"segment": n, "name": seg_name(n), "ended": ended, "temp_max_c": info["temp_max_c"],
               "undervoltage_checks": info["undervoltage_checks"],
               "cams": {STREAM: {x: rep.get(x) for x in
                                 ("frames", "fps", "drops", "drop_ratio", "max_gap_ms", "gap_from_prev_ms",
                                  "queue_dropped", "restarts", "controls_mismatch", "md_missing")}}}
        with self._lock:
            self.segments.append(row)
            self.segments.sort(key=lambda r: r["segment"])

    # -- 停止
    def stop(self, reason: str = STOPPED, text: str = "") -> dict[str, Any]:
        """停止錄影（重複呼叫時等第一次完成後回傳同一份摘要）。"""
        with self._lock:
            first = self.state == "recording"
            if first:
                self.state = "stopping"
                self.stop_reason, self.stop_text = reason, text
                self.t_stop_ns = self._now()
                self.stop_seg = segment_index(self.t_stop_ns, self.t0_ns, self.seg_ns)
        if not first:
            if self.state == "stopping":
                self._done.wait(timeout=60.0)
            return self.summary
        self._wait_in_flight()
        w = self.writer
        self.quad.unsubscribe(w.offer)
        while w.is_alive():           # 停止記號：寫完佇列裡已收到的影格後結束
            try:
                w.q.put(None, timeout=0.5)
                break
            except queue.Full:
                continue
        w.join(timeout=60.0)
        self._stop_evt.set()
        if self._monitor.is_alive() and threading.current_thread() is not self._monitor:
            self._monitor.join(timeout=10.0)
        self.summary = self._summary()
        try:
            write_json_fsync(self.session_dir / SUMMARY_NAME, self.summary)
            fsync_dir(self.session_dir)
        except OSError as e:
            self._warn(f"session_summary.json 寫入失敗：{type(e).__name__}: {e}")
        with self._lock:
            self.state = "stopped"
        self._done.set()
        q = self.summary["cameras"][STREAM]
        self._note(f"錄影 {self.rel} 結束（{text or reason}）：{self.summary['segments']} 段、"
                   f"{self.summary['duration_s']:.0f} 秒；{q['frames']} 張、掉幀 {q['drops']}")
        return self.summary

    def _wait_in_flight(self) -> None:
        """等收到一張時間戳晚於停止時間的影格（最多 stop_wait_s 秒）：按下停止前曝光的影格還在編碼。"""
        if self.writer.failed or self.t_stop_ns is None:
            return
        deadline = time.monotonic() + self.stop_wait_s
        while time.monotonic() < deadline:
            t = self.writer.last_offered
            if t is not None and t > self.t_stop_ns:
                return
            time.sleep(0.02)

    def _summary(self) -> dict[str, Any]:
        dur = ((self.t_stop_ns or self._now()) - self.t0_ns) / 1e9
        w = self.writer
        n, drops = w.frames_total, w.drops_closed
        span = (w.last_t - w.first_t) / 1e9 if w.first_t is not None and w.last_t is not None else 0.0
        cams = {STREAM: {
            "frames": n, "drops": drops, "drop_ratio": round(drops / (n + drops), 5) if n + drops else 0.0,
            "fps_mean": round((n - 1) / span, 2) if span > 0 else 0.0, "queue_dropped": w.queue_dropped,
            "restarts": self.restarts_now() - self._start_restarts, "controls_mismatch": w.mismatch_total,
            "md_missing": w.md_missing_total, "bytes": w.bytes_closed, "error": w.failed}}
        info = self.quad.info()
        return {"ended": now_iso(), "started": self.started, "stop_reason": self.stop_reason,
                "stop_text": self.stop_text, "segments": len(self.segments), "segment_s": self.seg_s,
                "duration_s": round(dur, 1), "clock": self.clock, "camera": MODEL, "cameras": cams,
                "warnings": list(self.warnings),
                "camera_disconnects": {STREAM: {k: info.get(k) for k in ("start_retries", "restarts", "events")}},
                "program": f"pi_rig {__version__}"}

    # -- 監看
    def _warn(self, text: str) -> None:
        self.warnings.append(f"{time.strftime('%H:%M:%S')} {text}")
        self._note(f"錄影：{text}")

    def _monitor_loop(self) -> None:
        while not self._stop_evt.wait(self.check_every_s):
            try:
                if self.check():
                    return
            except Exception:  # 監看失敗不影響寫入；記錄後繼續
                log.exception("錄影監看失敗")

    def check(self) -> bool:
        """監看一次；需要停止時停止並回傳 True。"""
        if self.state != "recording":
            return True
        now = self._now()
        n = segment_index(now, self.t0_ns, self.seg_ns)
        free, temp, thr = self._free(), self._temp(), self._throttled()
        self.free_gb, self.temp_c, self.throttled = free, temp, thr
        uv = undervoltage_now(thr)
        with self._lock:
            env = self._env.setdefault(n, {"temp_max": None, "throttled_or": None, "undervoltage": 0,
                                           "free_gb": None, "events": []})
            if temp is not None:
                env["temp_max"] = temp if env["temp_max"] is None else max(env["temp_max"], temp)
            if thr is not None:
                env["throttled_or"] = thr | (env["throttled_or"] or 0)
            env["undervoltage"] += int(uv)
            env["free_gb"] = None if free is None else round(free, 2)
        if uv and not self._uv_warned:
            self._warn(f"電壓不足（{seg_name(n)}）：照樣錄，檢查供電")
        self._uv_warned = uv
        self._check_camera(env)
        w = self.writer
        for key, value, text in (
                ("queue", w.queue_dropped, "寫入佇列滿，累計丟掉 {} 張（SSD 太慢？）"),
                ("mismatch", w.mismatch_total, "曝光 / 增益 / 白平衡讀回和設定不同：累計 {} 張（照樣寫入）"),
                ("md_missing", w.md_missing_total, "讀不到這張的相機設定（metadata）：累計 {} 張（照樣寫入）")):
            if value > self._warned[key]:
                self._warn(text.format(value))
                self._warned[key] = value
        if self.error:
            self.stop(WRITE_ERROR, self.error)
            return True
        if free is not None and free < self.min_free_gb:
            self.stop(DISK_LOW, f"剩餘 {free:.1f} GB，低於 {self.min_free_gb:g} GB（storage.min_free_gb）")
            return True
        return False

    def _event(self, env: dict[str, Any], text: str, warn: bool) -> None:
        with self._lock:
            env["events"].append(f"{now_iso()} {text}")
        if warn:
            self._warn(text)
        else:
            self._note(f"錄影：{text}")

    def _check_camera(self, env: dict[str, Any]) -> None:
        """相機重新啟動：記錄事件（QuadCamera 會自己重新套用控制項）；收到新影格後比對讀回。"""
        r = self.restarts_now()
        if r > self._restarts:
            self._restarts = r
            self._reapply_t = time.monotonic()
            self._event(env, f"B0397 重新啟動（第 {r} 次），中斷期間計入掉幀", warn=True)
        if self._reapply_t is None:
            return
        f = self.quad.latest()
        if f is None or f.t_mono <= self._reapply_t:
            return
        self._reapply_t = None
        bad = controls_mismatch(self.wanted, self.quad.readback())
        text = "和設定相同" if not bad else "和設定不同：" + "；".join(bad)
        self._event(env, "重新啟動後讀回" + text, warn=bool(bad))

    # -- 網頁
    def status(self) -> dict[str, Any]:
        now = self._now()
        end = self.t_stop_ns if self.t_stop_ns is not None else now
        elapsed = max(0.0, (end - self.t0_ns) / 1e9)
        w = self.writer
        seg = w.seg or segment_index(end, self.t0_ns, self.seg_ns)
        written = w.bytes_total
        rate = written / elapsed if elapsed >= 1.0 else None
        left = None
        if rate and self.free_gb is not None:
            left = round(max(0.0, self.free_gb - self.min_free_gb) * 1e9 / rate / 60.0, 1)
        cams = {STREAM: {"fps": self.quad.fps(), "frames": w.frames_total, "drops": w.drops_total,
                         "queue": w.q.qsize(), "queue_dropped": w.queue_dropped,
                         "controls_mismatch": w.mismatch_total, "md_missing": w.md_missing_total,
                         "restarts": self.restarts_now() - self._start_restarts, "error": w.failed}}
        with self._lock:
            segs = list(self.segments)
        return {"state": self.state, "active": self.active, "path": self.rel, "scene": self.scene,
                "session": self.session, "camera": MODEL, "clock": self.clock, "clock_check": self.clock_check,
                "segment": seg, "segment_s": self.seg_s, "frame_ms": round(self.period_ns / 1e6, 3),
                "segment_elapsed_s": round(max(0.0, elapsed - (seg - 1) * self.seg_s), 1),
                "elapsed_s": round(elapsed, 1), "bytes": written, "free_gb": self.free_gb,
                "minutes_left": left, "temp_c": self.temp_c,
                "throttled": [] if self.throttled is None else decode_throttled(self.throttled),
                "undervoltage_now": undervoltage_now(self.throttled), "cameras": cams,
                "segments": segs[-10:], "warnings": list(self.warnings),
                "stop_reason": self.stop_reason, "stop_text": self.stop_text, "error": self.error}
