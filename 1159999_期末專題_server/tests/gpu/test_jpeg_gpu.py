"""core/jpeg_gpu.py 的 GPU 版（nvJPEG）與 CPU 版（OpenCV）結果一致（需要 CUDA GPU：pytest -m gpu；M6a）。

- 尺寸相同；清晰度（縮圖 Laplacian 變異數）相對差 < 5%；平均亮度差 < 1；過曝比例差 < 0.01；差異小圖平均差 < 2。
  （兩邊的 JPEG 解碼器 IDCT 不同，縮圖演算法也只是近似相同，所以不要求位元相同。）
- 一批中有壞的 JPEG：好的照常用 GPU，壞的改用 CPU 再試並記錄（cpu_retry），CPU 也不能解時 ok = False；
  截斷的 JPEG 只要求不中斷整批。

程式來源：
  ① pytest；NumPy；OpenCV（產生合成 JPEG）
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節「測試」）
"""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from gs3d_pipeline.core.jpeg_gpu import check_decode, measure_jpegs, pick_device

pytestmark = pytest.mark.gpu


def _jpegs(n: int = 6, w: int = 1280, h: int = 960) -> list[bytes]:
    """有紋理也有平滑區的彩色影像；每張模糊程度不同（清晰度分布在不同量級）。"""
    rng = np.random.default_rng(0)
    out = []
    for i in range(n):
        img = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
        img = cv2.GaussianBlur(img, (0, 0), 0.5 + i)                   # [引用] OpenCV
        cv2.rectangle(img, (w // 4, h // 4), (w // 2, h // 2), (250, 250, 250), -1)
        cv2.putText(img, f"frame {i}", (40, h - 60), cv2.FONT_HERSHEY_SIMPLEX, 3.0, (20, 20, 20), 6)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        assert ok
        out.append(buf.tobytes() + b"\x00" * 32)                       # 同 UVC MJPEG 結尾補 0
    return out


def test_pick_device_gpu(cuda: None) -> None:
    pytest.importorskip("torchvision")
    assert pick_device() == "cuda" and pick_device(prefer_gpu=False) == "cpu"


def test_gpu_measure_matches_cpu(cuda: None) -> None:
    pytest.importorskip("torchvision")
    datas = _jpegs()
    gpu = measure_jpegs(datas, 640, 160, "cuda")
    cpu = measure_jpegs(datas, 640, 160, "cpu")
    for g, c in zip(gpu, cpu, strict=True):
        assert g["ok"] and c["ok"] and not g["cpu_retry"]
        assert (g["width"], g["height"]) == (c["width"], c["height"]) == (1280, 960)
        assert g["lap_var"] == pytest.approx(c["lap_var"], rel=0.05)
        assert abs(g["mean"] - c["mean"]) < 1.0
        assert abs(g["sat_ratio"] - c["sat_ratio"]) < 0.01
        assert g["small"].shape == c["small"].shape == (120, 160) and g["small"].dtype == np.uint8
        assert np.abs(g["small"].astype(float) - c["small"].astype(float)).mean() < 2.0


def test_gpu_bad_frames_retry_on_cpu(cuda: None) -> None:
    pytest.importorskip("torchvision")
    good = _jpegs(3, 320, 240)
    datas = [good[0], b"\xff\xd8 not a jpeg at all", good[1], good[2][: len(good[2]) // 2]]
    res = measure_jpegs(datas, 160, 80, "cuda")
    for k in (0, 2):
        assert res[k]["ok"] and not res[k]["cpu_retry"]
    assert not res[1]["ok"] and res[1]["cpu_retry"] and "無法解碼" in res[1]["error"]
    assert "ok" in res[3]          # 截斷的 JPEG：各解碼器處理方式不同（可能解出一部分），只要求不中斷整批
    sizes = check_decode(datas, "cuda")
    assert [s["ok"] for s in sizes][:3] == [True, False, True]
    assert (sizes[0]["width"], sizes[0]["height"]) == (320, 240) and sizes[1]["cpu_retry"]
