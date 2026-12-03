# S9：尺度與座標對齊（ChArUco）

> 狀態：**通過（2026-12-03，使用者在伺服器執行）**：run_20261203_085708，88/88 角點、RMS 0.058 mm、相機間距尺度誤差 0.88%（見文末「測試紀錄」）。

## 目標
S8 的模型尺度與方向是任意的（box_001 不加 rig，沒有公尺尺度）。S9 以桌上的 ChArUco 板把模型轉到：
**公尺、Y 軸朝上（垂直桌面）、原點在板子中心**（`config/scenes/<scene>.yaml` 的 `align`）。在訓練前對齊，之後 S10–S14 都在同一個座標系。

## 依賴的前期結果
- S8：`output/08_sfm/<scene>/<latest>/undistorted/images/`、`sparse_txt/`（去畸變後的 PINHOLE 模型）
- `config/board.yaml`（板子：12×9 方格、方格 30 mm、DICT_5X5_100）、`config/params.yaml` 的 `align`、場景的 `align`
- `config/rig.yaml` 的 `baseline_measured_mm`（只用在獨立的尺度檢查）

## 檔案
| 檔案 | 用途 |
|------|------|
| `align.py` | 偵測 ChArUco、三角化角點、求相似轉換、套用到模型、產生 gsplat 用的 `dataset/` |
| `../common/core/charuco.py`（新） | 伺服器端的 ChArUco 板與偵測（同 `common/pi_calib.py` 的 `CalibBoard` 做法） |
| `../common/core/colmap_txt.py`（新增函式） | `write_model_bin`：寫 COLMAP 二進位模型（gsplat 只讀得了二進位） |

## 執行（伺服器）
```bash
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S9/align.py --scene box_001
```
預設讀 S8 的 `latest.txt`；指定 S8 的 run：`--input-run run_20261203_084228`。

## 流程
1. **偵測**：在去畸變影像上偵測 ChArUco 角點（OpenCV `CharucoDetector`，含次像素精修）。影像已去畸變，投影只需要 PINHOLE 內參。
2. **三角化**：同一個角點 id 被 ≥ `min_views`（3）張影像看到時，以 S8 的相機位姿做多視角 DLT 三角化；
   重投影誤差 > `max_corner_reproj_px`（2 px）的觀測逐一剔除後重算，剩下的觀測仍 ≥ 3 張才採用。
3. **相似轉換**：以 Umeyama 求 `X_world = s·R·X_sfm + t`，目標座標 = 板子座標（mm → m，以板子中心為原點）× `BOARD_TO_YUP`
   （板子 x → 世界 x、板子 y → 世界 z、板子背面方向 → 世界 −y）。
4. **套用**：相機位姿（`transform_pose`）與 3D 點全部轉換，寫出 `sparse_aligned/`（txt）與 `dataset/sparse/0/`（bin）。
5. **dataset/**：`images/cam0__group_00001.jpg`（硬連結到 S8 的去畸變影像），模型中的影像名稱同步改名。

## 檢查
| 檢查 | 類型 | 說明 |
|------|------|------|
| 三角化角點數 ≥ `min_corners`（8） | 門檻 | 太少代表板子入鏡次數不夠或被遮住 |
| 方格邊長誤差 < `max_square_err_pct`（1%） | 門檻 | 對齊後相鄰角點距離的中位數 vs 30 mm（檢查形狀是否一致；尺度本身來自同一塊板子） |
| 角點對齊殘差 RMS < `max_rms_mm`（1.5 mm） | 門檻 | Umeyama 後三角化角點與板子座標的差距 |
| 相機高度中位數 > `min_camera_height_m`（0 m） | 防呆門檻 | 相機一定在桌面上方；不是代表座標軸方向錯了 |
| 相機間距尺度檢查 | 只警告 | **獨立的尺度檢查**：S8 模型中同組 cam0–cam1 距離 × 對齊尺度，與實測相機間距 341 mm 比較，誤差 ≤ `baseline_check_max_err_pct`（2%）。box_001 雖然不加 rig，但兩台相機的間距仍是剛性的（S8 測得 60 組散布 0.3%） |

## 輸出（`output/09_align/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `dataset/images/`、`dataset/sparse/0/*.bin` | jpg（硬連結）、COLMAP bin | **S10 gsplat 的 `--data-dir`** |
| `sparse_aligned/` | COLMAP txt | 對齊後的模型（公尺、Y 朝上），S11 與人工檢查用 |
| `alignment.json` | json | s、R、t、4×4 矩陣、各項誤差、原點與座標定義 |
| `corners.csv` | csv | 每個三角化角點：id、看到的影像數、重投影誤差、SfM 座標、對齊後座標、板子座標、殘差 mm |
| `detections.csv` | csv | 每張影像偵測到的角點數 |
| `align_check.jpg` | jpg | 對齊後的俯視圖（x–z）與側視圖（x–y）：稀疏點、相機、板子外框（綠）、三角化角點（紅）、S12 裁切範圍（藍） |
| `detect_sample.jpg` | jpg | 角點最多的一張影像與偵測結果 |
| `stats.json` 等 | — | 框架共用 |

## 通過條件
上表「門檻」全部通過（結束碼 0，更新 `latest.txt`）。

## 程式來源
| 類別 | 內容 |
|------|------|
| 外部套件（呼叫函式，未複製外部原始碼） | OpenCV 4.11 `cv2.aruco.CharucoBoard` / `CharucoDetector` / `getPredefinedDictionary`（ChArUco 偵測，Garrido-Jurado et al. 2014）、`cv2.imdecode`、繪圖函式；NumPy；Python `struct`（二進位模型格式依 COLMAP 文件與 gsplat 依賴的 pycolmap 讀取程式） |
| 參考方法 | 相似轉換：Umeyama, TPAMI 1991；多視角 DLT 三角化：Hartley & Zisserman, Multiple View Geometry |
| 本專題既有模組 | `common/core/geometry.py`（`umeyama`、`triangulate_dlt`、`project`、`transform_pose`、`BOARD_TO_YUP`、`R_to_qvec`）、`common/core/colmap_txt.py`（`read_model`、`write_model`）、`common/core/step.py`、`common/core/io_utils.py`；`common/pi_calib.py` 的 `CalibBoard`（charuco.py 依同樣做法改寫給伺服器用） |
| 本檔自行撰寫 | 偵測流程與座標慣例換算（OpenCV 像素中心 → COLMAP +0.5）、逐一剔除的三角化、目標座標建立、各項檢查（方格邊長、殘差、相機高度、相機間距尺度）、模型轉換與改名、`write_model_bin`、檢查圖 |
| 沒有使用 GitHub 倉庫的程式碼 | — |

## GPU
S9 的運算量很小（約 120 張影像的角點偵測 + 數百個角點的三角化），全部在 CPU 上執行，預期 1 分鐘內完成；沒有需要 GPU 的部分。

## 執行後請回報
1. 終端機的檢查結果（`[OK]` / `[!!]` / `[??]`）與結束碼。
2. 尺度 s、角點數、方格邊長誤差、殘差 RMS、相機間距尺度檢查的數值。
3. 打開 `align_check.jpg`：俯視圖中板子外框（綠）是否落在稀疏點的板子上、盒子是否在藍色裁切框內；側視圖中桌面是否在 y = 0、相機在上方。

## 備註
- 模式（場景的 `align.mode`）：`charuco`（本階段）；`none`（不對齊，原樣輸出 dataset，所有檢查改為警告）；`floor`（教室地面對齊，下一階段，目前會明確報錯）。
- box_001 不加 rig，所以公尺尺度**只**來自 ChArUco；相機間距檢查是唯一的獨立交叉驗證，S11 再用盒子實際尺寸驗證。

## 測試紀錄
**box_001，2026-12-03，run_20261203_085708**（輸入 S8 run_20261203_084228，總耗時 3 秒）→ **全部通過，結束碼 0**
| 項目 | 結果 |
|------|------|
| 偵測 | 120/120 張看到板子，7976 個角點觀測，88/88 個不同角點 |
| 三角化 | 88 個角點（≥ 3 張、重投影 ≤ 2 px） |
| 相似轉換 | s = 0.154189（SfM 單位 → 公尺），旋轉 121.6° |
| 方格邊長 | 中位數 30.000 mm，誤差 0.00%（157 對）。尺度本身就是由同一塊板子求得，這項只檢查形狀一致性，接近 0 是預期的 |
| 角點對齊殘差 | RMS 0.058 mm、最大 0.113 mm；板面起伏 0.033 mm |
| 相機高度 | 中位數 0.600 m（0.281–0.926 m） |
| 相機間距尺度（獨立檢查） | 模型 344.0 mm vs 實測 341.0 mm，誤差 0.88%（≤ 2%）→ ChArUco 定出的公尺尺度與 rig 實測間距一致 |

檢查圖（Claude 以讀檔查看）：`detect_sample.jpg` 中 88 個角點都落在板子內角上；`align_check.jpg` 俯視圖板子外框與三角化角點重合、原點在板子中心，
相機繞板子約 3/4 圈（同 S8）；側視圖板子在 y = 0、相機都在上方，桌面下方另有少量散點（地面 / 桌邊雜點，S12 裁切時去除）。
盒子在俯視圖中無法從稀疏點明確分辨，S12 拿到盒子尺寸後再確認並收緊 `crop`。
