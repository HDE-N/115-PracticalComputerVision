# S8：位姿估計（Structure-from-Motion，COLMAP）

> 狀態：**通過（2026-12-03，使用者在伺服器執行）**：最新為 run_20261203_084228（含 mapper GPU 參數的版本），120/120 張註冊、平均重投影 0.804 px、3D 點 32582、1 個模型，88 秒。
> GPU：特徵擷取、配對用 GPU；**mapper 的 BA 實際用 CPU**（conda-forge 的 Ceres 沒有編入 cuDSS，COLMAP 自動改用 CPU，S8 已正確偵測）。
> 先前 run_20261203_051652（加入 mapper GPU 參數之前的版本）結果相同：0.804 px、90 秒。

## 目標
由 S7 保留的影像估計每張影像的相機位姿與稀疏點雲，再輸出去畸變的針孔（PINHOLE）影像與模型，作為 3DGS 的初始化（Kerbl et al. 2023）。
有 S3 標定結果時**固定內參**；`sfm.use_rig: true` 時再以 rig 外參固定同一組影像的相對位姿。

## 依賴的前期結果
- S7：`output/07_preprocess/<scene>/<latest>/images/cam{i}/<group>.jpg`（每個資料夾 = 一台相機，同名 = 同一組）
- `config/rig.yaml`：場景設定檔（`profile`）的內參與外參；`config/pipeline.yaml` 的 `colmap`；`config/params.yaml` 的 `sfm`

## 檔案
| 檔案 | 用途 |
|------|------|
| `sfm.py` | 呼叫 COLMAP 完成特徵、配對、外參檢查、重建、去畸變，整理統計與相機軌跡圖 |

## 執行（伺服器）
```bash
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S8/sfm.py --scene box_001
```
預設讀 S7 的 `latest.txt`；指定 S7 的 run：`--input-run run_20261203_042856`。
COLMAP 執行檔位置在 `config/pipeline.yaml` 的 `colmap.bin`（不需要先 `conda activate colmap`）。

## 流程
| 步驟 | COLMAP 指令 | 說明 |
|------|-------------|------|
| 1. 特徵擷取 | `feature_extractor` | **每台相機各跑一次**（`--image_list_path` 只列該相機的影像、`--ImageReader.single_camera 1`），同一台相機的影像共用一組內參。有標定時用 `FULL_OPENCV` + rig.yaml 的參數；沒有時用 `OPENCV` 讓 COLMAP 估計。GPU SIFT 失敗時自動改用 CPU（`colmap.use_gpu: auto`） |
| 2. Rig 設定（`use_rig: true` 時） | `rig_configurator` | 由 rig.yaml 產生 `rig_config.json`：cam0 為參考相機，其他相機的 `cam_from_rig`（四元數 w, x, y, z；平移公尺） |
| 3. 配對 | `exhaustive_matcher` 或 `matches_importer` | `colmap.matcher: auto`：物品場景 exhaustive（全部兩兩配對）；教室場景 sequential：S8 自行產生「前後 `sequential_overlap` 組 × 所有相機」的配對清單（COLMAP 的 sequential 依檔名排序，不加 rig 時 cam0/、cam1/ 會被分成兩段）；有 `vocab_tree_path` 時再加詞彙樹配對做迴路偵測 |
| 4. 外參一致性檢查 | —（OpenCV） | 見下節 |
| 5. 重建 | `mapper` | 增量式 SfM（Schönberger & Frahm 2016）。固定內參時加 `mapper_args_calibrated`（不優化焦距 / 主點 / 畸變，並關掉 `max_extra_param` 檢查，見備註）；rig 時加 `mapper_args_rig`（不優化相機間外參）。有多個模型時取註冊影像最多的 |
| 6. 去畸變 | `image_undistorter` | 輸出 PINHOLE 影像與模型到 `undistorted/`（gsplat 讀 `undistorted/images/` 與 `undistorted/sparse/`） |
| 7. 文字格式 | `model_converter` | `sparse_txt/`（去畸變後模型，S9 讀取）、`sparse_raw_txt/`（原始畸變模型） |

## 外參一致性檢查（`sfm.rig_check`）
rig.yaml 有外參時，對每一組取資料庫中 cam0 與另一台相機的幾何驗證匹配，以標定內參去畸變後求本質矩陣與相對位姿（OpenCV `findEssentialMat` / `recoverPose`），
和 rig.yaml 的 `cam_from_rig` 比較，取所有組的**中位數**：
- 旋轉差 ≤ `rig_check_max_rot_deg`（2.0°）、平移方向差 ≤ `rig_check_max_dir_deg`（3.0°）。單組的兩視估計雜訊約 1°，中位數穩定。
- `use_rig: true` 時不一致 = **門檻失敗**（rig 約束會把錯的外參強加在每一組上）；`use_rig: false` 時只警告。
- 不加 rig 時，重建完成後另外由模型的位姿計算各組相對位姿（較精確），記錄在 `stats.json` 的 `rig_check.model`。

## 輸出（`output/08_sfm/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `undistorted/images/cam{i}/<group>.jpg`、`undistorted/sparse/` | jpg、COLMAP bin | **S10 gsplat 的 `--data-dir` = `undistorted/`**；兩台相機各一個 PINHOLE 相機（尺寸略有不同） |
| `sparse_txt/` | COLMAP txt | 去畸變後的模型（cameras / images / points3D，另有 COLMAP 4 的 rigs / frames）；**S9 讀取** |
| `sparse/<k>/`、`sparse_raw_txt/` | COLMAP bin / txt | 原始（含畸變）模型；`k` 為採用的模型編號 |
| `database.db` | SQLite | COLMAP 特徵與配對資料庫 |
| `images.csv` | csv | 每張影像：相機、組、是否註冊、看到的 3D 點數 |
| `rig_check.csv` | csv | 每組 cam0 → cam{i} 的兩視相對旋轉、與 rig.yaml 的旋轉差 / 平移方向差、內點數 |
| `camera_path.jpg` | jpg | 相機軌跡俯視圖（垂直方向 = 所有相機「影像向上」方向的平均，S9 對齊前的近似）：灰點 = 稀疏點、藍 = cam0、橘 = cam1，線依組號連接，每 10 組標號；用來看是否繞完一圈、有沒有斷段 |
| `stats.json` | json | 註冊數與比例、模型數、點數、平均軌跡長度、平均重投影誤差、內參 / rig 設定、GPU、外參檢查結果、各步驟輸出位置 |
| `logs/*.log` | 文字 | 每個 COLMAP 指令的完整輸出 |

## 通過條件（`config/params.yaml` → `sfm`）
| 門檻 | 值 |
|------|----|
| 註冊成功的影像比例 | ≥ 95% |
| 平均重投影誤差（各 3D 點誤差的平均，同 COLMAP `model_analyzer`） | < 1.0 px |
| 模型數 | 1 個（`require_single_model`） |
| 外參一致性（只在 `use_rig: true` 時是門檻） | 旋轉差中位數 ≤ 2.0°、平移方向差中位數 ≤ 3.0° |

## box_001 的設定（2026-12-03 使用者決定）
開發測試發現 rig.yaml 外參與 box_001 拍攝時的實際擺放不符：cam1 相對 cam0 的旋轉，60 組獨立估計都約 1°（兩視中位數 1.29°），rig.yaml 是 11.53°。
平移方向、基線長、內參都相符，所以推測標定後 cam1 被轉動過。box_001 因此**只固定內參、不加 rig**（`config/scenes/box_001.yaml` 的 `params_override.sfm.use_rig: false`），
尺度交給 S9 的 ChArUco。S3 外參之後重新標定，確認後教室場景再開 rig。

| 開發測試（皆固定 S3 內參，S7 的 120 張） | 註冊 | 平均重投影 | 3D 點 |
|------|------|------|------|
| 不加 rig（box_001 採用） | 120/120 | 0.80 px | 32622 |
| rig.yaml 外參 + rig | 120/120 | 1.05 px | 11547 |
| 由無 rig 重建推算外參 + rig | 120/120 | 1.26 px | 46138 |

## 程式來源
| 類別 | 內容 |
|------|------|
| 外部程式（子行程呼叫，未複製原始碼） | **COLMAP 4.2.1**（github.com/colmap/colmap，conda-forge CUDA 版，BSD）：`feature_extractor`、`rig_configurator`、`exhaustive_matcher`、`matches_importer`、`vocab_tree_matcher`、`mapper`、`image_undistorter`、`model_converter`。rig 設定檔格式、資料庫欄位（`pair_id`、`keypoints`、`two_view_geometries`）與 `images.bin` 開頭的影像數依 COLMAP 文件 / 原始碼的格式定義 |
| 外部套件（呼叫函式） | OpenCV 4.11 `cv2.undistortPoints`、`cv2.findEssentialMat`、`cv2.recoverPose`（外參一致性檢查）、`cv2.circle` / `cv2.line` / `cv2.putText`（軌跡圖）；NumPy；Python `sqlite3`、`struct` |
| 參考方法 | 增量式 SfM：Schönberger & Frahm, CVPR 2016（由 COLMAP mapper 執行）；COLMAP 文件的 rig 用法（每台相機分開擷取 + `rig_configurator`） |
| 本專題既有模組 | `common/core/step.py`（Step、`run_cmd`、門檻、latest.txt）、`common/core/io_utils.py`、`common/core/colmap_txt.py`（`read_model`、`model_stats`）、`common/core/geometry.py`（`R_to_qvec`） |
| 本檔自行撰寫 | 每台相機分開擷取的流程、GPU 失敗退回 CPU、rig.yaml → `rig_config.json`、sequential 配對清單、外參一致性檢查（兩視幾何與重建模型兩種）、多模型時挑選最大模型、`images.csv` / `rig_check.csv` / `stats.json` 格式、相機軌跡圖 |
| 沒有使用 GitHub 倉庫的 Python 程式碼 | — |

## GPU 使用
| 步驟 | GPU | 說明 |
|------|-----|------|
| 特徵擷取（SIFT） | ✅ `--FeatureExtraction.use_gpu 1` | 實測可在 sm_120 執行：60 張約 1.6 秒 |
| 配對 | ✅ `--FeatureMatching.use_gpu 1` | 120 張 exhaustive 約 19 秒 |
| 外參一致性檢查 | — | OpenCV 本質矩陣，60 組 < 1 秒，不需要 GPU |
| 重建（incremental，預設） | ⚠️ 參數已開（`--Mapper.ba_use_gpu 1`），**實際用 CPU** | 2026-12-03 實測記錄：「Ceres was compiled without cuDSS support. Falling back to CPU-based sparse solvers」。conda-forge 的 Ceres 沒有 NVIDIA cuDSS，BA 只能用 CPU（box_001 約 64 秒）；增量式的影像註冊、三角化本來就是 CPU 循序邏輯。換成有 cuDSS 的 COLMAP 後不用改程式 |
| 重建（global，選用） | 參數已開（`--GlobalMapper.gp_use_gpu 1`、`--GlobalMapper.ba_ceres_use_gpu 1`） | 兩者同樣依賴 Ceres，很可能也因為沒有 cuDSS 而改用 CPU；`--set pipeline.colmap.mapper=global` 切換，尚未在 box_001 上驗證 |
| 去畸變 | — | COLMAP 的 `image_undistorter` 沒有 GPU 選項 |

`colmap.use_gpu: auto`：每個步驟各自先用 GPU，只有該步驟失敗時才改用 CPU，實際情形記在 `stats.json` 的 `gpu_used`。
COLMAP 的 BA 若遇到 Ceres 沒有編入 CUDA，不會失敗而是印出警告、自行改用 CPU；S8 會從 mapper 記錄找出與 GPU / CUDA 有關的行
（`stats.json` 的 `mapper_gpu_log`），看到「改用 CPU」之類的訊息時把 `gpu_used.mapper` 記為 false，並在終端機顯示警告。
參數名稱依使用者執行 `colmap mapper -h`、`colmap global_mapper -h` 的輸出（2026-12-03）。

### 兩種重建方式（`config/pipeline.yaml` 的 `colmap.mapper`）
| 方式 | COLMAP 指令 | 說明 |
|------|-------------|------|
| `incremental`（預設） | `mapper` | 增量式 SfM（Schönberger & Frahm 2016），box_001 開發測試 0.80 px |
| `global` | `global_mapper` | 全域式 SfM（GLOMAP，Pan et al. ECCV 2024）：旋轉平均 + 全域定位 + BA，通常比增量式快、GPU 用得較多。固定內參用 `--GlobalMapper.ba_refine_*`，rig 用 `--GlobalMapper.refine_sensor_from_rig` |

## 測試紀錄（2026-12-03，伺服器，box_001 的 S7 輸出，結果寫在 scratchpad）
這些測試是在使用者要求「程式只由使用者執行」之前由 Claude 執行的；之後的測試都由使用者執行。

| 測試 | 結果 |
|------|------|
| 預設設定（固定內參、不加 rig、exhaustive） | 結束碼 0；120/120 張、平均重投影 0.802 px、32608 點、平均軌跡長度 10.07、1 個模型；外參一致性檢查列為警告（兩視中位數 1.32° vs rig.yaml 11.53°）；總耗時 122 秒 |
| `--set params.sfm.use_rig=true --set pipeline.colmap.matcher=sequential` | 結束碼 2：外參一致性判為**門檻失敗**（差異 10.43°），平均重投影 1.157 px 也未通過；sequential 配對清單 2240 對；latest.txt 未更新 |
| `--set scene.profile=room`（沒有標定，COLMAP 自行估內參） | 結束碼 0；OPENCV 模型，0.779 px，估計焦距 2090 / 2081（標定值 2092 / 2067） |
| `--set pipeline.colmap.bin=/nonexistent/colmap` | 結束碼 1，訊息指出 colmap.bin |
| 以包裝腳本模擬 GPU SIFT 失敗 | 結束碼 0：特徵擷取改用 CPU 重跑成功（約 18 秒），120/120、0.779 px；但當時配對也跟著改用 CPU，花了約 6 分 20 秒（GPU 約 19 秒），總計 476 秒 → **已改成各步驟各自先試 GPU**，特徵擷取改用 CPU 時配對仍用 GPU |
| 軌跡圖 | 原本用相機中心的 PCA 投影是斜的，已改成以相機「向上」方向的平均當垂直軸，板子在圖上呈長方形 |

## 執行後請回報
1. 終端機的檢查結果（`[OK]` / `[!!]` / `[??]` 各行）與結束碼。
2. 註冊數、3D 點數、平均重投影誤差、總耗時（最後幾行）。
3. 打開 `camera_path.jpg`：相機是否繞盒子一圈、有沒有明顯斷開或跳動的位置。
4. 終端機的「GPU 使用：…」那一行；若出現「BA 沒有使用 GPU」的警告也請貼上。
5. （選用）全域式重建比較：`python S8/sfm.py --scene box_001 --set pipeline.colmap.mapper=global`，回報同樣的資訊與耗時。
   這次執行若通過門檻也會更新 latest.txt；之後要用哪一個 run 給 S9，再以 `--input-run` 指定。

## 第 2 版：SfM 精度實驗（HQ_PLAN.md B 階段，2026-12-12 使用者同意）
> 狀態：**已執行（2026-12-12，sweep run_20261212_075957，22.5 分鐘，使用者執行）**，結果見本節「執行紀錄」：**位姿精度已飽和，沒有設定明顯改善**。預設 `colmap.preset: default` 時 `sfm.py` 的行為與第 1 版相同（多了執行前的參數名稱檢查，6 組全部通過）。

### 新增
| 項目 | 說明 |
|------|------|
| 設定組 `colmap.preset` / `colmap.presets`（`config/pipeline.yaml`） | 每組可設 `feature_extractor`（特徵擷取的額外參數）、`feature_gpu: false`（該組的特徵擷取必須用 CPU）、`matcher`（配對的額外參數，exhaustive / matches_importer / vocab_tree 都會加）、`mapper_kind`（incremental / global，覆寫 `colmap.mapper`）、`mapper_args`（重建的額外參數） |
| 參數名稱檢查 | 執行前對本次會用到的每個 COLMAP 指令跑 `colmap <指令> -h`，確認所有 `--參數` 都存在（`-h` 輸出存在 `logs/help_<指令>.log`）；不存在就結束碼 1，並列出相近的名稱（`common/core/colmap_cli.py`，與 `S11/dense.py` 共用） |
| `../tools/sfm_sweep.py`（原 `S8/sweep.py`，2026-12-12 REFACTOR_PLAN P1 移到 `tools/`，輸出資料夾 `output/08_sweep/` 不變） | 依序對每個設定組執行 `sfm.py --no-latest --set pipeline.colmap.preset=<名稱>`，通過後再執行 `S9/align.py --no-latest --input-run <該組的 S8 run>`；比較 S8 與 S9 的指標。S8 / S9 的 `latest.txt` 都不變 |

設定組（單一因素，詳見 HQ_PLAN.md B1）：`default`、`feat16k`（特徵上限 16384）、`affine_dsp`（affine 形狀 + DSP，CPU 擷取）、`guided`（guided matching）、`global`（GLOMAP）、`hq`（前三者組合）。

### 執行
```bash
tmux new -s sfmsweep
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python tools/sfm_sweep.py --scene box_001                          # params.yaml 的 sfm_sweep.presets（6 組，約 20–30 分鐘）
python tools/sfm_sweep.py --scene box_001 --presets default,guided  # 只跑指定的組
```
（2026-12-12 以前的紀錄寫的是 `S8/sweep.py`，是同一支程式。）

### P1 維護（2026-12-12，REFACTOR_PLAN.md）
- **修正**：`colmap.extra_args.matcher` 原本沒有被套用（程式以 COLMAP 指令名稱查表，`exhaustive_matcher` 等找不到 `matcher` 這個鍵）。
  現在 `extra_args.matcher` 會加到所有配對指令（exhaustive / sequential / matches_importer / vocab_tree 等），也可用指令名稱個別指定。
  box_001 的 `extra_args.matcher` 是空的，結果不受影響。
- 相機顏色改用 `common/core/plots.py` 的 `CAM_COLORS`（與 S9 共用，顏色不變）。

### 比較指標
**主要看 S9 的 ChArUco 角點重投影誤差**（`corner_reproj_mean_px`，第 1 版 0.520 px）：ChArUco 角點是 S9 另外偵測的，和 SIFT 無關，用 SfM 位姿三角化再投影，位姿越準越小。
另列角點對齊殘差 RMS、板面起伏、相機間距尺度誤差（S9），以及註冊數、SfM 重投影誤差、3D 點數、軌跡長度、特徵點數、耗時（S8）。
不同特徵設定的 SfM 重投影誤差不能直接比較（affine 特徵的定位方式不同），只當參考。
`default` 重跑一次並和既有 latest（S8 run_20261203_084228 → S9 run_20261203_085708）比，就是同設定重跑的差異（雜訊底線）。

### 輸出（`output/08_sweep/<scene>/run_*/`）
| 路徑 | 內容 |
|------|------|
| `sfm_sweep_summary.md`、`sfm_sweep_summary.csv` | 各組 S8 / S9 指標、與基準組的差 |
| `sweep_state.json` | 各組狀態、對應的 S8 / S9 run、結束碼 |
| `logs/sfm_<名稱>.log`、`logs/align_<名稱>.log` | 各組 `sfm.py` / `align.py` 的完整輸出 |
| 各組的 S8 / S9 run | `output/08_sfm/<scene>/run_*/`、`output/09_align/<scene>/run_*/`（latest 不變） |

### 執行紀錄：sweep run_20261212_075957（box_001，S7 run_20261203_042856）
參數名稱檢查：6 組用到的 COLMAP 參數全部存在（含推測的 `--FeatureMatching.guided_matching`）。
| 設定組 | 結束碼 S8 / S9 | SfM 重投影 px | 3D 點 | 軌跡長 | 特徵 / 張 | **角點重投影 px** | Δ | 角點殘差 mm | 間距尺度誤差 % | 特徵擷取 | S8 秒 |
|------|------|------|------|------|------|------|------|------|------|------|------|
| default | 0 / 0 | 0.803 | 32,599 | 10.07 | 10,567 | **0.515** | — | 0.057 | 0.89 | GPU | 88 |
| feat16k | 0 / 0 | 0.784 | 40,671 | 9.62 | 15,756 | **0.523** | +0.008 | 0.060 | 0.86 | GPU | 120 |
| affine_dsp | 0 / 0 | 0.949 | 45,908 | 11.17 | 10,792 | **0.510** | −0.005 | 0.051 | 0.85 | CPU | 139 |
| guided | **2** / 0 | **1.191** | 105,911 | 7.00 | 10,567 | **0.541** | +0.026 | 0.063 | 0.90 | GPU | 291 |
| global | **1** / — | — | — | — | — | — | — | — | — | GPU | — |
| hq | **2** / 0 | **1.270** | 161,735 | 8.61 | 17,272 | **0.597** | +0.082 | 0.064 | 0.90 | CPU | 638 |
| latest（既有，第 1 版） | 0 / 0 | 0.804 | 32,582 | 10.08 | 10,567 | **0.520** | +0.005 | 0.058 | 0.88 | GPU | 88 |

分析：
1. **雜訊底線**：default 重跑和既有 latest 差 0.005 px（角點重投影）、0.001 mm（角點殘差）。只有一對，估計不精確。
2. **affine_dsp**：角點重投影 −0.005 px（等於雜訊）、角點殘差 −0.006 mm、3D 點 +41%、軌跡長 +11%；SfM 重投影 0.949 px 是 affine 特徵的定位方式不同（不能和其他組比），但離 S8 的 1 px 門檻很近。改善很小，特徵擷取多 50 秒（CPU）。
3. **feat16k**：點數多 25%，角點重投影沒有改善（+0.008）。
4. **guided**：3D 點多 3 倍但軌跡變短（7.0），SfM 重投影 1.19 px **未過 S8 門檻**，角點重投影變差（+0.026）：guided matching 沿極線找回的匹配有不少是錯的。**hq**（含 guided）最差（+0.082、1.27 px、10.7 分鐘）。
5. **global**：重建在最後的「重新三角化」得到 0 個點而失敗（`Cannot run bundle adjustment: no 3D points to optimize`）。旋轉平均階段有 1,791 / 6,610 對（27%）被判為相對旋轉誤差 > 10°。推測和第 1 版 incremental 遇到的 `max_extra_param` 類似（S3 的畸變參數 |k| > 1 被當成壞相機），但 `global_mapper -h` 沒有對應參數，無法從命令列關掉；可以試 `--GlobalMapper.skip_retriangulation 1`（未驗證）。
6. **結論**：ChArUco 角點重投影在 0.51–0.52 px 之間，各組的差都在雜訊附近，**box_001 的位姿精度已飽和**（剩下的 0.5 px 多半是 ChArUco 角點偵測本身的誤差，而不是位姿）。不建議為此重訓 S10（S10 整張 PSNR 的重跑雜訊 1 dB，量不到這麼小的差異）。
   對之後的場景：affine_dsp 的點數與軌跡長度改善可能在視角變化大的錄影 / 教室較有用，屆時再比較；guided matching 在這批資料上有害。

### 程式來源（第 2 版新增部分）
| 類別 | 內容 |
|------|------|
| 外部程式 | COLMAP 4.2.1：各指令的 `-h`（參數名稱比對）、`global_mapper`；選項依 COLMAP 文件 FAQ「Increase number of matches / sparse 3D points」的建議（affine shape、DSP、guided matching、max_num_features） |
| 參考方法 | DSP-SIFT：Dong & Soatto, "Domain-Size Pooling in Local Descriptors: DSP-SIFT," CVPR 2015；GLOMAP：Pan et al., ECCV 2024 |
| 本專題既有模組 | `S8/sfm.py`、`S9/align.py`（以子行程執行）、`common/core/step.py`、`common/core/io_utils.py`、`common/core/colmap_cli.py` |
| 本檔自行撰寫 | 設定組合併、參數名稱檢查流程、`sweep.py` 的排程與比較表 |

## 備註
- **`--Mapper.max_extra_param`**：COLMAP 預設把 |畸變參數| > 1 的相機視為估計失敗，該相機的影像完全不三角化（記錄只顯示「Discarding reconstruction due to bad initial pair」）。
  S3 的 k2 ≈ −1.0、k3 ≈ 1.5 是合理的標定值（5 參數模型中高階項互相抵銷），固定內參時這個檢查沒有意義，已在 `pipeline.yaml` 的 `mapper_args_calibrated` 設為 `1e9`。
- Task.md 的「比較組」（COLMAP 自行估內參、無 rig）屬於 S11 實驗 1，之後以 `--set` 切換設定重跑即可，不在本階段的通過條件內。
