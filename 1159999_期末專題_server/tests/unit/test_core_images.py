"""core/images.py：中文路徑的影像讀寫。

程式來源：
  ① pytest；NumPy；OpenCV
  ③ 自行撰寫
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from gs3d_pipeline.core.images import imread, imwrite


def _image() -> np.ndarray:
    rng = np.random.default_rng(0)
    return rng.integers(0, 256, size=(48, 64, 3), dtype=np.uint8)


def test_png_roundtrip_with_chinese_path(tmp_path: Path) -> None:
    d = tmp_path / "中文資料夾"
    d.mkdir()
    img = _image()
    imwrite(d / "影像.png", img)
    np.testing.assert_array_equal(imread(d / "影像.png"), img)


def test_jpeg_and_flags(tmp_path: Path) -> None:
    import cv2

    img = np.full((32, 32, 3), 128, np.uint8)
    imwrite(tmp_path / "a.jpg", img)
    back = imread(tmp_path / "a.jpg")
    assert back is not None
    assert np.abs(back.astype(int) - 128).max() <= 2
    gray = imread(tmp_path / "a.jpg", cv2.IMREAD_GRAYSCALE)
    assert gray is not None
    assert gray.shape == (32, 32)


def test_no_suffix_writes_png(tmp_path: Path) -> None:
    img = _image()
    imwrite(tmp_path / "noext", img)
    assert (tmp_path / "noext").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    np.testing.assert_array_equal(imread(tmp_path / "noext"), img)


def test_empty_and_missing_files(tmp_path: Path) -> None:
    (tmp_path / "empty.png").write_bytes(b"")
    assert imread(tmp_path / "empty.png") is None
    (tmp_path / "junk.png").write_bytes(b"not an image")
    assert imread(tmp_path / "junk.png") is None
    with pytest.raises(FileNotFoundError):
        imread(tmp_path / "missing.png")
