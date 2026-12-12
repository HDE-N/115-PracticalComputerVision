# 第三方套件、工具與方法

本專案不複製外部原始碼，只呼叫套件 API 或以子行程執行工具。依論文或官方程式的做法自行實作的部分，在程式中以 `# [引用]` 標註。
新增依賴前先在此表加一列，並經使用者同意（CONTRIBUTING.md 第 8 節）。

## Python 套件

| 套件 | 版本（gs3d 環境） | 授權 | 用途 | 階段 |
|------|-------------------|------|------|------|
| PyYAML | 6.0.x | MIT | 讀寫設定檔 | M0 |
| pydantic | ≥ 2.5 | MIT | 設定 schema 驗證 | M0（新增） |
| NumPy | 1.26.4（固定） | BSD-3 | 數值計算 | M0 |
| pytest | ≥ 8 | MIT | 測試（開發用） | M0（新增） |
| ruff | ≥ 0.6 | MIT | lint 與格式（開發用） | M0（新增） |
| mypy | ≥ 1.10 | MIT | 型別檢查（開發用） | M0（新增） |
| OpenCV（opencv-python） | 4.11 | Apache-2.0 | 影像讀寫、ChArUco、繪圖 | M1 |
| SciPy / scikit-learn | 1.17 / 1.9 | BSD-3 | kNN 的 CPU 備案 | M1 |
| PyTorch | 2.11.0+cu128 | BSD-3 | GPU kNN、渲染 | M1 |
| gsplat | 1.5.3（commit 937e299） | Apache-2.0 | 光柵化（`gsplat.rasterization`）；訓練以 `examples/simple_trainer.py` 子行程執行 | M1 / M3 |
| tensorly | 0.10.0 | BSD-3 | gsplat 雙邊網格（bilagrid）依賴 | M3 |

## 外部工具

| 工具 | 版本 | 授權 | 用途 |
|------|------|------|------|
| COLMAP | 4.2.1（conda-forge，CUDA） | BSD-3 | SfM、去畸變、稠密重建 |
| ffmpeg / ffprobe | 系統 / imageio-ffmpeg | LGPL / GPL | 影片讀取（M6） |
| GaussianSplats3D | 0.4.7（jsDelivr） | MIT | 網頁檢視器 |
| three.js | 0.160.0（jsDelivr） | MIT | 網頁檢視器 |

## 方法（論文）

各模組實作時在 docstring 的「程式來源」列出，並彙整於此。

| 方法 | 出處 | 使用處 |
|------|------|--------|
| 增量式 SfM | Schönberger & Frahm, CVPR 2016 | sfm（COLMAP） |
| 3D Gaussian Splatting | Kerbl et al., ACM TOG 2023 | train |
| gsplat | Ye et al., JMLR 2025 | train、渲染 |
| 相似轉換 | Umeyama, TPAMI 1991 | align |
| 統計式離群點濾除 | Rusu et al., RAS 2008 | cleanup |
| 抗鋸齒（Mip 濾波） | Yu et al., Mip-Splatting, CVPR 2024 | train、渲染 |
| 雙邊網格顏色校正 | Wang et al., SIGGRAPH 2024 | train |
| PatchMatch MVS | Schönberger et al., ECCV 2016 | dense |
