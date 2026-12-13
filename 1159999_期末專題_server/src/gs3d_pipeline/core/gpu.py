"""GPU（CUDA）資訊：train、cleanup、export、dense、gs3d doctor 共用。

torch 在函式內才 import：沒有裝 torch 的環境也能 import 本模組（回傳「沒有 GPU」）。

函式：
  cuda_available() → 是否有可用的 CUDA GPU
  gpu_info() → {"cuda": bool, "torch", "torch_cuda", "name", "memory_gb", "capability", "n_gpus"}；
      沒有 GPU 時 {"cuda": False, "error": 原因}（同原版 S10 的 stats.json 欄位）

程式來源：
  ① PyTorch torch.cuda（is_available、get_device_properties、device_count）
  ② 移植自原資料夾 S10/train.py 的 gpu_info（2026-12-12，欄位不變）；
     S12 / S14 / S11 dense 各自的 `torch.cuda.is_available()` 改用 cuda_available
  ③ 自行撰寫：無
"""

from __future__ import annotations

from typing import Any


def cuda_available() -> bool:
    try:
        import torch
    except ImportError:
        return False
    return bool(torch.cuda.is_available())  # [引用] PyTorch torch.cuda.is_available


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
