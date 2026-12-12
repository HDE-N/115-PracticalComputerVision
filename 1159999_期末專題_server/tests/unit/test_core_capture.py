"""core/capture.py：JPEG 結構（含 EOI 後的 0 填充）、SHA256SUMS、session 檔案清單、影像分析與清晰度量測。

程式來源：
  ① pytest；NumPy；OpenCV（cv2.imencode 產生合成 JPEG、cv2.GaussianBlur）
  ③ 自行撰寫
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import cv2
import numpy as np
import pytest

from gs3d_pipeline.core.capture import (
    analyze_image,
    check_jpeg_structure,
    list_files,
    measure_image,
    read_sums,
    sha256_file,
)


def _jpeg(img: np.ndarray, pad: int = 0) -> bytes:
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes() + b"\x00" * pad


def _noise(h: int = 48, w: int = 64, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, 256, (h, w, 3), dtype=np.uint8)


def test_jpeg_structure_ok_with_zero_padding() -> None:
    data = _jpeg(_noise(), pad=362)
    assert check_jpeg_structure(data) == (True, "", 362)
    assert check_jpeg_structure(_jpeg(_noise())) == (True, "", 0)


@pytest.mark.parametrize(("data", "needle"), [
    (b"\x00\x01\x02\x03", "SOI"),
    (b"\xff\xd8\x00\x00\x00", "EOI"),
])
def test_jpeg_structure_bad_head_or_no_eoi(data: bytes, needle: str) -> None:
    ok, reason, _ = check_jpeg_structure(data)
    assert not ok and needle in reason


def test_jpeg_structure_nonzero_tail_is_bad() -> None:
    ok, reason, n = check_jpeg_structure(_jpeg(_noise()) + b"\x00\x07\x00")
    assert not ok and n == 3 and "非 0" in reason


def test_read_sums_formats(tmp_path: Path) -> None:
    p = tmp_path / "SHA256SUMS"
    p.write_text("# 註解\n"
                 "ABCDEF  ./group_00001/cam0.jpg\n"
                 "123456 *group_00001/cam1.jpg\n"
                 "\n"
                 "只有一欄\n", encoding="utf-8")
    assert read_sums(p) == {"group_00001/cam0.jpg": "abcdef", "group_00001/cam1.jpg": "123456"}


def test_list_files_skips_hidden_and_history(tmp_path: Path) -> None:
    for rel in ("session.json", "group_00001/cam0.jpg", "group_00001/.tmp", ".hidden/x", "_history/session_1.json"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x")
    assert [r.as_posix() for r in list_files(tmp_path)] == ["group_00001/cam0.jpg", "session.json"]


def test_sha256_file(tmp_path: Path) -> None:
    p = tmp_path / "a.bin"
    p.write_bytes(b"abc" * 1000)
    assert sha256_file(p, chunk=7) == hashlib.sha256(b"abc" * 1000).hexdigest()


def test_analyze_image(tmp_path: Path) -> None:
    data = _jpeg(_noise(48, 64), pad=100)
    p = tmp_path / "cam0.jpg"
    p.write_bytes(data)
    r = analyze_image(p, decode=True, thumb_w=32)
    assert r["bytes"] == len(data) and r["sha256"] == hashlib.sha256(data).hexdigest()
    assert r["jpeg_ok"] and r["pad_bytes"] == 100 and (r["width"], r["height"]) == (64, 48)
    assert r["thumb"].shape == (24, 32, 3)
    r = analyze_image(p, decode=False, thumb_w=32)
    assert r["width"] is None and r["thumb"] is None


def test_analyze_image_undecodable(tmp_path: Path) -> None:
    p = tmp_path / "bad.jpg"
    p.write_bytes(b"\xff\xd8garbage\xff\xd9")
    r = analyze_image(p, decode=True, thumb_w=32)
    assert not r["jpeg_ok"] and "無法解碼" in r["jpeg_reason"]


def test_measure_image_sharp_vs_blurred(tmp_path: Path) -> None:
    sharp = _noise(96, 128, seed=1)
    blurred = cv2.GaussianBlur(sharp, (0, 0), 3.0)
    (tmp_path / "s.jpg").write_bytes(_jpeg(sharp))
    (tmp_path / "b.jpg").write_bytes(_jpeg(blurred))
    a = measure_image(tmp_path / "s.jpg", 64)
    b = measure_image(tmp_path / "b.jpg", 64)
    assert a["lap_var"] > 10 * b["lap_var"]
    assert a["thumb"].shape == (48, 64)
    assert 0.0 <= a["sat_ratio"] < 0.1 and 100 < a["mean"] < 155


def test_measure_image_saturation_and_error(tmp_path: Path) -> None:
    (tmp_path / "w.jpg").write_bytes(_jpeg(np.full((48, 64, 3), 255, np.uint8)))
    r = measure_image(tmp_path / "w.jpg", 32)
    assert r["sat_ratio"] == 1.0 and r["lap_var"] == 0.0
    (tmp_path / "x.jpg").write_bytes(b"not a jpeg")
    assert measure_image(tmp_path / "x.jpg", 32) == {"error": "無法解碼"}
