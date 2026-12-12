"""GPU 精確最近鄰（cleanup 統計式離群點的 kNN、dense 的 3DGS ↔ 稠密點距離共用）。

做法（結果與暴力法完全相同，只影響速度）：
  1. 點依 Morton 碼排序，空間上相近的點排在一起。
  2. 每批查詢點只和「外框外擴 r」內的候選點比。
  3. 第 k 個鄰居（或最近點）距離超出 r 的，放大 r 重算，最後和全部點比。
距離一律用 torch.cdist 精確模式：矩陣乘法展開在 float32、公尺座標下，對 mm 級距離有相消誤差。

函式：
  knn_mean_dist(pts, k, chunk, radius, n_verify, log) → 每點到最近 k 個鄰居（不含自己）的平均距離；
      GPU 失敗時改 CPU KD-tree
  nn_dist_gpu(query, ref, radius, chunk) → 每個查詢點到參考點雲的最近距離

程式來源：
  ① PyTorch（torch.cdist 精確模式、torch.topk、torch.argsort）；NumPy；
     SciPy cKDTree / scikit-learn NearestNeighbors（CPU 備案）
     - Morton 碼位元交錯的 magic number 寫法（F. Giesen, "Decoding Morton Codes", 2009，常見公開寫法）
  ② 移植自原資料夾 common/core/knn.py（2026-12-12，做法與結果不變；只補型別，log 參數可省略）
  ③ 自行撰寫（原資料夾 S12 第 2 版、S11 dense.py 撰寫）：外擴候選 + 逐級放大的精確 kNN、抽樣驗證
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

CAND_BLOCK = 1 << 17          # 候選點每塊數量（cdist 輸出 = 批數 × 131072 × 4 bytes）

# 名稱在 runtime.logs 的 "gs3d" 之下，步驟設定的 handler 會收到（core 不能 import runtime，因此直接寫名稱）
_LOG = logging.getLogger("gs3d.core.knn")


def _morton30(q: Any) -> Any:
    """q：(N, 3) int64 tensor、各軸 0–1023 → 30 bit Morton 碼（3 軸位元交錯：空間上相近的點，碼值也相近）。"""
    def spread(x: Any) -> Any:
        # [引用] 10 bit 位元交錯的常見 magic number 寫法（F. Giesen, "Decoding Morton Codes", 2009）
        x = (x | (x << 16)) & 0xFF0000FF
        x = (x | (x << 8)) & 0x0300F00F
        x = (x | (x << 4)) & 0x030C30C3
        x = (x | (x << 2)) & 0x09249249
        return x
    return spread(q[:, 0]) | (spread(q[:, 1]) << 1) | (spread(q[:, 2]) << 2)


# ---------------------------------------------------------------- kNN（同一個點雲內）
def _knn_gpu(pts: np.ndarray, k: int, chunk: int, radius: float, n_verify: int,
             log: logging.Logger) -> tuple[np.ndarray, dict[str, Any]]:
    """GPU 精確 kNN：Morton 排序 → 每批只和外框外擴 r 內的點比 → 第 k 鄰居 > r 的放大 r 重算（最後和全部點比）。

    正確性：查詢點在本批外框內，所以與它距離 ≤ r 的點必在「外框外擴 r」的候選中；
    若候選中的第 k 鄰居距離 ≤ r，最近的 k+1 個點（含自己）都在候選中，結果與暴力法相同。
    """
    import torch

    dev = "cuda"
    P = torch.from_numpy(np.ascontiguousarray(pts, np.float32)).to(dev)
    n = len(P)
    lo = P.min(0).values
    span = float((P.max(0).values - lo).max().clamp_min(1e-9))
    order = torch.argsort(_morton30(((P - lo) / span * 1023).long().clamp_(0, 1023)))
    Ps = P[order].contiguous()                        # Morton 順序
    del P

    def nearest(Q: Any, C: Any) -> Any:
        """Q 到 C 的最近 k+1 個距離（含自己，由小到大）；C 分塊計算後合併。"""
        best: Any = None
        for j in range(0, len(C), CAND_BLOCK):
            # [引用] torch.cdist 精確模式（不用矩陣乘法展開，避免 float32 在 mm 尺度的相消誤差）+ torch.topk
            d = torch.cdist(Q, C[j:j + CAND_BLOCK], compute_mode="donot_use_mm_for_euclid_dist")
            if best is not None:
                d = torch.cat([best, d], 1)
            best = torch.topk(d, min(k + 1, d.shape[1]), dim=1, largest=False).values
        return best

    md = torch.full((n,), float("nan"), device=dev)
    pending = torch.arange(n, device=dev)
    levels: list[dict[str, Any]] = []
    for r in (radius, 4 * radius, 16 * radius, None):  # None = 和全部點比
        if len(pending) == 0:
            break
        left: list[Any] = []
        for i in range(0, len(pending), chunk):
            ids = pending[i:i + chunk]
            Q = Ps[ids]
            if r is None:
                C = Ps
            else:
                bmin, bmax = Q.min(0).values - r, Q.max(0).values + r
                C = Ps[((Ps >= bmin) & (Ps <= bmax)).all(1)]
            best = nearest(Q, C)
            if best.shape[1] < k + 1:                 # 候選不足 k+1 個（含自己）
                left.append(ids)
                continue
            ok = torch.ones(len(ids), dtype=torch.bool, device=dev) if r is None else best[:, k] <= r
            md[ids[ok]] = best[ok, 1:].mean(1)
            if not bool(ok.all()):
                left.append(ids[~ok])
        n_left = sum(len(x) for x in left)
        levels.append({"radius_m": r, "queries": len(pending), "resolved": int(len(pending) - n_left)})
        pending = torch.cat(left) if left else pending[:0]
    if len(pending):
        raise RuntimeError(f"{len(pending)} 點找不到 {k} 個鄰居")
    for lv in levels:
        rr = "全部點" if lv["radius_m"] is None else f"外擴 {lv['radius_m'] * 1000:.0f} mm"
        log.info(f"   GPU kNN {rr}：{lv['queries']} 點中 {lv['resolved']} 點確定")

    max_diff = None
    nv = min(int(n_verify), n)
    if nv > 0:                                        # 抽樣與全體暴力法比對
        sel = torch.randperm(n, generator=torch.Generator().manual_seed(0))[:nv].to(dev)
        ref = torch.cat([nearest(Ps[sel[i:i + chunk]], Ps)[:, 1:].mean(1) for i in range(0, nv, chunk)])
        max_diff = float((ref - md[sel]).abs().max())
    res = torch.empty(n, device=dev)
    res[order] = md
    out: np.ndarray = res.cpu().numpy()
    del Ps, md, res
    torch.cuda.empty_cache()
    return out, {"levels": levels, "verify_samples": nv, "verify_max_diff_m": max_diff}


def knn_mean_dist(pts: np.ndarray, k: int, chunk: int, radius: float, n_verify: int,
                  log: logging.Logger | None = None) -> tuple[np.ndarray, str, dict[str, Any]]:
    """每點到最近 k 個鄰居（不含自己）的平均距離。先用 GPU（_knn_gpu），失敗才改 CPU KD-tree。

    回傳（平均距離, 使用的裝置文字, GPU 的分級與抽樣驗證資訊）。log 省略時用本模組的 logger。
    """
    log = log or _LOG
    try:
        import torch

        if not torch.cuda.is_available():
            raise RuntimeError("torch.cuda.is_available() = False")
        md, info = _knn_gpu(pts, k, chunk, radius, n_verify, log)
        return md, "GPU", info
    except Exception as e:  # GPU 不可用或記憶體不足（torch.OutOfMemoryError）→ CPU
        log.warning(f"GPU kNN 失敗（{type(e).__name__}: {e}），改用 CPU KD-tree")
    try:
        from scipy.spatial import cKDTree

        # [引用] SciPy cKDTree.query：KD-tree 最近鄰（workers=-1 用全部 CPU 核心）
        d, _ = cKDTree(pts).query(pts, k=k + 1, workers=-1)
        return d[:, 1:].mean(1), "CPU (scipy)", {}
    except ImportError:
        from sklearn.neighbors import NearestNeighbors

        # [引用] scikit-learn NearestNeighbors：KD-tree 最近鄰
        d, _ = NearestNeighbors(n_neighbors=k + 1, n_jobs=-1).fit(pts).kneighbors(pts)
        return d[:, 1:].mean(1), "CPU (scikit-learn)", {}


# ---------------------------------------------------------------- 最近點（查詢點 → 另一個點雲）
def nn_dist_gpu(query: np.ndarray, ref: np.ndarray, radius: float = 0.01, chunk: int = 4096) -> np.ndarray:
    """每個查詢點到參考點雲的最近距離（公尺，精確）。

    兩邊都依 Morton 碼排序；每批查詢點（空間上集中）只和「外框外擴 r」內的參考點比。
    正確性：若最近點距離 ≤ r，它一定在外擴 r 的候選中，所以候選中的最近距離 ≤ r 時就是答案；
    否則放大 r（4×、16×、64×、全部）重算。
    """
    import torch

    dev = "cuda"
    R = torch.from_numpy(np.ascontiguousarray(ref, np.float32)).to(dev)
    Q = torch.from_numpy(np.ascontiguousarray(query, np.float32)).to(dev)
    lo = torch.minimum(R.min(0).values, Q.min(0).values)
    span = float((torch.maximum(R.max(0).values, Q.max(0).values) - lo).max().clamp_min(1e-9))

    def code(P: Any) -> Any:
        return _morton30(((P - lo) / span * 1023).long().clamp_(0, 1023))

    Rs = R[torch.argsort(code(R))].contiguous()
    del R
    q_order = torch.argsort(code(Q))
    Qs = Q[q_order].contiguous()
    del Q

    def nearest(q: Any, C: Any) -> Any:
        best: Any = None
        for j in range(0, len(C), CAND_BLOCK):
            # [引用] torch.cdist 精確模式（不用矩陣乘法展開，避免 float32 在 mm 尺度的相消誤差）
            d = torch.cdist(q, C[j:j + CAND_BLOCK], compute_mode="donot_use_mm_for_euclid_dist").min(1).values
            best = d if best is None else torch.minimum(best, d)
        return best

    out = torch.full((len(Qs),), float("nan"), device=dev)
    pending = torch.arange(len(Qs), device=dev)
    for r in (radius, 4 * radius, 16 * radius, 64 * radius, None):
        if len(pending) == 0:
            break
        left: list[Any] = []
        for i in range(0, len(pending), chunk):
            ids = pending[i:i + chunk]
            q = Qs[ids]
            if r is None:
                C = Rs
            else:
                bmin, bmax = q.min(0).values - r, q.max(0).values + r
                C = Rs[((Rs >= bmin) & (Rs <= bmax)).all(1)]
            if len(C) == 0:
                left.append(ids)
                continue
            d = nearest(q, C)
            ok = torch.ones_like(d, dtype=torch.bool) if r is None else d <= r
            out[ids[ok]] = d[ok]
            if not bool(ok.all()):
                left.append(ids[~ok])
        pending = torch.cat(left) if left else pending[:0]
    res = torch.empty_like(out)
    res[q_order] = out
    arr: np.ndarray = res.cpu().numpy().astype(np.float64)
    del Rs, Qs, out, res
    torch.cuda.empty_cache()
    return arr
