"""以 gsplat 從 COLMAP 相機渲染 3DGS（GPU）。S12 清理前後比較、S11 也可用。

設定與 gsplat examples/simple_trainer.py 的評估相同：黑色背景、使用全部 SH 階數、classic 光柵化、結果裁到 0–1，
因此以同一組相機渲染原始模型時，PSNR 應與 S10（gsplat 的 val 指標）一致。

程式來源：
  ① 外部套件 / GitHub 倉庫：gsplat v1.5.3 `gsplat.rasterization`（github.com/nerfstudio-project/gsplat，Apache-2.0）；PyTorch；NumPy
  ② 本專題既有模組：common/core/gs_ply.py（Gaussians）
  ③ 本檔自行撰寫：PLY 欄位 → gsplat 張量的轉換、COLMAP 位姿 → viewmat、PSNR 計算
"""
from __future__ import annotations

import math

import numpy as np

from .gs_ply import Gaussians


class GaussianRenderer:
    def __init__(self, g: Gaussians, device: str = "cuda"):
        import torch
        from gsplat import rasterization
        self.torch, self.rasterization, self.device = torch, rasterization, device
        n, k = len(g), g.shN.shape[1] // 3
        self.sh_degree = int(round(math.sqrt(k + 1))) - 1
        t = lambda a: torch.from_numpy(np.ascontiguousarray(a, np.float32)).to(device)  # noqa: E731
        self.means, self.quats = t(g.means), t(g.quats)
        self.scales = torch.exp(t(g.scales))                     # PLY 存 log 尺度
        self.opacities = torch.sigmoid(t(g.opacities))           # PLY 存 logit
        # [引用] gsplat simple_trainer.py：colors = cat([sh0 (N,1,3), shN (N,K,3)], 1)；
        #        PLY 的 f_rest 是 shN.permute(0, 2, 1).reshape(N, -1)（gsplat exporter），這裡反向還原
        sh = np.concatenate([g.sh0[:, None, :], g.shN.reshape(n, 3, k).transpose(0, 2, 1)], 1)
        self.colors = t(sh)

    def render(self, K: np.ndarray, R: np.ndarray, tvec: np.ndarray, width: int, height: int):
        """K：3x3；R、tvec：COLMAP cam_from_world。回傳 (RGB (H, W, 3) 0–1, alpha (H, W))。"""
        torch = self.torch
        vm = np.eye(4, dtype=np.float32)
        vm[:3, :3], vm[:3, 3] = R, tvec
        with torch.no_grad():
            # [引用] gsplat.rasterization：3DGS 光柵化（評估設定同 simple_trainer.py Runner.eval）
            colors, alphas, _ = self.rasterization(
                means=self.means, quats=self.quats, scales=self.scales, opacities=self.opacities,
                colors=self.colors, viewmats=torch.from_numpy(vm)[None].to(self.device),
                Ks=torch.from_numpy(np.asarray(K, np.float32))[None].to(self.device),
                width=int(width), height=int(height), sh_degree=self.sh_degree,
                near_plane=0.01, far_plane=1e10, render_mode="RGB")
        rgb = torch.clamp(colors[0], 0.0, 1.0).cpu().numpy()
        return rgb, alphas[0, ..., 0].cpu().numpy()


def psnr(a: np.ndarray, b: np.ndarray, mask: np.ndarray | None = None) -> float:
    """a、b 為 0–1 的 RGB；mask (H, W) 只算其中的像素（三個通道一起平均）。"""
    d = (np.asarray(a, np.float64) - np.asarray(b, np.float64)) ** 2
    if mask is not None:
        if not mask.any():
            return float("nan")
        d = d[mask]
    mse = float(d.mean())
    return float("inf") if mse == 0 else 10.0 * math.log10(1.0 / mse)
