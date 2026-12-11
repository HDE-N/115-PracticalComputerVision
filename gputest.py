import torch

print(f"PyTorch 版本: {torch.__version__}")

if torch.cuda.is_available():
    device = torch.device("cuda")
    print(f"成功抓到 NVIDIA GPU: {torch.cuda.get_device_name(0)}")
    print(f"PyTorch 編譯的 CUDA 版本: {torch.version.cuda}")
elif torch.backends.mps.is_available():
    device = torch.device("mps")
    print("成功抓到 Apple Silicon GPU (MPS)")
else:
    device = torch.device("cpu")
    print("警告：無法調用 GPU，目前僅能使用 CPU")

# 實際在目標裝置上建立張量並進行矩陣運算測試
try:
    x = torch.rand(1000, 1000, device=device)
    y = torch.rand(1000, 1000, device=device)
    z = torch.matmul(x, y)
    print(f"運算測試成功！結果張量位於: {z.device}")
except Exception as e:
    print(f"偵測到硬體但實際運算失敗，錯誤訊息：{e}")