# 第三方套件、工具與方法

除了 `web_next/vendor/` 的兩個網頁函式庫（原檔未修改，附授權文字），本專案不複製外部原始碼，只呼叫套件 API 或以子行程執行工具。
依論文或官方程式的做法自行實作的部分，在程式中以 `# [引用]` 標註。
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
| GaussianSplats3D | 0.4.7（`web_next/vendor/`；舊檢視器用 jsDelivr） | MIT | 網頁檢視器 |
| three.js | 0.160.0（`web_next/vendor/`；舊檢視器用 jsDelivr） | MIT | 網頁檢視器 |

## 方法（論文）

各模組實作時在 docstring 的「程式來源」列出，並彙整於此。

| 方法 | 出處 | 使用處 |
|------|------|--------|
| 增量式 SfM | Schönberger & Frahm, CVPR 2016 | sfm（COLMAP） |
| 全域式 SfM（GLOMAP） | Pan et al., ECCV 2024 | sfm（COLMAP `global_mapper`，設定組 global） |
| Laplacian 變異數清晰度 | Pech-Pacheco et al., ICPR 2000 | preprocess（`core/capture.py`，經 OpenCV） |
| 多視角 DLT 三角化 | Hartley & Zisserman, *Multiple View Geometry*, 2nd ed., 2004 | align（`core/alignment.py`、`core/geometry.py`） |
| 3D Gaussian Splatting | Kerbl et al., ACM TOG 2023 | train |
| gsplat | Ye et al., JMLR 2025 | train、渲染 |
| 相似轉換 | Umeyama, TPAMI 1991 | align |
| 統計式離群點濾除 | Rusu et al., RAS 2008 | cleanup |
| 抗鋸齒（Mip 濾波） | Yu et al., Mip-Splatting, CVPR 2024 | train、渲染 |
| 雙邊網格顏色校正 | Wang et al., SIGGRAPH 2024 | train |
| PatchMatch MVS | Schönberger et al., ECCV 2016 | dense（COLMAP `patch_match_stereo`） |
| Screened Poisson 表面重建 | Kazhdan & Hoppe, ACM TOG 2013 | dense（COLMAP `poisson_mesher`） |
| Delaunay 網格 | COLMAP `delaunay_mesher` 的實作（引用的論文待以 COLMAP 原始碼確認，同原資料夾） | dense |
| ChArUco 板 | Garrido-Jurado et al., Pattern Recognition 2014 | align（`core/charuco.py`，經 OpenCV） |
| Morton 碼位元交錯 | F. Giesen, "Decoding Morton Codes", 2009（常見公開寫法） | `core/knn.py` |

## 檔案格式（依官方文件或程式的欄位排列，自行實作讀寫）

| 格式 | 出處 | 使用處 |
|------|------|--------|
| COLMAP 模型 TXT / BIN | COLMAP 文件「Output Format」、`scripts/python/read_write_model.py`（BSD-3） | `core/colmap_model.py` |
| 3DGS PLY | gsplat v1.5.3 `gsplat/exporter.py`（Apache-2.0）、Inria 3DGS | `core/gs_ply.py` |
| .splat | antimatter15/splat `convert.py`（MIT） | `core/splat.py` |
| PLY | Paul Bourke, "PLY - Polygon File Format" | `core/pointcloud.py` |
