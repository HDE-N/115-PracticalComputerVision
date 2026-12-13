"""GPU（CUDA）資訊：train、cleanup、export、dense、gs3d doctor 共用。

torch 在函式內才 import：沒有裝 torch 的環境也能 import 本模組（回傳「沒有 GPU」）。

函式：
  cuda_available() → 是否有可用的 CUDA GPU
  gpu_info() → {"cuda": bool, "torch", "torch_cuda", "name", "memory_gb", "capability", "n_gpus"}；
      沒有 GPU 時 {"cuda": False, "error": 原因}（同原版 S10 的 stats.json 欄位）
  release_cuda_cache() → 釋放 PyTorch 快取的 GPU 記憶體（M4 流程用；torch 沒有載入時不做事）

程式來源：
  ① PyTorch torch.cuda（is_available、get_device_properties、device_count、empty_cache）；Python 標準函式庫 gc、sys
  ② 移植自原資料夾 S10/train.py 的 gpu_info（2026-12-12，欄位不變）；
     S12 / S14 / S11 dense 各自的 `torch.cuda.is_available()` 改用 cuda_available
  ③ 自行撰寫：release_cuda_cache（M4）
"""

from __future__ import annotations

import gc
import sys
from typing import Any


def cuda_available() -> bool:
    try:
        import torch
    except ImportError:
        return False
    return bool(torch.cuda.is_available())  # [引用] PyTorch torch.cuda.is_available


def release_cuda_cache() -> bool:
    """釋放 PyTorch 快取的 GPU 記憶體（流程中每一步結束後呼叫，M4）。

    torch 還沒有被 import 時不做事（不為了這件事載入 torch）；回傳是否有釋放。
    """
    torch = sys.modules.get("torch")
    if torch is None:
        return False
    gc.collect()                                 # 先回收已不再使用的張量，empty_cache 才能釋放它們的記憶體
    if not torch.cuda.is_available():
        return False
    torch.cuda.empty_cache()                     # [引用] PyTorch torch.cuda.empty_cache：釋放快取配置器保留的記憶體
    return True


def gpu_info() -> dict[str, Any]:
    try:
        import torch
    except ImportError as e:
        return {"cuda": False, "error": f"無法 import torch：{e}"}
    info: dict[str, Any] = {"torch": torch.__version__, "torch_cuda": torch.version.cuda}
    # [引用] PyTorch torch.cuda：確認 GPU 可用並讀取裝置資訊
    if not torch.cuda.is_available():
        return {**info, "cuda": False, "error": "torch.cuda.is_available() = False"}
    p = torch.cuda.get_device_properties(0)
    return {**info, "cuda": True, "name": p.name, "memory_gb": round(p.total_memory / 1024 ** 3, 1),
            "capability": f"{p.major}.{p.minor}", "n_gpus": torch.cuda.device_count()}
