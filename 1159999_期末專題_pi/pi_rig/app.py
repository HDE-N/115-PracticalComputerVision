"""網頁與 API：`python -m pi_rig` 開啟相機並啟動 Flask（PLAN.md 第 5 節）。

- Rig：持有相機與設定；同一時間只做一件事（busy），例：自動調整中不能手動改控制項。
- 單一串流：/stream 每次連線向 StreamHub 拿新序號，新的接手、舊的結束（stream.py）。
- 狀態：/api/status 每秒被網頁讀一次；亮度等統計每台最多每 0.5 秒算一次，控制項讀回值在設定後快取。
- 拍照（P1）：拍照 session 開著時鎖定相機設定（自動調整、套用設定檔、手動調整都拒絕）；程式結束時自動結束 session。
- 檔案（P1）：照片 session 的列表、內容、縮圖、下載、備註、刪除（files.py）。

程式來源：
  ① Flask（路由、Response 串流、send_file、test_client）；
     Python 標準函式庫 argparse、getpass、logging、signal、threading
  ② 啟動順序（開相機 → 等第一張影格 → 等一下再套用控制項）、SIGTERM 轉成 KeyboardInterrupt、關閉 werkzeug 的請求記錄
     同原資料夾 S1/cam_web.py
  ③ 自行撰寫：Rig、API、單一串流的分頁代號
"""

from __future__ import annotations

import argparse
import collections
import getpass
import importlib.util
import logging
import signal
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pi_rig import __version__, files
from pi_rig.cameras import decode_reduced, image_stats, open_cameras, stop_cameras
from pi_rig.config import (
    DEFAULT_CONFIG,
    PROJECT_DIR,
    ConfigError,
    load_config,
    wanted_controls,
    write_camera_controls,
)
from pi_rig.photo import CaptureError, PhotoSession
from pi_rig.storage import check_storage, safe_path, write_json_fsync
from pi_rig.stream import MIMETYPE, StreamHub, compose_preview
from pi_rig.system import ProcessMeter, system_status
from pi_rig.tuning import TuneParams, Tuner

log = logging.getLogger("pi_rig")

PAGE_FILE = PROJECT_DIR / "web" / "index.html"
MANUAL_CONTROLS = {"focus_absolute": (0, 1023), "gain": (0, 255)}   # 網頁可手動調整的控制項與範圍
STATS_INTERVAL_S = 0.5


class BusyError(RuntimeError):
    """目前正在做另一件事。"""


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
        self.photo: PhotoSession | None = None     # 開著的拍照 session（結束後設回 None）

    # ---------------------------------------------------------------- 共用
    def note(self, text: str) -> None:
        log.info(text)
        self.messages.append(f"{time.strftime('%H:%M:%S')} {text}")

    def cam(self, cam_id: int) -> Any:
        return next((c for c in self.cams if c.cam_id == cam_id), None)

    def begin(self, task: str, *, changes_camera: bool = False) -> None:
        """開始一件事；changes_camera=True 時拍照 session 開著就拒絕（同一個 session 的對焦必須一致）。"""
        with self._lock:
            if self._busy:
                raise BusyError(f"正在{self._busy}，請稍候")
            if changes_camera and self.photo is not None:
                raise BusyError(f"拍照 session {self.photo.info()['path']} 開著，請先結束才能{task}")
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

    def stop(self) -> None:
        self.stopping = True
        if self.photo is not None:
            try:
                self.photo.end("程式結束")
                log.info(f"拍照 session {self.photo.info()['path']} 已結束（程式結束）")
            except OSError:
                log.exception("結束拍照 session 失敗")
            self.photo = None
        stop_cameras(self.cams)

    @property
    def open_key(self) -> tuple[str, str] | None:
        p = self.photo
        return (p.scene, p.session) if p is not None else None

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

    # ---------------------------------------------------------------- 拍照（P1）
    def photo_start(self, scene: str, session: str | None = None) -> dict[str, Any]:
        """開始新的拍照 session；session 不是 None 時接續該 session（空字串會因名稱不合規則被拒絕）。"""
        self.begin("開始拍照")
        try:
            if self.photo is not None:
                raise BusyError(f"拍照 session {self.photo.info()['path']} 還開著，請先結束")
            if session is not None:
                self.photo = PhotoSession.resume(self.cfg, self.cams, self.profile, scene, session)
                self.note(f"接續拍照 {self.photo.info()['path']}（已有 {self.photo.group_idx} 組）")
            else:
                self.photo = PhotoSession.start(self.cfg, self.cams, self.profile, scene)
                self.note(f"開始拍照 {self.photo.info()['path']}（設定檔 {self.profile}）")
            return self.photo.info()
        finally:
            self.end()

    def photo_capture(self) -> dict[str, Any]:
        p = self.photo
        if p is None:
            raise CaptureError("沒有開著的拍照 session，請先開始拍照")
        self.begin("拍照")
        try:
            r = p.capture()
        finally:
            self.end()
        if r["reasons"]:
            self.note(f"{r['group']}：{'；'.join(r['reasons'])}（標記待重拍）")
        if r["stopped"]:
            self.note(f"停止拍攝：{r['stopped']}。請結束 session、檢查供電後再開新的")
        return r

    def photo_end(self) -> dict[str, Any]:
        p = self.photo
        if p is None:
            raise CaptureError("沒有開著的拍照 session")
        self.begin("結束拍照")
        try:
            summary = p.end()
            self.photo = None
        finally:
            self.end()
        self.note(f"結束拍照 {p.info()['path']}：共 {p.group_idx} 組（本次正常 {p.n_ok}、待重拍 {p.n_retake}）")
        return {"summary": summary, "path": p.info()["path"]}

    # ---------------------------------------------------------------- 檔案（P1）
    @property
    def data_root(self) -> str:
        return str(self.cfg["storage"]["root"])

    def delete_session(self, scene: str, session: str, confirm: str) -> str:
        self.begin("刪除檔案")
        try:
            files.delete_session(self.data_root, scene, session, confirm, self.open_key)
        finally:
            self.end()
        self.note(f"已刪除 photo/{scene}/{session}")
        return f"photo/{scene}/{session}"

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
            "profiles": list(self.cfg["profiles"]), "busy": self.busy,
            "system": system_status(self.meter),
            "storage": check_storage(self.cfg["storage"]).to_dict(),
            "stream": {"tab": self.hub.tab, "open": self.hub.open_count},
            "cameras": cams, "tune": self.tune, "messages": list(self.messages),
            "photo": self.photo.info() if self.photo is not None else None,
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
        gen = rig.hub.frames(sid, rig.render_preview, float(rig.cfg["web"]["preview_fps"]), lambda: rig.stopping)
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

    @app.get("/api/files")
    def files_list() -> Any:
        return run(lambda: {"root": rig.data_root, "sessions": files.list_sessions(rig.data_root, rig.open_key)})

    @app.get("/api/files/session")
    def files_session() -> Any:
        scene, session = request.args.get("scene", ""), request.args.get("session", "")

        def detail() -> dict[str, Any]:
            d = files.session_detail(rig.data_root, scene, session)
            host = request.host.rsplit(":", 1)[0] if request.host.count(":") == 1 else request.host
            d["rsync"] = files.rsync_command(getpass.getuser(), host, rig.data_root, scene, session)
            d["open"] = rig.open_key == (scene, session)
            return d
        return run(detail)

    @app.post("/api/files/notes")
    def files_notes() -> Any:
        b = body()
        return run(lambda: {"bytes": files.write_notes(rig.data_root, str(b.get("scene", "")),
                                                       str(b.get("session", "")), str(b.get("text", "")))})

    @app.post("/api/files/delete")
    def files_delete() -> Any:
        b = body()
        return run(lambda: {"deleted": rig.delete_session(str(b.get("scene", "")), str(b.get("session", "")),
                                                          str(b.get("confirm", "")))})

    def file_or_error(fn: Callable[[], Any]) -> Any:
        try:
            return no_store(fn())
        except FileNotFoundError as e:
            return error(str(e), 404)
        except ValueError as e:
            return error(str(e))

    @app.get("/files/thumb")
    def files_thumb() -> Any:
        def make() -> Any:
            path = files.resolve_file(rig.data_root, request.args.get("path", ""))
            scale = int(request.args.get("scale", "8"))
            return Response(files.thumbnail(path, scale), mimetype="image/jpeg")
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
