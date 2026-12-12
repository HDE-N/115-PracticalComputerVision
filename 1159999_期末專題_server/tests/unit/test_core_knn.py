"""core/knn.py 的 CPU 備案：沒有 GPU 時 knn_mean_dist 改用 SciPy KD-tree，結果同暴力法。

GPU 版在 tests/gpu/test_gpu_knn.py。

程式來源：
  ① pytest（monkeypatch、caplog）；NumPy；PyTorch、SciPy（未安裝時跳過）
  ③ 自行撰寫
"""

from __future__ import annotations

import logging

import numpy as np
import pytest

from gs3d_pipeline.core import knn


def _brute_knn_mean(pts: np.ndarray, k: int) -> np.ndarray:
    d = np.sqrt(((pts[:, None, :] - pts[None, :, :]) ** 2).sum(-1))
    return np.sort(d, axis=1)[:, 1:k + 1].mean(1)


def test_knn_mean_dist_cpu_fallback(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    torch = pytest.importorskip("torch")
    pytest.importorskip("scipy")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    pts = np.random.default_rng(0).uniform(-0.1, 0.1, size=(800, 3))
    log = logging.getLogger("tests.knn")
    caplog.set_level(logging.WARNING, logger="tests.knn")
    md, device, info = knn.knn_mean_dist(pts, k=6, chunk=128, radius=0.005, n_verify=0, log=log)
    assert device == "CPU (scipy)"
    assert info == {}
    np.testing.assert_allclose(md, _brute_knn_mean(pts, 6), rtol=1e-12)
    assert "改用 CPU" in caplog.text


def test_knn_mean_dist_default_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    """log 省略時用模組 logger，不會因 None 出錯。"""
    torch = pytest.importorskip("torch")
    pytest.importorskip("scipy")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    pts = np.random.default_rng(1).uniform(size=(50, 3))
    md, device, _ = knn.knn_mean_dist(pts, k=3, chunk=16, radius=0.1, n_verify=0)
    assert device == "CPU (scipy)"
    assert md.shape == (50,)


def test_morton_code_interleaves_bits() -> None:
    torch = pytest.importorskip("torch")
    q = torch.tensor([[1, 0, 0], [0, 1, 0], [0, 0, 1], [1023, 1023, 1023], [3, 0, 0]], dtype=torch.int64)
    assert knn._morton30(q).tolist() == [1, 2, 4, (1 << 30) - 1, 0b1001]
