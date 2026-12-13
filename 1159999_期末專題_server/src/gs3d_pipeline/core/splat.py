"""網頁用 .splat 格式（每顆高斯 32 bytes）的轉換與讀寫（export 步驟用）。

排列（little-endian）：位置 f32×3、尺度 f32×3（exp 後的軸長）、RGBA u8×4、四元數 u8×4（w x y z，× 128 + 128）。
只有 0 階顏色，高階 SH 捨棄。sort=True 時依重要度由大到小排序（網頁可先顯示重要的高斯）。

程式來源：
  ① NumPy
     - [引用] .splat 格式：antimatter15/splat convert.py（github.com/antimatter15/splat，MIT）的欄位排列與重要度排序，
       以 NumPy 重寫（顏色改為四捨五入，原程式為無條件捨去）
  ② 移植自原資料夾 S14/export.py 的 SPLAT_DTYPE、unit_quats、to_splat、splat_to_gaussians（2026-12-12，數值運算不變）；
     core/gs_ply.py（Gaussians、SH_C0）
  ③ 自行撰寫：write_splat、read_splat（原本在 S14 主程式中以 tofile / fromfile 直接寫）；
     M6c（2026-12-13）：trim_count（大小上限內最多幾顆）
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from gs3d_pipeline.core.gs_ply import SH_C0, Gaussians

# [引用] antimatter15/splat convert.py 的 .splat 排列：
#        位置 f32×3、尺度 f32×3、RGBA u8×4、四元數 u8×4（共 32 bytes，little-endian）
SPLAT_DTYPE = np.dtype([("pos", "<f4", (3,)), ("scale", "<f4", (3,)), ("rgba", "u1", (4,)), ("rot", "u1", (4,))])
SPLAT_ITEMSIZE = 32
if SPLAT_DTYPE.itemsize != SPLAT_ITEMSIZE:     # 原版為 assert；改成明確檢查（python -O 也會執行）
    raise RuntimeError(f"SPLAT_DTYPE 應為 {SPLAT_ITEMSIZE} bytes，實際 {SPLAT_DTYPE.itemsize}")


def trim_count(n: int, max_mb: float) -> int:
    """.splat 不超過 max_mb（10⁶ bytes）時最多保留幾顆：min(n, ⌊max_mb × 10⁶ / 32⌋)。"""
    return min(int(n), int(max_mb * 1e6 // SPLAT_ITEMSIZE))


def unit_quats(q: np.ndarray) -> np.ndarray:
    """四元數正規化（長度為 0 的改成單位四元數 (1, 0, 0, 0)），float64。"""
    n = np.linalg.norm(q, axis=1, keepdims=True)
    out = np.where(n > 1e-12, q / np.maximum(n, 1e-12), np.array([1.0, 0.0, 0.0, 0.0]))
    return out.astype(np.float64)


def to_splat(g: Gaussians, sort: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """回傳 (.splat 陣列, 排序索引, 排序後的 RGBA 浮點值 0–255, 排序後的單位四元數)。"""
    alpha = g.alpha().astype(np.float64)
    # [引用] antimatter15 convert.py：重要度 = exp(三軸 log 尺度和) × sigmoid(opacity)，由大到小
    order = (np.argsort(-(np.exp(g.scales.astype(np.float64).sum(1)) * alpha), kind="stable") if sort
             else np.arange(len(g)))
    rgba = np.concatenate([np.clip(g.rgb().astype(np.float64), 0, 1), alpha[:, None]], 1)[order] * 255.0
    q = unit_quats(g.quats)[order]
    arr = np.zeros(len(g), SPLAT_DTYPE)
    arr["pos"] = g.means[order]
    arr["scale"] = np.exp(g.scales[order])                          # PLY 存 log 尺度
    arr["rgba"] = np.clip(np.round(rgba), 0, 255).astype(np.uint8)
    arr["rot"] = np.clip(np.round(q * 128.0 + 128.0), 0, 255).astype(np.uint8)
    return arr, order, rgba, q


def splat_to_gaussians(b: np.ndarray) -> Gaussians:
    """讀回的 .splat → Gaussians（0 階 SH，給 gsplat 渲染；sigmoid / exp 的反函數）。"""
    rgba = b["rgba"].astype(np.float32) / 255.0
    a = np.clip(rgba[:, 3], 1e-6, 1 - 1e-6)
    q = unit_quats((b["rot"].astype(np.float64) - 128.0) / 128.0).astype(np.float32)
    return Gaussians(means=b["pos"].astype(np.float32), sh0=((rgba[:, :3] - 0.5) / SH_C0).astype(np.float32),
                     shN=np.zeros((len(b), 0), np.float32), opacities=np.log(a / (1 - a)).astype(np.float32),
                     scales=np.log(np.maximum(b["scale"].astype(np.float32), 1e-12)), quats=q)


def write_splat(path: Path, arr: np.ndarray) -> None:
    """寫 .splat（陣列原樣寫出，沒有標頭）。"""
    if arr.dtype != SPLAT_DTYPE:
        raise ValueError(f"write_splat 需要 SPLAT_DTYPE 陣列，收到 {arr.dtype}")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    arr.tofile(path)


def read_splat(path: Path) -> np.ndarray:
    """讀 .splat；檔案長度不是 32 的倍數時丟出 ValueError。"""
    path = Path(path)
    size = path.stat().st_size
    if size % SPLAT_ITEMSIZE:
        raise ValueError(f"{path}：檔案長度 {size} bytes 不是 {SPLAT_ITEMSIZE} 的倍數")
    return np.fromfile(path, SPLAT_DTYPE)
