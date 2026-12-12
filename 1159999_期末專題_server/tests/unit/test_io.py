"""runtime/io.py：原子寫入、型別轉換、JSON Lines、SHA-256、CSV、硬連結或複製。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pytest

from gs3d_pipeline.runtime import io


def test_to_builtin_converts_numpy_and_nan() -> None:
    data = {"a": np.float32(1.5), "b": np.int64(3), "c": np.array([1, 2]), "d": float("nan"), "e": math.inf,
            "f": (1, Path("x/y")), "g": np.bool_(True), 1: "key"}
    out = io.to_builtin(data)
    assert out == {"a": 1.5, "b": 3, "c": [1, 2], "d": None, "e": None, "f": [1, "x/y"], "g": True, "1": "key"}
    assert type(out["b"]) is int and type(out["g"]) is bool


def test_write_json_atomic_roundtrip_and_no_tmp_left(tmp_path: Path) -> None:
    p = tmp_path / "sub" / "a.json"
    io.write_json_atomic(p, {"中文": 1, "x": np.float64(2.0)})
    assert io.read_json(p) == {"中文": 1, "x": 2.0}
    io.write_json_atomic(p, {"v": 2})
    assert io.read_json(p) == {"v": 2}
    assert [q.name for q in p.parent.iterdir()] == ["a.json"]


def test_atomic_write_file_mode_follows_umask(tmp_path: Path) -> None:
    """mkstemp 建立的暫存檔是 0600；寫完要和一般 open() 建立的檔案權限相同。"""
    ref = tmp_path / "ref.txt"
    ref.write_text("x", encoding="utf-8")
    p = tmp_path / "a.txt"
    io.write_text_atomic(p, "x")
    assert p.stat().st_mode & 0o777 == ref.stat().st_mode & 0o777


def test_write_json_rejects_unserializable_and_keeps_old(tmp_path: Path) -> None:
    p = tmp_path / "a.json"
    io.write_json_atomic(p, {"ok": True})
    with pytest.raises(TypeError):
        io.write_json_atomic(p, {"bad": object()})
    assert io.read_json(p) == {"ok": True}
    assert [q.name for q in tmp_path.iterdir()] == ["a.json"]


def test_yaml_roundtrip_and_empty(tmp_path: Path) -> None:
    p = tmp_path / "a.yaml"
    io.write_yaml_atomic(p, {"b": [1, 2], "a": "中文"})
    assert io.load_yaml(p) == {"b": [1, 2], "a": "中文"}
    assert list(io.load_yaml(p)) == ["b", "a"]                # 保留鍵的順序
    e = tmp_path / "empty.yaml"
    e.write_text("", encoding="utf-8")
    assert io.load_yaml(e) == {}
    bom = tmp_path / "bom.yaml"
    bom.write_bytes("﻿k: 1\n".encode())
    assert io.load_yaml(bom) == {"k": 1}


def test_read_json_or_default(tmp_path: Path) -> None:
    assert io.read_json_or(tmp_path / "none.json", 5) == 5


def test_append_jsonl(tmp_path: Path) -> None:
    p = tmp_path / "e.jsonl"
    io.append_jsonl(p, {"a": 1})
    io.append_jsonl(p, {"b": "中"})
    lines = p.read_text(encoding="utf-8").splitlines()
    assert [json.loads(x) for x in lines] == [{"a": 1}, {"b": "中"}]


def test_save_csv_bytes_like_original(tmp_path: Path) -> None:
    """CSV 格式（M2，docs/data_contracts.md 第 9 節）：UTF-8 BOM、\\r\\n、欄位依出現順序、缺的欄位與 NaN 為空字串。"""
    p = tmp_path / "sub" / "a.csv"
    io.save_csv(p, [{"a": np.int64(1), "b": np.float64(0.5)}, {"a": 2, "c": "中", "b": float("nan")}])
    assert p.read_bytes() == b"\xef\xbb\xbf" + "a,b,c\r\n1,0.5,\r\n2,,中\r\n".encode()
    assert io.load_csv(p) == [{"a": "1", "b": "0.5", "c": ""}, {"a": "2", "b": "", "c": "中"}]
    assert [x.name for x in p.parent.iterdir()] == ["a.csv"]      # 沒有留下暫存檔

    q = tmp_path / "b.csv"
    io.save_csv(q, [{"y": 1}], fieldnames=["x", "y"])            # 指定欄位順序
    assert q.read_bytes() == b"\xef\xbb\xbf" + b"x,y\r\n,1\r\n"
    io.save_csv(q, [], fieldnames=["x"])                          # 沒有資料列：只有表頭
    assert io.load_csv(q) == [] and q.read_bytes() == b"\xef\xbb\xbfx\r\n"


def test_link_or_copy(tmp_path: Path) -> None:
    src = tmp_path / "src.jpg"
    src.write_bytes(b"jpeg")
    dst = tmp_path / "out" / "a" / "dst.jpg"
    assert io.link_or_copy(src, dst) is True                     # 同一檔案系統：硬連結
    assert dst.samefile(src)
    assert io.link_or_copy(src, dst) is True                     # 已存在：先刪除再建立

    cp = tmp_path / "out" / "copy.jpg"
    cp.write_bytes(b"old")
    assert io.link_or_copy(src, cp, allow_link=False) is False   # 不允許硬連結（例：來源在原資料夾）
    assert cp.read_bytes() == b"jpeg" and not cp.samefile(src)


def test_sha256(tmp_path: Path) -> None:
    p = tmp_path / "f.bin"
    p.write_bytes(b"abc" * 1000)
    assert io.sha256_file(p, chunk=7) == hashlib.sha256(b"abc" * 1000).hexdigest()
    assert io.sha256_json({"a": 1, "b": 2}) == io.sha256_json({"b": 2, "a": 1})
    assert io.sha256_json({"a": 1}) != io.sha256_json({"a": 2})
