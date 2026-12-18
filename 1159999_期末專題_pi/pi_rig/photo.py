"""拍照與標定拍攝（PLAN.md 第 6.1、6.2、7.3、10.13 節）。

<storage.root>/photo/<scene>/<session>/          拍照（session.json 的 mode: "scene"）
<storage.root>/calib/<profile>/<session>/        標定（mode: "calib"、scene: "calib_<profile>"；另有 calib/ 計算結果）
  session.json、session_resume_<時間>.json、group_xxxxx/{<影像>.jpg, group.json}、
  notes.txt、session_summary.json、SHA256SUMS

session 的共用部分（PhotoSession）與相機部分分開：
- QuadShot（B0397，P5b 起拍照用）：觸發後的下一張 4 合 1 存成 quad.jpg；session.json 加 format_version 2、
  camera B0397、quad 與 4 顆邏輯相機的切格位置（cameras[].rect）。
  待重拍：這張的 metadata 中曝光、增益、白平衡（鎖定時）和設定相對差 > 2%，或對不到 metadata。
- UsbShot（USB，P1–P3 的格式同原資料夾 S5；P5c 前標定仍用，P5d 後刪）：兩台挑時間差最小的影格存成
  cam0.jpg、cam1.jpg。待重拍：時間差 > capture.max_skew_ms、對焦讀回與設定不同。

共用：
- 每張原始 bytes 寫檔並 fsync（不解碼、不重新壓縮；EOI 之後的 0 填充保留）。
- 電壓不足標記待重拍；連續 power.stop_after_undervoltage 組電壓不足時，這個 session 停止拍攝。待重拍的組照樣保存。
- 標定（同 S5 --mode calib）：每組數每張的 ChArUco 角點（1/2 尺寸解碼），寫入 group.json 的 charuco_corners；
  角點不足時列出原因，但不標記待重拍（標定計算時自行判斷是否採用）。
- 結束時寫 session_summary.json 與 SHA256SUMS（sha256sum 格式；不含 SHA256SUMS 本身與 notes.txt）。

程式來源：
  ① Python 標準函式庫 hashlib、json、re、threading、time
  ② pick_synchronized 複製自原資料夾 common/pi_common.py（只把 lambda 的迴圈變數改成預設參數綁定，結果相同）；
     拍一組的流程、group.json / session.json / session_summary.json 的欄位、標定模式的角點數移植自原資料夾
     S5/capture_rig.py（Capturer）；本專題 quadcam.py 的 tile_rect、controls_mismatch
  ③ 自行撰寫：網頁上開始 / 結束 / 接續 session、SHA256SUMS、場景與 session 名稱檢查、照片與標定共用同一個類別、
     QuadShot（P5b，2026-12-18）
P5b（2026-12-18）：相機部分拆成 QuadShot 與 UsbShot；拍照改用 B0397。
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from pi_rig import __version__
from pi_rig.cameras import Frame, decode_reduced, now_iso
from pi_rig.config import wanted_controls
from pi_rig.quadcam import MODEL, controls_mismatch, tile_rect
from pi_rig.storage import check_storage, fsync_dir, safe_path, write_bytes_fsync, write_json_fsync
from pi_rig.system import decode_throttled, get_throttled, read_temp_c, undervoltage_now

PHOTO_DIR = "photo"
CALIB_DIR = "calib"
VIDEO_DIR = "video"
KINDS = (PHOTO_DIR, CALIB_DIR, VIDEO_DIR)             # storage.root 之下的種類資料夾（檔案區）
MODES = {PHOTO_DIR: "scene", CALIB_DIR: "calib"}      # 拍照 session 的種類與 session.json 的 mode（同 S5）
SUMS_NAME = "SHA256SUMS"
NOTES_NAME = "notes.txt"
SUMMARY_NAME = "session_summary.json"
SCENE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
SESSION_RE = re.compile(r"^\d{8}_\d{6}$")
GROUP_RE = re.compile(r"^group_(\d{5,})$")
QUAD_FORMAT = 2                                       # session.json 的 format_version（沒有這個欄位 = USB）
QUAD_FILE = "quad.jpg"
CHECK_KEYS = ("AwbEnable", "ExposureTime", "AnalogueGain", "ColourGains")   # 讀回檢查與接續比對的設定


class CaptureError(RuntimeError):
    """拍照被拒絕或失敗（訊息顯示在網頁上）。"""


def check_scene_name(scene: str) -> str:
    scene = (scene or "").strip()
    if not SCENE_RE.match(scene):
        raise CaptureError(f"場景名稱 {scene!r} 不合規則：英數字、_、-，1–64 字，第一個字是英數字")
    return scene


def check_session_name(session: str) -> str:
    if not SESSION_RE.match(session or ""):
        raise CaptureError(f"session 名稱 {session!r} 不合規則（YYYYMMDD_HHMMSS）")
    return session


def check_kind(kind: str) -> str:
    if kind not in KINDS:
        raise CaptureError(f"種類 {kind!r} 不合規則（{'、'.join(KINDS)}）")
    return kind


def check_photo_kind(kind: str) -> str:
    """拍照 session 只能是 photo 或 calib（錄影由 recorder.py 處理）。"""
    if kind not in MODES:
        raise CaptureError(f"拍照 session 的種類 {kind!r} 不合規則（{'、'.join(MODES)}）")
    return kind


def session_location(kind: str, scene: str, profile: str | None) -> tuple[str, str]:
    """(種類資料夾下的資料夾名稱, session.json 的 scene)。

    拍照：兩者都是場景名稱；標定：設定檔名稱與 calib_<設定檔>（同 S5）。
    """
    if check_photo_kind(kind) == PHOTO_DIR:
        s = check_scene_name(scene)
        return s, s
    if not profile:
        raise CaptureError("沒有套用設定檔，無法標定（內參與設定檔的對焦值綁定）")
    p = check_scene_name(profile)
    return p, f"calib_{p}"


# ---------------------------------------------------------------- 同步挑影格
def pick_synchronized(candidates: dict[int, list[Frame]]) -> tuple[dict[int, Frame], float]:
    """從每台相機的候選影格中，挑出時間差最小的組合。回傳 ({cam: Frame}, 時間差 ms)。"""
    # [引用] 原資料夾 common/pi_common.py pick_synchronized：以第一台的每張為基準，其他台取時間最接近的一張
    ids = sorted(candidates)
    ref_id = ids[0]
    best, best_skew = None, float("inf")
    for ref in candidates[ref_id]:
        combo = {ref_id: ref}
        for cid in ids[1:]:   # 唯一的改動：ref 以預設參數綁定（ruff B023），結果相同（測試對照原版）
            combo[cid] = min(candidates[cid], key=lambda f, r=ref: abs(f.t_mono - r.t_mono))
        ts = [f.t_mono for f in combo.values()]
        skew = (max(ts) - min(ts)) * 1000.0
        if skew < best_skew:
            best, best_skew = combo, skew
    return best or {}, best_skew


# ---------------------------------------------------------------- SHA256SUMS
def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()  # [引用] Python hashlib：SHA-256
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def write_sha256sums(session_dir: Path) -> int:
    """session 內所有檔案（不含 SHA256SUMS、notes.txt）的 sha256sum 格式清單；回傳檔案數。"""
    files = sorted(p for p in session_dir.rglob("*")
                   if p.is_file() and not p.is_symlink() and p.name not in (SUMS_NAME, NOTES_NAME))
    # [引用] GNU coreutils sha256sum 的輸出格式：「<hash>  <路徑>」（伺服器 ingest 的 read_sums 讀取）
    lines = [f"{sha256_file(p)}  {p.relative_to(session_dir).as_posix()}" for p in files]
    write_bytes_fsync(session_dir / SUMS_NAME, ("\n".join(lines) + "\n").encode("utf-8"))
    return len(lines)


# ---------------------------------------------------------------- 相機部分
def _check_values(controls: Mapping[str, Any]) -> dict[str, Any]:
    return {k: controls[k] for k in CHECK_KEYS if k in controls}


def controls_differ(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    """兩組設定（曝光、增益、白平衡）不同的項目：AwbEnable 要相同，數值相對差 ≤ 2%（同讀回檢查）。"""
    def awb(c: Mapping[str, Any]) -> str:
        return "自動" if c.get("AwbEnable") else "鎖定"

    out = [f"白平衡 {awb(old)} → {awb(new)}"] if bool(old.get("AwbEnable")) != bool(new.get("AwbEnable")) else []
    for k in CHECK_KEYS[1:]:
        a, b = old.get(k), new.get(k)
        if (a is None) != (b is None) or (a is not None and controls_mismatch({k: a}, {k: b})):
            out.append(f"{k} {a} → {b}")
    return out


class QuadShot:
    """B0397（PLAN.md 第 10.13 節）：觸發後的下一張 4 合 1 存成 quad.jpg，讀回這張的曝光、增益、白平衡。

    rotation：顯示旋轉（目前畫面用的值，記在 session.json；檔案頁的縮圖依此轉正）。
    """

    usb = False

    def __init__(self, cfg: dict[str, Any], quad: Any, rotation: Mapping[int, int] | None = None):
        self.cfg = cfg
        self.quad = quad
        q = cfg["quadcam"]
        self.tiles = {int(k): [int(x) for x in v] for k, v in q["tiles"].items()}
        rot = q["display_rotation"] if rotation is None else rotation
        self.rotation = {int(k): int(v) for k, v in rot.items()}

    def session_fields(self) -> dict[str, Any]:
        info = self.quad.info()
        size = info["size"]
        wanted = self.quad.wanted
        rb = self.quad.readback()
        return {"format_version": QUAD_FORMAT, "camera": MODEL,
                "quad": {k: info[k] for k in ("size", "tile", "bit_depth", "frame_duration_us", "expected_fps",
                                              "jpeg_quality")}
                | {"tiles": {str(k): v for k, v in sorted(self.tiles.items())},
                   "display_rotation": {str(k): v for k, v in sorted(self.rotation.items())}},
                "cameras": [{"id": rx, "name": f"RX{rx}", "tile": pos, "rect": list(tile_rect(pos, size))}
                            for rx, pos in sorted(self.tiles.items())],
                "controls": {"wanted": wanted, "readback": rb, "mismatch": controls_mismatch(wanted, rb)}}

    def check_resume(self, first: dict[str, Any]) -> None:
        if first.get("format_version") != QUAD_FORMAT:
            raise CaptureError("這是 USB 相機的 session，不能用 B0397 接續；請開新的 session")
        diff = controls_differ(_check_values((first.get("controls") or {}).get("wanted") or {}),
                               _check_values(self.quad.wanted))
        if diff:
            raise CaptureError("相機設定和這個 session 不同（" + "、".join(diff) + "）；請開新的 session")

    def grab(self) -> dict[str, Frame]:
        """觸發後收到的第 1 張（決定 1）；沒有影格時 CaptureError。回傳 {檔名主幹: Frame}。"""
        timeout = float(self.cfg["capture"]["timeout_s"])
        fs = self.quad.frames_after(time.monotonic(), 1, timeout)
        if not fs:
            raise CaptureError(f"B0397 {timeout:g} 秒內沒有影格，本組未存檔")
        return {"quad": fs[0]}

    @staticmethod
    def entry(name: str, f: Frame) -> dict[str, Any]:
        return {"cam": name, "file": f"{name}.jpg", "t_mono": f.t_mono, "t_wall": f.t_wall, "t_sensor": f.t_buf,
                "bytes": len(f.data), "raw_mjpeg": f.raw}

    def check(self, frames: dict[str, Frame], info: dict[str, Any], reasons: list[str]) -> None:
        """讀回檢查（決定 2）：這張的 metadata 和設定相對差 > 2%，或對不到 metadata → 待重拍。"""
        if not self.cfg["capture"].get("controls_check", True):
            return
        wanted = _check_values(self.quad.wanted)
        md = self.quad.metadata_for(frames["quad"])
        info["controls_wanted"] = wanted
        if md is None:
            info["controls_readback"] = None
            reasons.append("讀不到這張的相機設定（metadata）")
            return
        rb = self.quad.readback(md)
        info["controls_readback"] = rb
        bad = controls_mismatch(wanted, rb)
        if bad:
            reasons.append("相機設定讀回不同：" + "、".join(bad))

    def summary(self) -> dict[str, Any]:
        info = self.quad.info()
        return {"quad": {k: info.get(k) for k in ("start_retries", "restarts", "events")}}


class UsbShot:
    """USB 相機（P1–P3，格式同原資料夾 S5）：兩台挑時間差最小的影格，對焦讀回。P5c 前標定仍用，P5d 後刪。"""

    usb = True

    def __init__(self, cfg: dict[str, Any], cams: list[Any], profile: str | None):
        self.cfg = cfg
        self.cams = cams
        self.profile = profile
        self.focus_wanted = {c.cam_id: wanted_controls(cfg, profile, c.cam_id).get("focus_absolute") for c in cams}
        self.skew = 0.0                                   # 最近一組的時間差（ms；grab 時算）

    def session_fields(self) -> dict[str, Any]:
        controls = {}
        for c in self.cams:
            wanted = wanted_controls(self.cfg, self.profile, c.cam_id)
            rb = c.get_controls(list(wanted))
            mismatch = {k: {"wanted": int(v), "readback": rb.get(k)} for k, v in wanted.items()
                        if v is not None and rb.get(k) != int(v)}
            controls[f"cam{c.cam_id}"] = {"wanted": wanted, "readback": rb, "errors": [], "mismatch": mismatch}
        return {"stream": self.cfg["stream"],
                "cameras": [{"id": c.cam_id, "name": getattr(c, "cam_name", ""), "device": c.device,
                             "opened_size": c.opened_size} for c in self.cams],
                "controls": controls}

    def check_resume(self, first: dict[str, Any]) -> None:
        if first.get("format_version") is not None:
            raise CaptureError("這是 B0397 的 session，不能用 USB 相機接續；請開新的 session")
        old = {k: (v.get("wanted") or {}).get("focus_absolute") for k, v in (first.get("controls") or {}).items()}
        diff = [f"cam{i} {old[f'cam{i}']} → {fv}" for i, fv in self.focus_wanted.items()
                if f"cam{i}" in old and old[f"cam{i}"] != fv]
        if diff:
            raise CaptureError("對焦設定和這個 session 不同（" + "、".join(diff) + "）；請開新的 session")

    def grab(self) -> dict[str, Frame]:
        cap = self.cfg["capture"]
        t_trig = time.monotonic()
        n, timeout = int(cap["frames_after_trigger"]), float(cap["timeout_s"])
        cands = {c.cam_id: c.frames_after(t_trig, n, timeout) for c in self.cams}
        missing = [cid for cid, fs in cands.items() if not fs]
        if missing:
            raise CaptureError(f"相機 {missing} 沒有影格（檢查 USB 連線），本組未存檔")
        frames, self.skew = pick_synchronized(cands)
        return {f"cam{cid}": f for cid, f in sorted(frames.items())}

    @staticmethod
    def entry(name: str, f: Frame) -> dict[str, Any]:
        return {"cam": int(name[3:]), "file": f"{name}.jpg", "t_mono": f.t_mono, "t_wall": f.t_wall,
                "bytes": len(f.data), "raw_mjpeg": f.raw}

    def check(self, frames: dict[str, Frame], info: dict[str, Any], reasons: list[str]) -> None:
        cap = self.cfg["capture"]
        info["skew_ms"] = round(self.skew, 2)
        if self.skew > float(cap["max_skew_ms"]):
            reasons.append(f"時間差 {self.skew:.1f} ms")
        if cap["focus_check"]:
            fb, bad = {}, []
            for c in self.cams:
                want = self.focus_wanted.get(c.cam_id)
                got = c.get_controls(["focus_absolute"]).get("focus_absolute")
                fb[f"cam{c.cam_id}"] = got
                if want is not None and got != int(want):
                    bad.append(f"cam{c.cam_id} 讀回 {got}（設定 {want}）")
            info["focus_readback"] = fb
            info["focus_wanted"] = {f"cam{k}": v for k, v in self.focus_wanted.items()}
            if bad:
                reasons.append("對焦值與設定不同：" + "、".join(bad))

    def summary(self) -> dict[str, Any]:
        return {f"cam{c.cam_id}": list(getattr(c, "disconnect_events", [])) for c in self.cams}


def make_shot(cfg: dict[str, Any], camera: Any, profile: str | None,
              rotation: Mapping[int, int] | None = None) -> QuadShot | UsbShot:
    """camera 是 USB 相機的 list → UsbShot；否則（B0397）→ QuadShot。"""
    if isinstance(camera, list | tuple):
        return UsbShot(cfg, list(camera), profile)
    return QuadShot(cfg, camera, rotation)


# ---------------------------------------------------------------- session
class PhotoSession:
    """一個拍照或標定 session：start() 新建、resume() 接續；capture() 拍一組；end() 結束。

    kind：photo（拍照）或 calib（標定）。counter：標定時數 ChArUco 角點的物件（calib.BoardCounter），有 count(img)。
    camera：B0397（QuadCamera）或 USB 相機的 list（make_shot）；rotation：B0397 的顯示旋轉（None = 設定檔的值）。
    """

    def __init__(self, cfg: dict[str, Any], camera: Any, profile: str | None, session_dir: Path,
                 scene: str, *, kind: str = PHOTO_DIR, counter: Any = None, min_corners: int = 6,
                 rotation: Mapping[int, int] | None = None,
                 throttled: Callable[[], int | None] = get_throttled,
                 temp: Callable[[], float | None] = read_temp_c):
        self.cfg = cfg
        self.shot = make_shot(cfg, camera, profile, rotation)
        self.profile = profile
        self.session_dir = session_dir
        self.scene = scene
        self.session = session_dir.name
        self.kind = check_photo_kind(kind)
        self.mode = MODES[kind]
        self.folder = session_dir.parent.name             # 拍照：場景名稱；標定：設定檔名稱
        self.rel = f"{kind}/{self.folder}/{self.session}"   # 相對於 storage.root（網頁與檔案區用）
        self.counter = counter
        self.min_corners = int(min_corners)
        self._throttled = throttled
        self._temp = temp
        self._lock = threading.Lock()
        self.group_idx = max([int(m.group(1)) for p in session_dir.iterdir()
                              if p.is_dir() and (m := GROUP_RE.match(p.name))] or [0])
        self.n_ok = 0
        self.n_retake = 0
        self.uv_streak = 0
        self.stopped_reason = ""
        self.ended = False
        self.last: dict[str, Any] | None = None
        self.t_start = time.monotonic()

    # -- 建立
    @staticmethod
    def kind_root(cfg: dict[str, Any], kind: str = PHOTO_DIR) -> Path:
        return safe_path(cfg["storage"]["root"], check_photo_kind(kind))

    @classmethod
    def start(cls, cfg: dict[str, Any], camera: Any, profile: str | None, scene: str, *,
              kind: str = PHOTO_DIR, **kw: Any) -> PhotoSession:
        """開新的 session。標定時 scene 不使用（資料夾是設定檔名稱，scene 是 calib_<設定檔>）。"""
        folder, scene = session_location(kind, scene, profile)
        _require_storage(cfg)
        d = safe_path(cls.kind_root(cfg, kind), folder, time.strftime("%Y%m%d_%H%M%S"))
        if d.exists():
            raise CaptureError(f"{d.name} 已存在（同一秒內重複開始？），請再按一次")
        d.mkdir(parents=True)
        s = cls(cfg, camera, profile, d, scene, kind=kind, **kw)
        write_json_fsync(d / "session.json", s._session_info())
        fsync_dir(d)
        fsync_dir(d.parent)
        return s

    @classmethod
    def resume(cls, cfg: dict[str, Any], camera: Any, profile: str | None, scene: str, session: str, *,
               kind: str = PHOTO_DIR, **kw: Any) -> PhotoSession:
        """接續已有的 session（組號接著編）。標定時 scene 不使用（用目前的設定檔找資料夾）。

        設定檔要相同；相機設定也要相同（B0397：曝光、增益、白平衡；USB：對焦）。
        """
        folder, scene = session_location(kind, scene, profile)   # 種類不是 photo / calib 時在這裡拒絕
        session = check_session_name(session)
        _require_storage(cfg)
        d = safe_path(cls.kind_root(cfg, kind), folder, session)
        if not (d / "session.json").is_file():
            raise CaptureError(f"沒有 {kind}/{folder}/{session}（或缺少 session.json）")
        first = json.loads((d / "session.json").read_text(encoding="utf-8"))
        if first.get("profile") != profile:
            raise CaptureError(f"這個 session 的設定檔是 {first.get('profile')}，目前是 {profile}；請開新的 session")
        if first.get("mode") != MODES[kind]:
            raise CaptureError(f"這個 session 的 mode 是 {first.get('mode')}，不是 {MODES[kind]}")
        s = cls(cfg, camera, profile, d, scene, kind=kind, **kw)
        s.shot.check_resume(first)
        write_json_fsync(d / f"session_resume_{time.strftime('%Y%m%d_%H%M%S')}.json", s._session_info())
        fsync_dir(d)
        return s

    def _session_info(self) -> dict[str, Any]:
        return {"created": now_iso(), "mode": self.mode, "scene": self.scene, "profile": self.profile,
                "session": self.session, **self.shot.session_fields(),
                "pi_config": self.cfg, "program": f"pi_rig {__version__}"}

    # -- 拍一組
    def capture(self) -> dict[str, Any]:
        """拍一組並存檔；被拒絕時丟出 CaptureError。"""
        pw = self.cfg["power"]
        with self._lock:
            if self.ended:
                raise CaptureError("session 已結束")
            if self.stopped_reason:
                raise CaptureError(f"已停止拍攝：{self.stopped_reason}")
            st = check_storage(self.cfg["storage"])
            if not st.ok:
                raise CaptureError(f"儲存檢查不通過：{st.message}")
            t_trig_wall = time.time()
            frames = self.shot.grab()                      # 沒有影格時丟出 CaptureError，不建資料夾

            self.group_idx += 1
            gname = f"group_{self.group_idx:05d}"
            gdir = self.session_dir / gname
            gdir.mkdir()
            reasons: list[str] = []
            info: dict[str, Any] = {"group": gname, "t_trigger_wall": t_trig_wall, "time": now_iso(), "frames": []}
            for name, f in frames.items():
                entry = self.shot.entry(name, f)
                write_bytes_fsync(gdir / entry["file"], f.data)
                info["frames"].append(entry)
            self.shot.check(frames, info, reasons)       # USB：時間差、對焦；B0397：讀回

            if pw["check_throttled"]:
                thr = self._throttled()
                info["throttled"] = thr
                info["throttled_text"] = decode_throttled(thr)
                if undervoltage_now(thr):
                    self.uv_streak += 1
                    reasons.append("電壓不足")
                else:
                    self.uv_streak = 0
            info["temp_c"] = self._temp()

            if self.counter is not None:   # 標定：數角點（同 S5：1/2 尺寸解碼，只用於提示）
                corners = {}
                for name, f in frames.items():
                    img = decode_reduced(f.data, 2)
                    corners[name] = self.counter.count(img) if img is not None else 0
                info["charuco_corners"] = corners
                if min(corners.values()) < self.min_corners:
                    reasons.append(f"ChArUco 角點不足 {corners}")

            info["retake"] = bool(reasons) and self.mode != "calib"   # 標定的組不標記待重拍（同 S5）
            info["retake_reasons"] = reasons
            write_json_fsync(gdir / "group.json", info)
            fsync_dir(gdir)
            fsync_dir(self.session_dir)

            if reasons:
                self.n_retake += int(info["retake"])
            else:
                self.n_ok += 1
            limit = int(pw["stop_after_undervoltage"])
            if self.uv_streak >= limit:
                self.stopped_reason = f"連續 {self.uv_streak} 組電壓不足（電量將盡或線材問題）"
            self.last = {"group": gname, "skew_ms": info.get("skew_ms"), "readback": info.get("controls_readback"),
                         "retake": info["retake"], "reasons": reasons, "temp_c": info["temp_c"],
                         "corners": info.get("charuco_corners"),
                         "files": [f"{self.rel}/{gname}/{x['file']}" for x in info["frames"]]}
            return {"ok": True, **self.last, "stopped": self.stopped_reason}

    # -- 結束
    def end(self, reason: str = "") -> dict[str, Any]:
        """寫 session_summary.json 與 SHA256SUMS；重複呼叫只寫一次。"""
        with self._lock:
            if self.ended:
                return {}
            self.ended = True
            if reason and not self.stopped_reason:
                self.stopped_reason = reason
            summary = {"ended": now_iso(), "groups_total": self.group_idx, "groups_ok_this_run": self.n_ok,
                       "groups_retake_this_run": self.n_retake, "stopped_reason": self.stopped_reason,
                       "runtime_min": round((time.monotonic() - self.t_start) / 60, 1),
                       "camera_disconnects": self.shot.summary(),
                       "program": f"pi_rig {__version__}"}
            write_json_fsync(self.session_dir / SUMMARY_NAME, summary)
            summary["sha256sums_files"] = write_sha256sums(self.session_dir)
            fsync_dir(self.session_dir)
            return summary

    def discard(self) -> None:
        """不寫結束紀錄就關閉（重新標定：整個資料夾隨後刪除）。"""
        with self._lock:
            self.ended = True

    def info(self) -> dict[str, Any]:
        return {"kind": self.kind, "folder": self.folder, "scene": self.scene, "session": self.session,
                "path": self.rel, "profile": self.profile,
                "groups": self.group_idx, "groups_ok": self.n_ok, "groups_retake": self.n_retake,
                "stopped": self.stopped_reason, "ended": self.ended,
                "runtime_min": round((time.monotonic() - self.t_start) / 60, 1), "last": self.last}


def _require_storage(cfg: dict[str, Any]) -> None:
    st = check_storage(cfg["storage"], write_test=True)
    if not st.ok:
        raise CaptureError(f"儲存檢查不通過：{st.message}")
