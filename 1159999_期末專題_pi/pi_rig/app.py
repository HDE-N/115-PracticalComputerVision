"""網頁與 API：`python -m pi_rig` 開啟相機並啟動 Flask（PLAN.md 第 5 節）。

- Rig：持有相機與設定；同一時間只做一件事（busy），例：自動調整中不能手動改控制項。
- 單一串流：/stream 每次連線向 StreamHub 拿新序號，新的接手、舊的結束（stream.py）。
- 狀態：/api/status 每秒被網頁讀一次；亮度等統計每台最多每 0.5 秒算一次，控制項讀回值在設定後快取。
- 拍照（P1）：拍照 session 開著時鎖定相機設定（自動調整、套用設定檔、手動調整都拒絕）；程式結束時自動結束 session。
- 檔案（P1）：照片與標定 session 的列表、內容、縮圖、下載、備註、刪除（files.py）。
- 標定（P2）：標定 session（同拍照，另數角點）→ 背景計算（calib.py）→ 排除後自動重算 → 通過才寫入 rig.yaml（先備份）；
  重新標定 = 刪除目前的標定 session 並開新的。同一時間只能開一個拍照或標定 session。
  狀態列顯示目前設定檔的標定狀態（對焦和 rig.yaml 標定時的值對照；只警告，不阻止拍照）。
- 錄影（P3）：recorder.py；錄影中不能拍照、標定、改相機設定、自動調整（begin() 拒絕），預覽降到 record.preview_fps；
  可以刪除其他 session 與片段，正在錄影的 session 不能刪。程式結束時先停止錄影。

程式來源：
  ① Flask（路由、Response 串流、send_file、test_client）；OpenCV imencode；
     Python 標準函式庫 argparse、getpass、logging、signal、threading
  ② 啟動順序（開相機 → 等第一張影格 → 等一下再套用控制項）、SIGTERM 轉成 KeyboardInterrupt、關閉 werkzeug 的請求記錄
     同原資料夾 S1/cam_web.py；標定的背景計算、排除、寫入 rig.yaml、角點圖的流程移植自原資料夾 S5/capture_rig.py
  ③ 自行撰寫：Rig、API、單一串流的分頁代號、重新標定、標定狀態、錄影的開始與停止
"""

from __future__ import annotations

import argparse
import collections
import getpass
import importlib.util
import json
import logging
import signal
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cv2

from pi_rig import __version__, calib, files
from pi_rig.cameras import decode_reduced, image_stats, open_cameras, stop_cameras
from pi_rig.config import (
    DEFAULT_CONFIG,
    PROJECT_DIR,
    ConfigError,
    load_config,
    load_yaml,
    wanted_controls,
    write_camera_controls,
)
from pi_rig.photo import CALIB_DIR, GROUP_RE, PHOTO_DIR, VIDEO_DIR, CaptureError, PhotoSession
from pi_rig.recorder import CLOCK_MONO, STOPPED, Recorder
from pi_rig.storage import check_storage, safe_path, write_json_fsync
from pi_rig.stream import MIMETYPE, StreamHub, compose_preview
from pi_rig.system import ProcessMeter, system_status
from pi_rig.tuning import TuneParams, Tuner

log = logging.getLogger("pi_rig")

PAGE_FILE = PROJECT_DIR / "web" / "index.html"
MANUAL_CONTROLS = {"focus_absolute": (0, 1023), "gain": (0, 255)}   # 網頁可手動調整的控制項與範圍
STATS_INTERVAL_S = 0.5
KIND_TEXT = {PHOTO_DIR: "拍照", CALIB_DIR: "標定"}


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


class Rig:
    """相機、設定與目前的工作狀態。cams 可傳入假相機（測試）。"""

    def __init__(self, cfg: dict[str, Any], config_path: Path, cams: list[Any], profile: str | None):
        self.cfg = cfg
        self.config_path = Path(config_path)
        self.cams = cams
        self.profile = profile
        self.hub = StreamHub()
        self.meter = ProcessMeter()
        self.stopping = False
        self._busy: str | None = None
        self._lock = threading.Lock()
        self._stats: dict[int, tuple[float, float, dict[str, float] | None]] = {}
        self._controls: dict[int, dict[str, int]] = {}
        self.messages: collections.deque[str] = collections.deque(maxlen=20)
        self.tune: dict[str, Any] = {"running": False, "done": 0, "total": 1, "text": "", "result": None,
                                     "error": None, "record": None, "saved": False}
        self.photo: PhotoSession | None = None     # 開著的拍照或標定 session（kind 區分；結束後設回 None）
        self.calib = self._calib_reset(cfg.get("rig_measured_baseline_mm"))
        self._rig_cache: tuple[Any, dict[str, Any]] | None = None
        self.recorder: Recorder | None = None       # 最近一次錄影（停止後保留，網頁顯示結果）
        self.recorder_kw: dict[str, Any] = {}       # 傳給 Recorder.start 的替換函式（測試用）

    # ---------------------------------------------------------------- 共用
    def note(self, text: str) -> None:
        log.info(text)
        self.messages.append(f"{time.strftime('%H:%M:%S')} {text}")

    def cam(self, cam_id: int) -> Any:
        return next((c for c in self.cams if c.cam_id == cam_id), None)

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

    def read_controls(self) -> None:
        """讀回各相機的對焦與 gain（快取，狀態列顯示）。"""
        for c in self.cams:
            self._controls[c.cam_id] = c.get_controls(list(MANUAL_CONTROLS))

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
        stop_cameras(self.cams)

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
    def apply_profile(self, name: str | None = None) -> dict[int, dict[str, Any]]:
        """套用 controls + 設定檔（+ 每台相機的值），讀回比對。"""
        name = name or self.profile
        self.begin("套用設定檔", changes_camera=True)
        try:
            out = {}
            for c in self.cams:
                wanted = wanted_controls(self.cfg, name, c.cam_id)
                errors = c.set_controls(wanted)
                time.sleep(0.2)
                rb = c.get_controls(list(wanted))
                mismatch = {k: {"wanted": int(v), "readback": rb.get(k)} for k, v in wanted.items()
                            if v is not None and rb.get(k) != int(v)}
                out[c.cam_id] = {"errors": errors, "mismatch": mismatch}
                for e in errors:
                    self.note(f"cam{c.cam_id} 控制項設定失敗：{e}")
                if mismatch:
                    self.note(f"cam{c.cam_id} 讀回值與設定不同：{mismatch}")
            self.profile = name
            self.read_controls()
            self.note(f"已套用設定檔 {name}")
            return out
        finally:
            self.end()

    def set_control(self, cam_id: int, name: str, value: int) -> dict[str, int]:
        if name not in MANUAL_CONTROLS:
            raise ValueError(f"只能手動調整 {list(MANUAL_CONTROLS)}")
        lo, hi = MANUAL_CONTROLS[name]
        if not lo <= int(value) <= hi:
            raise ValueError(f"{name} 範圍 {lo}–{hi}")
        c = self.cam(cam_id)
        if c is None:
            raise ValueError(f"沒有 cam{cam_id}")
        self.begin("手動調整", changes_camera=True)
        try:
            errors = c.set_controls({name: int(value)})
            if errors:
                raise RuntimeError("；".join(errors))
            rb = c.get_controls(list(MANUAL_CONTROLS))
            self._controls[cam_id] = rb
            return rb
        finally:
            self.end()

    def save_controls(self) -> dict[int, dict[str, int]]:
        """把各相機目前的對焦與 gain（讀回值）寫入 pi.yaml 的 profiles.<profile>.cameras。"""
        if not self.profile:
            raise ValueError("目前沒有套用設定檔，不知道要寫到哪個 profile")
        self.begin("儲存設定")
        try:
            per_cam = {}
            for c in self.cams:
                rb = c.get_controls(list(MANUAL_CONTROLS))
                missing = [k for k in MANUAL_CONTROLS if k not in rb]
                if missing:
                    raise RuntimeError(f"cam{c.cam_id} 讀不到 {missing}，不寫入")
                per_cam[c.cam_id] = {k: rb[k] for k in MANUAL_CONTROLS}
            write_camera_controls(self.config_path, self.profile, per_cam,
                                  note=f"pi_rig 儲存 {time.strftime('%Y-%m-%d %H:%M')}")
            self.cfg = load_config(self.config_path)
            self.tune["saved"] = True
            self.note(f"已寫入 {self.config_path.name} profiles.{self.profile}.cameras：{per_cam}")
            return per_cam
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
            result = Tuner(self.cams, P, progress=progress).run()
            self.tune["result"] = {str(k): v for k, v in result.items()}
            self.read_controls()
            n_warn = sum(len(r["warnings"]) for r in result.values())
            self.note("自動調整完成：" + "；".join(f"cam{i} 對焦 {r['focus']['best']}、gain {r['gain']['best']}"
                                              for i, r in result.items())
                      + (f"；{n_warn} 個警告" if n_warn else "；沒有警告"))
            self.tune["record"] = self._save_tune_record(result)
        except Exception as e:  # 背景執行緒：錯誤顯示在網頁上
            log.exception("自動調整失敗")
            self.tune["error"] = f"{type(e).__name__}: {e}"
            self.note(f"自動調整失敗：{e}")
        finally:
            self.tune["running"] = False
            self.end()

    def _save_tune_record(self, result: dict[int, dict[str, Any]]) -> str | None:
        st = check_storage(self.cfg["storage"], write_test=True)
        if not st.ok:
            self.note(f"掃描紀錄沒有存檔：{st.message}")
            return None
        d = safe_path(st.root, "tuning")
        d.mkdir(exist_ok=True)
        path = d / f"tune_{time.strftime('%Y%m%d_%H%M%S')}.json"
        write_json_fsync(path, {"created": time.strftime("%Y-%m-%dT%H:%M:%S"), "profile": self.profile,
                                "version": __version__, "tuning": self.cfg["tuning"],
                                "cameras": {str(k): v for k, v in result.items()}})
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
            kw = self._calib_kw() if kind == CALIB_DIR else {}
            if session is not None:
                s = PhotoSession.resume(self.cfg, self.cams, self.profile, scene, session, kind=kind, **kw)
                self.note(f"接續{what} {s.rel}（已有 {s.group_idx} 組）")
            else:
                s = PhotoSession.start(self.cfg, self.cams, self.profile, scene, kind=kind, **kw)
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
        """背景執行標定（偵測 → 內參 → 外參 → 門檻）；計算中不能拍攝。"""
        p = self._require(CALIB_DIR)
        baseline = parse_baseline(baseline_mm)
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
            summary = calib.run_calibration(p.session_dir, load_yaml(f["board"]),
                                            [int(c["id"]) for c in self.cfg["cameras"]], params,
                                            self.calib["baseline_mm"],
                                            {f"cam{k}": v for k, v in p.focus_wanted.items()}, progress)
            self.calib.update(summary=summary, session_dir=p.session_dir, profile=p.profile)
            res = "通過" if summary["passed"] else "未通過：" + "；".join(summary["problems"])
            intr = "，".join(f"cam{c} RMS {v.get('rms_px')} px" for c, v in summary["intrinsic"].items())
            ext = summary.get("extrinsic") or {}
            self.note(f"標定 {p.rel} {summary['run']}：{intr}，外參 RMS {ext.get('rms_px')} px，"
                      f"基線 {ext.get('baseline_mm')} mm → {res}")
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
            s = PhotoSession.start(self.cfg, self.cams, self.profile, "", kind=CALIB_DIR, **kw)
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
        """角點分布圖（最近一次計算的 coverage_cam<i>.png）或畫出偵測角點的照片（JPEG）。"""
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
        p = Path(d) / group / f"cam{int(cam)}.jpg"
        if not p.is_file():
            raise FileNotFoundError(f"沒有 {group}/cam{int(cam)}.jpg")
        det: dict[str, Any] = {}
        try:   # 偵測快取有這張就畫出角點（同原版 S5 group_image）
            cache = (Path(d) / "calib" / "detections_cache.json").read_text(encoding="utf-8")
            det = json.loads(cache)["images"].get(f"{group}/cam{int(cam)}.jpg", {})
        except (OSError, ValueError, KeyError):
            det = {}
        img = calib.draw_detection(p, det) if det.get("size") else decode_reduced(p.read_bytes(), 4)
        if img is None:
            raise ValueError(f"{p.name} 無法解碼")
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            raise ValueError("影像壓縮失敗")
        return buf.tobytes(), "image/jpeg"

    def rig_state(self) -> dict[str, Any]:
        """目前設定檔的標定狀態（rig.yaml 改變、設定檔或對焦改變時才重新讀檔）。"""
        path = self.calib_paths()["rig"]
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            mtime = None
        focus = ({int(c["id"]): wanted_controls(self.cfg, self.profile, int(c["id"])).get("focus_absolute")
                  for c in self.cfg["cameras"]} if self.profile else {})
        key = (mtime, self.profile, tuple(sorted(focus.items())))
        if self._rig_cache is None or self._rig_cache[0] != key:
            self._rig_cache = (key, calib.rig_state(path, self.profile, focus))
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

    # ---------------------------------------------------------------- 錄影（P3）
    def record_start(self, scene: str) -> dict[str, Any]:
        self.begin("開始錄影")
        try:
            if self.photo is not None:
                p = self.photo
                raise BusyError(f"{KIND_TEXT[p.kind]} session {p.rel} 開著，請先結束才能錄影")
            rec = Recorder.start(self.cfg, self.cams, self.profile, scene, rig_text=self.rig_state()["text"],
                                 note=self.note, **self.recorder_kw)
            self.recorder = rec
        finally:
            self.end()
        self.note(f"開始錄影 {rec.rel}（設定檔 {self.profile}，每段 {rec.seg_s:g} 秒，時鐘 {rec.clock}）")
        if rec.clock == CLOCK_MONO:
            why = "；".join(f"{k} {v['reason']}" for k, v in rec.clock_check.items() if v["reason"])
            self.note(f"V4L2 緩衝時間不可用（{why}），改用讀到影格的時間")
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
        web = self.cfg["web"]
        reduce = int(web["preview_reduce"])
        w = int(self.cfg["stream"]["width"]) // reduce
        h = int(self.cfg["stream"]["height"]) // reduce
        imgs, labels = [], []
        for c in self.cams:
            f = c.latest()
            imgs.append(decode_reduced(f.data, reduce) if f is not None else None)
            labels.append(f"cam{c.cam_id} {getattr(c, 'cam_name', '')} {c.fps():.1f} fps")
        return compose_preview(imgs, labels, (w, h), int(web["preview_jpeg_quality"]))

    def stats(self, c: Any) -> dict[str, float] | None:
        f = c.latest()
        if f is None:
            return None
        now = time.monotonic()
        hit = self._stats.get(c.cam_id)
        if hit and (now - hit[0] < STATS_INTERVAL_S or hit[1] == f.t_mono):
            return hit[2]
        img = decode_reduced(f.data, 2)
        st = image_stats(img) if img is not None else None
        self._stats[c.cam_id] = (now, f.t_mono, st)
        return st

    def status(self) -> dict[str, Any]:
        cams = []
        for c in self.cams:
            cams.append({**c.info(), "stats": self.stats(c), "controls": self._controls.get(c.cam_id, {})})
        return {
            "version": __version__, "time": time.strftime("%H:%M:%S"), "profile": self.profile,
            "profiles": list(self.cfg["profiles"]), "busy": self.busy, "recording": self.recording,
            "system": system_status(self.meter),
            "storage": check_storage(self.cfg["storage"]).to_dict(),
            "stream": {"tab": self.hub.tab, "open": self.hub.open_count},
            "cameras": cams, "tune": self.tune, "messages": list(self.messages),
            "photo": self.photo.info() if self.photo is not None and self.photo.kind == PHOTO_DIR else None,
            "calib": self.calib_status(), "rig": self.rig_state(),
            "record": self.recorder.status() if self.recorder is not None else None,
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

    @app.post("/api/control")
    def control() -> Any:
        body = request.get_json(silent=True) or {}
        try:
            rb = rig.set_control(int(body["cam"]), str(body["name"]), int(body["value"]))
        except BusyError as e:
            return error(str(e), 409)
        except (KeyError, TypeError, ValueError, RuntimeError) as e:
            return error(f"{type(e).__name__}: {e}")
        return no_store(jsonify({"ok": True, "readback": rb}))

    @app.post("/api/profile")
    def profile() -> Any:
        body = request.get_json(silent=True) or {}
        name = body.get("profile")
        if name not in rig.cfg["profiles"]:
            return error(f"沒有設定檔 {name}（可用：{list(rig.cfg['profiles'])}）")
        try:
            out = rig.apply_profile(name)
        except BusyError as e:
            return error(str(e), 409)
        return no_store(jsonify({"ok": True, "result": {str(k): v for k, v in out.items()}}))

    @app.post("/api/tune")
    def tune() -> Any:
        try:
            rig.start_tune()
        except BusyError as e:
            return error(str(e), 409)
        return no_store(jsonify({"ok": True}))

    @app.post("/api/save")
    def save() -> Any:
        try:
            per_cam = rig.save_controls()
        except BusyError as e:
            return error(str(e), 409)
        except (ValueError, RuntimeError, ConfigError, OSError) as e:
            return error(f"{type(e).__name__}: {e}")
        return no_store(jsonify({"ok": True, "saved": {str(k): v for k, v in per_cam.items()}}))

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
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pi_rig", description="拍攝端網頁：串流、自動調整相機參數")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="pi.yaml 路徑（預設 config/pi.yaml）")
    ap.add_argument("--profile", help="啟動時套用的對焦設定檔（預設 pi.yaml 的 default_profile）")
    ap.add_argument("--host", help="綁定位址（預設 pi.yaml 的 web.host）")
    ap.add_argument("--port", type=int, help="網頁埠（預設 pi.yaml 的 web.port）")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    if importlib.util.find_spec("flask") is None:
        print("找不到 Flask，請先在 rig 環境安裝：pip install -r requirements.txt")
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

    def _on_term(*_: Any) -> None:
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _on_term)

    rig: Rig | None = None
    try:
        cams = open_cameras(cfg)
        rig = Rig(cfg, args.config, cams, profile)
        for c in cams:
            timeout = float(cfg["camera"]["first_frame_timeout_s"])
            if not c.wait_first_frame(timeout):
                raise RuntimeError(f"cam{c.cam_id} {timeout:g} 秒內沒有影格（檢查 USB 連線）")
            print(f"cam{c.cam_id} 已開啟 {c.opened_size[0]}x{c.opened_size[1]}  {c.device}")
        time.sleep(float(cfg["camera"]["settle_before_controls_s"]))   # 開始串流之後再套用控制項
        if profile:
            rig.apply_profile(profile)
        else:
            rig.read_controls()
        web = cfg["web"]
        host, port = args.host or web["host"], int(args.port or web["port"])
        logging.getLogger("werkzeug").setLevel(logging.WARNING)   # 不印每個請求（串流與輪詢很頻繁）
        print(f"網頁：http://<Pi 的 IP>:{port}（查 IP：hostname -I），Ctrl+C 結束")
        create_app(rig).run(host=host, port=port, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        pass
    except (FileNotFoundError, RuntimeError, OSError, ConfigError) as e:
        print(f"!! {e}")
        return 1
    finally:
        if rig is not None:
            rig.stop()
    return 0
