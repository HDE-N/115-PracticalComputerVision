"""網頁與 API：`python3 -m pi_rig` 開啟相機並啟動 Flask（PLAN.md 第 5 節、第 10.12 節）。

- Rig：持有相機與設定；同一時間只做一件事（busy），例：自動調整中不能手動改控制項。
- 相機（P5a 起）：B0397（quadcam.QuadCamera）。曝光、增益、白平衡 4 顆共用；每格的顯示旋轉只影響畫面。
  「儲存」把曝光、增益、白平衡寫入 pi.yaml 的 profiles.<設定檔>.controls，顯示旋轉寫入 quadcam.display_rotation。
- 拍照 P5b、標定 P5c、錄影 P5d 起都用 B0397；USB 相機的程式 P5d 起刪除。
- 單一串流：/stream 每次連線向 StreamHub 拿新序號，新的接手、舊的結束（stream.py）。
- 狀態：/api/status 每秒被網頁讀一次；4 格的亮度、過曝、清晰度最多每 1 秒算一次（1/2 尺寸解碼），清晰度記最高值。
  錄影中不計算（P5d 決定 3：減少 CPU 與溫度；錄影中不能改相機設定，用不到）。
- 拍照（P1）：拍照 session 開著時鎖定相機設定（自動調整、套用設定檔、手動調整都拒絕）；程式結束時自動結束 session。
- 檔案（P1）：照片與標定 session 的列表、內容、縮圖、下載、備註、刪除（files.py）。
- 標定（P2）：標定 session（同拍照，另數角點）→ 背景計算（calib.py）→ 排除後自動重算 → 通過才寫入 rig.yaml（先備份）；
  重新標定 = 刪除目前的標定 session 並開新的。同一時間只能開一個拍照或標定 session。
  狀態列顯示目前設定檔的標定狀態（calib.rig_state：rig.yaml 是不是目前 B0397 的標定；只警告，不阻止拍照）。
  P5c：標定用 B0397（4 格），實測間距是 3 個值（cam0 到 cam1、cam2、cam3）；角點圖從 quad.jpg 切格、依顯示旋轉轉正。
- 錄影（P3）：recorder.py；錄影中不能拍照、標定、改相機設定、自動調整（begin() 拒絕），預覽降到 record.preview_fps；
  可以刪除其他 session 與片段，正在錄影的 session 不能刪。程式結束時先停止錄影。

程式來源：
  ① Flask（路由、Response 串流、send_file、test_client）；OpenCV imencode；
     Python 標準函式庫 argparse、getpass、logging、signal、threading
  ② 啟動順序（開相機 → 等第一張影格 → 等一下再套用控制項）、SIGTERM 轉成 KeyboardInterrupt、關閉 werkzeug 的請求記錄
     同原資料夾 S1/cam_web.py；標定的背景計算、排除、寫入 rig.yaml、角點圖的流程移植自原資料夾 S5/capture_rig.py
  ③ 自行撰寫：Rig、API、單一串流的分頁代號、重新標定、標定狀態、錄影的開始與停止、B0397 的相機設定 API

P5a（2026-12-18）：改用 B0397。刪 USB 的 /api/control；新增 /api/quad/control、/api/quad/awb、/api/quad/rotation、
  /api/quad/peaks/reset；/api/profile、/api/tune、/api/save 改成 B0397；預覽改成 4 格（compose_quad）。
P5b（2026-12-18）：拍照改用 B0397（不需要 USB 相機；session.json 記目前的顯示旋轉）。
P5c（2026-12-18）：標定改用 B0397（3 對外參、3 個實測間距、rig_state 改成 B0397 的條件）；不再需要 USB 相機。
P5d（2026-12-19）：錄影改用 B0397（Recorder 接 QuadCamera，session.json 記目前的顯示旋轉）；錄影中不算 4 格統計、
  預覽 record.preview_fps（2）；/files/frame 遇到 B0397 的片段回傳 4 格合成；刪除 USB 相機的程式
  （legacy_cams、read_controls、狀態的 legacy / not_yet / cameras、NOT_YET）。
P6（2026-12-23，PLAN.md 第 11 節）：忽略 SIGHUP（SSH 斷線時程式與錄影繼續）；錄影前提醒亮度與白平衡（record_check，
  不阻止）；錄影附上當時的 rig.yaml。
"""

from __future__ import annotations

import argparse
import collections
import getpass
import importlib.util
import json
import logging
import os
import signal
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cv2

from pi_rig import __version__, calib, files
from pi_rig.cameras import decode_reduced
from pi_rig.config import (
    DEFAULT_CONFIG,
    PROJECT_DIR,
    QUAD_RX,
    ROTATIONS,
    ConfigError,
    load_config,
    load_yaml,
    quad_controls,
    write_yaml_value,
)
from pi_rig.photo import CALIB_DIR, GROUP_RE, PHOTO_DIR, QUAD_FILE, VIDEO_DIR, CaptureError, PhotoSession
from pi_rig.quadcam import QuadCamera, tile_size
from pi_rig.recorder import CLOCK_MONO, STOPPED, Recorder
from pi_rig.storage import check_storage, safe_path, write_json_fsync
from pi_rig.stream import MIMETYPE, StreamHub, compose_quad
from pi_rig.system import ProcessMeter, system_status
from pi_rig.tuning import QuadTuner, TuneParams, combine_tiles, tile_metrics

log = logging.getLogger("pi_rig")

PAGE_FILE = PROJECT_DIR / "web" / "index.html"
QUAD_STATS_INTERVAL_S = 1.0
SAVE_KEYS = ("ExposureTime", "AnalogueGain", "ColourGains")   # 寫入 profiles.<設定檔>.controls 的項目
KIND_TEXT = {PHOTO_DIR: "拍照", CALIB_DIR: "標定"}
BASELINE_CAMS = QUAD_RX[1:]                    # 實測間距：cam0 到這幾顆的鏡頭中心距離（P5c）


class BusyError(RuntimeError):
    """目前正在做另一件事。"""


def parse_baseline(value: Any) -> float | None:
    """網頁輸入的相機間距（mm）；空白 = 沒有實測值（標定只警告，不驗證基線，同原版）。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    x = float(value)
    if not 0 < x < 10000:
        raise ValueError(f"實測相機間距必須是正數（mm），收到 {value!r}")
    return x


def parse_baselines(value: Any) -> dict[int, float | None]:
    """B0397 的 3 個實測間距 {1: mm, 2: mm, 3: mm}（鍵可以是字串）；不是對照表（例：USB 時的單一數值）時全部空白。"""
    m = value if isinstance(value, dict) else {}
    return {b: parse_baseline(m.get(b, m.get(str(b)))) for b in BASELINE_CAMS}


class Rig:
    """相機、設定與目前的工作狀態。quad = QuadCamera（測試時傳入假的）。"""

    def __init__(self, cfg: dict[str, Any], config_path: Path, quad: Any, profile: str | None):
        self.cfg = cfg
        self.config_path = Path(config_path)
        self.quad = quad
        self.profile = profile
        self.hub = StreamHub()
        self.meter = ProcessMeter()
        self.stopping = False
        self._busy: str | None = None
        self._lock = threading.Lock()
        self.rotation = {int(k): int(v) for k, v in cfg["quadcam"]["display_rotation"].items()}
        self._quad_stats: tuple[float, float, dict[int, dict[str, float]] | None] = (0.0, 0.0, None)
        self.peaks: dict[int, float] = {}            # 每格清晰度的最高值（對焦時參考；按鈕清除）
        self._stats_lock = threading.Lock()
        self._preview: tuple[Any, bytes | None] | None = None
        self.messages: collections.deque[str] = collections.deque(maxlen=20)
        self.tune: dict[str, Any] = {"running": False, "done": 0, "total": 1, "text": "", "result": None,
                                     "error": None, "record": None, "saved": False}
        self.photo: PhotoSession | None = None     # 開著的拍照或標定 session（kind 區分；結束後設回 None）
        try:
            baselines = parse_baselines(cfg.get("rig_measured_baseline_mm"))
        except (TypeError, ValueError):            # pi.yaml 的值不合理：當成沒有實測值（網頁上再輸入）
            baselines = parse_baselines(None)
        self.calib = self._calib_reset(baselines)
        self._rig_cache: tuple[Any, dict[str, Any]] | None = None
        self.recorder: Recorder | None = None       # 最近一次錄影（停止後保留，網頁顯示結果）
        self.recorder_kw: dict[str, Any] = {}       # 傳給 Recorder.start 的替換函式（測試用）

    # ---------------------------------------------------------------- 共用
    def note(self, text: str) -> None:
        log.info(text)
        self.messages.append(f"{time.strftime('%H:%M:%S')} {text}")

    def begin(self, task: str, *, changes_camera: bool = False, during_record: bool = False) -> None:
        """開始一件事；changes_camera=True 時拍照或標定 session 開著就拒絕（同一個 session 的對焦必須一致）。

        錄影中只允許 during_record=True 的事（刪除其他 session 或片段）。
        """
        with self._lock:
            if self._busy:
                raise BusyError(f"正在{self._busy}，請稍候")
            if self.recording and not during_record:
                raise BusyError(f"正在錄影，請先停止才能{task}")
            if changes_camera and self.photo is not None:
                p = self.photo
                raise BusyError(f"{KIND_TEXT[p.kind]} session {p.rel} 開著，請先結束才能{task}")
            self._busy = task

    def end(self) -> None:
        with self._lock:
            self._busy = None

    @property
    def busy(self) -> str | None:
        with self._lock:
            return self._busy

    @property
    def recording(self) -> bool:
        r = self.recorder
        return r is not None and r.active

    def stop(self) -> None:
        self.stopping = True
        if self.recorder is not None and self.recorder.active:
            try:
                self.recorder.stop(STOPPED, "程式結束")
            except OSError:
                log.exception("停止錄影失敗")
        if self.photo is not None:
            try:
                self.photo.end("程式結束")
                log.info(f"{KIND_TEXT[self.photo.kind]} session {self.photo.rel} 已結束（程式結束）")
            except OSError:
                log.exception("結束 session 失敗")
            self.photo = None
        try:
            self.quad.stop()
        except Exception:  # 結束時照樣往下
            log.exception("停止 B0397 失敗")

    @property
    def open_key(self) -> files.OpenKey | None:
        """開著的拍照 / 標定 session，或正在錄影的 session（兩者互斥）。"""
        p, r = self.photo, self.recorder
        if p is not None:
            return (p.kind, p.folder, p.session)
        if r is not None and r.active:
            return (VIDEO_DIR, r.folder, r.session)
        return None

    # ---------------------------------------------------------------- 控制項
    def _verify(self, wanted: dict[str, Any], what: str) -> dict[str, Any]:
        """等影格的 metadata 顯示 wanted（最多 tuning.gain_settle_s 秒），不符合的項目記在訊息。"""
        rb, _, bad = self.quad.wait_controls(wanted, float(self.cfg["tuning"]["gain_settle_s"]))
        if bad:
            self.note(f"{what}：讀回值與設定不同（{'；'.join(bad)}）")
        return {"readback": rb, "mismatch": bad}

    def apply_profile(self, name: str | None = None) -> dict[str, Any]:
        """B0397 套用 quad_controls（固定項目 + 預設 + 設定檔的 controls），讀回比對。"""
        name = name or self.profile
        self.begin("套用設定檔", changes_camera=True)
        try:
            wanted = quad_controls(self.cfg, name)
            errors = self.quad.set_controls(wanted)
            for e in errors:
                self.note(f"控制項設定失敗：{e}")
            out = {"errors": errors, **self._verify(wanted, f"設定檔 {name}")}
            self.profile = name
            self.note(f"已套用設定檔 {name}（{', '.join(f'{k}={v}' for k, v in self.quad.wanted.items())}）")
            return out
        finally:
            self.end()

    def set_quad_control(self, name: str, value: Any) -> dict[str, Any]:
        """手動設定曝光時間（µs）或類比增益。"""
        lo, hi = self.quad.control_range(name)      # 不是這兩個時 ValueError
        v: float | int = int(value) if name == "ExposureTime" else round(float(value), 3)
        if not lo <= v <= hi:
            raise ValueError(f"{name} 範圍 {lo:g}–{hi:g}")
        self.begin("手動調整", changes_camera=True)
        try:
            errors = self.quad.set_controls({name: v})
            if errors:
                raise RuntimeError("；".join(errors))
            return self._verify({name: v}, f"手動設定 {name}")
        finally:
            self.end()

    def set_awb(self, mode: str) -> dict[str, Any]:
        """白平衡：auto = 自動；lock = 固定成目前的 ColourGains。"""
        if mode not in ("auto", "lock"):
            raise ValueError("白平衡只能是 auto 或 lock")
        self.begin("設定白平衡", changes_camera=True)
        try:
            if mode == "auto":
                errors = self.quad.set_controls({"AwbEnable": True})
            else:
                cg = self.quad.readback().get("ColourGains")
                if not cg:
                    raise RuntimeError("讀不到目前的白平衡增益（ColourGains），無法固定")
                errors = self.quad.set_controls({"AwbEnable": False,
                                                 "ColourGains": tuple(round(float(x), 4) for x in cg)})
            if errors:
                raise RuntimeError("；".join(errors))
            self.note("白平衡改成自動" if mode == "auto" else f"白平衡固定為 {self.quad.wanted.get('ColourGains')}")
            return {"wanted": self.quad.wanted}
        finally:
            self.end()

    def set_rotation(self, rx: int, deg: int) -> dict[int, int]:
        """某格的顯示旋轉（只影響畫面，立即生效；按「儲存」才寫入 pi.yaml）。"""
        if int(rx) not in QUAD_RX:
            raise ValueError(f"沒有 RX{rx}")
        if int(deg) not in ROTATIONS:
            raise ValueError(f"旋轉只能是 {ROTATIONS}")
        self.rotation[int(rx)] = int(deg)
        return dict(self.rotation)

    def reset_peaks(self) -> None:
        with self._stats_lock:
            self.peaks = {}

    def save_controls(self) -> dict[str, Any]:
        """把目前的曝光、增益、白平衡（設定值）寫入 profiles.<設定檔>.controls，
        顯示旋轉寫入 quadcam.display_rotation。"""
        if not self.profile:
            raise ValueError("目前沒有套用設定檔，不知道要寫到哪個 profile")
        self.begin("儲存設定")
        try:
            w = self.quad.wanted
            missing = [k for k in ("ExposureTime", "AnalogueGain") if k not in w]
            if missing:
                raise RuntimeError(f"沒有設定 {missing}，不寫入")
            controls = {k: w[k] for k in SAVE_KEYS if k in w and not (k == "ColourGains" and w.get("AwbEnable"))}
            note = f"pi_rig 儲存 {time.strftime('%Y-%m-%d %H:%M')}"
            write_yaml_value(self.config_path, ["profiles", self.profile, "controls"], controls,
                             note + ("" if "ColourGains" in controls else "；沒有 ColourGains = 白平衡自動"))
            rot = {rx: self.rotation[rx] for rx in QUAD_RX}
            write_yaml_value(self.config_path, ["quadcam", "display_rotation"], rot, note)
            self.cfg = load_config(self.config_path)
            self.tune["saved"] = True
            self.note(f"已寫入 {self.config_path.name}：profiles.{self.profile}.controls {controls}，顯示旋轉 {rot}")
            return {"controls": controls, "display_rotation": rot}
        finally:
            self.end()

    # ---------------------------------------------------------------- 自動調整
    def start_tune(self) -> None:
        self.begin("自動調整", changes_camera=True)
        self.tune.update(running=True, done=0, total=1, text="開始", result=None, error=None, record=None, saved=False)
        threading.Thread(target=self._tune_worker, name="tune", daemon=True).start()

    def _tune_worker(self) -> None:
        try:
            def progress(done: int, total: int, text: str) -> None:
                self.tune.update(done=done, total=total, text=text)

            P = TuneParams.from_cfg(self.cfg["tuning"])
            result = QuadTuner(self.quad, P, self.cfg["quadcam"]["tiles"], progress=progress).run()
            self.tune["result"] = result
            n_warn = len(result["warnings"])
            self.note(f"自動調整完成：增益 {result['gain']:g}、白平衡 {result['colour_gains']}"
                      + (f"；{n_warn} 個警告" if n_warn else "；沒有警告"))
            self.tune["record"] = self._save_tune_record(result)
        except Exception as e:  # 背景執行緒：錯誤顯示在網頁上
            log.exception("自動調整失敗")
            self.tune["error"] = f"{type(e).__name__}: {e}"
            self.note(f"自動調整失敗：{e}")
        finally:
            self.tune["running"] = False
            self.end()

    def _save_tune_record(self, result: dict[str, Any]) -> str | None:
        st = check_storage(self.cfg["storage"], write_test=True)
        if not st.ok:
            self.note(f"掃描紀錄沒有存檔：{st.message}")
            return None
        d = safe_path(st.root, "tuning")
        d.mkdir(exist_ok=True)
        path = d / f"tune_{time.strftime('%Y%m%d_%H%M%S')}.json"
        write_json_fsync(path, {"created": time.strftime("%Y-%m-%dT%H:%M:%S"), "profile": self.profile,
                                "version": __version__, "tuning": self.cfg["tuning"],
                                "camera": self.quad.info(), "result": result})
        return str(path)

    # ---------------------------------------------------------------- 拍照與標定共用的 session（P1、P2）
    def _open_session(self, kind: str, scene: str, session: str | None) -> dict[str, Any]:
        """開始新的 session；session 不是 None 時接續該 session（空字串會因名稱不合規則被拒絕）。"""
        what = KIND_TEXT[kind]
        self.begin(f"開始{what}")
        try:
            if self.photo is not None:
                p = self.photo
                raise BusyError(f"{KIND_TEXT[p.kind]} session {p.rel} 還開著，請先結束")
            # B0397，記下目前畫面用的顯示旋轉；標定另加角點計數器
            kw: dict[str, Any] = {"rotation": dict(self.rotation)}
            if kind == CALIB_DIR:
                kw.update(self._calib_kw())
            if session is not None:
                s = PhotoSession.resume(self.cfg, self.quad, self.profile, scene, session, kind=kind, **kw)
                self.note(f"接續{what} {s.rel}（已有 {s.group_idx} 組）")
            else:
                s = PhotoSession.start(self.cfg, self.quad, self.profile, scene, kind=kind, **kw)
                self.note(f"開始{what} {s.rel}（設定檔 {self.profile}）")
            self.photo = s
            if kind == CALIB_DIR:
                self.calib = self._calib_reset(self.calib["baseline_mm"])
            return s.info()
        finally:
            self.end()

    def _require(self, kind: str) -> PhotoSession:
        p = self.photo
        if p is None or p.kind != kind:
            other = f"（目前開著的是{KIND_TEXT[p.kind]} session）" if p is not None else ""
            raise CaptureError(f"沒有開著的{KIND_TEXT[kind]} session{other}")
        return p

    def _capture(self, kind: str) -> dict[str, Any]:
        p = self._require(kind)
        self.begin("拍照" if kind == PHOTO_DIR else "標定拍攝")
        try:
            r = p.capture()
        finally:
            self.end()
        if r["reasons"]:
            self.note(f"{r['group']}：{'；'.join(r['reasons'])}" + ("（標記待重拍）" if r["retake"] else ""))
        if r["stopped"]:
            self.note(f"停止拍攝：{r['stopped']}。請結束 session、檢查供電後再開新的")
        return r

    def _close_session(self, kind: str) -> dict[str, Any]:
        p = self._require(kind)
        self.begin(f"結束{KIND_TEXT[kind]}")
        try:
            summary = p.end()
            self.photo = None
        finally:
            self.end()
        self.note(f"結束{KIND_TEXT[kind]} {p.rel}：共 {p.group_idx} 組（本次正常 {p.n_ok}、待重拍 {p.n_retake}）")
        return {"summary": summary, "path": p.rel}

    def photo_start(self, scene: str, session: str | None = None) -> dict[str, Any]:
        return self._open_session(PHOTO_DIR, scene, session)

    def photo_capture(self) -> dict[str, Any]:
        return self._capture(PHOTO_DIR)

    def photo_end(self) -> dict[str, Any]:
        return self._close_session(PHOTO_DIR)

    # ---------------------------------------------------------------- 標定（P2）
    @staticmethod
    def _calib_reset(baseline_mm: Any) -> dict[str, Any]:
        return {"running": False, "done": 0, "total": 1, "text": "", "error": None, "version": 0, "saved": False,
                "summary": None, "session_dir": None, "profile": None, "baseline_mm": baseline_mm, "backup": None}

    def calib_paths(self) -> dict[str, Path]:
        return calib.config_files(self.config_path, self.cfg)

    def _calib_kw(self) -> dict[str, Any]:
        """標定 session 的角點計數器（board.yaml）與角點下限（calib.yaml）。"""
        f = self.calib_paths()
        try:
            counter = calib.BoardCounter(load_yaml(f["board"]))
            params = calib.merged_params(load_yaml(f["calib"]) if f["calib"].is_file() else None)
        except Exception as e:   # board.yaml 缺檔、缺欄位或字典名稱錯誤（cv2.error）都在這裡
            raise CaptureError(f"無法建立 ChArUco 偵測器（{f['board'].name}）：{type(e).__name__}: {e}") from e
        return {"counter": counter, "min_corners": int(params["intrinsic"]["min_corners"])}

    def calib_start(self, session: str | None = None) -> dict[str, Any]:
        """開始標定 session（目前的設定檔）；session 不是 None 時接續。"""
        return self._open_session(CALIB_DIR, self.profile or "", session)

    def calib_resume(self, folder: str, session: str) -> dict[str, Any]:
        if folder != self.profile:
            raise CaptureError(f"這個標定 session 屬於設定檔 {folder}，目前是 {self.profile}；請先套用該設定檔")
        return self.calib_start(session)

    def calib_capture(self) -> dict[str, Any]:
        return self._capture(CALIB_DIR)

    def calib_end(self) -> dict[str, Any]:
        return self._close_session(CALIB_DIR)

    def calib_run(self, baseline_mm: Any) -> dict[str, Any]:
        """背景執行標定（偵測 → 內參 → 外參 → 門檻）；計算中不能拍攝。baseline_mm：{另一顆: mm}（3 個實測間距）。"""
        p = self._require(CALIB_DIR)
        if baseline_mm is not None and not isinstance(baseline_mm, dict):
            raise ValueError("實測間距要是 {1: mm, 2: mm, 3: mm}（cam0 到 cam1、cam2、cam3）")
        baseline = parse_baselines(baseline_mm)
        self.begin("標定計算")
        self.calib.update(running=True, done=0, total=1, text="開始", error=None, saved=False, backup=None,
                          baseline_mm=baseline)
        threading.Thread(target=self._calib_worker, args=(p,), name="calib", daemon=True).start()
        return {"running": True, "baseline_mm": baseline}

    def _calib_worker(self, p: PhotoSession) -> None:
        def progress(done: int, total: int, text: str) -> None:
            self.calib.update(done=done, total=total, text=text)

        try:
            f = self.calib_paths()
            params = load_yaml(f["calib"]) if f["calib"].is_file() else None
            summary = calib.run_calibration(p.session_dir, load_yaml(f["board"]), list(QUAD_RX), params,
                                            self.calib["baseline_mm"], None, progress)
            self.calib.update(summary=summary, session_dir=p.session_dir, profile=p.profile)
            res = "通過" if summary["passed"] else "未通過：" + "；".join(summary["problems"])
            intr = "，".join(f"cam{c} RMS {v.get('rms_px')} px" for c, v in summary["intrinsic"].items())
            ext = "，".join(f"cam0–cam{b} RMS {(e or {}).get('rms_px')} px、基線 {(e or {}).get('baseline_mm')} mm"
                            for b, e in (summary.get("extrinsic") or {}).items())
            self.note(f"標定 {p.rel} {summary['run']}：{intr}；外參 {ext} → {res}")
        except Exception as e:  # 背景執行緒：錯誤顯示在網頁上
            log.exception("標定失敗")
            self.calib["error"] = f"{type(e).__name__}: {e}"
            self.note(f"標定失敗：{e}")
        finally:
            self.calib["version"] += 1
            self.calib["running"] = False
            self.end()

    def calib_exclude(self, group: str, exclude: bool) -> dict[str, Any]:
        """排除 / 取消排除一組（只記錄在 calib/exclude.json，不刪照片），之後自動重算。"""
        p = self._require(CALIB_DIR)
        if not GROUP_RE.match(group or "") or not (p.session_dir / group).is_dir():
            raise FileNotFoundError(f"沒有 {group}")
        self.begin("排除標定組")
        try:
            ex = calib.load_excluded(p.session_dir)
            (ex.add if exclude else ex.discard)(group)
            calib.save_excluded(p.session_dir, ex)
        finally:
            self.end()
        self.note(f"{'排除' if exclude else '取消排除'} {group}（原始影像保留），重新計算")
        self.calib_run(self.calib["baseline_mm"])
        return {"excluded": sorted(ex), "running": True}

    def calib_restart(self, confirm: str) -> dict[str, Any]:
        """重新標定：刪除目前標定 session 的照片與所有計算結果，再開新的 session（rig.yaml 不受影響）。"""
        p = self._require(CALIB_DIR)
        if confirm != p.session:
            raise ValueError("確認文字與 session 名稱不同，沒有刪除")
        self.begin("重新標定")
        try:
            kw = self._calib_kw()
            p.discard()
            self.photo = None
            files.delete_session(self.data_root, p.folder, p.session, confirm, None, kind=CALIB_DIR)
            self.calib = self._calib_reset(self.calib["baseline_mm"])
            self.note(f"重新標定：已刪除 {p.rel}")
            s = PhotoSession.start(self.cfg, self.quad, self.profile, "", kind=CALIB_DIR,
                                   rotation=dict(self.rotation), **kw)
            self.photo = s
        finally:
            self.end()
        self.note(f"開始標定 {s.rel}（設定檔 {self.profile}）")
        return {"deleted": p.rel, **s.info()}

    def calib_save(self) -> dict[str, Any]:
        """把最近一次通過的標定寫入 config/rig.yaml 的 profiles.<設定檔>（先備份舊檔到 config/rig_history/）。"""
        s = self.calib["summary"]
        if not s:
            raise CaptureError("沒有標定結果，請先執行標定")
        if not s["passed"]:
            raise CaptureError("標定未通過門檻，不寫入 rig.yaml（請排除誤差大的組或補拍後重算）")
        self.begin("寫入 rig.yaml")
        try:
            f = self.calib_paths()
            prof = calib.rig_profile_from_summary(s, self.calib["session_dir"])
            backup = calib.write_rig_yaml(f["rig"], self.calib["profile"], prof, backup_dir=f["history"])
        finally:
            self.end()
        self.calib.update(saved=True, backup=str(backup) if backup else None)
        self.calib["version"] += 1
        self._rig_cache = None
        self.note(f"已寫入 {f['rig'].name} profiles.{self.calib['profile']}（{s['run']}）"
                  + (f"，舊檔備份 {backup.name}" if backup else ""))
        return {"rig_yaml": str(f["rig"]), "backup": self.calib["backup"], "profile": self.calib["profile"]}

    def calib_status(self) -> dict[str, Any]:
        p = self.photo if self.photo is not None and self.photo.kind == CALIB_DIR else None
        s = self.calib["summary"]
        keys = ("running", "done", "total", "text", "error", "version", "saved", "baseline_mm", "backup")
        return {**{k: self.calib[k] for k in keys}, "session": p.info() if p is not None else None,
                "result": None if not s else {"run": s["run"], "session": s["session"], "passed": s["passed"],
                                              "problems": s["problems"], "warnings": s["warnings"]}}

    def calib_image(self, kind: str, cam: int, group: str = "") -> tuple[bytes, str]:
        """角點分布圖（最近一次計算的 coverage_cam<i>.png）或畫出偵測角點的照片（JPEG）。

        照片（P5c）：從該組的 quad.jpg 切出 cam<i> 那一格、畫上偵測快取中的角點，再依 session 的顯示旋轉轉正。
        """
        if int(cam) not in QUAD_RX:
            raise ValueError(f"cam 只能是 {list(QUAD_RX)}")
        d = self.calib["session_dir"]
        if d is None and self.photo is not None and self.photo.kind == CALIB_DIR:
            d = self.photo.session_dir
        if d is None:
            raise FileNotFoundError("沒有標定 session")
        if kind == "coverage":
            s = self.calib["summary"]
            if not s:
                raise FileNotFoundError("沒有標定結果")
            p = Path(d) / "calib" / s["run"] / f"coverage_cam{int(cam)}.png"
            if not p.is_file():
                raise FileNotFoundError(f"沒有 {p.name}")
            return p.read_bytes(), "image/png"
        if kind != "group":
            raise ValueError("kind 只能是 coverage 或 group")
        if not GROUP_RE.match(group or ""):
            raise ValueError(f"組名不合規則：{group!r}")
        layout = calib.session_layout(Path(d))
        if layout is None or int(cam) not in layout["rects"]:
            raise FileNotFoundError("不是 B0397 的標定 session（session.json 沒有 format_version 2 或這一格）")
        p = Path(d) / group / QUAD_FILE
        if not p.is_file():
            raise FileNotFoundError(f"沒有 {group}/{QUAD_FILE}")
        det: dict[str, Any] = {}
        try:   # 偵測快取有這一格就畫出角點（同原版 S5 group_image）
            cache = (Path(d) / "calib" / "detections_cache.json").read_text(encoding="utf-8")
            det = json.loads(cache)["images"].get(f"{group}/{QUAD_FILE}#cam{int(cam)}", {})
        except (OSError, ValueError, KeyError):
            det = {}
        img = calib.draw_tile_detection(p, layout["rects"][int(cam)], det,
                                        layout["display_rotation"].get(int(cam), 0))
        if img is None:
            raise ValueError(f"{p.name} 無法解碼")
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            raise ValueError("影像壓縮失敗")
        return buf.tobytes(), "image/jpeg"

    def rig_state(self) -> dict[str, Any]:
        """目前設定檔的標定狀態（rig.yaml 改變或換設定檔時才重新讀檔；tiles 只在 pi.yaml 讀入時決定）。"""
        path = self.calib_paths()["rig"]
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            mtime = None
        key = (mtime, self.profile)
        if self._rig_cache is None or self._rig_cache[0] != key:
            q = self.cfg["quadcam"]
            self._rig_cache = (key, calib.rig_state(path, self.profile, q["tiles"], tile_size(q["sensor"])))
        return self._rig_cache[1]

    # ---------------------------------------------------------------- 檔案（P1）
    @property
    def data_root(self) -> str:
        return str(self.cfg["storage"]["root"])

    def delete_session(self, scene: str, session: str, confirm: str, kind: str = PHOTO_DIR) -> str:
        self.begin("刪除檔案", during_record=True)
        try:
            files.delete_session(self.data_root, scene, session, confirm, self.open_key, kind=kind)
        finally:
            self.end()
        self.note(f"已刪除 {kind}/{scene}/{session}")
        return f"{kind}/{scene}/{session}"

    def delete_segment(self, scene: str, session: str, seg: str, confirm: str) -> str:
        self.begin("刪除片段", during_record=True)
        try:
            files.delete_segment(self.data_root, scene, session, seg, confirm, self.open_key)
        finally:
            self.end()
        rel = f"{VIDEO_DIR}/{scene}/{session}/{seg}"
        self.note(f"已刪除 {rel}")
        return rel

    # ---------------------------------------------------------------- 錄影（P3；P5d 起 B0397）
    def record_check(self) -> list[str]:
        """開始錄影前的提醒（PLAN.md 第 11.3 節）：白平衡沒有鎖定、目前畫面的亮度不在自動調整的範圍。只提醒，不阻止。"""
        out = []
        if self.quad.wanted.get("AwbEnable") is not False:
            out.append("白平衡是自動，錄影中顏色會變；請按「自動調整」，或在白平衡按「固定目前的值」")
        t = self.cfg["tuning"]
        lo, hi = float(t["brightness_min"]), float(t["brightness_max"])
        b, _ = combine_tiles(self.quad_stats())
        if b is not None and not lo <= b <= hi:
            hint = "太暗，請加燈或提高增益" if b < lo else "太亮，請調暗照明或降低增益"
            out.append(f"目前畫面的亮度 {b:.0f}（建議 {lo:g}–{hi:g}）：{hint}")
        return out

    def _rig_yaml(self) -> bytes | None:
        """config/rig.yaml 的內容（錄影時原樣存進 session）；沒有或讀不到時 None。"""
        try:
            return self.calib_paths()["rig"].read_bytes()
        except OSError:
            return None

    def record_start(self, scene: str) -> dict[str, Any]:
        self.begin("開始錄影")
        try:
            if self.photo is not None:
                p = self.photo
                raise BusyError(f"{KIND_TEXT[p.kind]} session {p.rel} 開著，請先結束才能錄影")
            rig = self.rig_state()
            rig_yaml = self._rig_yaml()
            reminders = self.record_check()          # 要在開始錄影之前：錄影中不計算亮度
            rec = Recorder.start(self.cfg, self.quad, self.profile, scene, rotation=dict(self.rotation),
                                 rig_text=rig["text"], rig_yaml=rig_yaml, note=self.note, **self.recorder_kw)
            self.recorder = rec
        finally:
            self.end()
        self.note(f"開始錄影 {rec.rel}（設定檔 {self.profile}，每段 {rec.seg_s:g} 秒，時鐘 {rec.clock}）")
        if rig["state"] != "ok":
            self.note(f"注意：目前設定檔的標定 {rig['text']}（照樣錄影）")
        if rig_yaml is None:
            reminders.append("讀不到 config/rig.yaml，這次錄影沒有附上標定")
        for w in reminders:
            rec.warnings.append(f"{time.strftime('%H:%M:%S')} {w}")
            self.note(f"注意：{w}（照樣錄影）")
        if rec.clock == CLOCK_MONO:
            rec.warnings.append(f"{time.strftime('%H:%M:%S')} 感光元件時間不可用（{rec.clock_check['reason']}），"
                                "改用收到影格的時間")
            self.note(f"錄影：感光元件時間不可用（{rec.clock_check['reason']}），改用收到影格的時間")
        return rec.status()

    def record_stop(self) -> dict[str, Any]:
        r = self.recorder
        if r is None or not r.active:
            raise CaptureError("目前沒有在錄影")
        summary = r.stop(STOPPED, "按下停止")
        return {"summary": summary, "path": r.rel}

    def preview_fps(self) -> float:
        """串流的 fps：錄影中降到 record.preview_fps（PLAN.md 第 2.1 節）。"""
        return float(self.cfg["record"]["preview_fps"] if self.recording else self.cfg["web"]["preview_fps"])

    # ---------------------------------------------------------------- 預覽與狀態
    def render_preview(self) -> bytes | None:
        """B0397 的 4 格預覽；同一張影格、同樣的旋轉時用上次的結果（串流比影格快時不重複解碼）。"""
        web = self.cfg["web"]
        reduce = int(web["preview_reduce"])
        f = self.quad.latest()
        stats = self.quad_stats()
        key = (f.t_mono if f is not None else None, tuple(sorted(self.rotation.items())),
               None if stats is None else tuple(sorted((k, v["sharpness"]) for k, v in stats.items())))
        if self._preview is not None and self._preview[0] == key:
            return self._preview[1]
        img = decode_reduced(f.data, reduce) if f is not None else None
        labels = {}
        for rx in QUAD_RX:
            s = (stats or {}).get(rx)
            sharp = f" sharp {s['sharpness']:.0f} (max {self.peaks.get(rx, 0):.0f})" if s else ""
            labels[rx] = f"RX{rx} rot {self.rotation[rx]}{sharp}"
        tw, th = (int(v) // 2 // reduce for v in self.cfg["quadcam"]["sensor"])
        jpg = compose_quad(img, self.cfg["quadcam"]["tiles"], self.rotation, labels, (tw, th),
                           int(web["preview_jpeg_quality"]))
        self._preview = (key, jpg)
        return jpg

    def quad_stats(self) -> dict[int, dict[str, float]] | None:
        """最新影格 4 格的亮度、過曝、清晰度（最多每 1 秒算一次）；更新清晰度最高值。錄影中不計算（P5d 決定 3）。"""
        if self.recording:
            return None
        f = self.quad.latest()
        if f is None:
            return None
        with self._stats_lock:       # 串流與狀態的執行緒都會呼叫
            now = time.monotonic()
            t, t_frame, st = self._quad_stats
            if st is not None and (now - t < QUAD_STATS_INTERVAL_S or t_frame == f.t_mono):
                return st
            st = tile_metrics([f], self.cfg["quadcam"]["tiles"])
            self._quad_stats = (now, f.t_mono, st)
            for rx, s in (st or {}).items():
                self.peaks[rx] = max(self.peaks.get(rx, 0.0), s["sharpness"])
            return st

    def quad_status(self) -> dict[str, Any]:
        st = self.quad_stats()
        with self._stats_lock:
            peaks = dict(self.peaks)
        return {**self.quad.info(), "wanted": self.quad.wanted, "readback": self.quad.readback(),
                "rotation": {str(k): v for k, v in self.rotation.items()},
                "tiles": {str(k): v for k, v in (st or {}).items()},
                "peaks": {str(k): round(v, 1) for k, v in peaks.items()},
                "stats_paused": self.recording,
                "ranges": {k: list(self.quad.control_range(k)) for k in ("ExposureTime", "AnalogueGain")}}

    def status(self) -> dict[str, Any]:
        return {
            "version": __version__, "time": time.strftime("%H:%M:%S"), "profile": self.profile,
            "profiles": list(self.cfg["profiles"]), "busy": self.busy, "recording": self.recording,
            "system": system_status(self.meter),
            "storage": check_storage(self.cfg["storage"]).to_dict(),
            "stream": {"tab": self.hub.tab, "open": self.hub.open_count},
            "quad": self.quad_status(), "tune": self.tune, "messages": list(self.messages),
            "photo": self.photo.info() if self.photo is not None and self.photo.kind == PHOTO_DIR else None,
            "calib": self.calib_status(), "rig": self.rig_state(),
            "record": self.recorder.status() if self.recorder is not None else None,
            "record_check": [] if self.recording else self.record_check(),
        }


# ---------------------------------------------------------------- Flask
def create_app(rig: Rig) -> Any:
    from flask import Flask, Response, jsonify, request, send_file

    app = Flask(__name__)

    def no_store(resp: Any) -> Any:
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def error(msg: str, code: int = 400) -> Any:
        return no_store(jsonify({"ok": False, "error": msg})), code

    @app.get("/")
    def index() -> Any:
        return no_store(Response(PAGE_FILE.read_text(encoding="utf-8"), mimetype="text/html"))

    @app.get("/stream")
    def stream() -> Any:
        tab = (request.args.get("tab") or "")[:64]
        sid = rig.hub.claim(tab)
        gen = rig.hub.frames(sid, rig.render_preview, rig.preview_fps, lambda: rig.stopping)
        return no_store(Response(gen, mimetype=MIMETYPE))

    @app.get("/api/status")
    def status() -> Any:
        return no_store(jsonify(rig.status()))

    def camera_op(fn: Callable[[], dict[str, Any]]) -> Any:
        """相機設定的 API：忙碌 409、輸入錯誤或設定失敗 400。"""
        try:
            out = fn()
        except BusyError as e:
            return error(str(e), 409)
        except (KeyError, TypeError, ValueError, RuntimeError, ConfigError, OSError) as e:
            return error(f"{type(e).__name__}: {e}")
        return no_store(jsonify({**out, "ok": True}))

    @app.post("/api/quad/control")
    def quad_control() -> Any:
        b = request.get_json(silent=True) or {}
        return camera_op(lambda: rig.set_quad_control(str(b["name"]), b["value"]))

    @app.post("/api/quad/awb")
    def quad_awb() -> Any:
        b = request.get_json(silent=True) or {}
        return camera_op(lambda: rig.set_awb(str(b.get("mode", ""))))

    @app.post("/api/quad/rotation")
    def quad_rotation() -> Any:
        b = request.get_json(silent=True) or {}
        return camera_op(lambda: {"rotation": {str(k): v for k, v in
                                               rig.set_rotation(int(b["rx"]), int(b["deg"])).items()}})

    @app.post("/api/quad/peaks/reset")
    def quad_peaks_reset() -> Any:
        rig.reset_peaks()
        return no_store(jsonify({"ok": True}))

    @app.post("/api/profile")
    def profile() -> Any:
        body = request.get_json(silent=True) or {}
        name = body.get("profile")
        if name not in rig.cfg["profiles"]:
            return error(f"沒有設定檔 {name}（可用：{list(rig.cfg['profiles'])}）")
        return camera_op(lambda: {"result": rig.apply_profile(name)})

    @app.post("/api/tune")
    def tune() -> Any:
        try:
            rig.start_tune()
        except BusyError as e:
            return error(str(e), 409)
        return no_store(jsonify({"ok": True}))

    @app.post("/api/save")
    def save() -> Any:
        return camera_op(lambda: {"saved": {k: ({str(i): x for i, x in v.items()} if k == "display_rotation" else v)
                                            for k, v in rig.save_controls().items()}})

    # -------------------------------------------------------- 拍照與檔案（P1）
    def run(fn: Callable[[], dict[str, Any]]) -> Any:
        """執行並把錯誤轉成 JSON：忙碌 409、找不到 404、輸入或規則不符 400、其他檔案錯誤 500。"""
        try:
            out = fn()
        except BusyError as e:
            return error(str(e), 409)
        except FileNotFoundError as e:
            return error(str(e), 404)
        except (CaptureError, ValueError, KeyError, TypeError) as e:
            return error(str(e))
        except OSError as e:
            log.exception("檔案操作失敗")
            return error(f"{type(e).__name__}: {e}", 500)
        return no_store(jsonify({**out, "ok": True}))   # ok 放最後，不會被回傳內容的同名鍵蓋掉

    def body() -> dict[str, Any]:
        return request.get_json(silent=True) or {}

    @app.post("/api/photo/start")
    def photo_start() -> Any:
        return run(lambda: rig.photo_start(str(body().get("scene", ""))))

    @app.post("/api/photo/resume")
    def photo_resume() -> Any:
        b = body()
        return run(lambda: rig.photo_start(str(b.get("scene", "")), str(b.get("session", ""))))

    @app.post("/api/photo/capture")
    def photo_capture() -> Any:
        return run(rig.photo_capture)

    @app.post("/api/photo/end")
    def photo_end() -> Any:
        return run(rig.photo_end)

    def host() -> str:
        """瀏覽器連線用的 Pi 位址（rsync / scp 指令用）。"""
        return request.host.rsplit(":", 1)[0] if request.host.count(":") == 1 else request.host

    @app.get("/api/files")
    def files_list() -> Any:
        return run(lambda: {"root": rig.data_root, "sessions": files.list_sessions(rig.data_root, rig.open_key)})

    @app.get("/api/files/session")
    def files_session() -> Any:
        scene, session = request.args.get("scene", ""), request.args.get("session", "")
        kind = request.args.get("kind", PHOTO_DIR)

        def detail() -> dict[str, Any]:
            d = files.session_detail(rig.data_root, scene, session, kind)
            d["rsync"] = files.rsync_command(getpass.getuser(), host(), rig.data_root, scene, session, kind)
            d["open"] = rig.open_key == (kind, scene, session)
            return d
        return run(detail)

    @app.post("/api/files/notes")
    def files_notes() -> Any:
        b = body()
        return run(lambda: {"bytes": files.write_notes(rig.data_root, str(b.get("scene", "")),
                                                       str(b.get("session", "")), str(b.get("text", "")),
                                                       str(b.get("kind", PHOTO_DIR)))})

    @app.post("/api/files/delete")
    def files_delete() -> Any:
        b = body()
        return run(lambda: {"deleted": rig.delete_session(str(b.get("scene", "")), str(b.get("session", "")),
                                                          str(b.get("confirm", "")), str(b.get("kind", PHOTO_DIR)))})

    @app.post("/api/files/delete_segment")
    def files_delete_segment() -> Any:
        b = body()
        return run(lambda: {"deleted": rig.delete_segment(str(b.get("scene", "")), str(b.get("session", "")),
                                                          str(b.get("seg", "")), str(b.get("confirm", "")))})

    # -------------------------------------------------------- 錄影（P3）
    @app.post("/api/record/start")
    def record_start() -> Any:
        return run(lambda: rig.record_start(str(body().get("scene", ""))))

    @app.post("/api/record/stop")
    def record_stop() -> Any:
        return run(rig.record_stop)

    # -------------------------------------------------------- 標定（P2）
    @app.post("/api/calib/start")
    def calib_start() -> Any:
        return run(rig.calib_start)

    @app.post("/api/calib/resume")
    def calib_resume() -> Any:
        b = body()
        return run(lambda: rig.calib_resume(str(b.get("scene", "")), str(b.get("session", ""))))

    @app.post("/api/calib/capture")
    def calib_capture() -> Any:
        return run(rig.calib_capture)

    @app.post("/api/calib/end")
    def calib_end() -> Any:
        return run(rig.calib_end)

    @app.post("/api/calib/run")
    def calib_run() -> Any:
        b = body()
        return run(lambda: rig.calib_run(b.get("baseline_mm", rig.calib["baseline_mm"])))

    @app.post("/api/calib/exclude")
    def calib_exclude() -> Any:
        b = body()
        return run(lambda: rig.calib_exclude(str(b.get("group", "")), bool(b.get("exclude", True))))

    @app.post("/api/calib/restart")
    def calib_restart() -> Any:
        return run(lambda: rig.calib_restart(str(body().get("confirm", ""))))

    @app.post("/api/calib/save")
    def calib_save() -> Any:
        return run(rig.calib_save)

    @app.get("/api/calib/summary")
    def calib_summary() -> Any:
        def make() -> dict[str, Any]:
            user, cfg_dir = getpass.getuser(), rig.calib_paths()["rig"].parent
            # 把 Pi 上寫入的設定檔拿回伺服器的倉庫（PLAN.md 第 7.7 節第 3 項；在伺服器執行）
            scp = [f"scp {user}@{host()}:{(cfg_dir / name).as_posix()} <伺服器上的 1159999_期末專題_pi/config>/"
                   for name in ("rig.yaml", rig.config_path.name)]
            return {"summary": rig.calib["summary"], "status": rig.calib_status(), "scp": scp}
        return run(make)

    def file_or_error(fn: Callable[[], Any]) -> Any:
        try:
            return no_store(fn())
        except FileNotFoundError as e:
            return error(str(e), 404)
        except (ValueError, CaptureError) as e:
            return error(str(e))

    @app.get("/calib/image")
    def calib_image() -> Any:
        def make() -> Any:
            data, mime = rig.calib_image(request.args.get("kind", ""), int(request.args.get("cam", "0")),
                                         request.args.get("group", ""))
            return Response(data, mimetype=mime)
        return file_or_error(make)

    @app.get("/files/thumb")
    def files_thumb() -> Any:
        def make() -> Any:
            path = files.resolve_file(rig.data_root, request.args.get("path", ""))
            scale = int(request.args.get("scale", "8"))
            return Response(files.thumbnail(path, scale), mimetype="image/jpeg")
        return file_or_error(make)

    @app.get("/files/frame")
    def files_frame() -> Any:
        """錄影片段第一張 / 最後一張影格的縮圖（kind 只能是 video）。"""
        def make() -> Any:
            a = request.args
            if a.get("kind", VIDEO_DIR) != VIDEO_DIR:
                raise ValueError("只有錄影有片段影格")
            data = files.video_frame_thumb(rig.data_root, a.get("scene", ""), a.get("session", ""), a.get("seg", ""),
                                           int(a.get("cam", "0")), a.get("which", "first"), int(a.get("scale", "8")))
            return Response(data, mimetype="image/jpeg")
        return file_or_error(make)

    @app.get("/files/download")
    def files_download() -> Any:
        def make() -> Any:
            path = files.resolve_file(rig.data_root, request.args.get("path", ""))
            # [引用] Flask send_file：以附件方式送出原檔（不改內容）
            return send_file(path, as_attachment=True, download_name=path.name)
        return file_or_error(make)

    return app


# ---------------------------------------------------------------- 啟動
def install_signals() -> None:
    """SIGTERM 等同 Ctrl+C（main 的 finally 會停止錄影、關閉相機）；忽略 SIGHUP：SSH 斷線時程式與錄影繼續。"""
    def on_term(*_: Any) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m pi_rig", description="拍攝端網頁（B0397）：串流、相機設定、自動調整")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="pi.yaml 路徑（預設 config/pi.yaml）")
    ap.add_argument("--profile", help="啟動時套用的設定檔（預設 pi.yaml 的 default_profile）")
    ap.add_argument("--host", help="綁定位址（預設 pi.yaml 的 web.host）")
    ap.add_argument("--port", type=int, help="網頁埠（預設 pi.yaml 的 web.port）")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    if importlib.util.find_spec("flask") is None:
        print("找不到 Flask：Pi 上用系統 Python（conda deactivate），並安裝 sudo apt install python3-flask")
        return 1
    try:
        cfg = load_config(args.config)
    except (OSError, ConfigError) as e:
        print(f"!! 設定檔錯誤：{e}")
        return 1
    profile = args.profile or cfg.get("default_profile")
    if profile is not None and profile not in cfg["profiles"]:
        print(f"!! 沒有設定檔 {profile}（可用：{list(cfg['profiles'])}）")
        return 1
    st = check_storage(cfg["storage"])
    print(("OK " if st.ok else "!! ") + st.message + ("" if st.ok else "（串流與自動調整仍可使用）"))

    install_signals()
    rig: Rig | None = None
    quad: QuadCamera | None = None
    try:
        quad = QuadCamera(cfg)
        print("開啟 B0397（HAT 設成 4 合 1、沒有影格時重新啟動，最多 "
              f"{cfg['quadcam']['start_tries']} 次）…")
        quad.open()
        rig = Rig(cfg, args.config, quad, profile)
        q = quad.info()
        print(f"B0397 已開啟 {q['size'][0]}x{q['size'][1]}（每格 {q['tile'][0]}x{q['tile'][1]}）"
              f"{q['bit_depth']}-bit，啟動重試 {q['start_retries']} 次")
        if profile:
            rig.apply_profile(profile)
        else:
            quad.set_controls(quad_controls(cfg, None))
        web = cfg["web"]
        host, port = args.host or web["host"], int(args.port or web["port"])
        logging.getLogger("werkzeug").setLevel(logging.WARNING)   # 不印每個請求（串流與輪詢很頻繁）
        print(f"網頁：http://<Pi 的 IP>:{port}（查 IP：hostname -I），Ctrl+C 結束；"
              f"SSH 斷線時程式會繼續執行，結束用 kill {os.getpid()}")
        create_app(rig).run(host=host, port=port, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        pass
    except (FileNotFoundError, RuntimeError, OSError, ConfigError) as e:
        print(f"!! {e}")
        return 1
    finally:
        if rig is not None:
            rig.stop()
        elif quad is not None:
            quad.stop()
    return 0
