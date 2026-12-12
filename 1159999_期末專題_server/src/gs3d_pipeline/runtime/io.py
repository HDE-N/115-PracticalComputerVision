"""檔案讀寫：原子寫入（JSON / YAML / 文字 / CSV）、numpy 等型別轉成可序列化的值、SHA-256、硬連結或複製。

原子寫入：先寫同資料夾的暫存檔再 os.replace，讀取端（前端、另一個步驟）不會讀到寫一半的檔案；
中斷時最多留下 .tmp 檔，原檔不受影響。

CSV（M2）：UTF-8 含 BOM、csv 模組預設的 \\r\\n 換行，與原資料夾 save_csv 寫出的檔案位元組相同
（docs/data_contracts.md 第 9 節）。

程式來源：
  ① Python 標準函式庫 json、csv、io、os.replace、tempfile、hashlib、shutil.copy2；
     PyYAML safe_dump / safe_load；NumPy（型別轉換）
  ② to_builtin、load_yaml、save_csv、load_csv、link_or_copy 的做法移植自原資料夾 common/core/io_utils.py
     （save_csv 改為原子寫入，內容不變；link_or_copy 加 allow_link）
  ③ 自行撰寫（原子寫入、sha256_file、append_jsonl）
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import shutil
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import yaml


def to_builtin(obj: Any) -> Any:
    """把 numpy、Path、tuple 等轉成 JSON / YAML 可以寫的型別；NaN / inf 轉成 None。"""
    if isinstance(obj, Mapping):
        return {str(k): to_builtin(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [to_builtin(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return to_builtin(obj.tolist())
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(obj, Path):
        return obj.as_posix()
    return obj


def _read_umask() -> int:
    # os.umask 只能「設定並回傳舊值」：在 import 時（單執行緒）讀一次，之後不再改動行程的 umask
    old = os.umask(0)
    os.umask(old)
    return old


_FILE_MODE = 0o666 & ~_read_umask()                    # 與 open() 建立的新檔相同的權限（通常 0644）


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        os.fchmod(fd, _FILE_MODE)                      # mkstemp 固定建立 0600，改名後其他帳號（例：網頁伺服器）會讀不到
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        Path(tmp).replace(path)                        # 同一檔案系統內的 rename：原子操作（os.replace）
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_text_atomic(path: Path, text: str) -> None:
    _atomic_write_bytes(path, text.encode("utf-8"))


def write_json_atomic(path: Path, data: Any) -> None:
    text = json.dumps(to_builtin(data), ensure_ascii=False, indent=2, allow_nan=False)
    write_text_atomic(path, text + "\n")


def write_yaml_atomic(path: Path, data: Any) -> None:
    text = yaml.safe_dump(to_builtin(data), allow_unicode=True, sort_keys=False)
    write_text_atomic(path, text)


def read_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_json_or(path: Path, default: Any) -> Any:
    """讀 JSON；檔案不存在時回傳 default（格式錯誤照常丟出例外）。"""
    p = Path(path)
    return read_json(p) if p.exists() else default


def load_yaml(path: Path) -> Any:
    """讀 YAML（容許 UTF-8 BOM）；空檔回傳 {}。"""
    with open(path, encoding="utf-8-sig") as f:
        data = yaml.safe_load(f)
    return {} if data is None else data


def append_jsonl(path: Path, record: Mapping[str, Any]) -> None:
    """在 JSON Lines 檔尾加一行（一次寫入完整的一行並 flush）。"""
    line = json.dumps(to_builtin(record), ensure_ascii=False, allow_nan=False) + "\n"
    with open(path, "a", encoding="utf-8") as f:
        f.write(line)
        f.flush()


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def save_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str] | None = None) -> None:
    """寫 CSV（UTF-8 BOM）。fieldnames 省略時依各列出現的順序收集欄位；列中沒有的欄位寫空字串。"""
    if fieldnames is None:
        names: list[str] = []
        for r in rows:
            for k in r:
                if k not in names:
                    names.append(k)
    else:
        names = list(fieldnames)
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=names)
    w.writeheader()
    for r in rows:
        w.writerow({k: to_builtin(v) for k, v in r.items()})
    _atomic_write_bytes(Path(path), ("﻿" + buf.getvalue()).encode("utf-8"))


def load_csv(path: Path) -> list[dict[str, str]]:
    """讀 CSV（容許 BOM），每列是 {欄位: 字串}。"""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def link_or_copy(src: Path, dst: Path, allow_link: bool = True) -> bool:
    """建立硬連結（不佔額外空間）；跨檔案系統、不支援或 allow_link=False 時改為複製。回傳是否為硬連結。

    dst 已存在時先刪除再建立（同原資料夾）。
    """
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    if allow_link:
        try:
            dst.hardlink_to(src)
            return True
        except (OSError, NotImplementedError):
            pass
    shutil.copy2(src, dst)
    return False


def sha256_json(data: Any) -> str:
    """資料的雜湊（鍵排序後的 JSON），用來辨識兩次執行的設定是否相同。"""
    text = json.dumps(to_builtin(data), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
