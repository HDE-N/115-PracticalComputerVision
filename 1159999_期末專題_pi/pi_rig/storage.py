"""儲存：資料根目錄的檢查（CLAUDE.md 第 3 節）、限制在根目錄內的路徑、寫入後 fsync。

規則：
- 根目錄只能是設定檔的 `storage.root`；所有讀寫刪都限制在這個目錄內（路徑正規化後檢查，防止 `..`）。
- 開始拍照 / 標定 / 錄影前檢查：根目錄存在且可寫入；不在 SD 卡的根檔案系統上（除非 `storage.allow_sd_card`）；
  剩餘空間 ≥ `storage.min_free_gb`。
- 程式不建立根目錄、不掛載：SSD 沒有掛載時 `/mnt/ssd` 只是 SD 卡上的空資料夾，在那裡建立資料夾會把資料寫到 SD 卡。

程式來源：
  ① Python 標準函式庫 os、shutil、tempfile、json
  ② write_bytes_fsync、write_json_fsync、fsync_dir 移植自原資料夾 common/pi_common.py
  ③ 自行撰寫：檢查規則（以 st_dev 判斷是否和根檔案系統同一個裝置）、safe_path
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------- 寫檔（每次寫入都 fsync，斷電時最多遺失正在寫的檔案）
def write_bytes_fsync(path: Path, data: bytes) -> None:
    with open(path, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def write_json_fsync(path: Path, obj: Any) -> None:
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


# ---------------------------------------------------------------- 根目錄檢查
@dataclass
class StorageStatus:
    ok: bool
    message: str
    root: str
    free_gb: float | None = None
    on_sd_card: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def device_of(path: Path | str) -> int:
    """檔案所在的裝置編號（不同的掛載點不同）。測試時以 monkeypatch 替換。"""
    return Path(path).stat().st_dev


def check_storage(scfg: dict[str, Any], *, write_test: bool = False, system_root: str = "/") -> StorageStatus:
    """檢查資料根目錄。write_test=True 時實際寫一個暫存檔（開始拍攝前用；狀態列只做不寫檔的檢查）。"""
    root = Path(scfg["root"])
    allow_sd = bool(scfg.get("allow_sd_card", False))
    need = float(scfg.get("min_free_gb", 5))

    def fail(msg: str, **kw: Any) -> StorageStatus:
        return StorageStatus(False, msg, str(root), **kw)

    if not root.is_dir():
        return fail(f"資料根目錄 {root} 不存在：SSD 沒有掛載，或還沒建立資料夾（見 CLAUDE.md 第 3 節）")
    if not os.access(root, os.W_OK):
        return fail(f"資料根目錄 {root} 沒有寫入權限（ls -ld 確認擁有者）")
    on_sd = device_of(root) == device_of(system_root)
    if on_sd and not allow_sd:
        return fail(f"資料根目錄 {root} 在 SD 卡的根檔案系統上（SSD 沒有掛載？）；"
                    "只供測試時可設 storage.allow_sd_card: true", on_sd_card=True)
    free_gb = shutil.disk_usage(root).free / 1e9
    if write_test:
        try:
            with tempfile.NamedTemporaryFile(dir=root, prefix=".write_test_") as f:
                f.write(b"ok")
                f.flush()
                os.fsync(f.fileno())
        except OSError as e:
            return fail(f"資料根目錄 {root} 無法寫入：{e}", free_gb=free_gb, on_sd_card=on_sd)
    if free_gb < need:
        return fail(f"剩餘 {free_gb:.1f} GB，低於 {need:g} GB（storage.min_free_gb）",
                    free_gb=free_gb, on_sd_card=on_sd)
    where = "SD 卡（只供測試）" if on_sd else "SSD"
    return StorageStatus(True, f"{where}剩餘 {free_gb:.1f} GB", str(root), free_gb, on_sd)


def safe_path(root: Path | str, *parts: str) -> Path:
    """root 之下的路徑；正規化後不在 root 之內（例：含 ..、絕對路徑、符號連結指到外面）時丟出 ValueError。"""
    base = Path(root).resolve()
    p = base.joinpath(*parts).resolve()
    if p != base and base not in p.parents:
        raise ValueError(f"路徑不在資料根目錄內：{'/'.join(parts)}")
    return p
