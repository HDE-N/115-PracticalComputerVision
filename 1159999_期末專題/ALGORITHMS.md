# 伺服器端演算法與套件總覽（S6 → S12：從影像與內外參到 cleaned.ply）

本文件整理伺服器端每一步用到的演算法、外部套件與對應論文，並說明每一步的輸入與輸出。
範圍從 Pi 拍攝完成後交給伺服器的資料（影像、`group.json`、內外參 `config/rig.yaml`）開始，到最終的 3DGS 模型 `output/12_cleanup/<scene>/run_*/cleaned.ply` 為止。
文中的數字為場景 `box_001` 的實際執行結果（2026-12-03），參數值取自 `config/params.yaml`、`config/pipeline.yaml` 與 gsplat 存下的 `cfg.yml`。

- 各步驟的檢查與測試紀錄見 `S6/`–`S12/` 的 README.md；本文件只講「做了什麼、為什麼、用誰的方法」。
- 方括號編號（例：[1]）對應文末「參考文獻」。
- `.ply` 之後的評估（S11）與網頁匯出（S14）不在本文件範圍，附錄 B 只列重點。

---

## 目錄
1. [整體流程與資料流](#1-整體流程與資料流)
2. [起始輸入（Pi 端產生）](#2-起始輸入pi-端產生)
3. [外部套件與程式總表](#3-外部套件與程式總表)
4. [S6 資料匯入與完整性檢查](#4-s6-資料匯入與完整性檢查)
5. [S7 影像前處理](#5-s7-影像前處理)
6. [S8 位姿估計（Structure-from-Motion）](#6-s8-位姿估計structure-from-motion)
7. [S9 尺度與座標對齊（ChArUco + Umeyama）](#7-s9-尺度與座標對齊charuco--umeyama)
8. [S10 3D Gaussian Splatting 訓練](#8-s10-3d-gaussian-splatting-訓練)
9. [S12 模型清理](#9-s12-模型清理)
10. [資料格式與座標系](#10-資料格式與座標系)
11. [共用框架](#11-共用框架)
12. [參考文獻](#12-參考文獻)
- [附錄 A：box_001 各步耗時與資料量](#附錄-abox_001-各步耗時與資料量)
- [附錄 B：.ply 之後的步驟（S11、S14）](#附錄-bply-之後的步驟s11s14)

---

## 1. 整體流程與資料流

```
 Pi 端產生（第 2 節）
 ├─ data/<scene>/<session>/group_xxxxx/cam{0,1}.jpg + group.json + session.json   原始 MJPEG 影像與拍攝紀錄
 ├─ config/rig.yaml        S3 標定：每台相機內參（FULL_OPENCV）+ rig 外參 cam_from_rig
 ├─ config/board.yaml      ChArUco 板定義（12×9 方格、30 mm）
 └─ config/scenes/<scene>.yaml   場景設定：對焦設定檔、對齊方式、裁切範圍、門檻覆寫
        │
        ▼
 S6 匯入 ── SHA-256、JPEG 結構、解碼、與標定條件比對 ──▶ data/raw/…（硬連結）、manifest.csv
        ▼
 S7 前處理 ── Laplacian 變異數（模糊）、灰階差（重複）、曝光統計 ──▶ images/cam{i}/<group>.jpg
        ▼
 S8 SfM ── COLMAP：GPU SIFT → exhaustive 配對 + RANSAC 幾何驗證 → 增量式 SfM + BA（固定內參）→ 去畸變
        │                                                  ──▶ undistorted/（PINHOLE 影像 + 模型）、sparse_txt/
        ▼
 S9 對齊 ── ChArUco 偵測 → 多視角 DLT 三角化 → Umeyama 相似轉換 ──▶ dataset/（公尺、Y 朝上、COLMAP bin）
        ▼
 S10 訓練 ── gsplat 3DGS：SfM 點初始化 → 可微分光柵化 → L1 + D-SSIM → Adam → 增密 / 剪枝 ──▶ point_cloud.ply
        ▼
 S12 清理 ── 裁切 → 不透明度 → 尺度 → SOR（GPU 精確 kNN + 尺寸保護）→ gsplat 渲染比較 ──▶ cleaned.ply
```

| 步驟 | 程式 | 主要輸入 | 主要輸出 | 核心方法 | 運算裝置 |
|------|------|---------|---------|---------|---------|
| S6 | `S6/ingest.py` | Pi 的 session、`rig.yaml` | `data/raw/…`、`manifest.csv`、`groups.csv` | SHA-256、JPEG 標記檢查、OpenCV 解碼 | CPU（多執行緒） |
| S7 | `S7/preprocess.py` | S6 的 `manifest.csv` | `images/cam{i}/`、`frames.csv` | Laplacian 變異數 [15]、平均灰階差 | CPU |
| S8 | `S8/sfm.py` | S7 的影像、`rig.yaml` 內參 | `undistorted/`、`sparse_txt/` | SIFT [4]、RANSAC [6]、增量式 SfM [3]、BA [9] | SIFT / 配對 GPU；BA CPU |
| S9 | `S9/align.py` | S8 的去畸變影像與模型、`board.yaml` | `dataset/`、`sparse_aligned/`、`alignment.json` | ChArUco [12]、DLT 三角化 [8]、Umeyama [14] | CPU |
| S10 | `S10/train.py` | S9 的 `dataset/` | `point_cloud.ply` | 3DGS [1]、gsplat [2] | GPU |
| S12 | `S12/cleanup.py` | S10 的 `point_cloud.ply`、場景 `crop` | `cleaned.ply` | 裁切、SOR [22]、Morton 排序 [23]、gsplat 渲染 [2] | kNN、渲染 GPU |

伺服器上的執行順序：S6 → S7 → S8 → S9 → S10 → S12（之後才是 S11 評估、S14 匯出）。每一步預設讀上一步的 `latest.txt`（只有通過門檻才會更新），所以每一步的輸入都是上一步「通過驗收」的結果。

---

## 2. 起始輸入（Pi 端產生）

伺服器流程的起點不是空白：拍攝與標定都在 Raspberry Pi 上完成（S1–S5），伺服器拿到的是下列檔案。

### 2.1 影像與拍攝紀錄（S5 產生）
| 檔案 | 格式 | 內容 | box_001 |
|------|------|------|---------|
| `group_xxxxx/cam0.jpg`、`cam1.jpg` | 原始 MJPEG（相機輸出原樣保存，未重新壓縮） | 同一組由左右兩台相機同時拍攝 | 60 組 / 120 張、2048×1536、平均 264 KB |
| `group_xxxxx/group.json` | json | 每台相機的時間戳、兩台時間差、檔案大小、對焦讀回值、電壓 / 溫度旗標、是否待重拍 | 時間差平均 1.9 ms、最大 2.05 ms |
| `session.json`、`session_summary.json` | json | 場景名、對焦設定檔（`object`）、解析度、相機路徑、控制項設定與讀回 | profile = object |

注意：這批 USB 相機的 JPEG 在結束標記 EOI（`FFD9`）之後有 0 填充（UVC 緩衝 4 KB 對齊），屬正常，S6 會辨識，不會裁掉（裁掉會改變 SHA-256）。

### 2.2 相機內參（S3 標定，`config/rig.yaml` 的 `profiles.object.cameras`）
S3 在 Pi 上以 ChArUco 板與 Zhang 平面標定法 [11]（OpenCV `calibrateCameraExtended`）求得，每台相機一組，結果 RMS 0.195 / 0.202 px。
以 COLMAP 的 `FULL_OPENCV` 模型儲存 12 個參數：`fx, fy, cx, cy, k1, k2, p1, p2, k3, k4, k5, k6`（S3 只估計 5 個畸變係數，k4–k6 = 0）。

投影模型（Brown–Conrady 畸變 [13]，OpenCV 慣例）：相機座標 $(X, Y, Z)$ 先正規化為 $x = X/Z,\ y = Y/Z$，$r^2 = x^2 + y^2$，

$$
x_d = x\,\frac{1 + k_1 r^2 + k_2 r^4 + k_3 r^6}{1 + k_4 r^2 + k_5 r^4 + k_6 r^6} + 2p_1 xy + p_2(r^2 + 2x^2),\qquad
y_d = y\,\frac{1 + k_1 r^2 + k_2 r^4 + k_3 r^6}{1 + k_4 r^2 + k_5 r^4 + k_6 r^6} + p_1(r^2 + 2y^2) + 2p_2 xy
$$

$$
u = f_x x_d + c_x,\qquad v = f_y y_d + c_y
$$

- 內參與「解析度 + 每台相機的對焦值」綁定。S6 會逐組比對對焦讀回值與標定值，不同就代表內參無效（門檻失敗）。
- S3 的 k2 ≈ −1.0、k3 ≈ 1.5，數值大但互相抵銷，是合理的標定值；S8 因此要關掉 COLMAP 的 `max_extra_param` 檢查（6.3 節）。

### 2.3 Rig 外參（S3 標定，`cam_from_rig`）
- 以 OpenCV `stereoCalibrateExtended`（`CALIB_FIX_INTRINSIC`）求 cam1 相對 cam0 的旋轉 R 與平移 t（**公尺**，cam0 為 rig 原點），RMS 0.933 px。
- 基線 340.2 mm，與游標卡尺實測值 `baseline_measured_mm` 341 mm 相差 0.22%。
- **box_001 沒有用外參當約束**：S8 發現拍攝時 cam1 的實際相對旋轉約 1°，rig.yaml 是 11.5°（標定後相機可能被轉動），使用者決定 box_001 只固定內參、不加 rig（`params_override.sfm.use_rig: false`）。
  外參在本場景只用於兩件事：S8 的外參一致性檢查（只警告），以及 S9 用實測基線 341 mm 做獨立的尺度檢查。

### 2.4 其他設定
| 檔案 | 內容 | 用在 |
|------|------|------|
| `config/board.yaml` | ChArUco：`DICT_5X5_100`、12×9 方格（內角點 11×8 = 88）、方格 30 mm、marker 22.5 mm | S9 |
| `config/scenes/box_001.yaml` | 對焦設定檔 `object`、`align.mode: charuco`、`crop`（x、z ∈ [−0.40, 0.40] m，y ∈ [−0.03, 0.40] m）、門檻覆寫（PSNR ≥ 28 dB 等）、`use_rig: false` | S6–S12 |
| `config/params.yaml` | 各步參數與門檻 | 全部 |
| `config/pipeline.yaml` | COLMAP、gsplat 的執行檔位置與指令樣板 | S8、S10 |

---

## 3. 外部套件與程式總表

只列伺服器端（S6–S12）實際用到的；版本為 gs3d / colmap conda 環境中安裝的版本。

| 套件 / 程式 | 版本 | 用在 | 用到的功能 | 授權 | 引用 |
|------------|------|------|-----------|------|------|
| COLMAP | 4.2.1（conda-forge CUDA 版） | S8 | `feature_extractor`、`exhaustive_matcher`、`mapper`、`image_undistorter`、`model_converter`（`rig_configurator`、`matches_importer` 為選用） | BSD | [3]、[4]、[5] |
| Ceres Solver | COLMAP 附帶 | S8 | BA 的非線性最小平方求解（本環境沒有 cuDSS，只能 CPU） | BSD | [10] |
| gsplat | v1.5.3（commit 937e299） | S10、S12 | `examples/simple_trainer.py`（訓練、DefaultStrategy 增密、評估）、`gsplat.rasterization`（渲染） | Apache-2.0 | [1]、[2] |
| PyTorch | 2.11.0+cu128 | S10、S12 | CUDA 張量運算、Adam、`torch.cdist` / `torch.topk`（GPU kNN） | BSD | [24]、[18] |
| OpenCV | 4.11（`opencv-python`，含 `cv2.aruco`） | S6–S12 | `imdecode`、`Laplacian`、`resize`、`CharucoDetector`、`findEssentialMat` / `recoverPose`、繪圖 | Apache-2.0 | [25]、[12] |
| NumPy | 1.26.4（gsplat 範例固定版本） | 全部 | 向量運算、SVD（DLT、Umeyama） | BSD | [26] |
| torchmetrics / LPIPS | gsplat 範例依賴 | S10 | PSNR、SSIM、LPIPS（AlexNet） | Apache-2.0 / BSD | [19]、[20]、[21] |
| pycolmap（`SceneManager`） | gsplat 範例依賴 | S10 | gsplat 讀取 COLMAP 二進位模型 | BSD | — |
| SciPy / scikit-learn | gs3d 環境 | S12（備案） | GPU kNN 失敗時改用 KD-tree（`cKDTree` / `NearestNeighbors`）；box_001 沒有用到 | BSD | [29]、[30]、[31] |
| Python 標準函式庫 | 3.12 | S6、S8、S9 | `hashlib.sha256`、`os.link`、`sqlite3`（讀 COLMAP 資料庫）、`struct`（寫 COLMAP 二進位模型）、`concurrent.futures` | PSF | [27] |
| PyYAML | gs3d 環境 | 全部 | 讀寫設定與 gsplat `cfg.yml` | MIT | — |

本專題自行撰寫的共用模組（`common/core/`）：`step.py`（步驟框架）、`io_utils.py`（設定、run 資料夾、檔案）、`geometry.py`（四元數、Umeyama、DLT、位姿轉換）、`colmap_txt.py`（COLMAP 模型讀寫）、`charuco.py`（伺服器端 ChArUco 偵測）、`gs_ply.py`（3DGS PLY 讀寫）、`gs_render.py`（以 gsplat 從 COLMAP 相機渲染）。

---

## 4. S6 資料匯入與完整性檢查

**目的**：確認從 Pi 傳過來的影像完整、可解碼，且拍攝條件與 S3 標定相同（否則內參無效）；把資料放進唯一的原始資料區 `data/raw/`，之後只增不刪。

### 輸入
| 項目 | 來源 |
|------|------|
| `data/<scene>/<session>/`（`session.json`、`group_xxxxx/{cam0.jpg, cam1.jpg, group.json}`） | Pi 以 rsync / scp 傳到伺服器 |
| `config/rig.yaml` 的解析度與每台對焦值 | S3 |
| `config/params.yaml` 的 `ingest` | — |

### 演算法
| 方法 | 說明 | 來源 |
|------|------|------|
| JPEG 結構檢查 | 檔頭必須是 SOI（`FFD8`）；必須有 EOI（`FFD9`），且 EOI 之後只能是 0 填充。截斷的檔案沒有 EOI，可以在不解碼的情況下發現 | ITU-T T.81 [28]；自行實作 |
| 大小比對 | 檔案大小必須等於 Pi 寫在 `group.json` 的 `bytes`，用來發現傳輸不完整 | 自行實作 |
| 完整解碼 | `cv2.imdecode` 解碼每張影像，並確認尺寸 = `session.json` 的解析度 | OpenCV [25] |
| SHA-256 雜湊 | 每張影像算 SHA-256 記在 `manifest.csv`；若 Pi 端有 `SHA256SUMS`（coreutils `sha256sum` 格式）則逐一比對，做端到端驗證 | FIPS 180-4 [27]；Python `hashlib` |
| 硬連結匯入 | `os.link` 讓 `data/raw/` 與下載資料夾共用同一份檔案（同一個 inode），不佔額外空間；跨檔案系統時自動改為複製並重新算雜湊 | POSIX link；自行實作 |
| 只增不刪 / 衝突偵測 | 已匯入的同名檔案若內容不同，整批停止、不改任何東西 | 自行實作 |
| 重複影像偵測 | 雜湊相同的影像列為警告（相機卡住重送同一張） | 自行實作 |
| 標定條件比對 | 解析度、對焦設定檔、每組讀回的對焦值與 `rig.yaml` 比較 | 自行實作 |

### 輸出（`output/06_ingest/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `data/raw/<scene>/<session>/` | 原檔（硬連結） | 原始資料區 |
| `manifest.csv` | csv | 每張影像：相對路徑、狀態、原因、大小、0 填充長度、SHA-256、解碼尺寸、時間差、對焦讀回 / 標定值 |
| `groups.csv` | csv | 每組：時間、時間差、待重拍、電壓旗標、溫度、狀態 |
| `contact_sheet_pNN.jpg` | jpg | 縮圖總覽 |
| `stats.json` | json | `raw_dir`（S7 由此找到影像）與統計 |

**box_001**：120 張全部完整、可解碼、2048×1536；對焦讀回皆等於標定值；12 項檢查全過，32.48 MB，< 1 秒。

---

## 5. S7 影像前處理

**目的**：剔除會拖累 SfM 與 3DGS 的影像（模糊、連按兩次的重複組、Pi 標記待重拍的組），標記曝光異常；以「組」為單位決定去留（同一組兩台要一起留或一起刪，rig 約束才成立）。

### 輸入
S6 的 `manifest.csv` 與 `stats.json`（`raw_dir`）；`config/params.yaml` 的 `preprocess`。

### 演算法
| 方法 | 說明 | 參數 | 來源 |
|------|------|------|------|
| Laplacian 變異數清晰度 | 影像縮到寬 640（`INTER_AREA`）轉灰階，計算 Laplacian 響應的變異數。模糊會抑制高頻，變異數變小 | — | Pech-Pacheco et al. [15]；OpenCV `cv2.Laplacian` |
| 相對 + 絕對門檻 | 清晰度 < 絕對下限 15，或 < 該相機中位數 × 0.35 視為模糊。用相對門檻是因為清晰度的絕對值取決於場景紋理多寡 | `blur_abs_min` 15、`blur_rel_ratio` 0.35 | 自行設計 |
| 整組剔除 | 一組中有 ≥ 1 張不合格就剔除整組 | `group_reject_bad` 1 | 自行設計 |
| 重複組偵測 | 與上一個保留組的平均灰階絕對差 < 1.5 視為重複按到（連按兩次的差異約為 0） | `dedupe_min_diff` 1.5 | 自行設計 |
| 曝光旗標 | 灰階 ≥ 250 的像素比例 > 5% 標記過曝；平均亮度 < 25 標記過暗。只標記不剔除（這批相機的曝光控制項無作用，重拍也無法改善） | `saturated_max_ratio` 0.05、`dark_mean_min` 25 | 自行設計 |

清晰度定義：

$$
\text{sharpness} = \operatorname{Var}\big(\nabla^2 I\big) = \frac{1}{N}\sum_{p}\big(\nabla^2 I(p) - \overline{\nabla^2 I}\big)^2
$$

### 輸出（`output/07_preprocess/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `images/cam{i}/<group>.jpg` | jpg（硬連結，內容 = 原始影像） | S8 的輸入：每個資料夾視為一台相機，同名檔案 = 同一組 |
| `frames.csv` | csv | 每張：保留與否、原因、旗標、清晰度、相對清晰度、平均亮度、過曝比例 |
| `groups.csv` | csv | 每組：保留與否、原因、與上一個保留組的差異 |
| `stats.json` | json | 保留比例、剔除原因統計 |

**box_001**：保留 60/60 組（100%，門檻 ≥ 80%）；清晰度中位數 cam0 2771、cam1 3112，最模糊的影像也有中位數的 0.46 倍；過曝標記 1 張（8.9%）。

---

## 6. S8 位姿估計（Structure-from-Motion）

**目的**：由 S7 的影像估計每張影像的相機位姿（旋轉、位置）與稀疏 3D 點雲，作為 3DGS 的相機與初始化；再把影像去畸變成理想針孔相機，讓 gsplat 不必處理畸變。

### 輸入
| 項目 | 來源 |
|------|------|
| `images/cam{i}/<group>.jpg` | S7 |
| 每台相機的 `FULL_OPENCV` 內參；rig 外參（只做一致性檢查） | `config/rig.yaml`（S3） |
| COLMAP 執行檔與參數 | `config/pipeline.yaml` 的 `colmap` |

### 6.1 特徵擷取：SIFT（COLMAP `feature_extractor`，GPU）
- **每台相機各跑一次**：`--image_list_path` 只列該相機的影像，`--ImageReader.single_camera 1` 讓同一台相機的影像共用一組內參，並把 rig.yaml 的 `FULL_OPENCV` 參數設為該相機的內參。
- **SIFT [4]**：在高斯差分（DoG）尺度空間找極值點作為關鍵點，以局部梯度方向決定主方向，再取 4×4 格 × 8 方向的梯度直方圖組成 128 維描述子。對尺度、旋轉不變，對光照與小幅視角變化穩健。
- GPU 版使用 COLMAP 內建的 SiftGPU 實作 [5]（`--FeatureExtraction.use_gpu 1`）；在 RTX PRO 5000（sm_120）上 60 張 2048×1536 約 1.6 秒、每張約 1 萬個特徵點。GPU 失敗時才改用 CPU（`colmap.use_gpu: auto`）。

### 6.2 特徵配對與幾何驗證（COLMAP `exhaustive_matcher`，GPU）
- **Exhaustive**：物品場景影像少（120 張），全部兩兩配對（7,140 對），不會漏掉繞一圈回來的迴路。教室場景改用自行產生的「前後 N 組 × 所有相機」配對清單（`matches_importer`），本場景沒有用到。
- **描述子配對**：最近鄰搜尋 + Lowe 比值檢定（最近 / 次近距離比 < 門檻才接受）+ 交叉檢查（雙向互為最近鄰）[4]。GPU 配對 120 張約 19 秒。
- **幾何驗證**：以 RANSAC [6] 估計兩視幾何（基本矩陣、本質矩陣（五點法 [7]）、單應矩陣），只保留符合幾何的內點匹配，並判斷兩視關係（一般 / 平面 / 純旋轉）供選初始對使用 [3][8]。

### 6.3 外參一致性檢查（自行撰寫，OpenCV）
rig.yaml 有外參時，對每一組取資料庫中 cam0 與 cam1 已通過幾何驗證的匹配，以標定內參去畸變（`cv2.undistortPoints`）後求本質矩陣（`cv2.findEssentialMat`，RANSAC + 五點法 [7]）並分解出相對位姿（`cv2.recoverPose`）；
與 rig.yaml 的 `cam_from_rig` 比較，取所有組的**中位數**。`use_rig: true` 時不一致是門檻失敗；box_001 為 `false`，只警告（兩視中位數 1.36° vs rig.yaml 11.53°）。

本質矩陣與相對位姿的關係 [8]：

$$
\mathbf{x}_1^{\top} E\, \mathbf{x}_0 = 0,\qquad E = [\mathbf{t}]_{\times} R
$$

### 6.4 增量式 SfM（COLMAP `mapper`）
依 Schönberger & Frahm [3]（增量式 SfM 的起源見 Snavely et al. [32]）：
1. **初始對**：選匹配多、基線夠大（非純旋轉 / 非平面退化）的兩張影像，由本質矩陣求相對位姿並三角化第一批點。
2. **影像註冊**：依「看到已重建點的數量與分布」挑下一張影像（next-best-view），以 2D–3D 對應用 PnP + RANSAC [6] 求位姿。
3. **三角化**：新註冊影像的匹配與既有影像三角化出新點；過濾重投影誤差過大、三角化角度太小的點。
4. **Bundle Adjustment（BA）[9]**：每註冊幾張做局部 BA，模型成長到一定比例做全域 BA，同時優化所有相機位姿與 3D 點，使重投影誤差最小：

$$
\min_{\{R_i, \mathbf{t}_i\},\, \{\mathbf{X}_j\}} \sum_{(i,j)\in\mathcal{O}} \rho\Big(\big\| \pi\big(K_i, R_i\mathbf{X}_j + \mathbf{t}_i\big) - \mathbf{x}_{ij} \big\|^2\Big)
$$

   其中 $\pi$ 是 2.2 節的投影模型（含畸變），$\rho$ 是穩健損失函數，以 Ceres Solver [10] 的 Levenberg–Marquardt 求解。
5. **重新三角化與過濾**，反覆直到所有影像都嘗試註冊。

本專題的設定（`pipeline.yaml` 的 `mapper_args_calibrated`）：
- `--Mapper.ba_refine_focal_length 0`、`--Mapper.ba_refine_principal_point 0`、`--Mapper.ba_refine_extra_params 0`：**固定 S3 內參**，BA 只優化位姿與點，減少自由度。
- `--Mapper.max_extra_param 1e9`：COLMAP 預設把 |畸變參數| > 1 的相機當成估計失敗、不三角化；S3 的 k2 ≈ −1.0、k3 ≈ 1.5 是合理值，固定內參時關掉這個檢查。
- `--Mapper.ba_use_gpu 1`：參數有開，但 conda-forge 的 Ceres 沒有編入 NVIDIA cuDSS，COLMAP 自動改用 CPU 稀疏求解器（S8 從記錄偵測並記在 `stats.json` 的 `gpu_used.mapper`）。
- 有多個模型時取註冊影像最多的一個（門檻要求只有 1 個模型）。

選用：`colmap.mapper: global` 改用 COLMAP 4 的 `global_mapper`（GLOMAP 全域式 SfM [33]：旋轉平均 + 全域定位 + BA），本場景未使用。

### 6.5 去畸變（COLMAP `image_undistorter`）與格式轉換（`model_converter`）
- 對每台相機計算一個新的 `PINHOLE` 內參（只有 fx、fy、cx、cy），把影像依 2.2 節的畸變模型反向重新取樣（remap），模型中的相機同步改成 PINHOLE。兩台相機去畸變後的影像尺寸略有不同。
- 3DGS 的光柵化假設理想針孔投影，所以畸變必須在訓練前去除。
- `model_converter` 把二進位模型轉成 TXT（`sparse_txt/`），供 S9 讀取與人工檢查。

### 輸出（`output/08_sfm/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `undistorted/images/cam{i}/<group>.jpg`、`undistorted/sparse/` | jpg、COLMAP bin | 去畸變影像與 PINHOLE 模型 |
| `sparse_txt/` | COLMAP txt | 去畸變後的模型（`cameras.txt`、`images.txt`、`points3D.txt`），**S9 讀取** |
| `sparse/<k>/`、`sparse_raw_txt/` | COLMAP bin / txt | 含畸變的原始模型 |
| `database.db` | SQLite | 特徵、匹配、兩視幾何 |
| `images.csv`、`rig_check.csv`、`camera_path.jpg` | csv / jpg | 每張影像註冊結果、外參一致性、相機軌跡俯視圖 |

座標此時仍是 SfM 的任意座標：尺度、方向、原點都沒有物理意義（沒有用 rig 基線，所以連公尺尺度也沒有）。

**box_001**（run_20261203_084228）：120/120 張註冊（門檻 ≥ 95%）、平均重投影誤差 0.804 px（門檻 < 1 px）、3D 點 32,582、平均軌跡長度 10.06、1 個模型；88 秒（特徵 3 秒、配對 19 秒、mapper 64 秒）。

---

## 7. S9 尺度與座標對齊（ChArUco + Umeyama）

**目的**：把 SfM 的任意座標轉成**公尺、Y 軸朝上（垂直桌面）、原點在 ChArUco 板中心**。在訓練前對齊，之後 S10–S14 都在同一個有物理意義的座標系，裁切範圍、尺寸量測、網頁視角都能直接用公尺設定。

### 輸入
| 項目 | 來源 |
|------|------|
| `undistorted/images/`、`sparse_txt/`（PINHOLE 模型） | S8 |
| `config/board.yaml` | ChArUco 板定義 |
| `config/rig.yaml` 的 `baseline_measured_mm`（341 mm） | 只用於獨立尺度檢查 |

### 演算法
**(1) ChArUco 角點偵測**（OpenCV `cv2.aruco.CharucoDetector` [12]）
- 先偵測 ArUco marker（二值編碼方塊，依 marker id 確定身分，局部被遮也能辨識），再由 marker 位置內插出棋盤格內角點，最後做次像素精修。
- 每個角點有唯一 id，所以不同影像中同一個角點可以直接對應，不需要特徵配對。
- 在去畸變影像上偵測，投影只需要 PINHOLE 內參。座標慣例換算：OpenCV 的像素中心在整數座標，COLMAP 在 +0.5，偵測結果加 0.5 後再使用。

**(2) 多視角 DLT 三角化**（Hartley & Zisserman [8]，`common/core/geometry.py`）
- 同一個角點 id 被 ≥ 3 張影像看到時，以 S8 的相機矩陣 $P_i = K_i[R_i \mid \mathbf{t}_i]$ 三角化。
- 每個觀測 $\mathbf{x}_i = (u_i, v_i)$ 由 $\mathbf{x}_i \times P_i\mathbf{X} = 0$ 提供兩條線性方程式：

$$
\begin{bmatrix} u_i\,\mathbf{p}_i^{3\top} - \mathbf{p}_i^{1\top} \\ v_i\,\mathbf{p}_i^{3\top} - \mathbf{p}_i^{2\top} \end{bmatrix} \mathbf{X} = \mathbf{0}
$$

  所有觀測疊成 $A\mathbf{X} = 0$，以 SVD 取 $A$ 最小奇異值對應的右奇異向量為齊次解。
- 穩健化（自行撰寫）：重投影誤差 > 2 px 的觀測逐一剔除（每次刪最大的一個）後重算，剩下的觀測仍 ≥ 3 張才採用。

**(3) Umeyama 相似轉換**（Umeyama [14]，`common/core/geometry.py`）
- 求 $s, R, \mathbf{t}$ 使三角化角點 $\mathbf{x}_k$（SfM 座標）對齊到目標座標 $\mathbf{y}_k$：

$$
\min_{s,R,\mathbf{t}} \sum_k \big\| \mathbf{y}_k - (sR\,\mathbf{x}_k + \mathbf{t}) \big\|^2
$$

- 封閉解：兩組點去中心後求共變異矩陣 $\Sigma_{xy} = \frac{1}{n}\sum (\mathbf{y}_k - \bar{\mathbf{y}})(\mathbf{x}_k - \bar{\mathbf{x}})^{\top} = UDV^{\top}$，

$$
R = U S V^{\top},\quad s = \frac{\operatorname{tr}(DS)}{\sigma_x^2},\quad \mathbf{t} = \bar{\mathbf{y}} - sR\bar{\mathbf{x}}
$$

  其中 $S = \operatorname{diag}(1, 1, \pm 1)$ 保證 $\det R = +1$（避免得到鏡像），$\sigma_x^2$ 是 $\mathbf{x}$ 的變異數。
- 目標座標 = 板子座標（mm → m，以板子中心為原點）乘上 `BOARD_TO_YUP = [[1,0,0],[0,0,-1],[0,1,0]]`：板子 x → 世界 x、板子 y → 世界 z、板子背面方向 → 世界 −y，所以桌面（板面）就是 y = 0、Y 軸朝上。

**(4) 套用到模型**
- 3D 點：$\mathbf{X}' = sR\mathbf{X} + \mathbf{t}$。
- 相機位姿（world-to-camera $R_c, \mathbf{t}_c$）：$R_c' = R_c R^{\top}$，$\mathbf{t}_c' = s\,\mathbf{t}_c - R_c' \mathbf{t}$（相機中心跟著做相似轉換，內參不變）。
- 寫成 COLMAP **二進位**格式（`dataset/sparse/0/*.bin`，自行撰寫的 `write_model_bin`）：gsplat 依賴的 pycolmap `SceneManager` 讀 TXT 的程式在 Python 3 下讀不出來，二進位格式可正常讀取。影像以硬連結攤平成 `images/cam0__group_00001.jpg`。

**(5) 檢查**
- 三角化角點數 ≥ 8；對齊後相鄰角點距離中位數 vs 30 mm 的誤差 < 1%（形狀一致性）；角點對齊殘差 RMS < 1.5 mm；相機高度中位數 > 0（相機必在桌面上方，防呆）。
- **獨立尺度檢查**（只警告）：S8 模型中同組 cam0–cam1 的距離 × s，與游標卡尺實測 341 mm 比較。這是唯一不依賴 ChArUco 的尺度驗證。

### 輸出（`output/09_align/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `dataset/images/`、`dataset/sparse/0/{cameras,images,points3D}.bin` | jpg（硬連結）、COLMAP bin | **S10 gsplat 的 `--data-dir`** |
| `sparse_aligned/` | COLMAP txt | 對齊後模型（S11、S12 渲染比較、人工檢查） |
| `alignment.json` | json | s、R、t、4×4 矩陣、誤差、座標定義 |
| `corners.csv`、`detections.csv` | csv | 每個角點的觀測數、重投影誤差、SfM / 對齊後 / 板子座標、殘差 |
| `align_check.jpg`、`detect_sample.jpg` | jpg | 俯視 / 側視檢查圖、偵測示例 |

**box_001**（run_20261203_085708）：120/120 張看到板子，7,976 個角點觀測，88/88 個角點三角化；s = 0.154189；方格邊長 30.000 mm；殘差 RMS 0.058 mm（最大 0.113 mm）；**相機間距 344.0 mm vs 實測 341 mm，誤差 0.88%**；相機高度中位數 0.60 m；3 秒。

---

## 8. S10 3D Gaussian Splatting 訓練

**目的**：以 S9 的去畸變影像與公尺座標的相機，訓練 3DGS 模型。場景以數百萬顆 3D 高斯表示，可從任意視角即時渲染。

### 輸入
| 項目 | 來源 |
|------|------|
| `dataset/images/`（105 張訓練 + 15 張測試）、`dataset/sparse/0/*.bin`（相機 + 32,582 個稀疏點） | S9 |
| gsplat v1.5.3（`~/gsplat`）與指令樣板 | `config/pipeline.yaml` 的 `trainer` |
| 門檻（box_001：PSNR ≥ 28 dB、SSIM ≥ 0.85、LPIPS ≤ 0.25、訓練 ≤ 20 分鐘） | `params.yaml` + 場景覆寫 |

### 8.1 場景表示（Kerbl et al. [1]）
每顆高斯有下列參數（括號內為 PLY 中的儲存方式）：
| 參數 | 意義 | 儲存 |
|------|------|------|
| 中心 $\boldsymbol{\mu} \in \mathbb{R}^3$ | 位置（公尺） | `x y z` |
| 尺度 $\mathbf{s} \in \mathbb{R}^3$ | 三軸標準差 | `scale_0–2` = log(s)，保證為正 |
| 旋轉 $\mathbf{q}$ | 單位四元數 | `rot_0–3`（w x y z） |
| 不透明度 $o$ | 0–1 | `opacity` = logit(o)，使用時取 sigmoid |
| 顏色 | 球諧函數（SH）係數，0–3 階共 16 組 × RGB，表示隨視角變化的顏色 [17] | `f_dc_0–2`（0 階）、`f_rest_0–44`（1–3 階） |

共變異矩陣由旋轉與尺度組成，保證半正定：

$$
\Sigma = R S S^{\top} R^{\top},\qquad S = \operatorname{diag}(\mathbf{s}),\ R = R(\mathbf{q})
$$

### 8.2 可微分光柵化（gsplat `rasterization` [2]）
1. **投影**：以 EWA splatting [16] 的局部線性近似，把 3D 高斯投影成 2D 高斯：$\Sigma' = J W \Sigma W^{\top} J^{\top}$，$W$ 為世界到相機的旋轉、$J$ 為投影的 Jacobian。
2. **分塊與排序**：畫面切成 16×16 像素的 tile，每顆高斯依其 2D 範圍（約 3σ）分配到所覆蓋的 tile，再依深度排序（GPU radix sort）。
3. **α 合成**：每個像素由前到後累積：

$$
C = \sum_{i=1}^{N} \mathbf{c}_i\, \alpha_i \prod_{j=1}^{i-1} (1 - \alpha_j),\qquad
\alpha_i = o_i \exp\!\Big(-\tfrac{1}{2}(\mathbf{p} - \boldsymbol{\mu}_i')^{\top} \Sigma_i'^{-1} (\mathbf{p} - \boldsymbol{\mu}_i')\Big)
$$

   $\mathbf{c}_i$ 由 SH 係數依觀看方向計算。整個流程可微分，梯度可回傳到每顆高斯的所有參數。
4. gsplat 與原始實作相比，記憶體約 1/4、速度較快，並以 CUDA 實作所有步驟 [2]。本專題設定：`packed: false`、`antialiased: false`、黑色背景（`random_bkgd: false`）、`near_plane` 0.01、`camera_model: pinhole`。

### 8.3 初始化
- `init_type: sfm`：以 S9 的 32,582 個稀疏點為初始高斯中心，顏色取自點雲的 RGB（轉成 0 階 SH）。
- 尺度：每點到最近 3 個鄰居的平均距離（× `init_scale` 1.0）取 log，三軸相同（等向）；不透明度 `init_opa` 0.1；四元數隨機。

### 8.4 損失函數與優化
- 損失（λ = `ssim_lambda` 0.2）[1]：

$$
\mathcal{L} = (1 - \lambda)\, \| \hat{I} - I \|_1 + \lambda \big(1 - \operatorname{SSIM}(\hat{I}, I)\big)
$$

- 優化器：Adam [18]，每次 1 張影像（`batch_size` 1），共 30,000 步。學習率（gsplat 預設）：位置 1.6e-4 × `scene_scale`（隨訓練指數衰減到 1%）、尺度 5e-3、旋轉 1e-3、不透明度 5e-2、0 階 SH 2.5e-3、高階 SH 1.25e-4。
- SH 階數逐步增加：每 1,000 步加 1 階，最多 3 階（`sh_degree_interval`、`sh_degree`），先學基本顏色再學視角相關效果。

### 8.5 自適應密度控制（gsplat `DefaultStrategy`，同原始 3DGS [1]）
| 操作 | 條件（box_001 實際值） | 作用 |
|------|----------------------|------|
| 期間 | 第 500–15,000 步，每 100 步一次（`refine_start_iter`、`refine_stop_iter`、`refine_every`） | — |
| 複製（clone） | 2D 位置梯度平均 > 0.0002（`grow_grad2d`）且尺度 ≤ 0.01 × scene_scale（`grow_scale3d`） | 小高斯在重建不足處複製，補細節 |
| 分裂（split） | 梯度大且尺度 > 0.01 × scene_scale，或 2D 半徑 > 0.05 畫面（`grow_scale2d`） | 大高斯拆成兩顆較小的，處理過度覆蓋 |
| 剪枝（prune） | 不透明度 < 0.005（`prune_opa`）；重設後尺度 > 0.1 × scene_scale（`prune_scale3d`）或 2D 半徑 > 0.15（`prune_scale2d`） | 刪除透明或過大的高斯 |
| 不透明度重設 | 每 3,000 步（`reset_every`）把不透明度壓低 | 讓多餘的高斯有機會被剪掉，抑制漂浮物 |

### 8.6 本專題對 gsplat 的設定
- **`--no-normalize-world-space`**：gsplat 預設會把場景重新平移、縮放、旋轉；關掉後高斯保持在 S9 的公尺座標，S12 的裁切與 S11 的尺寸量測才正確。由 `cfg.yml` 的 `normalize_world_space: false` 確認（門檻）。關掉後 `scene_scale` 由相機中心的分布自動計算（box_001 為 1.123 m），位置學習率與增密門檻都乘上它。
- `--data-factor 1`（原尺寸 2048×1536）、`--test-every 8`：依檔名排序每 8 張取 1 張當測試影像（120 張 → 訓練 105、測試 15），不參與訓練，同 3DGS 論文。
- 只在最後一步評估與存檔（`--eval-steps`、`--save-steps`、`--ply-steps` 皆 30000），只保留最後一個 checkpoint。

### 8.7 評估指標（gsplat 在測試視角計算）
| 指標 | 定義 | 來源 |
|------|------|------|
| PSNR | $10\log_{10}\big(1/\mathrm{MSE}\big)$（像素值 0–1），越高越好 | 影像處理標準指標 |
| SSIM | 比較局部亮度、對比、結構，0–1，越高越好 | Wang et al. [19] |
| LPIPS | 以 AlexNet [21] 特徵層的差異衡量感知相似度，越低越好 | Zhang et al. [20] |

### 輸出（`output/10_train/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `point_cloud.ply` | 3DGS PLY（10.2 節） | **S12 的輸入**：公尺、Y 朝上、原點 = 板子中心 |
| `gsplat/` | gsplat 原始輸出 | `ckpts/`、`ply/`、`stats/val_step*.json`（指標）、`renders/`（實拍 \| 渲染）、`cfg.yml` |
| `val_compare.jpg`、`gaussians_check.jpg` | jpg | 測試視角對照、高斯中心俯視 / 側視圖 |

**box_001**（run_20261203_090816）：訓練 15.8 分鐘、GPU 記憶體峰值 4.6 GB；32,582 → **2,984,946** 顆高斯、PLY 704 MB；測試視角 PSNR 22.63 dB（未達 28 dB）、SSIM 0.890、LPIPS 0.194。
PSNR 偏低的原因是周邊背景（地板、椅子）只被少數影像看到而產生漂浮物，以及拍攝時電線被移動；盒子與板子渲染良好。使用者決定小規模測試接受此結果，門檻不變。

---

## 9. S12 模型清理

**目的**：S10 的模型包含整個房間與漂浮雜點（只有 49% 在盒子周圍）。S12 只留盒子周圍的區域並去除雜點，輸出最終的 `cleaned.ply`，同時確認清理沒有傷到物體本身。

### 輸入
| 項目 | 來源 |
|------|------|
| `point_cloud.ply` | S10 |
| S10 使用的 S9 run 的 `sparse_aligned/`（相機）與 `dataset/images/`（實拍） | S9，用於渲染比較 |
| 場景 `crop`（x、z ∈ [−0.40, 0.40] m，y ∈ [−0.03, 0.40] m） | `config/scenes/box_001.yaml` |
| `cleanup` 參數（box_001 覆寫 `max_scale_m: 0.05`） | `config/params.yaml` |

### 9.1 過濾流程（依序）
| 順序 | 過濾 | 規則 | box_001 剩下 |
|------|------|------|-------------|
| 0 | 輸入 | — | 2,984,946 |
| 1 | 裁切 | 只留中心在 `crop` 方框內的高斯（S9 已對齊，可直接用公尺設定範圍） | 1,491,081 |
| 2 | 不透明度 | sigmoid(opacity) < 0.005 刪除（幾乎看不見） | — |
| 3 | 尺度 | 最大軸長 exp(max scale) > 0.05 m 刪除（大片霧狀雜點） | — |
| 4 | 統計式離群點（SOR）+ 尺寸保護 | 見 9.2 | **1,273,256**（42.7%） |

### 9.2 統計式離群點濾除（SOR）與尺寸保護
**SOR**（Rusu et al. [22]，PCL `StatisticalOutlierRemoval` 的做法，自行重寫）：
- 對每顆高斯中心 $\mathbf{p}_i$，計算到最近 $k = 20$ 個鄰居的平均距離 $d_i$。
- 全體的平均 $\mu_d$ 與標準差 $\sigma_d$；$d_i > \mu_d + 2\sigma_d$ 的是離群候選（box_001：門檻約 4.3 mm）。

**尺寸保護**（本專題新增，2026-12-03 使用者同意）：
- 問題：SOR 是點雲方法，只看中心。沒有紋理的平面（白色盒面、桌面）由又大又扁、中心稀疏的高斯覆蓋，會被誤判為離群點；第 2 次執行時因此造成盒面黑斑，物體區域 PSNR 掉 2.41 dB。
- 規則：候選中 $d_i \le 3 \times \max(\mathbf{s}_i)$ 的**不刪**（`sor_protect_sigma` 3）。3σ 是高斯渲染時的可見範圍，自身 3σ 碰得到鄰居的高斯是表面的一部分。
- 結果：候選 26,462 顆，保護 22,625 顆（最大軸長中位數 7.84 mm、不透明度 0.50），刪除 3,837 顆（1.46 mm、0.07），刪掉的確實是又小又淡的雜點。

### 9.3 GPU 精確 kNN（自行撰寫，PyTorch）
SOR 需要 125 萬點各自的 20 個最近鄰。第 1 版「每批查詢點和全部點比」的 GPU 暴力法花了 38 分鐘，改寫後約 40 秒，結果仍精確：
1. **Morton 排序**（Morton [23]）：每個點的 x、y、z 各量化成 10 bit，位元交錯成 30 bit 的 Z-order 碼，依此排序，空間上相近的點在陣列中也相近。
2. **分批**：每批取排序後連續 1,024 個查詢點（`knn_chunk`），計算這批的外框（AABB）。
3. **候選集**：外框向外擴 r = 1 cm（`knn_radius_m`）內的所有點。
4. **精確距離**：`torch.cdist(compute_mode="donot_use_mm_for_euclid_dist")` 逐對計算距離（不用矩陣乘法展開，避免 float32 公尺座標下 mm 級距離的相消誤差），`torch.topk` 取最近 k+1 個（含自己）。
5. **正確性保證**：若查詢點的第 k 個鄰居距離 ≤ r，則半徑 r 內的所有點都在候選集中，結果必定精確；超出的查詢點改用 4r、16r 外擴重算，最後才和全部點比。
6. **驗證**：隨機抽 2,000 點與全體暴力法比對（box_001 最大差 0.000 µm）。
7. 備案：GPU 失敗時改用 CPU 的 KD-tree [31]（SciPy `cKDTree` [29] / scikit-learn [30]），記錄在 stats。

### 9.4 渲染比較與檢查（GPU，gsplat `rasterization` [2]，`common/core/gs_render.py`）
- 從 S10 的 15 張測試視角（相同切分）渲染清理前後的模型，設定同 gsplat 評估（黑背景、SH 3 階、顏色裁到 0–1）。
- **渲染一致性**：清理前模型的整張 PSNR 必須等於 S10 的結果（22.63 dB = 22.63 dB），確認相機與渲染設定與訓練一致。
- **不透明區域 PSNR（檢查用）**：只算清理後 alpha > 0.99 的像素，比較清理前後，下降 ≤ 0.3 dB。
  不用整張（背景被裁掉，必然大降），也不用 alpha > 0.5 的物體區域：3DGS 的平面常是多層半透明高斯，半透明像素的顏色有一部分來自被裁掉的背景，裁切後必然變暗，量不到物體有沒有受損（2026-12-03 使用者同意改用不透明區域）。
- **逐步診斷**：每一步過濾後都渲染一次，列出整張、物體區域、不透明區域的 PSNR 變化，找出哪一步造成下降。
- **裁切邊界檢查**：桌面以上（y > 0.02 m）的高斯若大量貼在裁切框的側面或頂面，代表物體可能被切掉（各面 ≤ 1%）。

### 輸出（`output/12_cleanup/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| **`cleaned.ply`** | 3DGS PLY（10.2 節，欄位同輸入） | **本文件範圍的最終輸出**：公尺、Y 朝上、原點 = 板子中心；S11 / S14 的輸入 |
| `filter_steps.csv` | csv | 每一步刪除與剩下的數量、該步之後的整張 / 物體區域 / 不透明區域 PSNR |
| `cleanup_check.jpg`、`render_compare.jpg` | jpg | 清理後俯視 / 側視圖；測試視角「實拍 \| 清理前 \| 清理後」 |
| `stats.json` | json | 各步數量、PLY 大小、PSNR、清理後範圍、kNN 資訊（裝置、各級外擴確定的點數、驗證差異） |

**box_001**（run_20261203_105257）：1,273,256 顆、cleaned.ply 300.5 MB；範圍（1–99 百分位）x −0.238–0.382、y −0.013–0.101、z −0.391–0.241 m；不透明區域 PSNR 24.13 → 25.03 dB（+0.90，清理後反而變好，因為物體前方的漂浮物被刪掉）；55 秒（kNN 40 秒）。

---

## 10. 資料格式與座標系

### 10.1 座標系的變化
| 階段 | 座標系 | 單位 | 說明 |
|------|--------|------|------|
| S3 內參 / 外參 | 相機座標（OpenCV：x 右、y 下、z 前） | 像素 / 公尺 | 外參以 cam0 為 rig 原點 |
| S8 輸出 | SfM 任意座標 | 無物理意義 | 尺度、方向、原點由初始對決定 |
| S9 之後 | 世界座標：x、z 在桌面上，**Y 朝上**，原點 = ChArUco 板中心 | **公尺** | S10、S12 都保持此座標（gsplat 不正規化） |

COLMAP 模型中的位姿是 world-to-camera：$\mathbf{X}_{cam} = R\,\mathbf{X}_{world} + \mathbf{t}$，四元數 `QW QX QY QZ`；相機中心 $= -R^{\top}\mathbf{t}$。

### 10.2 3DGS PLY 格式（`common/core/gs_ply.py`，同 Inria 原始實作與 gsplat `export_splats`）
每顆高斯 59 個 float32（236 bytes），binary little-endian：
| 欄位 | 數量 | 儲存值 | 使用時 |
|------|------|--------|--------|
| `x y z` | 3 | 位置（公尺） | 原樣 |
| `f_dc_0–2` | 3 | 0 階 SH 係數 | 顏色 = 0.5 + 0.28209 × f_dc（加上高階項） |
| `f_rest_0–44` | 45 | 1–3 階 SH 係數（15 個 × RGB，依通道排列） | 依觀看方向計算 |
| `opacity` | 1 | logit(o) | sigmoid |
| `scale_0–2` | 3 | log(σ) | exp |
| `rot_0–3` | 4 | 四元數 w x y z（未必單位長） | 正規化 |

驗算：2,984,946 × 236 bytes = 704 MB（S10）；1,273,256 × 236 bytes = 300.5 MB（S12）。

### 10.3 COLMAP 模型
| 檔案 | 內容 |
|------|------|
| `cameras.txt/.bin` | 相機 id、模型（S8 前 `FULL_OPENCV`，去畸變後 `PINHOLE`）、寬高、參數 |
| `images.txt/.bin` | 影像 id、四元數、平移、相機 id、檔名、2D 觀測與對應的 3D 點 id |
| `points3D.txt/.bin` | 3D 點 id、座標、RGB、重投影誤差、軌跡（看到它的影像與觀測） |

---

## 11. 共用框架

每個伺服器步驟都用 `common/core/step.py` 的 `Step` 框架（自行撰寫），這不是演算法，但決定了步驟之間如何銜接：
- 每次執行建立新資料夾 `output/<步驟>/<scene>/run_YYYYMMDD_HHMMSS/`，內含 `config_used.yaml`（實際使用的完整設定）、`run.log`、`stats.json`、`checks.json`、`timing.json`，不覆寫舊結果。
- `step.check()` 登記每項檢查（門檻或只警告）；`step.finish()` 依結果決定結束碼（0 通過、2 未過門檻、1 執行錯誤），**只有通過時才更新 `latest.txt`**。
- 下一步預設讀上一步的 `latest.txt`，可用 `--input-run` 指定、`--set KEY=VALUE` 臨時覆寫參數。
- 外部程式（COLMAP、gsplat）以 `step.run_cmd()` 用 list 形式呼叫（不經 shell），完整輸出寫到 `logs/<name>.log`。

---

## 12. 參考文獻

同一主題的文獻放在一起，所以編號不連續；內文的 [n] 對應下列編號。

**3DGS 與渲染**
- [1] B. Kerbl, G. Kopanas, T. Leimkühler, G. Drettakis, "3D Gaussian Splatting for Real-Time Radiance Field Rendering," *ACM Transactions on Graphics*, 42(4), 2023.
- [2] V. Ye et al., "gsplat: An Open-Source Library for Gaussian Splatting," *Journal of Machine Learning Research*, 26(34), 2025.
- [16] M. Zwicker, H. Pfister, J. van Baar, M. Gross, "EWA Volume Splatting," *IEEE Visualization*, 2001.
- [17] S. Fridovich-Keil, A. Yu, M. Tancik, Q. Chen, B. Recht, A. Kanazawa, "Plenoxels: Radiance Fields without Neural Networks," *CVPR*, 2022.（以球諧函數表示視角相關顏色，3DGS 沿用）

**Structure-from-Motion 與多視角幾何**
- [3] J. L. Schönberger, J.-M. Frahm, "Structure-from-Motion Revisited," *CVPR*, 2016.（COLMAP）
- [4] D. G. Lowe, "Distinctive Image Features from Scale-Invariant Keypoints," *International Journal of Computer Vision*, 60(2), 91–110, 2004.
- [5] C. Wu, "SiftGPU: A GPU Implementation of Scale Invariant Feature Transform (SIFT)," 2007.（COLMAP 的 GPU SIFT）
- [6] M. A. Fischler, R. C. Bolles, "Random Sample Consensus: A Paradigm for Model Fitting with Applications to Image Analysis and Automated Cartography," *Communications of the ACM*, 24(6), 381–395, 1981.
- [7] D. Nistér, "An Efficient Solution to the Five-Point Relative Pose Problem," *IEEE TPAMI*, 26(6), 756–770, 2004.
- [8] R. Hartley, A. Zisserman, *Multiple View Geometry in Computer Vision*, 2nd ed., Cambridge University Press, 2004.
- [9] B. Triggs, P. McLauchlan, R. Hartley, A. Fitzgibbon, "Bundle Adjustment — A Modern Synthesis," *Vision Algorithms: Theory and Practice*, LNCS 1883, 2000.
- [10] S. Agarwal, K. Mierle, and The Ceres Solver Team, "Ceres Solver," http://ceres-solver.org .
- [32] N. Snavely, S. M. Seitz, R. Szeliski, "Modeling the World from Internet Photo Collections," *International Journal of Computer Vision*, 80(2), 2008.
- [33] L. Pan, D. Baráth, M. Pollefeys, J. L. Schönberger, "Global Structure-from-Motion Revisited," *ECCV*, 2024.（GLOMAP，選用）

**相機標定與對齊**
- [11] Z. Zhang, "A Flexible New Technique for Camera Calibration," *IEEE TPAMI*, 22(11), 1330–1334, 2000.
- [12] S. Garrido-Jurado, R. Muñoz-Salinas, F. J. Madrid-Cuevas, M. J. Marín-Jiménez, "Automatic Generation and Detection of Highly Reliable Fiducial Markers under Occlusion," *Pattern Recognition*, 47(6), 2280–2292, 2014.
- [13] D. C. Brown, "Decentering Distortion of Lenses," *Photogrammetric Engineering*, 32(3), 444–462, 1966.
- [14] S. Umeyama, "Least-Squares Estimation of Transformation Parameters Between Two Point Patterns," *IEEE TPAMI*, 13(4), 376–380, 1991.

**影像品質與評估指標**
- [15] J. L. Pech-Pacheco, G. Cristóbal, J. Chamorro-Martínez, J. Fernández-Valdivia, "Diatom Autofocusing in Brightfield Microscopy: A Comparative Study," *ICPR*, 2000.（Laplacian 變異數）
- [19] Z. Wang, A. C. Bovik, H. R. Sheikh, E. P. Simoncelli, "Image Quality Assessment: From Error Visibility to Structural Similarity," *IEEE Transactions on Image Processing*, 13(4), 600–612, 2004.（SSIM）
- [20] R. Zhang, P. Isola, A. A. Efros, E. Shechtman, O. Wang, "The Unreasonable Effectiveness of Deep Features as a Perceptual Metric," *CVPR*, 2018.（LPIPS）
- [21] A. Krizhevsky, I. Sutskever, G. E. Hinton, "ImageNet Classification with Deep Convolutional Neural Networks," *NeurIPS*, 2012.（AlexNet，LPIPS 的特徵網路）

**點雲處理與空間索引**
- [22] R. B. Rusu, Z. C. Marton, N. Blodow, M. Dolha, M. Beetz, "Towards 3D Point Cloud Based Object Maps for Household Environments," *Robotics and Autonomous Systems*, 56(11), 927–941, 2008.（統計式離群點濾除）
- [23] G. M. Morton, "A Computer Oriented Geodetic Data Base and a New Technique in File Sequencing," IBM Technical Report, 1966.（Morton / Z-order 碼）
- [31] J. L. Bentley, "Multidimensional Binary Search Trees Used for Associative Searching," *Communications of the ACM*, 18(9), 509–517, 1975.（k-d tree，CPU 備案）

**優化與軟體**
- [18] D. P. Kingma, J. Ba, "Adam: A Method for Stochastic Optimization," *ICLR*, 2015.
- [24] A. Paszke et al., "PyTorch: An Imperative Style, High-Performance Deep Learning Library," *NeurIPS*, 2019.
- [25] G. Bradski, "The OpenCV Library," *Dr. Dobb's Journal of Software Tools*, 2000.
- [26] C. R. Harris et al., "Array Programming with NumPy," *Nature*, 585, 357–362, 2020.
- [29] P. Virtanen et al., "SciPy 1.0: Fundamental Algorithms for Scientific Computing in Python," *Nature Methods*, 17, 261–272, 2020.
- [30] F. Pedregosa et al., "Scikit-learn: Machine Learning in Python," *Journal of Machine Learning Research*, 12, 2825–2830, 2011.

**標準**
- [27] NIST, "Secure Hash Standard (SHS)," FIPS PUB 180-4, 2015.（SHA-256）
- [28] ITU-T, "Information Technology — Digital Compression and Coding of Continuous-Tone Still Images — Requirements and Guidelines," Recommendation T.81, 1992.（JPEG）

---

## 附錄 A：box_001 各步耗時與資料量

| 步驟 | run | 耗時 | 輸出資料量 | 關鍵數字 |
|------|-----|------|-----------|---------|
| S6 | run_20261203_042337 | < 1 秒 | 120 張、32.48 MB（硬連結，不佔額外空間） | 12 項檢查全過 |
| S7 | run_20261203_042856 | < 1 秒 | 120 張（硬連結） | 保留 60/60 組 |
| S8 | run_20261203_084228 | 88 秒 | 120 張去畸變影像 + 32,582 點 | 0.804 px、120/120 註冊 |
| S9 | run_20261203_085708 | 3 秒 | dataset（硬連結 + bin 模型） | s = 0.154189、相機間距誤差 0.88% |
| S10 | run_20261203_090816 | 16.5 分鐘（純訓練 15.8 分鐘） | point_cloud.ply 704 MB（2,984,946 顆） | PSNR 22.63 / SSIM 0.890 / LPIPS 0.194 |
| S12 | run_20261203_105257 | 55 秒 | cleaned.ply 300.5 MB（1,273,256 顆） | 不透明區域 PSNR +0.90 dB |

S6–S12 合計約 19 分鐘，其中 S10 訓練佔 87%。

## 附錄 B：.ply 之後的步驟（S11、S14）

不在本文件範圍，詳見各自的 README.md。
| 步驟 | 輸入 | 方法 | 輸出 |
|------|------|------|------|
| S11 評估 | `cleaned.ply`、各步 run 的 stats | 桌面以上 1 cm 的不透明高斯 → 5 mm 俯視格點 → 形態學閉運算 + 連通區域取最大團 → `cv2.minAreaRect` 求方向 → 0.5–99.5 百分位求長寬高 | `metrics.json`、`summary.md`；box_001 盒子 212.5 × 140.9 × 103.2 mm |
| S14 網頁匯出 | `cleaned.ply` | 轉成 `.splat`（每顆 32 bytes，格式同 antimatter15/splat，捨棄高階 SH），依重要度排序；網頁以 GaussianSplats3D 0.4.7 + three.js 0.160.0 顯示 | `<scene>.splat`（40.7 MB）、`web/assets/`、`site/` |
