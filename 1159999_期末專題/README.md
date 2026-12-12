# 1159999_期末專題 — 基於多視角影像與 3D 高斯潑濺之快速三維重建框架

## 作業目標
以 Raspberry Pi 5 + 2 台 USB 相機拍攝，在 GPU 伺服器上以 COLMAP + 3D Gaussian Splatting（3DGS）重建，
成果可在瀏覽器中自由觀看。整學期的目標是校園建築 / 教室（見 [Task.md](Task.md)）。

**當前階段（P0）：建模出放置於桌上的一個盒子（場景 `box_001`），並將此方法彙總成一個框架。**
（2026-12-02 改以盒子取代原本規劃的書；`config/scenes/book_001.yaml` 保留作為其他物品場景的範本。）
同一套程式之後只要新增場景設定檔，就能用在教室與建築。

| 文件 | 內容 |
|------|------|
| [Task.md](Task.md) | 整學期計畫：動機、文獻作法、15 個步驟、門檻、時程 |
| [CLAUDE.md](CLAUDE.md) | 給 Claude Code 的規範：當前目標、硬體事實、設計決策、進度與待辦 |
| [PATH.md](PATH.md) | 環境安裝：Raspberry Pi、Ubuntu 26.04 伺服器、Windows |
| [ALGORITHMS.md](ALGORITHMS.md) | 伺服器端 S6 → S12 各步的演算法、套件、引用論文與輸入 / 輸出（從影像與內外參到 cleaned.ply） |
| [HQ_PLAN.md](HQ_PLAN.md) | 高精度重建計畫（現有資料集下提高品質）：A 訓練設定實驗完成（採用 bilagrid）；E 稠密重建程式已寫；之後 B SfM 精度、C / D |
| [ppt.md](ppt.md) | 簡報草稿（49 頁）：依 ALGORITHMS.md 整理每步的演算法、計算方式、公式與論文引用 |
| README.md（本檔） | 技術與論文、檔案說明、所有程式的執行方法、輸出 |

## 依賴的前期結果
- [../1151125_3D稀疏點雲](../1151125_3D稀疏點雲/)：**沿用標定程式**（`src/calib_intrinsic.py`、`src/calib_extrinsic.py`）與 ChArUco 標定板設定（`config/board.yaml`）。
  不沿用其標定結果（1151125 在 Windows / DSHOW 下拍攝，對焦設定不同），本專題在 Pi 上重新拍標定照片。

---

## 系統架構

```
 ┌──────────── 拍攝端：Raspberry Pi 5（電池供電、手持） ────────────┐
 │ cam0（左）、cam1（右） ──USB──▶ capture_rig.py ──▶ SSD /mnt/ssd     │
 │ 筆電瀏覽器 http://<Pi>:8000：預覽、拍攝、警告                      │
 └────────────────────────────┬────────────────────────────────────┘
                              │ rsync / scp → data/<scene>/<session>/（伺服器沒有 sudo，不能掛載 SSD）
 ┌────────────────────────────▼──── 運算端：Ubuntu + RTX PRO 5000 ───┐
 │ S6 匯入 → S7 前處理 → S8 SfM（COLMAP）→ S9 尺度對齊（ChArUco）     │
 │ → S10 3DGS 訓練（gsplat）→ S12 清理 → S11 評估 → S14 網頁匯出       │
 └────────────────────────────┬────────────────────────────────────┘
                              ▼
                 瀏覽器（web/index.html，GaussianSplats3D）
```

| 步驟 | 內容 | 程式 | 狀態 |
|------|------|------|------|
| S1 | 相機與環境檢查、鎖定相機參數 | `S1/check_cameras.py`、`S1/set_controls.py`、`S1/check_env.py` | **Pi 端通過（2026-11-29）**；伺服器 `check_env.py` 未執行（[S1/README.md](S1/README.md)） |
| S2 | 行動供電燒機測試 | `S2/check_power.py` | 已寫，S1 通過後驗證（[S2/README.md](S2/README.md)） |
| S3 | 相機標定（內參 + rig 外參） | `S5/capture_rig.py --mode calib` + `common/pi_calib.py`（Pi 上拍完立即計算） | **通過（2026-12-02）**：外參 0.93 px、基線誤差 0.22%（[S3/README.md](S3/README.md)） |
| S5 | 同步拍攝 | `S5/capture_rig.py` | **box_001 首次實拍（2026-12-02）**：60 組、時間差最大 2.05 ms、待重拍 0（[S5/README.md](S5/README.md)） |
| S6 | 資料匯入與完整性檢查 | `S6/ingest.py` | **通過（2026-12-03）**：60 組 / 120 張全部完整，12 項檢查全過（[S6/README.md](S6/README.md)） |
| S7 | 影像前處理（模糊、重複、曝光） | `S7/preprocess.py` | **通過（2026-12-03）**：保留 60/60 組（[S7/README.md](S7/README.md)） |
| S8 | 位姿估計（SfM） | `S8/sfm.py` | **通過（2026-12-03）**：120/120、0.804 px、1 個模型（[S8/README.md](S8/README.md)）；box_001 只固定內參、不加 rig |
| S9 | 尺度與座標對齊 | `S9/align.py` | **通過（2026-12-03）**：88/88 角點、RMS 0.058 mm、相機間距尺度誤差 0.88%（[S9/README.md](S9/README.md)） |
| S10 | 3DGS 訓練 | `S10/train.py` | **使用者接受（2026-12-03）**：PSNR 22.63 dB < 28 dB（背景漂浮物、拍攝時電線移動），SSIM / LPIPS / 時間通過；門檻不變（[S10/README.md](S10/README.md)） |
| S12 | 模型清理 | `S12/cleanup.py` | **通過（2026-12-03，run_20261203_105257）**：1.27M 高斯、.splat 約 40.7 MB、不透明區域 PSNR +0.90 dB、檢查全部 OK、55 秒。過程：第 2 次通過門檻（49 秒）但有警告，物體區域 PSNR −2.27 dB，第 3 次加 SOR 尺寸保護後盒面黑斑消失；剩下的 −3.54 dB 來自裁切切到桌面；crop 底面改為 −0.03 m 後（第 4 次）物體區域 −4.54 dB、不透明區域 +0.90 dB；檢查改用不透明區域 PSNR（使用者同意），等待第 5 次確認（[S12/README.md](S12/README.md)） |
| S11 | 評估 | `S11/evaluate.py`、`S11/dense.py`（第 2 版） | **通過（2026-12-03）**：盒子量測 212.5 × 140.9 × 103.2 mm（尚無實測值，尺寸門檻跳過）；目標除 PSNR（使用者接受）外皆達成。第 2 版：COLMAP 稠密重建作為幾何參考與網格（HQ_PLAN.md E 階段），已寫，等待執行（[S11/README.md](S11/README.md)） |
| S14 | 網頁匯出與檢視 | `S14/export.py`、`web/index.html` | **通過（2026-12-03）**：.splat 40.7 MB，網頁可正常顯示；第 2 版加入可直接部署的 `site/` 靜態網站輸出（[S14/README.md](S14/README.md)） |
| — | 一鍵執行 S6–S14 | `run_pipeline.py` | 待實作 |

---

## 技術與論文

### 本專題使用的技術
| 技術 | 用在 | 為什麼這樣做 | 來源 / 論文 |
|------|------|-------------|-------------|
| ChArUco 標定、平面標定法 | S3 內參 | 有編碼的標定板，局部入鏡也能辨識角點；沿用 1151125 | Zhang, TPAMI 2000 [11]；Garrido-Jurado et al., Pattern Recognition 2014 [12]；OpenCV `cv2.aruco` |
| stereoCalibrate（固定內參） | S3 rig 外參 | 最小化兩台相機的重投影誤差求相對位姿；2 台相機時與 1151125 的 solvePnP + BA 等價，且可在 Pi（OpenCV 5、無 scipy）上執行 | Triggs et al., BA；Hartley & Zisserman [21] |
| 固定式 camera rig + 軟體同步 | S5 | 一次多拍一個角度；USB 相機無硬體同步，採停拍並挑時間差最小的影格組合 | — |
| 保存 MJPEG 原始資料 | S5 | Pi 不解碼、不重新壓縮，CPU / 記憶體負擔最小、無二次壓縮損失 | V4L2 / OpenCV `CAP_PROP_CONVERT_RGB=0` |
| SHA-256、JPEG 結構檢查、硬連結匯入 | S6 | 發現傳輸不完整 / 損壞的影像；硬連結讓原始資料多一份目錄入口卻不佔空間，且只增不刪 | Python `hashlib`、`os.link`；JPEG SOI / EOI 標記（ITU-T T.81） |
| Laplacian 變異數清晰度 | S7 | 快速剔除動態模糊與失焦影像；用「相機中位數 × 比例」的相對門檻，不受場景紋理多寡影響 | Pech-Pacheco et al., ICPR 2000（自行實作）；OpenCV `cv2.Laplacian` |
| 增量式 Structure-from-Motion | S8 | 由影像估計相機位姿與稀疏點雲，作為 3DGS 的初始化 | Snavely et al., IJCV 2008 [13]；Schönberger & Frahm, CVPR 2016 [16]（COLMAP） |
| SIFT 特徵 | S8 | COLMAP 預設特徵，穩定、GPU 加速 | Lowe, IJCV 2004 [14] |
| 固定內參 + rig 約束 | S8 | 減少自由度、提升位姿穩定性；同一組影像共用 rig 位姿（box_001 因 rig.yaml 外參與拍攝不符，只固定內參） | COLMAP rig 支援（3.12+） |
| 外參一致性檢查（本質矩陣） | S8 | 以同組 cam0 / cam1 的兩視幾何（`findEssentialMat` + `recoverPose`）檢查 rig 外參是否仍有效，抓出標定後被轉動的相機 | Hartley & Zisserman, Multiple View Geometry（五點法 / 本質矩陣分解，OpenCV 實作）；自行實作比較流程 |
| ChArUco 三角化 + Umeyama 相似轉換 | S9 | 讓模型以公尺為單位、桌面水平（Y 軸朝上），量測與網頁檢視都方便；在去畸變影像上偵測角點，以 SfM 位姿多視角 DLT 三角化（逐一剔除誤差最大的觀測），再求相似轉換；同組 cam0–cam1 距離 vs 實測 341 mm 做獨立尺度檢查 | Umeyama, TPAMI 1991 [19]；Hartley & Zisserman [21]；OpenCV `CharucoDetector` [12] |
| 3D Gaussian Splatting | S10 | 數十分鐘訓練出照片級場景、可即時渲染，適合網頁檢視 | Kerbl et al., ACM TOG 2023 [1] |
| gsplat | S10 | 開源 CUDA 函式庫，記憶體約原始實作的 1/4；提供 default / MCMC 策略 | Ye et al., JMLR 2025 [3] |
| 裁切、統計式離群點濾除、不透明度 / 尺度過濾 | S12 | 只留物體周圍並去除漂浮雜點（floaters）；SOR 的 kNN 在 GPU 上以 Morton 排序 + 外擴候選精確計算（暴力法 125 萬點要 38 分鐘）；SOR 加尺寸保護（自身 3σ 碰得到鄰居的高斯不刪，避免誤刪平面上又大又扁的高斯）；以 gsplat 渲染清理前後的「不透明區域 PSNR」（清理後 alpha > 0.99；半透明處的顏色有一部分來自被裁掉的背景，所以排除），並逐步診斷確認沒有傷到物體 | Rusu et al., RAS 2008（PCL StatisticalOutlierRemoval 的做法，自行實作）；gsplat `rasterization` [3] |
| PSNR / SSIM / LPIPS | S10、S11 | 3DGS 論文的標準畫質指標（每 8 張取 1 張當測試影像）；S10 計算，S11 彙整 | [1] |
| 物體尺寸量測（高度分割 + 俯視連通區域 + 最小外接矩形） | S11 | 盒子放在已對齊的水平桌面上：取桌面以上的不透明高斯，俯視找最大的一團，以最小外接矩形求方向，長寬高取 0.5–99.5 百分位，避免雜點撐大 | OpenCV `connectedComponentsWithStats`、`minAreaRect`（自行組合） |
| `.splat` 格式 + GaussianSplats3D | S14 | 每顆高斯 32 bytes，瀏覽器可直接載入 | mkkellogg/GaussianSplats3D |
| PatchMatch 多視角立體 + 融合 + Poisson / Delaunay 網格 | S11 第 2 版（`dense.py`） | 3DGS 適合看但幾何不一定準；MVS 稠密點雲作為獨立的幾何參考（第二個尺寸量測來源、驗證 S9 的板子平面）與網格（古蹟紀錄、碰撞網格的基礎） | Schönberger et al., ECCV 2016 [22]；Kazhdan & Hoppe, ACM TOG 2013 [23]；COLMAP `patch_match_stereo` / `stereo_fusion` / `poisson_mesher` / `delaunay_mesher` |

### 下一階段（教室 / 建築）預計使用
| 技術 | 用途 | 來源 / 論文 |
|------|------|-------------|
| 地面 RANSAC + 曼哈頓對齊 | 教室的尺度與水平 | — |
| sequential 配對 + vocabulary tree 迴路偵測、GLOMAP | 大範圍拍攝的位姿估計 | Pan et al., ECCV 2024 [15] |
| 曝光補償、深度正則化、分塊訓練與 LOD | 大場景畫質與規模 | Kerbl et al., ACM TOG 2024 [2] |
| 2DGS / PGSR 網格提取 | 遊戲碰撞網格 | Huang et al., SIGGRAPH 2024 [18]；Chen et al., IEEE TVCG 2024 [9] |
| 剪枝、量化、壓縮 | 網頁模型 < 100 MB | Chen et al., IEEE TPAMI 2025 [10]（HAC++，比較用） |
| Unity Gaussian Splatting 外掛 | 遊戲引擎展示 | aras-p/UnityGaussianSplatting |

### 外部程式（只用官方 / 原作者來源，版本裝好後填入）
| 程式 | 來源 | 版本 / commit | 授權 | 用途 |
|------|------|--------------|------|------|
| COLMAP | github.com/colmap/colmap（conda-forge 預編譯） | 4.2.1（build `cuda_129gpl_h960d87c_409`，CUDA 12.9 執行環境） | BSD | S8；S11 第 2 版稠密重建 |
| gsplat | github.com/nerfstudio-project/gsplat | v1.5.3（`937e29912570c372bed6747a5c9bf85fed877bae`） | Apache-2.0 | S10 |
| PyTorch | download.pytorch.org（cu128） | 2.11.0+cu128 | BSD | S10 |
| GaussianSplats3D | github.com/mkkellogg/GaussianSplats3D（npm `@mkkellogg/gaussian-splats-3d`，jsDelivr CDN） | 0.4.7（2026-12-03 npm 最新版；官方表示已不再積極開發） | MIT | S14 網頁檢視 |
| three.js | threejs.org（npm `three`，jsDelivr CDN） | 0.160.0（GaussianSplats3D 的 peerDependency ≥ 0.160.0） | MIT | S14 網頁檢視 |
| antimatter15/splat | github.com/antimatter15/splat | — | MIT | S14 `.splat` 格式參考（`convert.py`，本專題以 NumPy 重寫） |
| SuperSplat | superspl.at（PlayCanvas） | 網頁版 | MIT | S12 手動清理 |
| 1151125 標定程式 | 本倉庫 `../1151125_3D稀疏點雲` | — | — | S3 演算法參考（Pi 端以 OpenCV 內建函式重寫於 `common/pi_calib.py`） |

### 參考論文
期刊論文（分區以學校 JCR 為準）：
1. B. Kerbl, G. Kopanas, T. Leimkühler, G. Drettakis, "3D Gaussian Splatting for Real-Time Radiance Field Rendering," *ACM TOG*, 42(4), 2023.
2. B. Kerbl et al., "A Hierarchical 3D Gaussian Representation for Real-Time Rendering of Very Large Datasets," *ACM TOG*, 43(4), 2024.
3. V. Ye et al., "gsplat: An Open-Source Library for Gaussian Splatting," *JMLR*, 26(34), 2025.
4. T. Wu et al., "Recent Advances in 3D Gaussian Splatting," *Computational Visual Media*, 10, 2024.
5. B. Fei et al., "3D Gaussian Splatting as a New Era: A Survey," *IEEE TVCG*, 2024.
6. Fang et al., "Performance Evaluation and Optimization of 3D Gaussian Splatting in Indoor Scene Generation and Rendering," *ISPRS IJGI*, 2025.
7. Yu et al., "From comparison to integration: A workflow evaluation of 3D Gaussian splatting and LiDAR point cloud for modern architectural heritage," *Automation in Construction*, 180, 106509, 2025.
8. F. Remondino et al., "A Critical Analysis of NeRF-Based 3D Reconstruction," *Remote Sensing*, 15(14), 3585, 2023.
9. D. Chen et al., "PGSR: Planar-based Gaussian Splatting for Efficient and High-Fidelity Surface Reconstruction," *IEEE TVCG*, 2024.
10. Y. Chen et al., "HAC++: Towards 100X Compression of 3D Gaussian Splatting," *IEEE TPAMI*, 47(11), 2025.
11. Z. Zhang, "A Flexible New Technique for Camera Calibration," *IEEE TPAMI*, 22(11), 2000.
12. S. Garrido-Jurado et al., "Automatic generation and detection of highly reliable fiducial markers under occlusion," *Pattern Recognition*, 47(6), 2014.
13. N. Snavely, S. M. Seitz, R. Szeliski, "Modeling the World from Internet Photo Collections," *IJCV*, 80(2), 2008.
14. D. G. Lowe, "Distinctive Image Features from Scale-Invariant Keypoints," *IJCV*, 60(2), 2004.

會議論文與其他：

15. L. Pan et al., "Global Structure-from-Motion Revisited," ECCV 2024.（GLOMAP）
16. J. L. Schönberger, J.-M. Frahm, "Structure-from-Motion Revisited," CVPR 2016.（COLMAP）
17. Clini et al., "3D representation of Architectural Heritage: a comparative analysis of NeRF, Gaussian Splatting, and SfM-MVS reconstructions using low-cost sensors," ISPRS Archives, 2024.
18. B. Huang et al., "2D Gaussian Splatting for Geometrically Accurate Radiance Fields," SIGGRAPH 2024.
19. S. Umeyama, "Least-squares estimation of transformation parameters between two point patterns," *IEEE TPAMI*, 13(4), 1991.
20. B. Triggs et al., "Bundle Adjustment — A Modern Synthesis," Vision Algorithms: Theory and Practice, 2000.
21. R. Hartley, A. Zisserman, *Multiple View Geometry in Computer Vision*, Cambridge University Press.
22. J. L. Schönberger, E. Zheng, M. Pollefeys, J.-M. Frahm, "Pixelwise View Selection for Unstructured Multi-View Stereo," ECCV 2016.（COLMAP MVS）
23. M. Kazhdan, H. Hoppe, "Screened Poisson Surface Reconstruction," *ACM TOG*, 32(3), 2013.

---

## 檔案說明

程式**依階段分資料夾**（`S1/`、`S2/`、`S3/`、`S5/`、`S6/` …），每個資料夾都有 `README.md`，寫明該階段的目標、執行方式、通過條件與要回報的資訊。
一次完成並驗證一個階段，再進行下一個。共用程式放在 `common/`。


| 檔案 | 用途 |
|------|------|
| `config/pi.yaml` | 拍攝端：相機實體路徑、解析度、V4L2 控制項、對焦設定檔、同步 / 供電檢查、網頁埠 |
| `config/pipeline.yaml` | 運算端：COLMAP / gsplat 的路徑與指令樣板（換工具只改這裡） |
| `config/params.yaml` | 各步驟參數與品質門檻 |
| `config/rig.yaml` | 相機內參與 rig 外參（S3 自動寫入，依對焦設定檔分組） |
| `config/board.yaml` | ChArUco 標定板（自 1151125 複製） |
| `config/scenes/box_001.yaml` | **目前的 P0 場景（盒子）**：類型、對焦設定檔、對齊方式、裁切範圍、實測尺寸、門檻覆寫、網頁初始視角、拍攝計畫 |
| `config/scenes/_template_tabletop.yaml` | **新場景範本**（桌上的物體，含錄影拍攝規則；2026-12-12 REFACTOR_PLAN P1）：複製改名後修改 name、crop、measured |
| `config/scenes/book_001.yaml` | 舊場景範本（原本規劃的書） |
| `common/pi_common.py` | Pi 共用：V4L2 控制、相機讀取執行緒、同步挑選、供電 / 溫度 / SSD 檢查、fsync 寫檔、軟體自動對焦 |
| `common/pi_calib.py` | Pi 端標定（S3）：ChArUco 偵測、內參、rig 外參、每組誤差、寫入 `config/rig.yaml` |
| `S1/set_controls.py` | 套用並讀回相機控制項；掃描對焦 / 曝光值 |
| `S1/check_cameras.py` | 相機格式、同時串流 fps、掉幀、CPU、電壓（可測 4 台） |
| `S1/cam_web.py`、`S1/cam_web.html` | Flask 網頁工具：即時串流、拍照 / 連拍（原始 MJPEG）、調整控制項並讀回、軟體自動對焦並鎖定（每台相機各自的對焦值寫入 `pi.yaml`） |
| `S1/check_env.py` | 伺服器環境檢查：CUDA、PyTorch、gsplat（GPU 實測）、COLMAP、OpenCV、1151125 程式、硬碟空間 |
| `S2/check_power.py` | 電池供電燒機測試 |
| `S5/capture_rig.py` | 同步拍攝（場景 / 標定模式），網頁預覽與操作 |
| `S6/ingest.py` | 匯入 session 到 `data/raw/`（硬連結、只增不刪）、逐張檢查完整性與 SHA-256、比對標定條件、縮圖總覽 |
| `S7/preprocess.py` | 以組為單位剔除模糊 / 重複 / 待重拍的組，標記過曝 / 過暗，輸出 `images/cam{i}/` 給 S8 |
| `S8/sfm.py` | COLMAP SfM（每台相機分開擷取特徵、固定 S3 內參、可選 rig）、外參一致性檢查、去畸變，輸出 `undistorted/`（S10）、`sparse_txt/`（S9）、相機軌跡圖 |
| `S9/align.py` | 偵測 ChArUco 角點、三角化、Umeyama 相似轉換到公尺 / Y 朝上 / 板子中心，輸出 `dataset/`（S10 gsplat 用，二進位模型）、`sparse_aligned/`、檢查圖 |
| `S10/train.py` | 檢查 GPU、以 gsplat `simple_trainer.py` 訓練 3DGS（不正規化座標，保持公尺 / Y 朝上）、讀取測試視角指標、輸出 `point_cloud.ply` 與檢查圖 |
| `S12/cleanup.py` | 裁切 → 不透明度 → 尺度 → 統計式離群點（GPU kNN），輸出 `cleaned.ply`；GPU 渲染清理前後比較、裁切邊界檢查 |
| `S14/export.py` | `cleaned.ply` → `.splat`（排序、讀回驗證）、GPU 渲染比較 cleaned.ply vs .splat、輸出到 `web/assets/` 並寫網頁設定 |
| `web/index.html` | 網頁檢視器（GaussianSplats3D 0.4.7 + three.js 0.160.0，CDN）：`?scene=<名稱>` 載入 `assets/<名稱>.splat` |
| `S11/evaluate.py` | 沿 S12 → S6 追溯各步 run 並彙整指標、量測物體長寬高並與實測比較，輸出 `metrics.json`、`summary.md`、檢查圖 |
| `S11/dense.py` | （選用）COLMAP MVS 稠密點雲與網格，作為 3DGS 之外的獨立幾何參考（HQ_PLAN E 階段） |
| `tools/sfm_sweep.py` | （實驗工具，不屬於正式流程）SfM 設定實驗：每組 `colmap.presets` 依序跑 S8 → S9（`--no-latest`），比較 ChArUco 角點重投影誤差（HQ_PLAN B 階段；原 `S8/sweep.py`） |
| `tools/train_sweep.py` | （實驗工具）訓練設定實驗：依序以 `trainer.presets` 執行 `train.py --no-latest`，以各組共同的不透明區域遮罩與多尺度 PSNR 比較，輸出 `sweep_summary.md`（HQ_PLAN A / C 階段；原 `S10/sweep.py`） |
| `common/core/charuco.py` | 伺服器端 ChArUco 板與角點偵測（S9） |
| `common/core/gs_render.py` | 以 gsplat `rasterization` 從 COLMAP 相機渲染 3DGS（S12、S11）；`render_mode_of` 判斷 S10 run 的光柵化模式（classic / antialiased） |
| `common/core/views.py` | 測試視角（依檔名排序、每 test_every 張取 1 張，同 gsplat）與實拍讀取（S12、S14、S11 dense、tools/train_sweep；REFACTOR_PLAN P1） |
| `common/core/knn.py` | GPU 精確 kNN（Morton 排序 + 外擴候選，S12 SOR）與最近鄰距離（S11 dense）（P1 自 S12 / pointcloud 移出） |
| `common/core/plots.py` | 檢查圖共用：相機顏色、板子外框的世界座標（S8、S9、S10、S12；P1） |
| `common/core/measure.py` | 物體分割與尺寸量測（S11 evaluate、dense 共用） |
| `common/core/pointcloud.py` | 點雲 / 網格 PLY 讀寫、裁切、GPU 點投影、網格取樣（S11 dense） |
| `common/core/colmap_cli.py` | 執行前以 `colmap <指令> -h` 比對參數名稱（S8、S11 dense） |
| `common/core/gs_ply.py` | 3DGS PLY 讀寫（gsplat / Inria 格式）、checkpoint 轉 PLY（S10、S12、S14） |
| `common/core/io_utils.py` | 設定讀取與覆寫、run 資料夾、latest.txt、log、檔案讀寫 |
| `common/core/step.py` | 步驟框架：共用參數、計時、外部指令、門檻、結束碼 |
| `common/core/geometry.py` | 四元數、Umeyama、多視角三角化、相似轉換套用到位姿 |
| `common/core/colmap_txt.py` | COLMAP 文字模型讀寫與統計；二進位模型寫出（`write_model_bin`，給 gsplat） |
| `requirements.txt` / `requirements_pi.txt` | 運算端 / 拍攝端 Python 套件 |

---

## 執行方法

環境安裝見 [PATH.md](PATH.md)（伺服器沒有 sudo，全部裝在使用者空間）。以下指令都在 `1159999_期末專題/` 下執行。
伺服器上的拍攝資料以 rsync / scp 從 Pi 傳到專題的 `data/<scene>/<session>/`（或 `~/capture_in/<scene>/`，PATH.md B7），再由 S6 匯入。
Pi 指令在 `conda activate rig` 後、伺服器指令在 `conda activate gs3d` 後執行。標示「待實作」的指令是框架預定的介面。

### 1. 拍攝端（Raspberry Pi）

```bash
# S1：相機檢查與參數鎖定
python S1/set_controls.py --list                                   # 目前的控制項
python S1/set_controls.py --profile object                         # 套用 controls + object 對焦，讀回比對
python S1/set_controls.py --profile object --sweep focus_absolute --values 0:1023:100      # 找最清晰的對焦值
python S1/set_controls.py --profile object --sweep exposure_time_absolute --values 65524,65526,65528,65530,65532
python S1/cam_web.py --profile object                             # 網頁即時預覽、拍照、調控制項（http://<Pi IP>:8000）
python S1/check_cameras.py --seconds 600                           # 2 台同時串流 10 分鐘
python S1/check_cameras.py --all-usb --seconds 600                 # 測試 4 台

# S2：燒機測試（以 PB-Y37 供電）
python S2/check_power.py --minutes 30

# S3：拍標定照片並在 Pi 上計算（網頁「執行標定」→ 看誤差、排除壞組、補拍 → 「寫入 config/rig.yaml」）
python S5/capture_rig.py --mode calib --profile object

# S5：拍攝場景（在 tmux 中執行）
python S5/capture_rig.py --scene box_001 --profile object
python S5/capture_rig.py --scene box_001 --profile object --session <既有 session>   # 接續拍攝
```
拍攝操作：筆電瀏覽器開 `http://<Pi 的 IP>:8000`，按「拍攝」或空白鍵；終端機 Enter 也可拍攝，`q` 結束。
有警告（時間差過大、電壓不足、對焦被重設、角點不足）時會發出提示音並標記「待重拍」。結束後 `sudo shutdown -h now` 再拔電。

**盒子的拍攝方式**（`config/scenes/box_001.yaml` 的 `capture_plan`）：
盒子放在桌上，ChArUco 板平放在盒子旁（不要被蓋住），兩者都不能移動；繞盒子 3 圈（rig 下俯約 0°、30°、60°，距離 0.5–0.8 m），每 10–15° 停下拍一組，計畫約 80–120 組（2026-12-02 第一次拍了 60 組）。

### 2. 運算端（Linux 伺服器）

```bash
# S1：環境檢查
python S1/check_env.py

# S3：標定已在 Pi 上完成（S5/capture_rig.py --mode calib），config/rig.yaml 以 git / scp 帶到伺服器

# 一鍵執行 S6–S14（待實作）
python run_pipeline.py --scene box_001 --source data/box_001/<session>
python run_pipeline.py --scene box_001 --from sfm --to export        # 只重跑部分步驟

# 逐步執行（待實作；每一步預設讀上一步的 latest.txt）
python S6/ingest.py     --scene box_001 --source data/box_001/<session>                       # S6
python S7/preprocess.py --scene box_001                                                       # S7
python S8/sfm.py        --scene box_001                                                       # S8
python S9/align.py      --scene box_001                                                       # S9
python S10/train.py     --scene box_001                                                       # S10
python tools/train_sweep.py --scene box_001                                                   # （選用，實驗工具）S10 訓練設定實驗，約 3–4 小時，建議在 tmux 中執行
python S12/cleanup.py   --scene box_001                                                       # S12
python S11/evaluate.py  --scene box_001                                                       # S11
python S14/export.py    --scene box_001                                                       # S14
```
所有伺服器步驟共用的參數：

| 參數 | 用途 |
|------|------|
| `--scene` | 場景名稱（`config/scenes/<scene>.yaml`） |
| `--input-run run_xxx` | 指定上一步驟的 run（預設讀 latest.txt） |
| `--force-latest` | 未通過門檻也更新 latest.txt |
| `--no-latest` | 實驗用：通過門檻也不更新 latest.txt（`tools/sfm_sweep.py`、`tools/train_sweep.py` 使用） |
| `--set KEY=VALUE` | 只在本次覆寫設定，例：`--set params.sfm.min_registered_ratio=0.9`、`--set pipeline.trainer.strategy=mcmc` |

結束碼：0 = 通過門檻；2 = 未通過門檻（latest.txt 不更新，run_pipeline 停止）；1 = 執行錯誤。

### 3. 檢視成果
```bash
python S14/export.py --scene box_001          # 產生 web/assets/box_001.splat 與 box_001.json
cd web && python -m http.server 8080
# 筆電：ssh -L 8080:localhost:8080 <帳號>@<伺服器>，再開 http://localhost:8080/?scene=box_001
# （同網段且防火牆允許時也可直接開 http://<伺服器 IP>:8080/?scene=box_001；看網頁的電腦要能上網載入 CDN）
```

### 4. 新增場景
複製 `config/scenes/box_001.yaml` 為 `config/scenes/<新名稱>.yaml`，修改類型、對焦設定檔、裁切範圍、實測尺寸；
Pi 以 `--scene <新名稱>` 拍攝，伺服器以 `--scene <新名稱>` 執行，程式不需修改。

---

## 輸出結果（供後續調用）

| 路徑 | 格式 | 內容 |
|------|------|------|
| `/mnt/ssd/3dgs_capture/<scene>/<session>/group_xxxxx/cam{0,1}.jpg` | MJPEG | 原始影像（相機輸出原樣保存）；下載到伺服器的 `data/<scene>/<session>/` |
| `.../group_xxxxx/group.json` | json | 時間戳、時間差、電壓旗標、溫度、對焦讀回、是否待重拍 |
| `.../session.json`、`session_summary.json` | json | 相機路徑、控制項設定與讀回、統計 |
| `/mnt/ssd/3dgs_capture/_tests/` | csv / json / jpg | check_cameras、check_power、set_controls 掃描結果 |
| `config/rig.yaml` | yaml | 各對焦設定檔的內參（COLMAP FULL_OPENCV）與 rig 外參（公尺） |
| `/mnt/ssd/3dgs_capture/calib_<profile>/<session>/calib/run_*/` | json / csv / png | Pi 端標定結果：summary.json、per_group_errors.csv、角點分布圖 |
| `data/raw/<scene>/<session>/` | 原檔 | S6 匯入後的原始資料（硬連結） |
| `output/06_ingest/<scene>/run_*/manifest.csv`、`groups.csv` | csv | 每張影像的 SHA-256、大小、JPEG 檢查、狀態；每組的時間差、待重拍、狀態 |
| `output/06_ingest/<scene>/run_*/contact_sheet_pNN.jpg`、`stats.json` | jpg / json | 縮圖總覽；`raw_dir` 等統計（S7 讀取） |
| `output/07_preprocess/<scene>/run_*/images/cam{i}/`、`frames.csv`、`groups.csv` | jpg / csv | 保留的影像（硬連結）；每張的清晰度、亮度、過曝比例、保留與否、原因 |
| `output/08_sfm/<scene>/run_*/undistorted/`、`sparse_txt/` | COLMAP | 去畸變影像與模型（S10 / S9 讀取） |
| `output/08_sfm/<scene>/run_*/camera_path.jpg`、`rig_check.csv`、`images.csv` | jpg / csv | 相機軌跡俯視圖、外參一致性、每張影像的註冊結果 |
| `output/09_align/<scene>/run_*/dataset/images/`、`dataset/sparse/0/*.bin` | jpg / COLMAP bin | gsplat 訓練資料（S10 `--data-dir`） |
| `output/09_align/<scene>/run_*/alignment.json`、`sparse_aligned/`、`corners.csv`、`align_check.jpg` | json / COLMAP txt / csv / jpg | 相似轉換（s, R, t, 4×4）與誤差；對齊後模型；三角化角點；俯視 / 側視檢查圖 |
| `output/10_train/<scene>/run_*/point_cloud.ply` | 3DGS PLY | 訓練結果（公尺、Y 朝上），S12 / S14 的輸入 |
| `output/10_train/<scene>/run_*/val_compare.jpg`、`gaussians_check.jpg`、`gsplat/` | jpg / gsplat 原始輸出 | 測試視角實拍 \| 渲染對照、高斯中心俯視 / 側視圖；gsplat 的 checkpoint、指標、渲染 |
| `output/12_cleanup/<scene>/run_*/cleaned.ply` | 3DGS PLY | 清理後模型（公尺、Y 朝上），S11 / S14 的輸入 |
| `output/12_cleanup/<scene>/run_*/cleanup_check.jpg`、`render_compare.jpg`、`filter_steps.csv` | jpg / csv | 清理後俯視 / 側視圖；測試視角實拍 \| 清理前 \| 清理後；各步刪除數量 |
| `output/11_eval/<scene>/run_*/metrics.json`、`summary.md` | json / md | 所有步驟的指標、尺寸誤差、耗時、目標達成表 |
| `output/11_eval/<scene>/run_*/measure_check.jpg`、`components.csv` | jpg / csv | 盒子量測檢查圖（俯視外接矩形、側視高度）；前幾大物體列表 |
| `output/14_export/<scene>/run_*/<scene>.splat`、`render_compare.jpg` | splat / jpg | 網頁模型；實拍 \| cleaned.ply \| .splat 渲染對照 |
| `web/assets/<scene>.splat`、`<scene>.json` | splat / json | 網頁使用的模型（硬連結）與設定（初始視角、資訊） |
| `output/14_export/<scene>/run_*/site/` | 靜態網站 | 可直接部署（GitHub Pages 等）：index.html（預設本場景）、assets/、.nojekyll；部署方式見 S14/README.md「分享」 |

每個 run 資料夾都有 `config_used.yaml`、`run.log`、`stats.json`、`checks.json`、`timing.json`；各步驟資料夾的 `latest.txt` 記錄目前採用的 run。

- 座標（S9 之後）：公尺、Y 軸朝上（垂直桌面）、原點在 ChArUco 板中心。
- 原始影像、`.ply`、`.splat`、COLMAP 資料庫只存在本機 / SSD，不上傳 GitHub。

---

## 實際數據
- 相機設定（2026-11-29，Pi 實測）：2048×1536 MJPG 30 fps；對焦 `object` 設定檔 cam0 = 150、cam1 = 140（軟體自動對焦，物體約 0.5–0.8 m）；曝光固定 256（曝光控制項無作用）、gain 0、白平衡 3。一般室內照明下 gain 0 仍有約 10–12% 像素過曝（白色物體），未達 < 1% 門檻
- 串流（`check_cameras.py --seconds 600`，原廠電源）：2 台皆 29.84 fps、無效影格 0、重連 0、電壓不足 0、5V 最低 5.10 V、CPU 1.1%、記憶體 1536 MB、最高 49.6°C → **通過**
- 供電：整機功耗（USB 電流表）、燒機測試結果（S2 尚未執行）
- 標定（S3，2026-12-02，object 設定檔，兩台對焦皆 150）：內參 RMS 0.195 / 0.202 px（各 18 張）、外參 RMS 0.933 px（17 組）、基線 340.2 mm vs 實測 341 mm（誤差 0.22%）→ **通過**
- 盒子拍攝（S5，2026-12-02，session `20261202_175718`）：60 組 / 120 張，2048×1536 原始 MJPEG（平均 264 KB/張，共 32 MB），實際拍攝約 12.5 分鐘；時間差平均 1.9 ms、最大 2.05 ms（門檻 20 ms），待重拍 0、電壓不足 0、斷線 0，對焦讀回皆 150，溫度 44.7–49.1°C → **S5 門檻全過**
- 匯入（S6，2026-12-03，run_20261203_042337）：硬連結 182 個檔案；120 張全部完整、可解碼、2048×1536，對焦與標定一致，待重拍 0、電壓旗標 0、重複影像 0，12 項檢查全過，耗時 < 1 秒 → **通過**
- 前處理（S7，2026-12-03，run_20261203_042856）：保留 60/60 組（120 張），模糊 0、重複 0；過曝標記 1 張（group_00020 cam0，8.9%）→ **通過**
- SfM（S8，2026-12-03，run_20261203_051652）：120/120 張註冊、平均重投影誤差 0.804 px、3D 點 32653、平均軌跡長度 10.06、1 個模型，90 秒（GPU SIFT 3 秒、GPU 配對 19 秒、mapper 64 秒）→ **通過**。
  rig.yaml 外參與拍攝不符（拍攝時 cam1 相對旋轉約 1.2°，標定值 11.5°），本場景只固定內參、不加 rig
- 尺度對齊（S9，2026-12-03，run_20261203_085708）：120/120 張看到 ChArUco 板、88/88 角點三角化，s = 0.154189；方格邊長 30.000 mm、角點殘差 RMS 0.058 mm（最大 0.113 mm）、板面起伏 0.033 mm；
  獨立尺度檢查：模型中 cam0–cam1 距離 344.0 mm vs 實測 341 mm（誤差 0.88%）；相機高度中位數 0.60 m，3 秒 → **通過**
- 3DGS 訓練（S10，2026-12-03，run_20261203_090816）：gsplat default 策略 30000 步、2048×1536，15.8 分鐘、GPU 峰值 4.6 GB；測試視角（15 張）PSNR 22.63 dB / SSIM 0.890 / LPIPS 0.194；
  2.98M 高斯、PLY 704 MB → PSNR 未達 28 dB（周邊背景漂浮物、拍攝時電線移動；盒子與板子渲染良好），**使用者決定小規模測試接受**，門檻不變
- 清理（S12 第 1 次，2026-12-03，run_20261203_094137）：2.98M → 1.23M 高斯（保留 41.1%），cleaned.ply 289.6 MB、預估 .splat 39.3 MB；盒子完整在裁切框內；
  渲染一致性 22.63 dB = S10；**物體區域 PSNR 23.65 → 21.38 dB（警告，> 0.3 dB）**：白色盒面出現黑斑、框內桌面變黑。SOR 的 kNN（GPU 暴力法）花了 38 分鐘。
  第 2 次（run_20261203_103107）：改寫後總時間 49 秒，kNN 與暴力法結果相同。逐步診斷：裁切 +0.14 dB、不透明度 / 尺度約 0、**SOR −2.41 dB**，下降全部來自 SOR（誤刪平面上又大又扁的高斯）。
  第 3 次（run_20261203_103612，SOR 尺寸保護 3σ）：SOR 只刪 3,482 顆小而淡的雜點（−0.06 dB），盒面黑斑消失；1,245,368 顆、預估 .splat 39.9 MB。
  物體區域 24.04 → 20.50 dB（警告），下降全部在裁切：被重建在 y = −1~−2 cm 的桌面被切掉，剩下半透明的桌面變暗；不透明區域反而 +0.60 dB。
  第 4 次（run_20261203_104703，crop 底面 −0.03 m）：1,273,256 顆、預估 .splat 40.7 MB；桌面較完整但仍偏暗。物體區域 −4.54 dB（警告），不透明區域 +0.90 dB；保留越多，物體區域越大、下降越多。
  **第 5 次（run_20261203_105257，採用）**：檢查改用不透明區域 PSNR（使用者同意），24.13 → 25.03 dB → 檢查全部 OK，55 秒 → **通過**
- 評估（S11，2026-12-03，run_20261203_110205）：
  - **盒子量測 長 212.5、寬 140.9、高 103.2 mm**（cleaned.ply 中高於桌面 1 cm 的不透明高斯，最大一團 70,332 顆）。
  - 實測尺寸尚未提供，誤差待補。
  - S6–S12 合計 19.0 分鐘（S10 訓練 16.6 分鐘）。
- 網頁匯出（S14，2026-12-03，run_20261203_111127）：.splat 1,273,256 顆、40.7 MB（< 100 MB），讀回驗證通過。
  不透明區域 PSNR cleaned.ply 25.03 → .splat 23.61 dB（.splat 捨棄高階 SH）；瀏覽器可正常顯示、旋轉、縮放 → **通過**
