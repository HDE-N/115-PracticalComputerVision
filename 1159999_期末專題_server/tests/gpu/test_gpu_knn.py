"""core/knn.py 的 GPU 版：精確 kNN 與最近點距離 = 暴力法（需要 CUDA GPU：pytest -m gpu）。

測試點雲刻意包含密集區、稀疏區與很遠的離群點，讓「外擴半徑 → 放大半徑 → 全部點」各級都會用到。

程式來源：
  ① pytest；NumPy；PyTorch（暴力法參考值用同樣的 torch.cdist 精確模式）
  ③ 自行撰寫
"""

from __future__ import annotations

import numpy as np
import pytest

from gs3d_pipeline.core import knn

pytestmark = pytest.mark.gpu


def _cloud(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    dense = rng.uniform(-0.05, 0.05, size=(10000, 3))                 # 約 5 mm 間距
    sparse = rng.uniform(-0.5, 0.5, size=(2000, 3))                   # 約 8 cm 間距
    far = rng.uniform(4.0, 6.0, size=(12, 3))                         # 遠處的離群點
    return np.vstack([dense, sparse, far]).astype(np.float32)


def _brute_knn_gpu(pts: np.ndarray, k: int) -> np.ndarray:
    import torch

    P = torch.from_numpy(pts).cuda()
    out = []
    for i in range(0, len(P), 1024):
        d = torch.cdist(P[i:i + 1024], P, compute_mode="donot_use_mm_for_euclid_dist")
        out.append(torch.topk(d, k + 1, dim=1, largest=False).values[:, 1:].mean(1))
    return torch.cat(out).cpu().numpy()


def _brute_knn_np(pts: np.ndarray, k: int) -> np.ndarray:
    p = pts.astype(np.float64)
    out = []
    for i in range(0, len(p), 1000):
        d = np.sqrt(((p[i:i + 1000, None, :] - p[None, :, :]) ** 2).sum(-1))
        out.append(np.sort(d, axis=1)[:, 1:k + 1].mean(1))
    return np.concatenate(out)


def test_knn_mean_dist_gpu_matches_brute_force(cuda: None) -> None:
    pts = _cloud(0)
    md, device, info = knn.knn_mean_dist(pts, k=8, chunk=512, radius=0.002, n_verify=500)
    assert device == "GPU"
    assert md.shape == (len(pts),)
    np.testing.assert_allclose(md, _brute_knn_gpu(pts, 8), rtol=0, atol=1e-9)
    np.testing.assert_allclose(md, _brute_knn_np(pts, 8), rtol=0, atol=1e-6)
    assert info["verify_samples"] == 500
    assert info["verify_max_diff_m"] == 0.0
    radii = [lv["radius_m"] for lv in info["levels"]]
    assert radii[0] == pytest.approx(0.002)
    assert radii[-1] is None                                          # 離群點最後和全部點比
    assert sum(lv["resolved"] for lv in info["levels"]) == len(pts)


def test_knn_mean_dist_gpu_small_cloud(cuda: None) -> None:
    """點數少於 k+1 的批次：候選不足時放大半徑，結果仍正確。"""
    pts = np.random.default_rng(1).uniform(size=(40, 3)).astype(np.float32)
    md, device, _ = knn.knn_mean_dist(pts, k=5, chunk=7, radius=1e-4, n_verify=40)
    assert device == "GPU"
    np.testing.assert_allclose(md, _brute_knn_np(pts, 5), rtol=0, atol=1e-6)


def test_nn_dist_gpu_matches_brute_force(cuda: None) -> None:
    import torch

    rng = np.random.default_rng(2)
    ref = rng.uniform(-0.1, 0.1, size=(6000, 3)).astype(np.float32)
    query = np.vstack([rng.uniform(-0.15, 0.15, size=(3000, 3)),
                       rng.uniform(1.0, 3.0, size=(20, 3))]).astype(np.float32)        # 遠處的查詢點
    d = knn.nn_dist_gpu(query, ref, radius=0.003, chunk=256)
    assert d.dtype == np.float64
    Q, R = torch.from_numpy(query).cuda(), torch.from_numpy(ref).cuda()
    ref_gpu = torch.cdist(Q, R, compute_mode="donot_use_mm_for_euclid_dist").min(1).values.cpu().numpy()
    np.testing.assert_allclose(d, ref_gpu, rtol=0, atol=1e-9)
    q64, r64 = query.astype(np.float64), ref.astype(np.float64)
    ref_np = np.concatenate([np.sqrt(((q64[i:i + 500, None] - r64[None]) ** 2).sum(-1)).min(1)
                             for i in range(0, len(q64), 500)])
    np.testing.assert_allclose(d, ref_np, rtol=0, atol=1e-6)
