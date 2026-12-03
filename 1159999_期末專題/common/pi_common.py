"""Pi 端共用工具：設定檔、V4L2 控制、相機擷取（保存 MJPEG 原始資料）、供電與儲存檢查。

只依賴 numpy、opencv-python、PyYAML 與系統指令 v4l2-ctl / vcgencmd，
不 import 運算端的程式，方便單獨部署到 Raspberry Pi。
"""
from __future__ import annotations

import collections
import json
import os
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import yaml

try:
    import cv2
except ImportError:  # 讓 --help 等不需要相機的功能仍可執行
    cv2 = None

PROJECT_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = PROJECT_DIR / "config"


# ---------------------------------------------------------------- 設定檔
def load_yaml(path: Path) -> dict:
    with open(path, "r", encoding="utf-8-sig") as f:
        return yaml.safe_load(f) or {}


def load_pi_config(path: Path | None = None) -> dict:
    return load_yaml(path or CONFIG_DIR / "pi.yaml")


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


# ---------------------------------------------------------------- 檔案（每次寫入都 fsync，斷電時最多遺失正在寫的檔案）
def write_bytes_fsync(path: Path, data: bytes) -> None:
    with open(path, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def write_json_fsync(path: Path, obj) -> None:
    write_bytes_fsync(path, json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8"))


def fsync_dir(path: Path) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def check_storage(cfg: dict, allow_non_ssd: bool = False) -> tuple[bool, str, float]:
    """確認 capture_root 位於已掛載的 SSD 上，且剩餘空間足夠。回傳 (ok, 訊息, 剩餘 GB)。"""
    mount = Path(cfg.get("ssd_mount", "/mnt/ssd"))
    root = Path(cfg["capture_root"])
    if not allow_non_ssd and not os.path.ismount(mount):
        return False, f"{mount} 沒有掛載 SSD（請檢查 lsblk -f 與 /etc/fstab）", 0.0
    if not allow_non_ssd and mount not in root.resolve().parents and root.resolve() != mount:
        return False, f"capture_root {root} 不在 SSD {mount} 底下", 0.0
    root.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(root).free / 1e9
    need = float(cfg.get("min_free_gb", 5))
    if free_gb < need:
        return False, f"SSD 剩餘 {free_gb:.1f} GB，低於 {need} GB", free_gb
    return True, f"SSD 剩餘 {free_gb:.1f} GB", free_gb


# ---------------------------------------------------------------- 系統指令
def run_cmd(args: list[str], timeout: float = 5.0) -> tuple[int, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, f"找不到指令 {args[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"{args[0]} 逾時"


# ---------------------------------------------------------------- V4L2 控制項
def v4l2_set(device: str, controls: dict) -> list[str]:
    """依序設定控制項（順序很重要：先關自動，再設數值），回傳錯誤訊息列表。"""
    errors = []
    for name, value in controls.items():
        if value is None:
            continue
        code, out = run_cmd(["v4l2-ctl", "-d", device, "-c", f"{name}={int(value)}"])
        if code != 0:
            errors.append(f"{name}={value}: {out}")
    return errors


def v4l2_get(device: str, names: list[str]) -> dict:
    """讀回控制項目前的值，回傳 {name: int}；讀不到的不列入。"""
    out_vals = {}
    if not names:
        return out_vals
    code, out = run_cmd(["v4l2-ctl", "-d", device, "-C", ",".join(names)])
    for line in out.splitlines():
        m = re.match(r"\s*(\w+):\s*(-?\d+)", line)
        if m:
            out_vals[m.group(1)] = int(m.group(2))
    return out_vals


def profile_camera_overrides(cfg: dict, profile: str | None, cam_id: int | None) -> dict:
    """profiles.<profile>.cameras.<cam_id> 的個別覆寫（例如每台相機自己的 focus_absolute）。"""
    if not profile or cam_id is None:
        return {}
    cams = ((cfg.get("profiles") or {}).get(profile) or {}).get("cameras") or {}
    return dict(cams.get(cam_id) or cams.get(str(cam_id)) or {})


def wanted_controls(cfg: dict, profile: str | None, cam_id: int | None = None) -> dict:
    """要套用的控制項：controls → profiles.<profile>（不含 cameras）→ profiles.<profile>.cameras.<cam_id>。"""
    ctrls = dict(cfg.get("controls") or {})
    if profile:
        profiles = cfg.get("profiles") or {}
        if profile not in profiles:
            raise ValueError(f"config/pi.yaml 沒有對焦設定檔 {profile}（可用：{list(profiles)}）")
        ctrls.update({k: v for k, v in (profiles[profile] or {}).items() if k != "cameras"})
        ctrls.update(profile_camera_overrides(cfg, profile, cam_id))
    return ctrls


def apply_controls(device: str, cfg: dict, profile: str | None, cam_id: int | None = None) -> dict:
    """套用共同控制項 + 設定檔（+ 該相機的個別覆寫），讀回比對。回傳 {"wanted", "readback", "errors", "mismatch"}。"""
    wanted = wanted_controls(cfg, profile, cam_id)
    errors = v4l2_set(device, wanted)
    time.sleep(0.2)
    readback = v4l2_get(device, list(wanted))
    mismatch = {k: {"wanted": int(v), "readback": readback.get(k)}
                for k, v in wanted.items() if v is not None and readback.get(k) != int(v)}
    return {"wanted": wanted, "readback": readback, "errors": errors, "mismatch": mismatch}


# ---------------------------------------------------------------- 軟體自動對焦（相機內建 AF 不可靠、也不回報鏡頭位置）
def frame_sharpness(cam: "Camera", t_after: float, n: int = 2, timeout: float = 2.0) -> float | None:
    """t_after 之後 n 張影格的中央清晰度中位數（1/2 尺寸，與 set_controls 掃描相同）。"""
    vals = []
    for f in cam.frames_after(t_after, n, timeout):
        img = decode_reduced(f.data, 2)
        if img is not None:
            vals.append(sharpness(img))
    return float(np.median(vals)) if vals else None


def software_autofocus(cams: list, coarse_step: int = 50, fine_half: int = 40, fine_step: int = 5,
                       settle_s: float = 0.7, vmin: int = 0, vmax: int = 1023, progress=None) -> dict:
    """以對比度掃描找出每台相機最清晰的 focus_absolute，並鎖定在該值（手動對焦）。

    粗掃 vmin..vmax（間隔 coarse_step，所有相機同步移動）→ 各相機在最佳值 ±fine_half 細掃（間隔 fine_step）
    → 設定為最佳值並驗證。progress(done, total, text) 用於回報進度。
    回傳 {cam_id: {"best", "peak_sharpness", "final_sharpness", "coarse": [[v, s]], "fine": [[v, s]], "warnings"}}。
    """
    for c in cams:
        v4l2_set(c.device, {"focus_automatic_continuous": 0})
    coarse = list(range(vmin, vmax + 1, coarse_step))
    curves: dict[int, dict[str, list]] = {c.cam_id: {"coarse": [], "fine": []} for c in cams}
    fine_lists: dict[int, list[int]] = {}

    def measure(values: dict[int, int], kind: str, extra: float = 0.0) -> None:
        for c in cams:
            if c.cam_id in values:
                v4l2_set(c.device, {"focus_absolute": values[c.cam_id]})
        time.sleep(settle_s + extra)
        t = time.monotonic()
        for c in cams:
            if c.cam_id in values:
                curves[c.cam_id][kind].append([values[c.cam_id], frame_sharpness(c, t)])

    def best_of(cid: int) -> tuple[int, float]:
        pts = [p for k in ("coarse", "fine") for p in curves[cid][k] if p[1] is not None]
        v, s = max(pts, key=lambda p: p[1]) if pts else (vmin, 0.0)
        return int(v), float(s)

    total = len(coarse)
    for i, v in enumerate(coarse):
        measure({c.cam_id: v for c in cams}, "coarse", extra=0.8 if i == 0 else 0.0)
        if progress:
            progress(i + 1, total + 2 * fine_half // fine_step + 2, f"粗掃 focus={v}")
    for c in cams:
        b, _ = best_of(c.cam_id)
        fine_lists[c.cam_id] = [v for v in range(max(vmin, b - fine_half), min(vmax, b + fine_half) + 1, fine_step)]
    n_fine = max(len(v) for v in fine_lists.values())
    for i in range(n_fine):
        measure({cid: lst[i] for cid, lst in fine_lists.items() if i < len(lst)}, "fine", extra=0.8 if i == 0 else 0.0)
        if progress:
            progress(total + i + 1, total + n_fine + 1, "細掃 " + "、".join(
                f"cam{cid}={lst[i]}" for cid, lst in fine_lists.items() if i < len(lst)))

    result = {}
    best = {c.cam_id: best_of(c.cam_id) for c in cams}
    for c in cams:   # 從略遠處回到最佳值，再驗證
        v4l2_set(c.device, {"focus_absolute": max(vmin, best[c.cam_id][0] - fine_half)})
    time.sleep(settle_s)
    for c in cams:
        v4l2_set(c.device, {"focus_absolute": best[c.cam_id][0]})
    time.sleep(settle_s + 0.5)
    t = time.monotonic()
    for c in cams:
        v, peak = best[c.cam_id]
        final = frame_sharpness(c, t, n=3)
        coarse_vals = [s for _, s in curves[c.cam_id]["coarse"] if s is not None]
        warns = []
        if coarse_vals and peak < 3 * min(coarse_vals):
            warns.append("清晰度曲線太平（畫面中央缺少紋理或物體太遠），結果可能不可靠")
        if v in (vmin, vmax):
            warns.append(f"最佳值在掃描邊界 {v}，物體可能超出對焦範圍")
        if final is not None and peak > 0 and final < 0.85 * peak:
            warns.append(f"鎖定後清晰度 {final:.0f} 低於掃描峰值 {peak:.0f} 的 85%（物體或相機移動？），建議重做")
        readback = v4l2_get(c.device, ["focus_absolute"]).get("focus_absolute")
        if readback != v:
            warns.append(f"focus_absolute 讀回 {readback}，與設定 {v} 不同")
        result[c.cam_id] = {"best": v, "peak_sharpness": round(peak, 1),
                            "final_sharpness": round(final, 1) if final is not None else None,
                            "readback": readback, "coarse": curves[c.cam_id]["coarse"],
                            "fine": curves[c.cam_id]["fine"], "warnings": warns}
    if progress:
        progress(1, 1, "完成")
    return result


def write_profile_camera_controls(path: Path, profile: str, per_cam: dict[int, dict], note: str = "") -> None:
    """把每台相機的控制項寫入 pi.yaml 的 profiles.<profile>.cameras（以文字方式修改，保留其他內容與註解）。

    寫入後重新讀取驗證；驗證失敗時還原原檔並丟出錯誤。
    """
    path = Path(path)
    original = path.read_text(encoding="utf-8-sig")
    lines = original.splitlines()

    def indent(s: str) -> int:
        return len(s) - len(s.lstrip(" "))

    def block_end(start: int, parent_indent: int) -> int:
        """start 行之後第一個縮排 <= parent_indent 的非空白、非註解行。"""
        for j in range(start + 1, len(lines)):
            s = lines[j]
            if s.strip() and not s.lstrip().startswith("#") and indent(s) <= parent_indent:
                return j
        return len(lines)

    p_idx = next((i for i, s in enumerate(lines) if re.match(r"^profiles:\s*(#.*)?$", s)), None)
    if p_idx is None:
        raise ValueError(f"{path} 沒有 profiles 區塊")
    p_end = block_end(p_idx, 0)
    prof_idx = next((i for i in range(p_idx + 1, p_end)
                     if re.match(rf"^\s+{re.escape(profile)}:\s*(#.*)?$", lines[i])), None)
    if prof_idx is None:
        raise ValueError(f"{path} 的 profiles 沒有 {profile}")
    pi_ = indent(lines[prof_idx])
    prof_end = block_end(prof_idx, pi_)
    child = pi_ + 2
    for i in range(prof_idx + 1, prof_end):   # 實際的子項縮排
        if lines[i].strip() and not lines[i].lstrip().startswith("#"):
            child = indent(lines[i])
            break
    pad = " " * child
    comment = "# 各相機個別覆寫" + (f"（{note}）" if note else "")
    new_block = [f"{pad}cameras:".ljust(39) + comment]
    for cid in sorted(per_cam):
        body = ", ".join(f"{k}: {int(v)}" for k, v in per_cam[cid].items())
        new_block.append(f"{pad}  {cid}: {{{body}}}")
    cam_idx = next((i for i in range(prof_idx + 1, prof_end)
                    if indent(lines[i]) == child and re.match(r"^\s*cameras:", lines[i])), None)
    if cam_idx is not None:
        cam_end = block_end(cam_idx, child)
        while cam_end > cam_idx + 1 and not lines[cam_end - 1].strip():   # 保留區塊後的空行
            cam_end -= 1
        lines[cam_idx:cam_end] = new_block
    else:
        last = max([i for i in range(prof_idx, prof_end) if lines[i].strip()] or [prof_idx])
        lines[last + 1:last + 1] = new_block

    text = "\n".join(lines) + "\n"
    tmp = path.with_name(path.name + ".tmp")
    write_bytes_fsync(tmp, text.encode("utf-8"))
    try:
        cfg = load_yaml(tmp)
        for cid, ctrls in per_cam.items():
            got = profile_camera_overrides(cfg, profile, int(cid))
            if any(int(got.get(k, -10**9)) != int(v) for k, v in ctrls.items()):
                raise ValueError(f"驗證失敗：cam{cid} 讀回 {got}")
        if yaml.safe_load(original) and set(cfg) != set(yaml.safe_load(original)):
            raise ValueError("驗證失敗：寫入後頂層設定項目改變")
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, path)
    fsync_dir(path.parent)


# ---------------------------------------------------------------- 供電、溫度
THROTTLE_BITS = {
    0: "目前電壓不足", 1: "目前 CPU 頻率受限", 2: "目前降頻", 3: "目前達溫度軟限制",
    16: "曾經電壓不足", 17: "曾經 CPU 頻率受限", 18: "曾經降頻", 19: "曾經達溫度軟限制",
}


def get_throttled() -> int | None:
    code, out = run_cmd(["vcgencmd", "get_throttled"])
    m = re.search(r"0x([0-9a-fA-F]+)", out)
    return int(m.group(1), 16) if code == 0 and m else None


def decode_throttled(value: int | None) -> list[str]:
    if value is None:
        return ["無法讀取（vcgencmd 不可用）"]
    return [text for bit, text in THROTTLE_BITS.items() if value & (1 << bit)]


def undervoltage_now(value: int | None) -> bool:
    return value is not None and bool(value & 1)


def read_temp_c() -> float | None:
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text().strip()) / 1000.0
    except (OSError, ValueError):
        code, out = run_cmd(["vcgencmd", "measure_temp"])
        m = re.search(r"([\d.]+)", out)
        return float(m.group(1)) if m else None


def read_pmic() -> dict:
    """vcgencmd pmic_read_adc：輸入電壓 EXT5V 與 PMIC 各電源軌的功耗總和。

    注意：USB 周邊（相機、SSD）的耗電不經過這些電源軌，不包含在 rails_w 內；整機功耗請用 USB 電流表量測。
    """
    code, out = run_cmd(["vcgencmd", "pmic_read_adc"])
    if code != 0:
        return {}
    amps, volts = {}, {}
    for line in out.splitlines():
        m = re.match(r"\s*(\S+)_([AV])\s+\w+\(\d+\)=([\d.]+)", line)
        if m:
            (amps if m.group(2) == "A" else volts)[m.group(1)] = float(m.group(3))
    rails_w = sum(amps[k] * volts[k] for k in amps if k in volts)
    return {"ext5v_v": volts.get("EXT5V"), "rails_w": round(rails_w, 3)}


def read_cpu_times() -> tuple[int, int]:
    """回傳 (idle, total)，用兩次取樣的差計算 CPU 使用率。"""
    with open("/proc/stat") as f:
        vals = [int(v) for v in f.readline().split()[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return idle, sum(vals)


def read_mem_used_mb() -> float | None:
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0])
        return (info["MemTotal"] - info["MemAvailable"]) / 1024.0
    except (OSError, KeyError, ValueError):
        return None


# ---------------------------------------------------------------- JPEG
def is_valid_jpeg(data: bytes) -> bool:
    """MJPEG 影格完整性：開頭 SOI（FFD8），後半段有 EOI（FFD9；部分相機會在 EOI 後補 0）。"""
    if len(data) < 1024 or data[:2] != b"\xff\xd8":
        return False
    return data.rfind(b"\xff\xd9") > len(data) // 2


def decode_reduced(data: bytes, factor: int = 4):
    """快速解碼成 1/factor 尺寸（2、4、8），預覽與清晰度檢查用。"""
    flag = {1: cv2.IMREAD_COLOR, 2: cv2.IMREAD_REDUCED_COLOR_2,
            4: cv2.IMREAD_REDUCED_COLOR_4, 8: cv2.IMREAD_REDUCED_COLOR_8}[factor]
    return cv2.imdecode(np.frombuffer(data, np.uint8), flag)


def sharpness(img) -> float:
    """畫面中央 50% 區域的 Laplacian 變異數（越大越清晰）。"""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = g.shape
    roi = g[h // 4: 3 * h // 4, w // 4: 3 * w // 4]
    return float(cv2.Laplacian(roi, cv2.CV_64F).var())


# ---------------------------------------------------------------- 相機（背景執行緒持續讀取，保留最近幾張）
Frame = collections.namedtuple("Frame", "t_mono t_wall data raw")


class Camera(threading.Thread):
    """以 OpenCV V4L2 讀取 MJPEG 原始資料（CAP_PROP_CONVERT_RGB = 0），不解碼。

    若後端不支援原始資料輸出（拿到已解碼的影像），改以 JPEG 品質 95 壓縮並標記 raw=False。
    """

    def __init__(self, cam_id: int, device: str, stream: dict, ring_size: int = 6,
                 reconnect_after_s: float = 2.0):
        super().__init__(daemon=True)
        self.cam_id = cam_id
        self.device = device
        self.stream = stream
        self.reconnect_after_s = reconnect_after_s
        self.ring: collections.deque[Frame] = collections.deque(maxlen=ring_size)
        self.cond = threading.Condition()
        self.cap = None
        self.running = True
        self.frames = 0
        self.invalid = 0
        self.reconnects = 0
        self.disconnect_events: list[str] = []
        self.last_frame_mono = 0.0
        self.opened_size = None

    # -- 開啟 / 關閉
    def open(self) -> bool:
        if cv2 is None:
            raise RuntimeError("沒有安裝 opencv-python")
        real = os.path.realpath(self.device)
        cap = cv2.VideoCapture(real, cv2.CAP_V4L2)
        if not cap.isOpened():
            return False
        s = self.stream
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*s.get("fourcc", "MJPG")))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(s["width"]))
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(s["height"]))
        cap.set(cv2.CAP_PROP_FPS, int(s.get("fps", 30)))
        cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
        self.opened_size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        self.cap = cap
        return True

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def stop(self) -> None:
        self.running = False

    # -- 讀取迴圈
    def _to_bytes(self, frame) -> tuple[bytes | None, bool]:
        if frame is None:
            return None, False
        if frame.ndim == 1 or (frame.ndim == 2 and frame.shape[0] == 1):
            return frame.reshape(-1).tobytes(), True
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        return (buf.tobytes(), False) if ok else (None, False)

    def run(self) -> None:
        if self.cap is None and not self.open():
            self.disconnect_events.append(f"{now_iso()} 無法開啟 {self.device}")
        while self.running:
            if self.cap is None:
                time.sleep(0.5)
                if self.open():
                    self.reconnects += 1
                continue
            ok, frame = self.cap.read()
            t = time.monotonic()
            if ok:
                data, raw = self._to_bytes(frame)
                if data is not None and is_valid_jpeg(data):
                    with self.cond:
                        self.ring.append(Frame(t, time.time(), data, raw))
                        self.frames += 1
                        self.last_frame_mono = t
                        self.cond.notify_all()
                    continue
                self.invalid += 1
            if self.last_frame_mono and t - self.last_frame_mono > self.reconnect_after_s:
                self.disconnect_events.append(f"{now_iso()} 超過 {self.reconnect_after_s}s 沒有影格，重新開啟")
                self.close()
                self.last_frame_mono = time.monotonic()
            elif not ok:
                time.sleep(0.01)
        self.close()

    # -- 取影格
    def latest(self) -> Frame | None:
        with self.cond:
            return self.ring[-1] if self.ring else None

    def frames_after(self, t_mono: float, n: int, timeout: float) -> list[Frame]:
        """等待時間戳晚於 t_mono 的 n 張影格（逾時則回傳目前已收到的）。"""
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                got = [f for f in self.ring if f.t_mono > t_mono]
                if len(got) >= n:
                    return got[:n]
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return got
                self.cond.wait(remaining)

    def wait_first_frame(self, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.latest() is not None:
                return True
            time.sleep(0.05)
        return False


def pick_synchronized(candidates: dict[int, list[Frame]]) -> tuple[dict[int, Frame], float]:
    """從每台相機的候選影格中，挑出時間差最小的組合。回傳 ({cam: Frame}, 時間差 ms)。"""
    ids = sorted(candidates)
    ref_id = ids[0]
    best, best_skew = None, float("inf")
    for ref in candidates[ref_id]:
        combo = {ref_id: ref}
        for cid in ids[1:]:
            combo[cid] = min(candidates[cid], key=lambda f: abs(f.t_mono - ref.t_mono))
        ts = [f.t_mono for f in combo.values()]
        skew = (max(ts) - min(ts)) * 1000.0
        if skew < best_skew:
            best, best_skew = combo, skew
    return best or {}, best_skew


def open_cameras(cfg: dict, cam_ids: list[int] | None = None, devices: list[str] | None = None) -> list[Camera]:
    """依 config/pi.yaml 開啟相機並啟動讀取執行緒。devices 指定時改用這些裝置（測試 4 台用）。"""
    cap_cfg = cfg.get("capture") or {}
    if devices:
        specs = [{"id": i, "device": d} for i, d in enumerate(devices)]
    else:
        specs = [c for c in cfg["cameras"] if cam_ids is None or int(c["id"]) in cam_ids]
    cams = []
    for c in specs:
        cam = Camera(int(c["id"]), c["device"], cfg["stream"], int(cap_cfg.get("ring_size", 6)),
                     float(cap_cfg.get("reconnect_after_s", 2.0)))
        if not os.path.exists(c["device"]):
            raise FileNotFoundError(f"cam{c['id']} 裝置不存在：{c['device']}（檢查 USB 是否插好、插孔是否正確）")
        if not cam.open():
            raise RuntimeError(f"cam{c['id']} 無法開啟：{c['device']}")
        cam.start()
        cams.append(cam)
    return cams


def stop_cameras(cams: list[Camera]) -> None:
    for c in cams:
        c.stop()
    for c in cams:
        c.join(timeout=2.0)


def list_usb_video_devices() -> list[str]:
    """列出所有 USB 相機的擷取節點（by-path 的 video-index0，依實體路徑去重）。"""
    seen, out = set(), []
    for p in sorted(Path("/dev/v4l/by-path").glob("*usb-*video-index0")):
        real = os.path.realpath(p)
        if real not in seen:
            seen.add(real)
            out.append(str(p))
    return out


# ---------------------------------------------------------------- ChArUco（標定模式顯示角點數）
class BoardCounter:
    """依 config/board.yaml 偵測 ChArUco 角點數（只用於拍攝時的提示）。"""

    def __init__(self, board_yaml: Path):
        b = load_yaml(board_yaml)
        dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, b["dictionary"]))
        board = cv2.aruco.CharucoBoard((int(b["squares_x"]), int(b["squares_y"])),
                                       float(b["square_length_mm"]), float(b["marker_length_mm"]), dictionary)
        board.setLegacyPattern(bool(b.get("legacy_pattern", False)))
        self.detector = cv2.aruco.CharucoDetector(board)
        self.max_corners = (int(b["squares_x"]) - 1) * (int(b["squares_y"]) - 1)

    def count(self, img) -> int:
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        _, ids, _, _ = self.detector.detectBoard(g)
        return 0 if ids is None else int(len(ids))
