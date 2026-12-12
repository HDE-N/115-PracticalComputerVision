"""gs3d_pipeline：桌上物體的 3D Gaussian Splatting 重建流程（伺服器端）。

子套件（依賴方向只能往下，見 CONTRIBUTING.md 第 2 節；tests/unit/test_layering.py 檢查）：
  cli → diagnostics → pipeline → steps → adapters → config → runtime → core

程式來源：
  ③ 自行撰寫（2026-12-12，PLAN.md M0）
"""

__version__ = "0.1.0.dev0"
PACKAGE_NAME = "gs3d_pipeline"
