"""檔案管理（PLAN.md 第 6.3、7.3、8.5 節）：照片、標定、錄影 session 的列表、內容、縮圖、下載、備註、刪除。

- 種類（kind）：photo（`photo/<scene>/<session>`）、calib（`calib/<profile>/<session>`）、
  video（`video/<scene>/<session>`）。以下的 scene 參數在標定時是設定檔名稱。
- 所有路徑都限制在 `<storage.root>/<kind>/` 之內：只接受 `<scene>/<session>` 兩層、名稱符合規則的資料夾；
  拒絕 `..`、絕對路徑、指到外面的符號連結（storage.safe_path）。
- 刪除：照片與標定只能刪整個 session（2026-12-13 使用者決定）；錄影另外可以刪單一片段（P3 決定 7）。
  請求要帶 confirm = session 名稱（片段：片段名稱）；開著或正在錄影的 session 不能刪。
- 錄影片段沒有 segment.json 表示沒有正常結束（例：斷電）。
- 原資料夾 S5 留在 storage.root 下的舊資料夾（例：calib_object/）不在 photo/、calib/、video/ 之下，不會列出也不會被刪。
- B0397 的照片（P5b，PLAN.md 第 10.13 節）：quad.jpg 的縮圖依 session.json 的 quad.tiles 與 display_rotation
  排成 2×2 並轉正（同串流）；下載照舊是原檔。

程式來源：
  ① Python 標準函式庫 contextlib、json、os、shutil；OpenCV imencode
  ② pi_rig.photo（名稱規則、檔名）、pi_rig.recorder（片段名稱、讀取片段影格）、pi_rig.storage（safe_path、fsync）、
     pi_rig.cameras（decode_reduced）、pi_rig.stream（compose_quad）
  ③ 自行撰寫
P5b（2026-12-18）：B0397 照片的 4 格縮圖（quad_thumbnail）；每組加 controls_readback。
P5d（2026-12-19）：B0397 的錄影片段（quad.mjpeg、quad.csv）：片段的影格來源依 CSV 的檔名主幹
  （quad 或 USB 時的 cam<i>），
  第一張 / 最後一張的縮圖合成 4 格（PLAN.md 第 10.15 節）。
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import cv2

from pi_rig.cameras import decode_reduced
from pi_rig.photo import (
    CALIB_DIR,
    GROUP_RE,
    KINDS,
    NOTES_NAME,
    PHOTO_DIR,
    QUAD_FILE,
    QUAD_FORMAT,
    SCENE_RE,
    SESSION_RE,
    SUMMARY_NAME,
    VIDEO_DIR,
    CaptureError,
    check_kind,
    check_scene_name,
    check_session_name,
)
from pi_rig.recorder import SEG_RE, SEGMENT_NAME, STREAM, STREAM_RE, segment_frame
from pi_rig.storage import fsync_dir, safe_path, write_bytes_fsync
from pi_rig.stream import compose_quad

NOTES_MAX_BYTES = 10 * 1024
THUMB_SCALES = (2, 8)
OpenKey = tuple[str, str, str]    # (kind, scene, session)：目前開著的 session


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _dir_size(path: Path) -> int:
    total = 0
    for dirpath, _, names in os.walk(path):
        for n in names:
            with contextlib.suppress(OSError):   # 讀取期間被刪除的檔案略過
                total += (Path(dirpath) / n).lstat().st_size
    return total


def session_path(root: Path | str, scene: str, session: str, kind: str = PHOTO_DIR) -> Path:
    """<kind>/<scene>/<session> 的實際路徑；名稱不合規則、不存在或是符號連結時丟出錯誤。"""
    check_kind(kind)
    check_scene_name(scene)
    check_session_name(session)
    d = safe_path(root, kind, scene, session)
    base = Path(root) / kind
    if (base.is_symlink() or (base / scene).is_symlink() or (base / scene / session).is_symlink()
            or not d.is_dir()):
        raise FileNotFoundError(f"沒有 {kind}/{scene}/{session}")
    return d


# ---------------------------------------------------------------- 列表與內容
def _groups(d: Path) -> list[Path]:
    return sorted(p for p in d.iterdir() if p.is_dir() and not p.is_symlink() and GROUP_RE.match(p.name))


def _segments(d: Path) -> list[Path]:
    return sorted(p for p in d.iterdir() if p.is_dir() and not p.is_symlink() and SEG_RE.match(p.name))


def list_sessions(root: Path | str, open_key: OpenKey | None = None) -> list[dict[str, Any]]:
    """photo/、calib/、video/ 之下所有 session 的列表（新的在前）。"""
    out = []
    for kind in KINDS:
        base = Path(root) / kind
        if not base.is_dir() or base.is_symlink():
            continue
        for sd in sorted(base.iterdir()):
            if not sd.is_dir() or sd.is_symlink() or not SCENE_RE.match(sd.name):
                continue
            for d in sorted(sd.iterdir()):
                if not d.is_dir() or d.is_symlink() or not SESSION_RE.match(d.name):
                    continue
                groups = _groups(d)
                retake = sum(bool((_read_json(g / "group.json") or {}).get("retake")) for g in groups)
                segs = _segments(d) if kind == VIDEO_DIR else []
                first = _read_json(d / "session.json") or {}
                summary = (_read_json(d / SUMMARY_NAME) or {}) if kind == VIDEO_DIR else {}
                notes = ""
                if (d / NOTES_NAME).is_file():
                    notes = (d / NOTES_NAME).read_text(encoding="utf-8", errors="replace").strip().split("\n", 1)[0]
                out.append({"kind": kind, "scene": sd.name, "session": d.name, "created": first.get("created"),
                            "profile": first.get("profile"), "groups": len(groups), "retake": retake,
                            "segments": len(segs), "incomplete": sum(not (s / SEGMENT_NAME).is_file() for s in segs),
                            "duration_s": summary.get("duration_s"),
                            "bytes": _dir_size(d), "ended": (d / SUMMARY_NAME).is_file(),
                            "open": open_key == (kind, sd.name, d.name), "notes": notes[:80]})
    out.sort(key=lambda s: (s["session"], s["scene"], s["kind"]), reverse=True)
    return out


def _files_under(d: Path, rel: str) -> list[str]:
    return [f"{rel}/{p.relative_to(d).as_posix()}" for p in sorted(d.rglob("*")) if p.is_file() and not p.is_symlink()]


def session_detail(root: Path | str, scene: str, session: str, kind: str = PHOTO_DIR) -> dict[str, Any]:
    d = session_path(root, scene, session, kind)
    rel = f"{kind}/{scene}/{session}"
    sj = _read_json(d / "session.json")
    groups = []
    for g in _groups(d):
        gj = _read_json(g / "group.json") or {}
        files = [f"{rel}/{g.name}/{p.name}" for p in sorted(g.iterdir()) if p.is_file() and not p.is_symlink()]
        groups.append({"group": g.name, "time": gj.get("time"), "skew_ms": gj.get("skew_ms"),
                       "retake": bool(gj.get("retake")), "reasons": gj.get("retake_reasons", []),
                       "temp_c": gj.get("temp_c"), "focus_readback": gj.get("focus_readback"),
                       "readback": gj.get("controls_readback"),
                       "corners": gj.get("charuco_corners"),
                       "images": [f for f in files if f.endswith(".jpg")], "files": files,
                       "has_json": (g / "group.json").is_file()})
    top = [f"{rel}/{p.name}" for p in sorted(d.iterdir()) if p.is_file() and not p.is_symlink()]
    results = []   # 標定的計算結果（calib/ 之下）
    if kind == CALIB_DIR and (d / "calib").is_dir() and not (d / "calib").is_symlink():
        results = _files_under(d / "calib", f"{rel}/calib")
    segments = [_segment_info(s, rel) for s in _segments(d)] if kind == VIDEO_DIR else []
    notes = (d / NOTES_NAME).read_text(encoding="utf-8", errors="replace") if (d / NOTES_NAME).is_file() else ""
    return {"kind": kind, "scene": scene, "session": session, "path": rel,
            "camera": (sj or {}).get("camera", "USB"),
            "session_json": sj, "summary": _read_json(d / SUMMARY_NAME),
            "groups": groups, "segments": segments, "files": top, "results": results, "notes": notes,
            "bytes": _dir_size(d)}


def _segment_info(s: Path, rel: str) -> dict[str, Any]:
    """錄影片段表的一列：segment.json 的統計（沒有 segment.json = 未正常結束）與檔案。"""
    sj = _read_json(s / SEGMENT_NAME)
    files = [f"{rel}/{s.name}/{p.name}" for p in sorted(s.iterdir()) if p.is_file() and not p.is_symlink()]
    cams = sorted({p.stem for p in s.glob("*.csv") if p.is_file() and not p.is_symlink() and STREAM_RE.match(p.stem)})
    return {"segment": s.name, "normal": sj is not None, "ended": (sj or {}).get("ended"),
            "boundary_s": (sj or {}).get("boundary_s"), "cameras": (sj or {}).get("cameras"),
            "temp_max_c": (sj or {}).get("temp_max_c"), "throttled_seen": (sj or {}).get("throttled_seen", []),
            "undervoltage_checks": (sj or {}).get("undervoltage_checks"), "events": (sj or {}).get("events", []),
            "cams": cams, "files": files, "bytes": _dir_size(s)}


# ---------------------------------------------------------------- 單一檔案
def resolve_file(root: Path | str, rel: str) -> Path:
    """網頁傳來的相對路徑（<kind>/<scene>/<session>/...，kind 是 photo、calib、video）→ 實際檔案。

    不在 photo/、calib/、video/ 之內或不是檔案時丟出錯誤。
    """
    parts = (rel or "").split("/")
    if len(parts) < 4 or parts[0] not in KINDS or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"路徑不合規則：{rel!r}")
    session_path(root, parts[1], parts[2], parts[0])          # 名稱規則、符號連結
    p = safe_path(Path(root) / parts[0], *parts[1:])
    raw = Path(root).joinpath(*parts)
    if raw.is_symlink() or not p.is_file():
        raise FileNotFoundError(f"沒有檔案 {rel}")
    return p


def thumbnail(path: Path, scale: int = 8, quality: int = 80) -> bytes:
    """JPEG 縮小解碼（1/2 或 1/8）後重新壓縮；只給網頁看，原檔不變。

    B0397 session（session.json 的 format_version 2）的 quad.jpg：依拍攝時的格位置與顯示旋轉合成 2×2（決定 3）。
    """
    if path.suffix.lower() != ".jpg":
        raise ValueError("只有 .jpg 有縮圖")
    if path.name == QUAD_FILE:
        sj = _read_json(path.parent.parent / "session.json") or {}
        if sj.get("format_version") == QUAD_FORMAT and isinstance(sj.get("quad"), dict):
            return quad_thumbnail(path.read_bytes(), sj["quad"], scale, quality, path.name)
    return thumbnail_bytes(path.read_bytes(), scale, quality, path.name)


def _decode_thumb(data: bytes, scale: int, name: str) -> Any:
    if scale not in THUMB_SCALES:
        raise ValueError(f"scale 只能是 {THUMB_SCALES}")
    img = decode_reduced(data, scale)
    if img is None:
        raise ValueError(f"{name} 無法解碼")
    return img


def quad_thumbnail(data: bytes, quad: Mapping[str, Any], scale: int = 8, quality: int = 80,
                   name: str = QUAD_FILE) -> bytes:
    """4 合 1 JPEG → 2×2、每格轉正、標 RX 編號的縮圖（同串流的 compose_quad，不畫清晰度的框）。"""
    img = _decode_thumb(data, scale, name)
    h, w = img.shape[:2]
    tiles = {int(k): v for k, v in quad["tiles"].items()}
    rotation = {int(k): int(v) for k, v in (quad.get("display_rotation") or {}).items()}
    jpg = compose_quad(img, tiles, rotation, {rx: f"RX{rx}" for rx in tiles}, (w // 2, h // 2), quality, box=False)
    if jpg is None:
        raise ValueError("縮圖壓縮失敗")
    return jpg


def thumbnail_bytes(data: bytes, scale: int = 8, quality: int = 80, name: str = "影格") -> bytes:
    img = _decode_thumb(data, scale, name)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("縮圖壓縮失敗")
    return buf.tobytes()


def _segment_dir(root: Path | str, scene: str, session: str, seg: str) -> Path:
    d = session_path(root, scene, session, VIDEO_DIR)
    if not SEG_RE.match(seg or ""):
        raise ValueError(f"片段名稱 {seg!r} 不合規則（seg_0001）")
    s = d / seg
    if s.is_symlink() or not s.is_dir():
        raise FileNotFoundError(f"沒有 {VIDEO_DIR}/{scene}/{session}/{seg}")
    return s


def video_frame_thumb(root: Path | str, scene: str, session: str, seg: str, cam: int, which: str = "first",
                      scale: int = 8) -> bytes:
    """錄影片段第一張 / 最後一張影格的縮圖。

    B0397 的錄影（session.json 的 format_version 2）：quad.mjpeg 的影格依 session.json 的格位置與顯示旋轉合成 2×2
    （同拍照的 quad_thumbnail；不看 cam）。USB 時的錄影：cam<cam>.mjpeg。
    """
    s = _segment_dir(root, scene, session, seg)
    sj = _read_json(s.parent / "session.json") or {}
    if sj.get("format_version") == QUAD_FORMAT and isinstance(sj.get("quad"), dict):
        data = segment_frame(s, STREAM, which)
        return quad_thumbnail(data, sj["quad"], scale, name=f"{seg} {STREAM} {which}")
    return thumbnail_bytes(segment_frame(s, f"cam{int(cam)}", which), scale, name=f"{seg} cam{int(cam)} {which}")


# ---------------------------------------------------------------- 備註與刪除
def write_notes(root: Path | str, scene: str, session: str, text: str, kind: str = PHOTO_DIR) -> int:
    d = session_path(root, scene, session, kind)
    data = (text or "").replace("\r\n", "\n").encode("utf-8")
    if len(data) > NOTES_MAX_BYTES:
        raise ValueError(f"備註太長（{len(data)} bytes，上限 {NOTES_MAX_BYTES}）")
    write_bytes_fsync(d / NOTES_NAME, data)
    fsync_dir(d)
    return len(data)


def delete_session(root: Path | str, scene: str, session: str, confirm: str,
                   open_key: OpenKey | None = None, kind: str = PHOTO_DIR) -> Path:
    """刪除整個 session 資料夾；confirm 必須等於 session 名稱，開著的 session 不能刪。"""
    if confirm != session:
        raise ValueError("確認文字與 session 名稱不同，沒有刪除")
    if open_key == (kind, scene, session):
        raise CaptureError("這個 session 正在錄影，請先停止" if kind == VIDEO_DIR
                           else "這個 session 正在拍攝，請先結束")
    d = session_path(root, scene, session, kind)
    shutil.rmtree(d)   # [引用] Python shutil.rmtree：不跟隨資料夾內的符號連結（只刪連結本身）
    parent = d.parent
    if parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()   # 場景（設定檔）資料夾空了就一起刪
    fsync_dir(parent.parent if not parent.exists() else parent)
    return d


def delete_segment(root: Path | str, scene: str, session: str, seg: str, confirm: str,
                   open_key: OpenKey | None = None) -> Path:
    """刪除錄影的單一片段；confirm 必須等於片段名稱，正在錄影的 session 不能刪。"""
    if confirm != seg:
        raise ValueError("確認文字與片段名稱不同，沒有刪除")
    if open_key == (VIDEO_DIR, scene, session):
        raise CaptureError("這個 session 正在錄影，請先停止")
    s = _segment_dir(root, scene, session, seg)
    shutil.rmtree(s)
    fsync_dir(s.parent)
    return s


def rsync_command(user: str, host: str, root: Path | str, scene: str, session: str, kind: str = PHOTO_DIR) -> str:
    """從伺服器執行、把 session 拉回伺服器的指令（伺服器目的地由使用者替換）。"""
    src = Path(root).resolve() / check_kind(kind) / scene / session
    return (f"rsync -av --progress {user}@{host}:{src.as_posix()}/ "
            f"<伺服器資料夾>/{scene}/{session}/")
