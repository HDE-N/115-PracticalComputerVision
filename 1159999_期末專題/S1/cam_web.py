"""S1 工具：以 Flask 在瀏覽器即時觀看 Pi 相機畫面，並可拍照、調整控制項（對焦、gain、白平衡…）。

用途：
  - 即時預覽 2 台（或指定的）相機，畫面上顯示亮度、過曝比例、中央清晰度、實際 fps
  - 拍照：全部相機同步拍一組（挑時間差最小的影格），或只拍單一台；保存相機輸出的 MJPEG 原始資料（不重新壓縮）
  - 連拍：每隔 S 秒拍一組，共 N 組
  - 以滑桿調整 V4L2 控制項並讀回（輔助 S1 找對焦值 / gain），可套用 config/pi.yaml 的對焦設定檔
  - 自動對焦並鎖定（軟體）：對比度掃描找出每台相機最清晰的 focus_absolute 並固定；確認後可寫入
    config/pi.yaml 的 profiles.<profile>.cameras.<id>（相機內建 AF 不可靠、也不回報鏡頭位置，因此不使用）
  - 下載目前畫面的全解析度原圖、瀏覽本次拍的照片

輸入：config/pi.yaml（相機 by-path、解析度、控制項、對焦設定檔、capture_root、web.port）
輸出：<capture_root>/_tests/cam_web_<時間>/
  snap_00001_cam0.jpg、snap_00001_cam1.jpg   相機原始 MJPEG
  snap_00001.json                            時間差、各台時間戳、控制項讀回、亮度 / 清晰度
  <capture_root>/_tests/autofocus_<時間>.json 自動對焦的掃描曲線與結果
注意：
  - 網頁上調整的控制項只套用到相機，不會寫回 config/pi.yaml（頁面下方會產生可貼回的設定片段）；
    唯一的例外是自動對焦結果，按「寫入 pi.yaml」並再按一次確認後才寫入（只改 profiles.<profile>.cameras）。
  - 相機同一時間只能被一支程式開啟：不要與 S5/capture_rig.py、S1/check_cameras.py 同時執行。
  - 需要 Flask：pip install flask（見 requirements_pi.txt）。

範例：
  python S1/cam_web.py                              # 依 config/pi.yaml 開啟全部相機，不改控制項
  python S1/cam_web.py --profile object             # 開始串流後套用 controls + object 對焦設定
  python S1/cam_web.py --cam 0 --size 1280x720      # 只開 cam0，改用 1280x720
  python S1/cam_web.py --port 8001
然後在筆電瀏覽器開 http://<Pi 的 IP>:8000 （查 IP：hostname -I），Ctrl+C 結束。
"""
from __future__ import annotations

import argparse
import copy
import json
import logging
import os
import re
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 專題資料夾
from common.pi_common import (CONFIG_DIR, apply_controls, check_storage, cv2, decode_reduced,  # noqa: E402
                              decode_throttled, fsync_dir, get_throttled, load_pi_config, now_iso,
                              open_cameras, pick_synchronized, read_mem_used_mb, read_temp_c, run_cmd,
                              sharpness, software_autofocus, stop_cameras, timestamp, v4l2_get, v4l2_set,
                              wanted_controls, write_bytes_fsync, write_json_fsync,
                              write_profile_camera_controls)

try:
    from flask import Flask, Response, abort, jsonify, request, send_file
except ImportError:
    Flask = None

HERE = Path(__file__).resolve().parent
PAGE_FILE = HERE / "cam_web.html"
SNAP_RE = re.compile(r"^snap_\d{5}(_cam\d+\.jpg|\.json)$")
CTRL_RE = re.compile(r"^\s*(\w+)\s+0x[0-9a-fA-F]+\s+\((\w+)\)\s*:\s*(.*)$")
# 讀回控制項時一併記錄的名稱（存進 snap_xxxxx.json 與頁面上的 pi.yaml 設定片段）
RECORD_CTRLS = ["focus_automatic_continuous", "focus_absolute", "auto_exposure", "exposure_time_absolute",
                "gain", "white_balance_automatic", "white_balance_temperature", "power_line_frequency",
                "sharpness", "backlight_compensation", "brightness", "contrast", "saturation", "gamma"]


def list_controls(device: str) -> list[dict]:
    """解析 v4l2-ctl --list-ctrls-menus，回傳 [{name, type, min, max, step, default, value, flags, menu}]。"""
    code, out = run_cmd(["v4l2-ctl", "-d", device, "--list-ctrls-menus"])
    ctrls: list[dict] = []
    if code != 0:
        return ctrls
    for line in out.splitlines():
        m = CTRL_RE.match(line)
        if m:
            name, ctype, rest = m.groups()
            c = {"name": name, "type": ctype, "menu": {}}
            for k, v in re.findall(r"(\w+)=(-?\d+)", rest):
                c[k] = int(v)
            fm = re.search(r"flags=([\w, -]+)", rest)
            c["flags"] = [f.strip() for f in fm.group(1).split(",")] if fm else []
            ctrls.append(c)
            continue
        mm = re.match(r"^\s+(\d+):\s*(.+)$", line)   # menu 選項，例如「2: 60 Hz」
        if mm and ctrls and ctrls[-1]["type"] in ("menu", "intmenu"):
            ctrls[-1]["menu"][mm.group(1)] = mm.group(2).strip()
    return ctrls


def image_stats(img) -> dict:
    """亮度（平均）、過曝比例（任一通道 >= 250）、中央清晰度；與 set_controls.py 掃描的算法相同（1/2 尺寸）。"""
    return {"brightness": round(float(img.mean()), 1),
            "saturated_pct": round(float((img.max(axis=2) >= 250).mean()) * 100, 2),
            "sharpness": round(sharpness(img), 1)}


class CamService:
    def __init__(self, cfg: dict, args):
        self.cfg = cfg
        self.args = args
        self.cap_cfg = cfg.get("capture") or {}
        self.cams = []
        self.specs = {}
        self.lock = threading.Lock()            # 拍照、存檔編號
        self.cache_lock = threading.Lock()      # 預覽 / 統計快取
        self.preview_cache: dict[tuple, tuple] = {}   # (cam, scale) -> (t_mono, jpeg)
        self.stats_cache: dict[int, tuple] = {}       # cam -> (計算時間, t_mono, dict)
        self.fps_state: dict[int, tuple] = {}         # cam -> (frames, 時間, fps)
        self.out_dir: Path | None = None
        self.snap_idx = 0
        self.stopping = False
        self.messages: list[str] = []
        self.config_path = Path(args.config) if args.config else CONFIG_DIR / "pi.yaml"
        self.af = {"running": False, "done": 0, "total": 1, "text": "", "result": None, "profile": None,
                   "error": None, "saved": False, "record": None}

    # ---------------------------------------------------------------- 啟動 / 結束
    def start(self) -> None:
        cam_ids = None if self.args.cam == "all" else [int(v) for v in self.args.cam.split(",")]
        self.cams = open_cameras(self.cfg, cam_ids)
        self.specs = {int(c["id"]): c for c in self.cfg["cameras"]}
        for cam in self.cams:
            if not cam.wait_first_frame():
                raise RuntimeError(f"cam{cam.cam_id} 5 秒內沒有影格（檢查 USB 連線）")
            print(f"cam{cam.cam_id} 已開啟 {cam.opened_size[0]}x{cam.opened_size[1]}  {cam.device}")
        if self.args.profile:
            time.sleep(0.5)   # 開始串流之後再套用控制項（部分相機開始串流時會重設參數）
            print(self.apply_profile(self.args.profile)["message"])

    def stop(self) -> None:
        self.stopping = True
        stop_cameras(self.cams)
        if self.out_dir:
            fsync_dir(self.out_dir)

    def note(self, text: str) -> None:
        msg = f"{time.strftime('%H:%M:%S')} {text}"
        print(msg)
        self.messages = (self.messages + [msg])[-10:]

    def cam(self, cam_id: int):
        return next((c for c in self.cams if c.cam_id == cam_id), None)

    # ---------------------------------------------------------------- 預覽與統計
    def preview(self, cam_id: int, scale: int) -> tuple[float, bytes | None]:
        """回傳最新影格的縮小 JPEG；同一張影格只解碼一次，多個瀏覽器共用。"""
        cam = self.cam(cam_id)
        f = cam.latest() if cam else None
        if f is None:
            return 0.0, None
        key = (cam_id, scale)
        with self.cache_lock:
            hit = self.preview_cache.get(key)
            if hit and hit[0] == f.t_mono:
                return hit
        img = decode_reduced(f.data, scale)
        if img is None:
            return 0.0, None
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if not ok:
            return 0.0, None
        res = (f.t_mono, buf.tobytes())
        with self.cache_lock:
            self.preview_cache[key] = res
        return res

    def stats(self, cam_id: int) -> dict | None:
        cam = self.cam(cam_id)
        f = cam.latest() if cam else None
        if f is None:
            return None
        now = time.monotonic()
        with self.cache_lock:
            hit = self.stats_cache.get(cam_id)
            if hit and (now - hit[0] < 0.5 or hit[1] == f.t_mono):
                return hit[2]
        img = decode_reduced(f.data, 2)
        st = image_stats(img) if img is not None else None
        with self.cache_lock:
            self.stats_cache[cam_id] = (now, f.t_mono, st)
        return st

    def fps(self, cam) -> float:
        now = time.monotonic()
        prev = self.fps_state.get(cam.cam_id)
        if prev is None:
            self.fps_state[cam.cam_id] = (cam.frames, now, 0.0)
            return 0.0
        frames0, t0, fps0 = prev
        if now - t0 >= 1.0:
            fps0 = (cam.frames - frames0) / (now - t0)
            self.fps_state[cam.cam_id] = (cam.frames, now, fps0)
        return round(fps0, 1)

    def status(self) -> dict:
        thr = get_throttled()
        cams = []
        for c in self.cams:
            f = c.latest()
            cams.append({"id": c.cam_id, "name": self.specs.get(c.cam_id, {}).get("name", ""),
                         "size": c.opened_size, "fps": self.fps(c), "frames": c.frames,
                         "invalid": c.invalid, "reconnects": c.reconnects,
                         "raw_mjpeg": f.raw if f else None,
                         "age_s": round(time.monotonic() - c.last_frame_mono, 2) if c.last_frame_mono else None,
                         "stats": self.stats(c.cam_id)})
        return {"time": now_iso(), "temp_c": read_temp_c(), "throttled": thr,
                "throttled_text": decode_throttled(thr), "mem_used_mb": read_mem_used_mb(),
                "profile": self.args.profile, "profiles": list((self.cfg.get("profiles") or {}).keys()),
                "out_dir": str(self.out_dir) if self.out_dir else None, "snaps": self.snap_idx,
                "focus_config": self.focus_config(self.args.profile),
                "af": {k: v for k, v in self.af.items() if k != "result"} | {
                    "result": {f"cam{cid}": {k: v for k, v in r.items()} for cid, r in (self.af["result"] or {}).items()}
                    if self.af["result"] else None},
                "messages": self.messages, "cams": cams}

    # ---------------------------------------------------------------- 控制項
    def controls(self, cam_id: int) -> list[dict]:
        cam = self.cam(cam_id)
        return list_controls(cam.device) if cam else []

    def set_control(self, cam_ids: list[int], name: str, value: int) -> dict:
        result = {}
        for cid in cam_ids:
            cam = self.cam(cid)
            if cam is None:
                result[f"cam{cid}"] = {"error": "相機未開啟"}
                continue
            valid = {c["name"] for c in list_controls(cam.device)}
            if name not in valid:
                result[f"cam{cid}"] = {"error": f"沒有控制項 {name}"}
                continue
            errors = v4l2_set(cam.device, {name: value})
            time.sleep(0.1)
            got = v4l2_get(cam.device, [name]).get(name)
            result[f"cam{cid}"] = {"wanted": value, "readback": got, "errors": errors}
        self.note(f"設定 {name}={value} → " + "，".join(
            f"{k} 讀回 {v.get('readback', v.get('error'))}" for k, v in result.items()))
        return result

    def reload_controls(self) -> None:
        """重新讀取 pi.yaml 的 controls / profiles（解析度等其他設定維持啟動時的值）。"""
        fresh = load_pi_config(self.config_path)
        self.cfg["controls"] = fresh.get("controls") or {}
        self.cfg["profiles"] = fresh.get("profiles") or {}

    def focus_config(self, profile: str | None) -> dict:
        """pi.yaml 中各相機目前設定的 focus_absolute。"""
        if not profile or profile not in (self.cfg.get("profiles") or {}):
            return {}
        return {f"cam{c.cam_id}": wanted_controls(self.cfg, profile, c.cam_id).get("focus_absolute") for c in self.cams}

    def apply_profile(self, profile: str) -> dict:
        self.reload_controls()
        res, bad = {}, []
        for cam in self.cams:
            r = apply_controls(cam.device, self.cfg, profile, cam.cam_id)
            res[f"cam{cam.cam_id}"] = r
            if r["mismatch"] or r["errors"]:
                bad.append(f"cam{cam.cam_id} {r['mismatch'] or r['errors']}")
        self.args.profile = profile
        focus = "、".join(f"{k} focus {v}" for k, v in self.focus_config(profile).items())
        msg = (f"已套用 config/pi.yaml 的 controls + {profile}（{focus}）："
               + ("全部讀回一致" if not bad else "未生效 " + "；".join(bad)))
        self.note(msg)
        return {"ok": not bad, "message": msg, "result": res}

    # ---------------------------------------------------------------- 拍照
    def _ensure_out_dir(self) -> Path:
        if self.out_dir is None:
            ok, msg, _ = check_storage(self.cfg, self.args.allow_non_ssd)
            if not ok:
                raise RuntimeError(msg)
            self.out_dir = Path(self.cfg["capture_root"]) / "_tests" / f"cam_web_{timestamp()}"
            self.out_dir.mkdir(parents=True, exist_ok=True)
            self.note(f"照片存放位置：{self.out_dir}")
        return self.out_dir

    def capture(self, cam_ids: list[int] | None = None) -> dict:
        if self.af["running"]:
            return {"ok": False, "error": "自動對焦進行中，請稍候"}
        with self.lock:
            cams = [c for c in self.cams if cam_ids is None or c.cam_id in cam_ids]
            if not cams:
                return {"ok": False, "error": "沒有可用的相機"}
            try:
                out = self._ensure_out_dir()
            except Exception as e:  # noqa: BLE001
                return {"ok": False, "error": f"無法存檔：{e}"}
            t_trig = time.monotonic()
            n = int(self.cap_cfg.get("frames_after_trigger", 3))
            timeout = float(self.cap_cfg.get("timeout_s", 2.0))
            cands = {c.cam_id: c.frames_after(t_trig, n, timeout) for c in cams}
            missing = [cid for cid, fs in cands.items() if not fs]
            if missing:
                return {"ok": False, "error": f"相機 {missing} 沒有新影格（檢查 USB 連線）"}
            frames, skew = pick_synchronized(cands)
            self.snap_idx += 1
            name = f"snap_{self.snap_idx:05d}"
            info = {"snap": name, "time": now_iso(), "skew_ms": round(skew, 2) if len(frames) > 1 else 0.0,
                    "size": self.cfg["stream"], "profile": self.args.profile, "frames": []}
            files = []
            for cid, f in sorted(frames.items()):
                fname = f"{name}_cam{cid}.jpg"
                write_bytes_fsync(out / fname, f.data)
                img = decode_reduced(f.data, 2)
                info["frames"].append({
                    "cam": cid, "file": fname, "t_mono": f.t_mono, "t_wall": f.t_wall, "bytes": len(f.data),
                    "raw_mjpeg": f.raw, "stats": image_stats(img) if img is not None else None,
                    "controls": v4l2_get(self.cam(cid).device, RECORD_CTRLS)})
                files.append(fname)
            info["temp_c"] = read_temp_c()
            info["throttled"] = get_throttled()
            write_json_fsync(out / f"{name}.json", info)
            fsync_dir(out)
            warn = ""
            if len(frames) > 1 and skew > float(self.cap_cfg.get("max_skew_ms", 20)):
                warn = f"時間差 {skew:.1f} ms 超過 {self.cap_cfg.get('max_skew_ms', 20)} ms"
            self.note(f"{name}：{', '.join(files)}" + (f"，時間差 {skew:.1f} ms" if len(frames) > 1 else "")
                      + (f"（{warn}）" if warn else ""))
            return {"ok": True, "snap": name, "files": files, "skew_ms": info["skew_ms"], "warning": warn}

    # ---------------------------------------------------------------- 自動對焦（軟體）
    def start_autofocus(self, profile: str | None) -> dict:
        if self.af["running"]:
            return {"ok": False, "error": "自動對焦已在進行中"}
        self.af = {"running": True, "done": 0, "total": 1, "text": "開始", "result": None,
                   "profile": profile or self.args.profile, "error": None, "saved": False, "record": None}
        threading.Thread(target=self._autofocus_worker, daemon=True).start()
        return {"ok": True}

    def _autofocus_worker(self) -> None:
        def progress(done, total, text):
            self.af.update(done=done, total=total, text=text)
        try:
            self.note("自動對焦開始（軟體對比度掃描，約 30 秒；請勿移動相機與物體）")
            with self.lock:
                res = software_autofocus(self.cams, progress=progress)
            self.af["result"] = res
            self.note("自動對焦完成：" + "，".join(
                f"cam{cid} focus {r['best']}（清晰度 {r['final_sharpness']}）" for cid, r in res.items()))
            for cid, r in res.items():
                for w in r["warnings"]:
                    self.note(f"cam{cid}：{w}")
            ok, msg, _ = check_storage(self.cfg, self.args.allow_non_ssd)
            if ok:
                rec = Path(self.cfg["capture_root"]) / "_tests" / f"autofocus_{timestamp()}.json"
                rec.parent.mkdir(parents=True, exist_ok=True)
                write_json_fsync(rec, {"time": now_iso(), "profile": self.af["profile"],
                                       "size": self.cfg["stream"], "result": res})
                self.af["record"] = str(rec)
            else:
                self.note(f"自動對焦紀錄未存檔：{msg}")
        except Exception as e:  # noqa: BLE001
            self.af["error"] = str(e)
            self.note(f"自動對焦失敗：{e}")
        finally:
            self.af["running"] = False

    def save_autofocus(self, profile: str) -> dict:
        res = self.af.get("result")
        if self.af["running"] or not res:
            return {"ok": False, "error": "沒有可寫入的自動對焦結果"}
        if profile not in (self.cfg.get("profiles") or {}):
            return {"ok": False, "error": f"pi.yaml 沒有對焦設定檔 {profile}"}
        per_cam = {cid: {"focus_absolute": r["best"]} for cid, r in res.items()}
        try:
            write_profile_camera_controls(self.config_path, profile, per_cam,
                                          note=f"S1/cam_web.py 自動對焦 {time.strftime('%Y-%m-%d %H:%M')}")
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"寫入失敗（原檔未變更）：{e}"}
        self.reload_controls()
        self.af["saved"] = True
        self.note(f"已寫入 {self.config_path} profiles.{profile}.cameras："
                  + "，".join(f"cam{cid}={v['focus_absolute']}" for cid, v in per_cam.items()))
        return {"ok": True, "focus_config": self.focus_config(profile)}

    def photos(self, limit: int = 40) -> list[dict]:
        if self.out_dir is None or not self.out_dir.exists():
            return []
        out = []
        for j in sorted(self.out_dir.glob("snap_*.json"), reverse=True)[:limit]:
            try:
                info = json.loads(j.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append({"snap": info.get("snap"), "time": info.get("time"), "skew_ms": info.get("skew_ms"),
                        "files": [f["file"] for f in info.get("frames", [])]})
        return out

    def photo_path(self, name: str) -> Path | None:
        if self.out_dir is None or not SNAP_RE.match(name):
            return None
        p = self.out_dir / name
        return p if p.is_file() else None


# ---------------------------------------------------------------- Flask
def create_app(svc: CamService) -> "Flask":
    app = Flask(__name__)

    def no_store(resp):
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/")
    def index():
        return no_store(Response(PAGE_FILE.read_text(encoding="utf-8"), mimetype="text/html"))

    @app.get("/stream/<int:cam_id>")
    def stream(cam_id: int):
        if svc.cam(cam_id) is None:
            abort(404)
        scale = int(request.args.get("scale", 4))
        scale = scale if scale in (2, 4, 8) else 4
        fps = min(max(float(request.args.get("fps", 10)), 1.0), 30.0)

        def gen():
            last = None
            while not svc.stopping:
                t0 = time.monotonic()
                t, jpg = svc.preview(cam_id, scale)
                if jpg and t != last:
                    last = t
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                           + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                time.sleep(max(0.0, 1.0 / fps - (time.monotonic() - t0)))

        return no_store(Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame"))

    @app.get("/frame/<int:cam_id>.jpg")
    def frame(cam_id: int):
        """目前畫面的全解析度原始 JPEG（不存檔，直接下載）。"""
        cam = svc.cam(cam_id)
        f = cam.latest() if cam else None
        if f is None:
            abort(404)
        resp = Response(f.data, mimetype="image/jpeg")
        resp.headers["Content-Disposition"] = f'attachment; filename="cam{cam_id}_{timestamp()}.jpg"'
        return no_store(resp)

    @app.get("/api/status")
    def api_status():
        return jsonify(svc.status())

    @app.get("/api/controls/<int:cam_id>")
    def api_controls(cam_id: int):
        return jsonify(svc.controls(cam_id))

    @app.post("/api/control")
    def api_control():
        d = request.get_json(force=True, silent=True) or {}
        try:
            name = str(d["name"])
            value = int(d["value"])
            cams = d.get("cams", "all")
            cam_ids = [c.cam_id for c in svc.cams] if cams == "all" else [int(v) for v in cams]
        except (KeyError, TypeError, ValueError):
            return jsonify({"ok": False, "error": "參數錯誤：需要 name、value、cams"}), 400
        if not re.fullmatch(r"\w+", name):
            return jsonify({"ok": False, "error": "控制項名稱不合法"}), 400
        return jsonify({"ok": True, "result": svc.set_control(cam_ids, name, value)})

    @app.post("/api/profile")
    def api_profile():
        d = request.get_json(force=True, silent=True) or {}
        profile = d.get("profile")
        if profile not in (svc.cfg.get("profiles") or {}):
            return jsonify({"ok": False, "message": f"沒有對焦設定檔 {profile}"}), 400
        return jsonify(svc.apply_profile(profile))

    @app.post("/api/autofocus")
    def api_autofocus():
        d = request.get_json(force=True, silent=True) or {}
        return jsonify(svc.start_autofocus(d.get("profile")))

    @app.post("/api/autofocus/save")
    def api_autofocus_save():
        d = request.get_json(force=True, silent=True) or {}
        return jsonify(svc.save_autofocus(str(d.get("profile", ""))))

    @app.post("/api/capture")
    def api_capture():
        d = request.get_json(force=True, silent=True) or {}
        cams = d.get("cams", "all")
        try:
            cam_ids = None if cams == "all" else [int(v) for v in cams]
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "cams 參數錯誤"}), 400
        return jsonify(svc.capture(cam_ids))

    @app.get("/api/photos")
    def api_photos():
        return jsonify(svc.photos())

    @app.get("/photos/<name>")
    def photo(name: str):
        p = svc.photo_path(name)
        if p is None:
            abort(404)
        if request.args.get("thumb") and p.suffix == ".jpg":
            img = decode_reduced(p.read_bytes(), 8)
            ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70]) if img is not None else (False, None)
            if not ok:
                abort(500)
            return Response(buf.tobytes(), mimetype="image/jpeg")
        return send_file(p, as_attachment=bool(request.args.get("download")), max_age=0)

    return app


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, help="pi.yaml 路徑（預設 config/pi.yaml）")
    ap.add_argument("--cam", default="all", help="相機 id，例如 0 或 0,1（預設全部）")
    ap.add_argument("--profile", help="開始串流後套用 controls + 此對焦設定檔（object / room / outdoor）；不填則不改控制項")
    ap.add_argument("--size", help="解析度 WxH，例如 1280x720（預設 config/pi.yaml stream）")
    ap.add_argument("--host", help="綁定位址（預設 config/pi.yaml web.host）")
    ap.add_argument("--port", type=int, help="網頁埠（預設 config/pi.yaml web.port）")
    ap.add_argument("--autofocus", action="store_true", help="啟動後立即執行一次軟體自動對焦（結果仍需在網頁上確認才寫入）")
    ap.add_argument("--allow-non-ssd", action="store_true", help="測試用：允許照片不存在 SSD")
    args = ap.parse_args()

    if Flask is None:
        print("找不到 Flask，請先在 rig 環境安裝：pip install flask")
        return 1
    cfg = copy.deepcopy(load_pi_config(args.config))
    if args.size:
        m = re.fullmatch(r"(\d+)[xX](\d+)", args.size)
        if not m:
            ap.error("--size 格式為 WxH，例如 1280x720")
        cfg["stream"]["width"], cfg["stream"]["height"] = int(m.group(1)), int(m.group(2))
    ok, msg, _ = check_storage(cfg, args.allow_non_ssd)
    print(("OK " if ok else "!! ") + msg + ("" if ok else "（拍照會失敗；測試可加 --allow-non-ssd）"))

    svc = CamService(cfg, args)

    def _on_term(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _on_term)

    try:
        svc.start()
        web = cfg.get("web") or {}
        host = args.host or web.get("host", "0.0.0.0")
        port = args.port or int(web.get("port", 8000))
        logging.getLogger("werkzeug").setLevel(logging.WARNING)   # 不印每個請求（串流與輪詢很頻繁）
        app = create_app(svc)
        if args.autofocus:
            svc.start_autofocus(args.profile)
        print(f"網頁：http://<Pi 的 IP>:{port}  （查 IP：hostname -I），Ctrl+C 結束")
        app.run(host=host, port=port, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        pass
    except (FileNotFoundError, RuntimeError, OSError) as e:
        print(f"!! {e}")
        return 1
    finally:
        svc.stop()
        if svc.out_dir:
            print(f"本次共拍 {svc.snap_idx} 組，存於 {svc.out_dir}")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("FLASK_DEBUG", "0")
    sys.exit(main())
