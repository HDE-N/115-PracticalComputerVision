"""設定檔 config/pi.yaml：讀取並補預設值、合併控制項、把設定寫回（保留註解）。

程式來源：
  ① PyYAML safe_load / safe_dump（flow style）；Python 標準函式庫 copy、os、re
  ② 移植自原資料夾 common/pi_common.py：load_yaml、profile_camera_overrides、wanted_controls、
     write_profile_camera_controls（改成與該相機既有的鍵合併，未寫到的相機保留）
  ③ 自行撰寫：預設值、必要欄位檢查、quadcam 的檢查與 quad_controls、write_yaml_value

P5a（2026-12-18）：加 quadcam 區塊（B0397）的預設值與檢查、quad_controls、write_yaml_value（寫入一行 `鍵: {…}`）；
  tuning 改成類比增益（刪 USB 對焦掃描的鍵）；wanted_controls（USB）排除設定檔的 controls 鍵（B0397 用）。
"""

from __future__ import annotations

import copy
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from pi_rig.storage import fsync_dir, write_bytes_fsync

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_DIR / "config" / "pi.yaml"

ROTATIONS = (0, 90, 180, 270)
QUAD_RX = (0, 1, 2, 3)

# 各區塊的預設值（pi.yaml 沒寫的鍵用這裡的值；數值同 config/pi.yaml 的說明）
DEFAULTS: dict[str, dict[str, Any]] = {
    "quadcam": {
        "sensor": [4056, 3040], "bit_depth": 12, "frame_duration_us": 100000, "expected_fps": 5,
        "jpeg_quality": 90, "jpeg_threads": 4, "buffer_count": 4, "i2c_bus": 10, "start_tries": 3,
        "first_frame_wait_s": 3.0, "tiles": {0: [0, 0], 1: [0, 1], 2: [1, 0], 3: [1, 1]},
        "display_rotation": {0: 0, 1: 0, 2: 0, 3: 0},
        "fixed_controls": {"AeEnable": False, "Sharpness": 0.0},
        "default_controls": {"ExposureTime": 8333, "AnalogueGain": 1.0},   # 8333 µs：60 Hz 燈光不產生光柵
    },
    "camera": {"ring_size": 6, "reconnect_after_s": 2.0, "first_frame_timeout_s": 5.0,
               "settle_before_controls_s": 0.5},
    "storage": {"root": "/mnt/ssd/3dgs_capture", "allow_sd_card": False, "min_free_gb": 5},
    "capture": {"frames_after_trigger": 3, "timeout_s": 2.0, "max_skew_ms": 20, "focus_check": True,
                "controls_check": True},                # controls_check：B0397 每組讀回檢查（P5b）
    "power": {"check_throttled": True, "stop_after_undervoltage": 3},
    "record": {"segment_s": 60, "queue_frames": 60, "fsync_every_s": 5, "preview_fps": 5, "check_every_s": 1,
               "buffer_lag_max_ms": 200},
    "web": {"host": "0.0.0.0", "port": 8000, "preview_fps": 5, "preview_reduce": 4, "preview_jpeg_quality": 75},
    "tuning": {
        "analogue_gains": [1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0], "brightness_min": 100,
        "brightness_max": 150, "saturated_max_pct": 1.0, "gain_settle_s": 3.0, "gain_frames": 3,
        "min_brightness_span": 5.0, "awb_settle_s": 2.0,
    },
}


def _check_quadcam(path: Path, q: dict[str, Any]) -> dict[str, Any]:
    """quadcam：tiles 剛好佔滿 2×2、旋轉只能是 0 / 90 / 180 / 270；鍵統一成 int。"""
    w, h = (int(v) for v in q["sensor"])
    if w <= 0 or h <= 0 or w % 2 or h % 2:
        raise ConfigError(f"{path}：quadcam.sensor 必須是正的偶數（{q['sensor']}）")
    tiles = {int(k): tuple(int(x) for x in v) for k, v in (q.get("tiles") or {}).items()}
    if set(tiles) != set(QUAD_RX):
        raise ConfigError(f"{path}：quadcam.tiles 要有 RX 0–3（{sorted(tiles)}）")
    if sorted(tiles.values()) != [(0, 0), (0, 1), (1, 0), (1, 1)]:
        raise ConfigError(f"{path}：quadcam.tiles 要剛好佔滿 2×2 的 4 個位置（{tiles}）")
    rot = {int(k): int(v) for k, v in (q.get("display_rotation") or {}).items()}
    if set(rot) != set(QUAD_RX) or any(v not in ROTATIONS for v in rot.values()):
        raise ConfigError(f"{path}：quadcam.display_rotation 要有 RX 0–3，值只能是 {ROTATIONS}（{rot}）")
    return {**q, "sensor": [w, h], "tiles": {k: list(v) for k, v in tiles.items()}, "display_rotation": rot}


class ConfigError(ValueError):
    """設定檔缺少必要欄位或內容不合理。"""


def load_yaml(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8-sig") as f:
        return yaml.safe_load(f) or {}


def load_config(path: Path | None = None) -> dict[str, Any]:
    """讀 pi.yaml、檢查必要欄位、補預設值。"""
    path = Path(path or DEFAULT_CONFIG)
    cfg = load_yaml(path)
    cams = cfg.get("cameras")
    if not isinstance(cams, list) or not cams:
        raise ConfigError(f"{path}：cameras 必須是非空的清單")
    ids = []
    for c in cams:
        if not isinstance(c, dict) or "id" not in c or "device" not in c:
            raise ConfigError(f"{path}：cameras 的每一項都要有 id 與 device（{c}）")
        ids.append(int(c["id"]))
    if len(set(ids)) != len(ids):
        raise ConfigError(f"{path}：cameras 的 id 重複（{ids}）")
    stream = cfg.get("stream") or {}
    for k in ("width", "height", "fps"):
        if k not in stream:
            raise ConfigError(f"{path}：stream 缺少 {k}")
    if not isinstance(cfg.get("profiles"), dict) or not cfg["profiles"]:
        raise ConfigError(f"{path}：profiles 必須是非空的對照表")
    out = copy.deepcopy(cfg)
    for section, defaults in DEFAULTS.items():
        out[section] = {**copy.deepcopy(defaults), **(cfg.get(section) or {})}
    out.setdefault("controls", {})
    out["quadcam"] = _check_quadcam(path, out["quadcam"])
    prof = out.get("default_profile")
    if prof is not None and prof not in out["profiles"]:
        raise ConfigError(f"{path}：default_profile {prof} 不在 profiles 中（可用：{list(out['profiles'])}）")
    return out


# ---------------------------------------------------------------- 控制項
def profile_camera_overrides(cfg: dict[str, Any], profile: str | None, cam_id: int | None) -> dict[str, Any]:
    """profiles.<profile>.cameras.<cam_id> 的個別覆寫（例：每台相機自己的 focus_absolute、gain）。"""
    if not profile or cam_id is None:
        return {}
    cams = ((cfg.get("profiles") or {}).get(profile) or {}).get("cameras") or {}
    return dict(cams.get(cam_id) or cams.get(str(cam_id)) or {})


def wanted_controls(cfg: dict[str, Any], profile: str | None, cam_id: int | None = None) -> dict[str, Any]:
    """USB 相機要套用的控制項：controls → profiles.<profile>（不含 cameras、controls）
    → profiles.<profile>.cameras.<cam_id>。

    profiles.<profile>.controls 是 B0397 的控制項（quad_controls），不給 USB 相機。
    """
    ctrls = dict(cfg.get("controls") or {})
    if profile:
        profiles = cfg.get("profiles") or {}
        if profile not in profiles:
            raise ConfigError(f"pi.yaml 沒有對焦設定檔 {profile}（可用：{list(profiles)}）")
        ctrls.update({k: v for k, v in (profiles[profile] or {}).items() if k not in ("cameras", "controls")})
        ctrls.update(profile_camera_overrides(cfg, profile, cam_id))
    return ctrls


def quad_controls(cfg: dict[str, Any], profile: str | None) -> dict[str, Any]:
    """B0397 要套用的 libcamera 控制項：quadcam.fixed_controls → default_controls → profiles.<profile>.controls。

    有 ColourGains 時固定白平衡（AwbEnable False）；沒有時白平衡自動（AwbEnable True）。
    """
    q = cfg["quadcam"]
    ctrls: dict[str, Any] = {**(q.get("fixed_controls") or {}), **(q.get("default_controls") or {})}
    if profile:
        profiles = cfg.get("profiles") or {}
        if profile not in profiles:
            raise ConfigError(f"pi.yaml 沒有設定檔 {profile}（可用：{list(profiles)}）")
        ctrls.update((profiles[profile] or {}).get("controls") or {})
    if ctrls.get("ColourGains") is not None:
        ctrls["ColourGains"] = tuple(float(v) for v in ctrls["ColourGains"])
        ctrls["AwbEnable"] = False
    else:
        ctrls.pop("ColourGains", None)
        ctrls["AwbEnable"] = True
    return ctrls


# ---------------------------------------------------------------- 寫回每台相機的值
def write_camera_controls(path: Path, profile: str, per_cam: dict[int, dict[str, int]], note: str = "") -> None:
    """把每台相機的控制項寫入 pi.yaml 的 profiles.<profile>.cameras（以文字方式修改，保留其他內容與註解）。

    與該相機既有的鍵合併（例：只寫 gain 時保留 focus_absolute）；per_cam 沒有的相機保留原值。
    寫入後重新讀取驗證；驗證失敗時不改原檔並丟出錯誤。
    """
    path = Path(path)
    original = path.read_text(encoding="utf-8-sig")
    lines = original.splitlines()
    old_cfg = yaml.safe_load(original) or {}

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
        raise ConfigError(f"{path} 沒有 profiles 區塊")
    p_end = block_end(p_idx, 0)
    prof_idx = next((i for i in range(p_idx + 1, p_end)
                     if re.match(rf"^\s+{re.escape(profile)}:\s*(#.*)?$", lines[i])), None)
    if prof_idx is None:
        raise ConfigError(f"{path} 的 profiles 沒有 {profile}")
    pi_ = indent(lines[prof_idx])
    prof_end = block_end(prof_idx, pi_)
    child = pi_ + 2
    for i in range(prof_idx + 1, prof_end):   # 實際的子項縮排
        if lines[i].strip() and not lines[i].lstrip().startswith("#"):
            child = indent(lines[i])
            break

    # 合併：既有的每台值 + 這次的值
    existing = ((old_cfg.get("profiles") or {}).get(profile) or {}).get("cameras") or {}
    merged: dict[int, dict[str, int]] = {int(k): {kk: int(vv) for kk, vv in (v or {}).items()}
                                         for k, v in existing.items()}
    for cid, ctrls in per_cam.items():
        merged.setdefault(int(cid), {}).update({k: int(v) for k, v in ctrls.items()})

    pad = " " * child
    comment = "# 各相機個別覆寫" + (f"（{note}）" if note else "")
    new_block = [f"{pad}cameras:".ljust(39) + comment]
    for cid in sorted(merged):
        body = ", ".join(f"{k}: {v}" for k, v in merged[cid].items())
        new_block.append(f"{pad}  {cid}: {{{body}}}")
    cam_idx = next((i for i in range(prof_idx + 1, prof_end)
                    if indent(lines[i]) == child and re.match(r"^\s*cameras:", lines[i])), None)
    if cam_idx is not None:
        cam_end = block_end(cam_idx, child)
        while cam_end > cam_idx + 1 and not _is_content(lines[cam_end - 1]):   # 保留區塊後的空行與註解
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
        for cid, ctrls in merged.items():
            got = profile_camera_overrides(cfg, profile, cid)
            if any(int(got.get(k, -10**9)) != int(v) for k, v in ctrls.items()):
                raise ConfigError(f"寫入驗證失敗：cam{cid} 讀回 {got}")
        if set(cfg) != set(old_cfg):
            raise ConfigError("寫入驗證失敗：寫入後頂層設定項目改變")
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(path)
    fsync_dir(path.parent)


# ---------------------------------------------------------------- 寫入一個值（B0397）
def _indent(s: str) -> int:
    return len(s) - len(s.lstrip(" "))


def _is_content(s: str) -> bool:
    """非空白、非註解行。"""
    return bool(s.strip()) and not s.lstrip().startswith("#")


def _get_path(cfg: Any, keys: Sequence[Any]) -> Any:
    cur = cfg
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k, cur.get(str(k)))
    return cur


def write_yaml_value(path: Path, keys: Sequence[str], value: dict[Any, Any] | list[Any], note: str = "") -> None:
    """把 value 寫成一行 `鍵: {…}`（flow style），放在 keys 指定的位置；其他行與註解不變。

    - 上層的鍵都要已經存在；最後一個鍵存在時取代它整個區塊（一行或多行），不存在時加在上層區塊的最後。
    - 寫入暫存檔後重新讀取，值不同或頂層項目改變時不改原檔並丟出錯誤。
    """
    path = Path(path)
    original = path.read_text(encoding="utf-8-sig")
    lines = original.splitlines()
    old_cfg = yaml.safe_load(original) or {}
    flow = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True, sort_keys=False, width=10**6).strip()

    def block_end(start: int, own_indent: int) -> int:
        for j in range(start + 1, len(lines)):
            if _is_content(lines[j]) and _indent(lines[j]) <= own_indent:
                return j
        return len(lines)

    start, end, parent_indent = -1, len(lines), -1      # 目前所在的區塊（一開始是整個檔案）
    for depth, key in enumerate(keys):
        last = depth == len(keys) - 1
        first = next((i for i in range(start + 1, end) if _is_content(lines[i])), None)
        child = _indent(lines[first]) if first is not None and _indent(lines[first]) > parent_indent \
            else parent_indent + 2 if depth else 0
        pat = re.compile(rf"^\s*{re.escape(str(key))}:(\s|$)")
        idx = next((i for i in range(start + 1, end) if _indent(lines[i]) == child and pat.match(lines[i])), None)
        text = " " * child + f"{key}: {flow}" + (f"  # {note}" if note else "")
        if idx is None:
            if not last:
                raise ConfigError(f"{path} 沒有 {'.'.join(str(k) for k in keys[:depth + 1])}")
            last_line = max([i for i in range(start + 1, end) if _is_content(lines[i])] or [start])
            lines.insert(last_line + 1, text)
        elif last:
            stop = block_end(idx, child)
            while stop > idx + 1 and not _is_content(lines[stop - 1]):   # 保留區塊後的空行與註解
                stop -= 1
            lines[idx:stop] = [text]
        else:
            start, end, parent_indent = idx, block_end(idx, child), child

    new_text = "\n".join(lines) + "\n"
    tmp = path.with_name(path.name + ".tmp")
    write_bytes_fsync(tmp, new_text.encode("utf-8"))
    try:
        cfg = load_yaml(tmp)
        if _get_path(cfg, keys) != value:
            raise ConfigError(f"寫入驗證失敗：{'.'.join(keys)} 讀回 {_get_path(cfg, keys)}")
        if set(cfg) != set(old_cfg):
            raise ConfigError("寫入驗證失敗：寫入後頂層設定項目改變")
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(path)
    fsync_dir(path.parent)
