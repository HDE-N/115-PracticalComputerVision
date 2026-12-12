"""以 gsplat 從 COLMAP 相機渲染 3DGS（GPU）。cleanup 清理前後比較、export 渲染比較、evaluate 用。

設定與 gsplat examples/simple_trainer.py 的評估相同：
  - 黑色背景、使用全部 SH 階數、結果裁到 0–1。
  - 光柵化模式與訓練時相同（classic，或 --antialiased 訓練的 antialiased）。
因此以同一組相機渲染原始模型時，PSNR 應與 train 步驟（gsplat 的 val 指標）一致。

antialiased 模式訓練的模型，不透明度是配合「投影後模糊 + 不透明度補償」學出來的，必須用同樣的模式渲染，
否則細小的高斯會太不透明。

程式來源：
  ① gsplat v1.5.3 `gsplat.rasterization`（github.com/nerfstudio-project/gsplat，Apache-2.0）的
     rasterize_mode（"classic" | "antialiased"）；simple_trainer.py Config.antialiased；PyTorch；NumPy
  ② 移植自原資料夾 common/core/gs_render.py（2026-12-12）：GaussianRenderer、psnr、RENDER_MODES 不變；
     render_mode_of(s10_run) 拆成純函式 render_mode_from(stats, cfg_yml_text)，
     讀檔由步驟負責（core 不知道 run 資料夾結構）；
     core/gs_ply.py（Gaussians）
  ③ 自行撰寫（原資料夾撰寫）：PLY 欄位 → gsplat 張量的轉換、COLMAP 位姿 → viewmat、PSNR 計算、渲染模式判斷
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

import numpy as np

from gs3d_pipeline.core.gs_ply import Gaussians

RENDER_MODES = ("classic", "antialiased")

# [引用] gsplat simple_trainer.py：Config 以 yaml 存成 cfg.yml，antialiased: true 時 rasterize_mode = "antialiased"
_ANTIALIASED_RE = re.compile(r"^antialiased:\s*true\s*$", re.M)


def render_mode_from(stats: Mapping[str, Any] | None, cfg_yml_text: str | None) -> str:
    """train run 的光柵化模式。

    優先用 stats.json 的 rasterize_mode；沒有時看 gsplat cfg.yml 的 antialiased；都沒有 = classic。
    stats、cfg_yml_text 由呼叫端讀檔後傳入（檔案不存在時傳 None）。
    """
    if stats is not None:
        m = stats.get("rasterize_mode")
        if m in RENDER_MODES:
            return str(m)
    if cfg_yml_text is not None and _ANTIALIASED_RE.search(cfg_yml_text):
        return "antialiased"
    return "classic"


class GaussianRenderer:
    def __init__(self, g: Gaussians, device: str = "cuda", mode: str = "classic") -> None:
        import torch
        from gsplat import rasterization

        if mode not in RENDER_MODES:
            raise ValueError(f"渲染模式只能是 {RENDER_MODES}：{mode}")
        self.torch, self.rasterization, self.device, self.mode = torch, rasterization, device, mode
        n, k = len(g), g.shN.shape[1] // 3
        self.sh_degree = round(math.sqrt(k + 1)) - 1

        def t(a: np.ndarray) -> Any:
            return torch.from_numpy(np.ascontiguousarray(a, np.float32)).to(device)

        self.means, self.quats = t(g.means), t(g.quats)
        self.scales = torch.exp(t(g.scales))                     # PLY 存 log 尺度
        self.opacities = torch.sigmoid(t(g.opacities))           # PLY 存 logit
        # [引用] gsplat simple_trainer.py：colors = cat([sh0 (N,1,3), shN (N,K,3)], 1)；
        #        PLY 的 f_rest 是 shN.permute(0, 2, 1).reshape(N, -1)（gsplat exporter），這裡反向還原
        sh = np.concatenate([g.sh0[:, None, :], g.shN.reshape(n, 3, k).transpose(0, 2, 1)], 1)
        self.colors = t(sh)

    def render(self, K: np.ndarray, R: np.ndarray, tvec: np.ndarray, width: int,
               height: int) -> tuple[np.ndarray, np.ndarray]:
        """K：3x3；R、tvec：COLMAP cam_from_world。回傳 (RGB (H, W, 3) 0–1, alpha (H, W))。"""
        torch = self.torch
        vm = np.eye(4, dtype=np.float32)
        vm[:3, :3], vm[:3, 3] = R, tvec
        with torch.no_grad():
            # [引用] gsplat.rasterization：3DGS 光柵化
            #        （評估設定同 simple_trainer.py Runner.eval；rasterize_mode 同訓練）
            colors, alphas, _ = self.rasterization(
                means=self.means, quats=self.quats, scales=self.scales, opacities=self.opacities,
                colors=self.colors, viewmats=torch.from_numpy(vm)[None].to(self.device),
                Ks=torch.from_numpy(np.asarray(K, np.float32))[None].to(self.device),
                width=int(width), height=int(height), sh_degree=self.sh_degree,
                near_plane=0.01, far_plane=1e10, render_mode="RGB", rasterize_mode=self.mode)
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
