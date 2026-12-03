"""S5：Raspberry Pi 同步擷取 —— 每次觸發時每台相機各存一張（MJPEG 原始資料），並即時檢查。

範例：
  python S5/capture_rig.py --scene book_001 --profile object         # 拍攝場景
  python S5/capture_rig.py --mode calib --profile object              # 拍 S3 標定用的 ChArUco 照片
  python S5/capture_rig.py --scene book_001 --profile object --session 20261129_101500   # 接續同一個 session
  python S5/capture_rig.py --mode calib --profile object --session <既有 session>   # 接續標定照片（補拍後重算）

標定模式（--mode calib）的 Pi 端標定（S3）：
  拍完後在網頁按「執行標定」→ 在 Pi 上計算各相機內參與 rig 外參（common/pi_calib.py，約數秒～數十秒），
  顯示 RMS、基線與每組誤差；誤差大的組可「排除」（只記錄，不刪原始影像）並在同一個 session 補拍後再算一次。
  通過門檻（config/params.yaml calib）後按「寫入 config/rig.yaml」並確認，寫入 profiles.<profile>。

操作：
  - 筆電瀏覽器開 http://<Pi 的 IP>:8000 ：即時預覽、按「拍攝」或空白鍵、看警告（會發出提示音）
  - SSH 終端機：Enter = 拍攝，s = 狀態，q = 結束
  - （選用）GPIO 按鈕：config/pi.yaml gpio.button_pin

輸出：<capture_root>/<scene>/<session>/
  session.json                      相機路徑、控制項設定與讀回值、設定檔快照
  group_00001/cam0.jpg、cam1.jpg     每台相機的 MJPEG 原始影格
  group_00001/group.json             時間戳、時間差、電壓旗標、溫度、對焦讀回值、是否需要重拍
  session_summary.json              結束時的統計
  calib/run_<時間>/                  （標定模式）summary.json、per_group_errors.csv、coverage_cam{i}.png
  calib/exclude.json、detections_cache.json、latest.txt
所有檔案寫入後都會 fsync；結束後請在 SSH 執行 sudo shutdown -h now 再拔電。
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 專題資料夾
from common.pi_common import (CONFIG_DIR, BoardCounter, apply_controls, check_storage, cv2, wanted_controls,  # noqa: E402
                       decode_reduced, decode_throttled, fsync_dir, get_throttled, load_pi_config,
                       now_iso, open_cameras, pick_synchronized, read_temp_c, run_cmd, sharpness,
                       stop_cameras, timestamp, undervoltage_now, v4l2_get, write_bytes_fsync,
                       write_json_fsync)
from common.pi_calib import (draw_detection, load_excluded, rig_profile_from_summary, run_calibration,  # noqa: E402
                             save_excluded, write_rig_yaml)
from common.pi_common import load_yaml  # noqa: E402


class Capturer:
    def __init__(self, cfg: dict, args, session_dir: Path):
        self.cfg = cfg
        self.args = args
        self.session_dir = session_dir
        self.cap_cfg = cfg.get("capture") or {}
        self.power_cfg = cfg.get("power") or {}
        self.lock = threading.Lock()
        self.cams = []
        # 每台相機的對焦值（profiles.<profile>.cameras.<id> 可個別覆寫）
        self.focus_wanted = {int(c["id"]): wanted_controls(cfg, args.profile, int(c["id"])).get("focus_absolute")
                             for c in cfg["cameras"]}
        self.group_idx = max([int(p.name.split("_")[1]) for p in session_dir.glob("group_*")
                              if p.name.split("_")[1].isdigit()] or [0])
        self.n_ok = 0
        self.n_retake = 0
        self.uv_streak = 0
        self.stopped_reason = ""
        self.last_group = None          # 最近一組：{"bytes": {cam: data}, "info": {...}}
        self.warnings: list[str] = []
        self.t_start = time.monotonic()
        self.reminded = False
        self.board = None
        self.calib = {"running": False, "done": 0, "total": 1, "text": "", "error": None, "version": 0,
                      "saved": False, "summary": None}
        self.measured_baseline_mm = cfg.get("rig_measured_baseline_mm")
        # board.yaml、params.yaml、rig.yaml 與 pi.yaml 放在同一個資料夾（預設 config/）
        self.config_dir = Path(args.config).resolve().parent if args.config else CONFIG_DIR
        if args.mode == "calib":
            try:
                self.board = BoardCounter(self.config_dir / cfg.get("board_yaml", "board.yaml"))
            except Exception as e:  # noqa: BLE001
                print(f"（無法建立 ChArUco 偵測器，標定模式不顯示角點數：{e}）")

    # ---------------------------------------------------------------- 啟動
    def start(self) -> None:
        self.cams = open_cameras(self.cfg)
        for cam in self.cams:
            if not cam.wait_first_frame():
                raise RuntimeError(f"cam{cam.cam_id} 5 秒內沒有影格")
        time.sleep(0.5)
        controls = {}
        for c in self.cfg["cameras"]:
            res = apply_controls(c["device"], self.cfg, self.args.profile, int(c["id"]))
            controls[f"cam{c['id']}"] = res
            if res["mismatch"] or res["errors"]:
                self.warn(f"cam{c['id']} 控制項未生效：{res['mismatch'] or res['errors']}")
        info = {
            "created": now_iso(), "mode": self.args.mode, "scene": self.args.scene, "profile": self.args.profile,
            "session": self.session_dir.name, "stream": self.cfg["stream"],
            "cameras": [{"id": c["id"], "name": c.get("name"), "device": c["device"],
                         "opened_size": cam.opened_size} for c, cam in zip(self.cfg["cameras"], self.cams)],
            "controls": controls, "pi_config": self.cfg,
        }
        p = self.session_dir / "session.json"
        if p.exists():  # 接續拍攝時保留第一次的紀錄
            p = self.session_dir / f"session_resume_{timestamp()}.json"
        write_json_fsync(p, info)

    def stop(self) -> None:
        stop_cameras(self.cams)
        summary = {"ended": now_iso(), "groups_total": self.group_idx, "groups_ok_this_run": self.n_ok,
                   "groups_retake_this_run": self.n_retake, "stopped_reason": self.stopped_reason,
                   "runtime_min": round((time.monotonic() - self.t_start) / 60, 1),
                   "camera_disconnects": {f"cam{c.cam_id}": c.disconnect_events for c in self.cams}}
        write_json_fsync(self.session_dir / "session_summary.json", summary)
        fsync_dir(self.session_dir)

    def warn(self, text: str) -> None:
        msg = f"{time.strftime('%H:%M:%S')} {text}"
        print(f"\n!! {msg}")
        self.warnings = (self.warnings + [msg])[-20:]
        self.beep()

    def beep(self) -> None:
        pin = (self.cfg.get("gpio") or {}).get("buzzer_pin")
        if pin is None:
            print("\a", end="", flush=True)
            return
        try:
            from gpiozero import Buzzer
            Buzzer(pin).beep(on_time=0.15, off_time=0.1, n=2, background=True)
        except Exception:  # noqa: BLE001
            pass

    # ---------------------------------------------------------------- 拍攝
    def capture(self) -> dict:
        if self.calib["running"]:
            return {"ok": False, "error": "標定計算中，請稍候再拍"}
        with self.lock:
            if self.stopped_reason:
                return {"ok": False, "error": f"已停止拍攝：{self.stopped_reason}"}
            t_trig = time.monotonic()
            n = int(self.cap_cfg.get("frames_after_trigger", 3))
            timeout = float(self.cap_cfg.get("timeout_s", 2.0))
            cands = {cam.cam_id: cam.frames_after(t_trig, n, timeout) for cam in self.cams}
            missing = [cid for cid, fs in cands.items() if not fs]
            if missing:
                self.warn(f"相機 {missing} 沒有影格（檢查 USB 連線），本組未存檔")
                return {"ok": False, "error": f"相機 {missing} 沒有影格"}
            frames, skew = pick_synchronized(cands)

            self.group_idx += 1
            gname = f"group_{self.group_idx:05d}"
            gdir = self.session_dir / gname
            gdir.mkdir(parents=True, exist_ok=True)
            reasons = []
            info = {"group": gname, "t_trigger_wall": time.time(), "time": now_iso(),
                    "skew_ms": round(skew, 2), "frames": []}
            for cid, f in sorted(frames.items()):
                fname = f"cam{cid}.jpg"
                write_bytes_fsync(gdir / fname, f.data)
                info["frames"].append({"cam": cid, "file": fname, "t_mono": f.t_mono, "t_wall": f.t_wall,
                                       "bytes": len(f.data), "raw_mjpeg": f.raw})
            if skew > float(self.cap_cfg.get("max_skew_ms", 20)):
                reasons.append(f"時間差 {skew:.1f} ms")

            if self.power_cfg.get("check_throttled", True):
                thr = get_throttled()
                info["throttled"] = thr
                info["throttled_text"] = decode_throttled(thr)
                if undervoltage_now(thr):
                    self.uv_streak += 1
                    reasons.append("電壓不足")
                else:
                    self.uv_streak = 0
            info["temp_c"] = read_temp_c()

            if self.cap_cfg.get("focus_check", True):
                fb, bad = {}, []
                for c in self.cfg["cameras"]:
                    cid = int(c["id"])
                    want = self.focus_wanted.get(cid)
                    got = v4l2_get(c["device"], ["focus_absolute"]).get("focus_absolute")
                    fb[f"cam{cid}"] = got
                    if want is not None and got != int(want):
                        bad.append(f"cam{cid} 讀回 {got}（設定 {want}）")
                info["focus_readback"] = fb
                info["focus_wanted"] = {f"cam{k}": v for k, v in self.focus_wanted.items()}
                if bad:
                    reasons.append("對焦值與設定不同：" + "、".join(bad))

            if self.board is not None:
                corners = {}
                for cid, f in frames.items():
                    img = decode_reduced(f.data, 2)
                    corners[f"cam{cid}"] = self.board.count(img) if img is not None else 0
                info["charuco_corners"] = corners
                if min(corners.values()) < 6:
                    reasons.append(f"ChArUco 角點不足 {corners}")

            info["retake"] = bool(reasons) and self.args.mode != "calib"
            info["retake_reasons"] = reasons
            write_json_fsync(gdir / "group.json", info)
            fsync_dir(gdir)
            fsync_dir(self.session_dir)

            self.last_group = {"bytes": {cid: f.data for cid, f in frames.items()}, "info": info}
            if reasons:
                self.n_retake += int(info["retake"])
                self.warn(f"{gname}：{'；'.join(reasons)}" + ("（標記待重拍，請在同一位置再拍一次）"
                                                               if info["retake"] else ""))
            else:
                self.n_ok += 1
            self._check_power_and_time()
            print(f"\r已拍 {self.group_idx} 組（本次正常 {self.n_ok}、待重拍 {self.n_retake}）"
                  f"  時間差 {skew:5.1f} ms  溫度 {info['temp_c']}°C", end="", flush=True)
            return {"ok": True, "group": gname, "skew_ms": info["skew_ms"], "retake": info["retake"],
                    "reasons": reasons, "corners": info.get("charuco_corners")}

    def _check_power_and_time(self) -> None:
        limit = int(self.power_cfg.get("stop_after_undervoltage", 3))
        if self.uv_streak >= limit:
            self.stopped_reason = f"連續 {self.uv_streak} 組電壓不足（電量將盡或線材問題）"
            self.warn(f"停止拍攝：{self.stopped_reason}。請安全關機（sudo shutdown -h now）後更換電池 / 線材")
            if self.power_cfg.get("auto_shutdown", False):
                self.stop()
                run_cmd(["sudo", "shutdown", "-h", "now"])
        hours = float(self.power_cfg.get("runtime_remind_hours", 3.5))
        if not self.reminded and (time.monotonic() - self.t_start) / 3600 >= hours:
            self.reminded = True
            self.warn(f"已運行 {hours} 小時，請檢查行動電源電量燈")

    # ---------------------------------------------------------------- Pi 端標定（S3）
    def start_calibration(self, baseline_mm) -> dict:
        if self.args.mode != "calib":
            return {"ok": False, "error": "只有標定模式（--mode calib）可以執行標定"}
        if self.calib["running"]:
            return {"ok": False, "error": "標定已在計算中"}
        try:
            self.measured_baseline_mm = float(baseline_mm) if baseline_mm not in (None, "") else None
        except (TypeError, ValueError):
            return {"ok": False, "error": "實測基線必須是數字（mm）"}
        self.calib.update(running=True, done=0, total=1, text="開始", error=None, saved=False)
        threading.Thread(target=self._calib_worker, daemon=True).start()
        return {"ok": True}

    def _calib_worker(self) -> None:
        def progress(done, total, text):
            self.calib.update(done=done, total=total, text=text)
        try:
            board_cfg = load_yaml(self.config_dir / self.cfg.get("board_yaml", "board.yaml"))
            pp = self.config_dir / "params.yaml"
            params = load_yaml(pp) if pp.exists() else {}
            summary = run_calibration(self.session_dir, board_cfg, [int(c["id"]) for c in self.cfg["cameras"]],
                                      params.get("calib"), self.measured_baseline_mm,
                                      {f"cam{k}": v for k, v in self.focus_wanted.items()}, progress)
            self.calib["summary"] = summary
            res = "通過" if summary["passed"] else "未通過：" + "；".join(summary["problems"])
            intr = "，".join(f"cam{c} RMS {v.get('rms_px')} px" for c, v in summary["intrinsic"].items())
            ext = summary.get("extrinsic") or {}
            print(f"\n標定（{summary['run']}）{intr}，外參 RMS {ext.get('rms_px')} px，基線 {ext.get('baseline_mm')} mm → {res}")
        except Exception as e:  # noqa: BLE001
            self.calib["error"] = str(e)
            print(f"\n!! 標定失敗：{e}")
        finally:
            self.calib["version"] += 1
            self.calib["running"] = False

    def set_excluded(self, group: str, exclude: bool) -> dict:
        if not (self.session_dir / group).is_dir() or not group.startswith("group_"):
            return {"ok": False, "error": f"沒有 {group}"}
        ex = load_excluded(self.session_dir)
        (ex.add if exclude else ex.discard)(group)
        save_excluded(self.session_dir, ex)
        print(f"\n{'排除' if exclude else '取消排除'} {group}（原始影像保留；重新執行標定後生效）")
        return {"ok": True, "excluded": sorted(ex)}

    def save_rig(self) -> dict:
        s = self.calib.get("summary")
        if self.calib["running"] or not s:
            return {"ok": False, "error": "沒有標定結果"}
        if not s["passed"]:
            return {"ok": False, "error": "標定未通過門檻，不寫入 rig.yaml（請排除誤差大的組並補拍後重算）"}
        try:
            write_rig_yaml(self.config_dir / "rig.yaml", self.args.profile, rig_profile_from_summary(s, self.session_dir))
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"寫入失敗：{e}"}
        self.calib["saved"] = True
        self.calib["version"] += 1
        print(f"\n已寫入 {self.config_dir / 'rig.yaml'} profiles.{self.args.profile}（{s['run']}）")
        return {"ok": True}

    def calib_file(self, name: str) -> bytes | None:
        s = self.calib.get("summary")
        if not s or "/" in name or not name.startswith("coverage_cam"):
            return None
        p = self.session_dir / "calib" / s["run"] / name
        return p.read_bytes() if p.is_file() else None

    def group_image(self, group: str, cam: int) -> bytes | None:
        if not group.startswith("group_") or "/" in group:
            return None
        p = self.session_dir / group / f"cam{cam}.jpg"
        if not p.is_file():
            return None
        cache = self.session_dir / "calib" / "detections_cache.json"
        d = {}
        try:
            d = json.loads(cache.read_text(encoding="utf-8"))["images"].get(f"{group}/cam{cam}.jpg", {})
        except (OSError, ValueError, KeyError):
            pass
        img = draw_detection(p, d) if d.get("size") else decode_reduced(p.read_bytes(), 4)
        if img is None:
            return None
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes() if ok else None

    # ---------------------------------------------------------------- 狀態與預覽
    def status(self) -> dict:
        return {"scene": self.args.scene, "mode": self.args.mode, "profile": self.args.profile,
                "session": self.session_dir.name, "groups": self.group_idx, "ok": self.n_ok,
                "retake": self.n_retake, "stopped": self.stopped_reason,
                "runtime_min": round((time.monotonic() - self.t_start) / 60, 1),
                "temp_c": read_temp_c(), "warnings": self.warnings[-8:],
                "calib": {k: v for k, v in self.calib.items() if k != "summary"} | {
                    "measured_baseline_mm": self.measured_baseline_mm,
                    "focus": {f"cam{k}": v for k, v in self.focus_wanted.items()}},
                "last": self.last_group["info"] if self.last_group else None,
                "cams": [{"id": c.cam_id, "frames": c.frames, "reconnects": c.reconnects,
                          "age_s": round(time.monotonic() - c.last_frame_mono, 2) if c.last_frame_mono else None}
                         for c in self.cams]}

    def thumbnail(self, cam_id: int, live: bool) -> bytes | None:
        if live:
            cam = next((c for c in self.cams if c.cam_id == cam_id), None)
            f = cam.latest() if cam else None
            data = f.data if f else None
        else:
            data = self.last_group["bytes"].get(cam_id) if self.last_group else None
        if data is None:
            return None
        img = decode_reduced(data, 4)
        if img is None:
            return None
        w = int((self.cfg.get("web") or {}).get("thumb_width", 480))
        if img.shape[1] > w:
            img = cv2.resize(img, (w, int(img.shape[0] * w / img.shape[1])), interpolation=cv2.INTER_AREA)
        cv2.putText(img, f"sharp {sharpness(img):.0f}", (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        return buf.tobytes() if ok else None


PAGE = """<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>3DGS 拍攝</title>
<style>
body{font-family:system-ui,"Microsoft JhengHei",sans-serif;margin:12px;background:#111;color:#eee}
button{font-size:22px;padding:14px 36px;border:0;border-radius:10px;background:#2b7;color:#fff;cursor:pointer}
button:disabled{background:#555} .row{display:flex;gap:10px;flex-wrap:wrap;align-items:flex-start}
img{background:#222;border-radius:6px;max-width:48vw} .warn{color:#fb4} .bad{color:#f66} .ok{color:#6d6}
#st{font-size:15px;line-height:1.6} label{margin-left:14px}
#cal{margin-top:14px;padding:12px;border:1px solid #333;border-radius:10px;background:#181818}
#cal button{font-size:16px;padding:8px 18px} #cal input{font-size:15px;width:90px;background:#222;color:#eee;border:1px solid #444;border-radius:6px;padding:4px}
#cal table{border-collapse:collapse;font-size:14px;margin:8px 0} #cal th,#cal td{border-bottom:1px solid #333;padding:3px 8px;text-align:left}
#cal .tbl{overflow-x:auto} #cal img.cov{max-width:min(46vw,480px)} #cal a{color:#8cc4ff}
tr.sug td{background:#3a2a10} tr.exc td{color:#888;text-decoration:line-through} tr.exc td.act{text-decoration:none}
</style></head><body>
<div class="row"><button id="b" onclick="cap()">拍攝（空白鍵）</button>
<label><input type="checkbox" id="live" checked> 即時預覽</label></div>
<p id="msg"></p>
<div class="row" id="imgs"></div>
<div id="st"></div>
<div id="cal" hidden>
  <b>Pi 端標定（S3）</b>
  <label>相機間距實測（游標卡尺）<input id="bl" type="number" step="0.1" placeholder="mm"> mm</label>
  <button id="calBtn" onclick="calRun()">執行標定</button>
  <progress id="calProg" max="1" value="0" style="width:200px"></progress> <span id="calText"></span>
  <div id="calRes"></div>
</div>
<script>
let ac=null; function tone(f,ms){try{ac=ac||new AudioContext();const o=ac.createOscillator(),g=ac.createGain();
o.frequency.value=f;o.connect(g);g.connect(ac.destination);o.start();setTimeout(()=>o.stop(),ms);}catch(e){}}
let ncam=0, busy=false;
async function cap(){ if(busy) return; busy=true; document.getElementById('b').disabled=true;
  try{ const r=await (await fetch('/capture',{method:'POST'})).json();
    const m=document.getElementById('msg');
    if(!r.ok){m.className='bad';m.textContent='失敗：'+r.error;tone(220,600);}
    else if(r.reasons.length){m.className='warn';m.textContent=r.group+'：'+r.reasons.join('；')+(r.retake?'（待重拍）':'');tone(330,500);}
    else{m.className='ok';m.textContent=r.group+' 完成，時間差 '+r.skew_ms+' ms'+(r.corners?' 角點 '+JSON.stringify(r.corners):'');tone(880,120);}
  }finally{busy=false;document.getElementById('b').disabled=false;}}
document.addEventListener('keydown',e=>{if(e.code==='Space'){e.preventDefault();cap();}});
async function poll(){ try{ const s=await (await fetch('/status')).json();
  if(s.mode==='calib') calRender(s.calib);
  if(ncam!==s.cams.length){ncam=s.cams.length;document.getElementById('imgs').innerHTML=
    s.cams.map(c=>`<div>cam${c.id}<br><img id="i${c.id}" width="480"></div>`).join('');}
  const live=document.getElementById('live').checked;
  s.cams.forEach(c=>{document.getElementById('i'+c.id).src=`/thumb/${c.id}?live=${live?1:0}&t=${Date.now()}`;});
  document.getElementById('st').innerHTML=`場景 <b>${s.scene}</b>（${s.mode}，對焦 ${s.profile}） session ${s.session}<br>
  已拍 <b>${s.groups}</b> 組，本次正常 ${s.ok}、待重拍 <span class="warn">${s.retake}</span>，運行 ${s.runtime_min} 分，溫度 ${s.temp_c}°C<br>
  ${s.cams.map(c=>`cam${c.id}: 重連 ${c.reconnects}，最後影格 ${c.age_s}s 前`).join('；')}<br>
  ${s.stopped?'<span class="bad">已停止：'+s.stopped+'</span><br>':''}
  ${s.warnings.map(w=>'<span class="warn">'+w+'</span>').join('<br>')}`;
 }catch(e){document.getElementById('st').innerHTML='<span class="bad">與 Pi 的連線中斷</span>';}
 setTimeout(poll,700);}
// ---------------------------------------------------------------- 標定
let calVer=-1, blInit=false, saveArm=null;
async function calRun(){ const b=document.getElementById('bl').value;
  const r=await (await fetch('/calib/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({baseline_mm:b})})).json();
  if(!r.ok){alert0(r.error);} }
function alert0(t){const m=document.getElementById('msg');m.className='bad';m.textContent=t;}
async function calExclude(g,ex){ const r=await (await fetch('/calib/exclude',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({group:g,exclude:ex})})).json();
  if(!r.ok){alert0(r.error);return;} const m=document.getElementById('msg');m.className='warn';
  m.textContent=(ex?'已排除 ':'已取消排除 ')+g+'（原始影像保留）。補拍後按「執行標定」重新計算。'; calRun(); }
async function calSave(btn){ if(!saveArm){ saveArm=setTimeout(()=>{saveArm=null;btn.textContent='寫入 config/rig.yaml';},6000);
    btn.textContent='確定寫入？6 秒內再按一次'; return; }
  clearTimeout(saveArm); saveArm=null; const r=await (await fetch('/calib/save',{method:'POST'})).json();
  const m=document.getElementById('msg'); if(r.ok){m.className='ok';m.textContent='已寫入 config/rig.yaml';} else alert0(r.error); }
const f=(v,d=3)=>v===null||v===undefined?'-':(+v).toFixed(d);
function cls(v,lim){return v===null||v===undefined?'':(v>lim?'bad':'ok');}
async function calRender(c){
  const box=document.getElementById('cal'); box.hidden=false;
  if(!blInit && c.measured_baseline_mm){document.getElementById('bl').value=c.measured_baseline_mm;} blInit=true;
  document.getElementById('calBtn').disabled=c.running;
  const pg=document.getElementById('calProg'); pg.max=c.total||1; pg.value=c.running?c.done:(c.total||1);
  document.getElementById('calText').textContent=c.error?('失敗：'+c.error):(c.running?c.text:'');
  if(c.version===calVer) return; calVer=c.version;
  const s=await (await fetch('/calib/state')).json(); if(!s) return;
  const P=s.params, li=P.intrinsic.max_rms_px, le=P.extrinsic.max_rms_px; const cams=Object.keys(s.intrinsic);
  let h=`<p class="${s.passed?'ok':'bad'}" style="font-size:18px"><b>${s.passed?'通過':'未通過'}</b>（${s.run}，${s.n_groups} 組，${s.seconds} 秒）</p>`;
  h+=s.problems.map(x=>`<div class="bad">✗ ${x}</div>`).join('')+s.warnings.map(x=>`<div class="warn">! ${x}</div>`).join('');
  h+=`<div class="tbl"><table><tr><th>相機</th><th>內參 RMS（門檻 ${li}）</th><th>採用 / 可用 / 全部</th><th>涵蓋率</th><th>fx</th><th>fy</th><th>cx</th><th>cy</th><th>對焦</th></tr>`+
    cams.map(k=>{const i=s.intrinsic[k];const K=i.K||[[null,0,null],[0,null,null]];return `<tr><td>cam${k}</td><td class="${cls(i.rms_px,li)}"><b>${f(i.rms_px)}</b> px</td>
    <td>${i.n_used??'-'} / ${i.n_valid} / ${i.n_total}</td><td>${i.coverage!==undefined?Math.round(i.coverage*100)+'%':'-'}</td>
    <td>${f(K[0][0],1)}</td><td>${f(K[1][1],1)}</td><td>${f(K[0][2],1)}</td><td>${f(K[1][2],1)}</td><td>${s.focus_absolute['cam'+k]??'-'}</td></tr>`}).join('')+'</table></div>';
  const e=s.extrinsic; if(e){ const b=s.baseline||{};
    h+=`<div>外參 RMS（門檻 ${le}）：<b class="${cls(e.rms_px,le)}">${f(e.rms_px)}</b> px，採用 ${e.n_used??'-'} / ${e.n_pairs_valid} 組；
      基線 <b>${f(e.baseline_mm,2)}</b> mm${b.measured_mm?`，實測 ${b.measured_mm} mm，誤差 <b class="${b.err_pct>P.max_baseline_err_pct?'bad':'ok'}">${f(b.err_pct,2)}%</b>（門檻 ${P.max_baseline_err_pct}%）`:'（未輸入實測值）'}</div>`; }
  h+='<div class="row" style="margin-top:8px">'+cams.map(k=>`<div>cam${k} 角點分布（紅色格子 = 沒有角點，請補拍）<br><img class="cov" src="/calib/file/coverage_cam${k}.png?v=${calVer}"></div>`).join('')+'</div>';
  if(s.passed) h+=`<p><button onclick="calSave(this)">寫入 config/rig.yaml</button> ${c.saved?'<span class="ok">已寫入</span>':''}</p>`;
  const rows=Object.values(s.groups).map(g=>{const errs=[...Object.values(g.cams).map(x=>x.error_px),g.stereo?g.stereo.error_px:null].filter(x=>x!==null);
    return {...g,worst:errs.length?Math.max(...errs):-1};}).sort((a,b)=>(b.suggest_retake-a.suggest_retake)||(b.worst-a.worst));
  h+=`<p>每組誤差（建議重拍的排在最前面；排除只記錄、不刪原始影像）</p><div class="tbl"><table><tr><th>組</th>`+
    cams.map(k=>`<th>cam${k} 角點 / 誤差</th>`).join('')+`<th>雙相機 共同角點 / 誤差</th><th>狀態</th><th></th></tr>`+
    rows.map(g=>{const st=g.stereo;const reasons=[...Object.entries(g.cams).map(([k,x])=>x.reason?('cam'+k+' '+x.reason):''),st&&st.reason?('雙相機 '+st.reason):''].filter(Boolean);
      return `<tr class="${g.excluded?'exc':(g.suggest_retake?'sug':'')}"><td>${g.group}</td>`+
      cams.map(k=>{const x=g.cams[k]||{};return `<td class="${x.used?cls(x.error_px,2*li):''}">${x.n_corners??'-'} / ${f(x.error_px)}</td>`}).join('')+
      `<td class="${st&&st.used?cls(st.error_px,2*le):''}">${st?st.n_common+' / '+f(st.error_px):'-'}</td>
      <td>${g.suggest_retake?'<span class="warn">建議重拍：'+g.issues.join('、')+'</span>':(reasons.join('；')||'<span class="ok">採用</span>')}</td>
      <td class="act">${cams.map(k=>`<a href="/calib/group/${g.group}/${k}" target="_blank">cam${k}</a>`).join(' ')}
      <button onclick="calExclude('${g.group}',${!g.excluded})">${g.excluded?'取消排除':'排除'}</button></td></tr>`}).join('')+'</table></div>';
  document.getElementById('calRes').innerHTML=h;
}
poll();
</script></body></html>"""


def make_handler(capturer: Capturer):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # 不在終端機印每個請求
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/" or self.path.startswith("/?"):
                self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif self.path.startswith("/status"):
                self._send(200, json.dumps(capturer.status(), ensure_ascii=False, default=str).encode(),
                           "application/json")
            elif self.path.startswith("/calib/state"):
                self._send(200, json.dumps(capturer.calib.get("summary"), ensure_ascii=False, default=str).encode(),
                           "application/json")
            elif self.path.startswith("/calib/file/"):
                data = capturer.calib_file(self.path[len("/calib/file/"):].split("?")[0])
                self._send(200 if data else 404, data or b"", "image/png")
            elif self.path.startswith("/calib/group/"):
                parts = self.path[len("/calib/group/"):].split("?")[0].split("/")
                data = capturer.group_image(parts[0], int(parts[1])) if len(parts) == 2 and parts[1].isdigit() else None
                self._send(200 if data else 404, data or b"", "image/jpeg")
            elif self.path.startswith("/thumb/"):
                part = self.path[len("/thumb/"):]
                cam_id = int(part.split("?")[0])
                live = "live=1" in part
                data = capturer.thumbnail(cam_id, live)
                if data:
                    self._send(200, data, "image/jpeg")
                else:
                    self._send(404, b"", "text/plain")
            else:
                self._send(404, b"not found", "text/plain")

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            try:
                return json.loads(self.rfile.read(n) or b"{}") if n else {}
            except ValueError:
                return {}

        def do_POST(self):
            if self.path.startswith("/capture"):
                res = capturer.capture()
                self._send(200, json.dumps(res, ensure_ascii=False).encode(), "application/json")
            elif self.path.startswith("/calib/run"):
                res = capturer.start_calibration(self._body().get("baseline_mm"))
                self._send(200, json.dumps(res, ensure_ascii=False).encode(), "application/json")
            elif self.path.startswith("/calib/exclude"):
                b = self._body()
                res = capturer.set_excluded(str(b.get("group", "")), bool(b.get("exclude", True)))
                self._send(200, json.dumps(res, ensure_ascii=False).encode(), "application/json")
            elif self.path.startswith("/calib/save"):
                self._send(200, json.dumps(capturer.save_rig(), ensure_ascii=False).encode(), "application/json")
            else:
                self._send(404, b"not found", "text/plain")
    return Handler


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path)
    ap.add_argument("--mode", choices=["scene", "calib"], default="scene")
    ap.add_argument("--scene", help="場景名稱（與 config/scenes/<scene>.yaml 相同）；標定模式預設 calib_<profile>")
    ap.add_argument("--profile", required=True, help="對焦設定檔：object / room / outdoor")
    ap.add_argument("--session", help="session 名稱（預設為目前時間）；填既有名稱可接續拍攝")
    ap.add_argument("--no-web", action="store_true", help="不開網頁，只用終端機 / GPIO 操作")
    ap.add_argument("--port", type=int, help="網頁埠（預設 config/pi.yaml web.port）")
    ap.add_argument("--allow-non-ssd", action="store_true", help="測試用：允許不存到 SSD")
    args = ap.parse_args()
    if args.mode == "calib" and not args.scene:
        args.scene = f"calib_{args.profile}"
    if not args.scene:
        ap.error("拍攝場景時需要 --scene")

    cfg = load_pi_config(args.config)
    ok, msg, _ = check_storage(cfg, args.allow_non_ssd)
    print(("OK " if ok else "!! ") + msg)
    if not ok:
        return 1
    session_dir = Path(cfg["capture_root"]) / args.scene / (args.session or timestamp())
    session_dir.mkdir(parents=True, exist_ok=True)
    print(f"存檔位置：{session_dir}")

    def _on_term(*_):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)   # 收尾期間忽略重複的 kill
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _on_term)   # kill 時也會寫完 session_summary.json

    capturer = Capturer(cfg, args, session_dir)
    capturer.start()

    server = None
    if not args.no_web:
        web = cfg.get("web") or {}
        port = args.port or int(web.get("port", 8000))
        server = ThreadingHTTPServer((web.get("host", "0.0.0.0"), port), make_handler(capturer))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"網頁：http://<Pi 的 IP>:{port}  （查 IP：hostname -I）")

    pin = (cfg.get("gpio") or {}).get("button_pin")
    if pin is not None:
        try:
            from gpiozero import Button
            btn = Button(pin, bounce_time=0.2)
            btn.when_pressed = lambda: capturer.capture()
            print(f"GPIO 按鈕：BCM {pin}")
        except Exception as e:  # noqa: BLE001
            print(f"（GPIO 按鈕無法使用：{e}）")

    print("Enter = 拍攝，s = 狀態，q = 結束" if sys.stdin.isatty() else "（背景執行：以網頁 / GPIO 操作，Ctrl+C 或 kill 結束）")
    try:
        if not sys.stdin.isatty():
            while True:          # 背景執行：等 Ctrl+C / kill（time.sleep 被中斷時不會留下鎖的例外）
                time.sleep(1.0)
        while True:
            cmd = input().strip().lower()
            if cmd == "q":
                break
            if cmd == "s":
                print(json.dumps(capturer.status(), ensure_ascii=False, indent=1, default=str))
            else:
                capturer.capture()
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        # 收尾（關閉網頁、相機、寫 session_summary.json）期間不再被 Ctrl+C / kill 中斷
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if server:
            server.shutdown()
        capturer.stop()
        print(f"\n結束：共 {capturer.group_idx} 組，存於 {session_dir}")
        print("拔電前請執行：sudo shutdown -h now")
    return 0


if __name__ == "__main__":
    sys.exit(main())
