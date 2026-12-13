"""檔案管理（PLAN.md 第 6.3 節）：照片 session 的列表、內容、縮圖、下載、備註、刪除。

- 所有路徑都限制在 `<storage.root>/photo/` 之內：只接受 `<scene>/<session>` 兩層、名稱符合規則的資料夾；
  拒絕 `..`、絕對路徑、指到外面的符號連結（storage.safe_path）。
- 刪除只能刪整個 session（2026-12-13 使用者決定），請求要帶 confirm = session 名稱；開著的 session 不能刪。
- 原資料夾 S5 留在 storage.root 下的舊資料夾不在 photo/ 之下，不會列出也不會被刪。

程式來源：
  ① Python 標準函式庫 contextlib、json、os、shutil；OpenCV imencode
  ② pi_rig.photo（名稱規則、檔名）、pi_rig.storage（safe_path、fsync）、pi_rig.cameras（decode_reduced）
  ③ 自行撰寫
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

import cv2

from pi_rig.cameras import decode_reduced
from pi_rig.photo import (
    GROUP_RE,
    NOTES_NAME,
    PHOTO_DIR,
    SCENE_RE,
    SESSION_RE,
    SUMMARY_NAME,
    CaptureError,
    check_scene_name,
    check_session_name,
)
from pi_rig.storage import fsync_dir, safe_path, write_bytes_fsync

NOTES_MAX_BYTES = 10 * 1024
THUMB_SCALES = (2, 8)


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


def session_path(root: Path | str, scene: str, session: str) -> Path:
    """photo/<scene>/<session> 的實際路徑；名稱不合規則、不存在或是符號連結時丟出錯誤。"""
    check_scene_name(scene)
    check_session_name(session)
    d = safe_path(root, PHOTO_DIR, scene, session)
    raw = Path(root) / PHOTO_DIR / scene / session
    if raw.is_symlink() or (Path(root) / PHOTO_DIR / scene).is_symlink() or not d.is_dir():
        raise FileNotFoundError(f"沒有 {PHOTO_DIR}/{scene}/{session}")
    return d


# ---------------------------------------------------------------- 列表與內容
def _groups(d: Path) -> list[Path]:
    return sorted(p for p in d.iterdir() if p.is_dir() and not p.is_symlink() and GROUP_RE.match(p.name))


def list_sessions(root: Path | str, open_key: tuple[str, str] | None = None) -> list[dict[str, Any]]:
    """photo/<scene>/<session> 的列表（新的在前）。"""
    base = Path(root) / PHOTO_DIR
    if not base.is_dir() or base.is_symlink():
        return []
    out = []
    for sd in sorted(base.iterdir()):
        if not sd.is_dir() or sd.is_symlink() or not SCENE_RE.match(sd.name):
            continue
        for d in sorted(sd.iterdir()):
            if not d.is_dir() or d.is_symlink() or not SESSION_RE.match(d.name):
                continue
            groups = _groups(d)
            retake = sum(bool((_read_json(g / "group.json") or {}).get("retake")) for g in groups)
            first = _read_json(d / "session.json") or {}
            notes = ""
            if (d / NOTES_NAME).is_file():
                notes = (d / NOTES_NAME).read_text(encoding="utf-8", errors="replace").strip().split("\n", 1)[0]
            out.append({"scene": sd.name, "session": d.name, "created": first.get("created"),
                        "profile": first.get("profile"), "groups": len(groups), "retake": retake,
                        "bytes": _dir_size(d), "ended": (d / SUMMARY_NAME).is_file(),
                        "open": open_key == (sd.name, d.name), "notes": notes[:80]})
    out.sort(key=lambda s: (s["session"], s["scene"]), reverse=True)
    return out


def session_detail(root: Path | str, scene: str, session: str) -> dict[str, Any]:
    d = session_path(root, scene, session)
    rel = f"{PHOTO_DIR}/{scene}/{session}"
    groups = []
    for g in _groups(d):
        gj = _read_json(g / "group.json") or {}
        files = [f"{rel}/{g.name}/{p.name}" for p in sorted(g.iterdir()) if p.is_file() and not p.is_symlink()]
        groups.append({"group": g.name, "time": gj.get("time"), "skew_ms": gj.get("skew_ms"),
                       "retake": bool(gj.get("retake")), "reasons": gj.get("retake_reasons", []),
                       "temp_c": gj.get("temp_c"), "focus_readback": gj.get("focus_readback"),
                       "images": [f for f in files if f.endswith(".jpg")], "files": files,
                       "has_json": (g / "group.json").is_file()})
    top = [f"{rel}/{p.name}" for p in sorted(d.iterdir()) if p.is_file() and not p.is_symlink()]
    notes = (d / NOTES_NAME).read_text(encoding="utf-8", errors="replace") if (d / NOTES_NAME).is_file() else ""
    return {"scene": scene, "session": session, "path": rel, "session_json": _read_json(d / "session.json"),
            "summary": _read_json(d / SUMMARY_NAME), "groups": groups, "files": top, "notes": notes,
            "bytes": _dir_size(d)}


# ---------------------------------------------------------------- 單一檔案
def resolve_file(root: Path | str, rel: str) -> Path:
    """網頁傳來的相對路徑（photo/<scene>/<session>/...）→ 實際檔案；不在 photo/ 之內或不是檔案時丟出錯誤。"""
    parts = (rel or "").split("/")
    if len(parts) < 4 or parts[0] != PHOTO_DIR or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"路徑不合規則：{rel!r}")
    session_path(root, parts[1], parts[2])          # 名稱規則、符號連結
    p = safe_path(Path(root) / PHOTO_DIR, *parts[1:])
    raw = Path(root).joinpath(*parts)
    if raw.is_symlink() or not p.is_file():
        raise FileNotFoundError(f"沒有檔案 {rel}")
    return p


def thumbnail(path: Path, scale: int = 8, quality: int = 80) -> bytes:
    """JPEG 縮小解碼（1/2 或 1/8）後重新壓縮；只給網頁看，原檔不變。"""
    if scale not in THUMB_SCALES:
        raise ValueError(f"scale 只能是 {THUMB_SCALES}")
    if path.suffix.lower() != ".jpg":
        raise ValueError("只有 .jpg 有縮圖")
    img = decode_reduced(path.read_bytes(), scale)
    if img is None:
        raise ValueError(f"{path.name} 無法解碼")
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("縮圖壓縮失敗")
    return buf.tobytes()


# ---------------------------------------------------------------- 備註與刪除
def write_notes(root: Path | str, scene: str, session: str, text: str) -> int:
    d = session_path(root, scene, session)
    data = (text or "").replace("\r\n", "\n").encode("utf-8")
    if len(data) > NOTES_MAX_BYTES:
        raise ValueError(f"備註太長（{len(data)} bytes，上限 {NOTES_MAX_BYTES}）")
    write_bytes_fsync(d / NOTES_NAME, data)
    fsync_dir(d)
    return len(data)


def delete_session(root: Path | str, scene: str, session: str, confirm: str,
                   open_key: tuple[str, str] | None = None) -> Path:
    """刪除整個 session 資料夾；confirm 必須等於 session 名稱，開著的 session 不能刪。"""
    if confirm != session:
        raise ValueError("確認文字與 session 名稱不同，沒有刪除")
    if open_key == (scene, session):
        raise CaptureError("這個 session 正在拍攝，請先結束")
    d = session_path(root, scene, session)
    shutil.rmtree(d)   # [引用] Python shutil.rmtree：不跟隨資料夾內的符號連結（只刪連結本身）
    parent = d.parent
    if parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()   # 場景資料夾空了就一起刪
    fsync_dir(parent.parent if not parent.exists() else parent)
    return d


def rsync_command(user: str, host: str, root: Path | str, scene: str, session: str) -> str:
    """從伺服器執行、把 session 拉回伺服器的指令（伺服器目的地由使用者替換）。"""
    src = Path(root).resolve() / PHOTO_DIR / scene / session
    return (f"rsync -av --progress {user}@{host}:{src.as_posix()}/ "
            f"<伺服器資料夾>/{scene}/{session}/")
