# CLAUDE.md — 1159999_期末專題

本檔案給 Claude Code 使用，說明在此資料夾工作時的目標、硬體事實、規範與必須遵守的規則。
- 完整專題計畫（4 階段、S1–S15）見 [Task.md](Task.md)；環境安裝見 [PATH.md](PATH.md)；技術、論文與執行方式見 [README.md](README.md)。
- **本檔案的規則優先於 Task.md**；Task.md 描述整個學期的計畫，本檔案定義「當前階段」要做什麼。

---

## 1. 當前階段的最終目標（P0：桌上的一個盒子，場景 `box_001`）

> **建模出放置於桌上的一個盒子，並將此方法彙總成一個可重複使用的框架。**
>
> 2026-12-02 使用者決定以**盒子**（白色紙盒）取代原本的書，場景名稱 `box_001`（`config/scenes/box_001.yaml`）；
> `config/scenes/book_001.yaml` 保留作為之後其他物品場景的範本。

### 完成的定義（全部達成才算完成本階段）
1. **拍攝**：Raspberry Pi 5 + 2 台 USB 相機，以 `S5/capture_rig.py` 繞盒子拍攝，影像存在 SSD（`/mnt/ssd/3dgs_capture/box_001/<session>/`），再下載到伺服器的 `data/box_001/<session>/`。
2. **重建**：在 Linux 伺服器上，以**一行指令** `python run_pipeline.py --scene box_001 ...` 依序完成
   匯入 → 前處理 → SfM → 尺度對齊 → 3DGS 訓練 → 清理 → 評估 → 網頁匯出，每一步都有輸出與品質門檻。
3. **成果**：瀏覽器開 `web/index.html?scene=box_001` 可自由旋轉、縮放觀看盒子的 3DGS 模型。
4. **量化**：以 `config/scenes/box_001.yaml` 的門檻驗收：
   - SfM 註冊率 ≥ 95%、平均重投影誤差 < 1 px
   - ChArUco 尺度誤差 < 1%（方格邊長 30 mm）
   - 測試視角 PSNR ≥ 28 dB
   - 盒子的長、寬、高與實測值誤差 < 3%
5. **框架化**：換場景只需新增 `config/scenes/<name>.yaml`（之後的教室直接沿用同一套程式）；
   換工具只改 `config/pipeline.yaml`；所有參數與門檻在 `config/params.yaml`。
6. **文件**：README.md 寫明每支程式的執行方式與實際數據；PATH.md 可讓別人從乾淨系統重建環境。

### 本階段不做（列為下一階段，不要主動實作）
教室 / 建築拍攝（`room` / `outdoor` 場景的地面對齊）、S13 碰撞網格、Unity 匯入、壓縮比較實驗、GUI 主選單。
程式結構要**預留**這些擴充點（例如 align 的 `mode: floor` 先丟出「下一階段實作」的明確錯誤），但不實作。

---

## 2. 硬體與環境事實（已實測，寫程式時以此為準）

### 拍攝端
| 項目 | 事實 |
|------|------|
| 樹莓派 | Raspberry Pi 5 Model B Rev 1.1（2 GB），原廠散熱器 + 風扇，Raspberry Pi OS 64-bit（**Debian 13 trixie**，aarch64，有 conda base 環境），主機名稱 `immich-vv202`（只是名字，沒有跑 Immich） |
| 相機 | 與 1151125 同一批通用 USB 相機（USB ID `5843:e603`，名稱「WebCamera」，內建麥克風），共 4 台，**預設用 2 台**；USB 2.0 裝置 |
| 相機格式 | MJPG：2048×1536、1920×1080、1280×720…皆 30 fps；YUYV 最高 1280×720 @ 10 fps。**採用 MJPG，直接保存原始 JPEG bytes** |
| Rig 配置 | **左右並排**：cam1 在 cam0 右側約 341 mm（S3 標定 340.2 mm）。S3 標定時 cam1 相對 cam0 轉約 11.5°（主要是左右內轉，另有約 3.5° 滾轉）；**但 box_001 拍攝時實際只有約 1°**（S8 測試，2026-12-03，見第 10 節），標定後相機可能被轉動，使用者不確定。**rig.yaml 的外參目前不可信，重新標定 S3 外參之前不要開 rig 約束**。Task.md S2-1 的「上下排列」是原本的規劃，**以本列為準** |
| 相機接法 | cam0（左）= `/dev/v4l/by-path/platform-xhci-hcd.0-usb-0:2:1.0-video-index0`（Bus 001）；cam1（右）= `/dev/v4l/by-path/platform-xhci-hcd.1-usb-0:2:1.0-video-index0`（Bus 003）。**一律用 by-path 開相機**，`/dev/videoN` 會互換 |
| V4L2 控制項 | `focus_automatic_continuous` / `focus_absolute`（0–1023，**僅能軟體對焦**）；`auto_exposure`（預設 0 = 自動，1 = 手動）/ `exposure_time_absolute`（**回報範圍異常 min=65522 max=256**，**實測（2026-11-28）：min > max，驅動把任何寫入值夾到 256，手動曝光固定在 256，亮度改用 `gain` 調整**；**2026-11-29 再測：寫入 1–200 讀回 65522、其他值讀回 256，但畫面亮度完全不變（手動 / 自動曝光皆同），曝光控制項實際上無作用；gain 0 是最暗，室內一般照明下仍有約 10–12% 像素過曝，`brightness` 1–10 只是數位調整、無法救回過曝**）；`white_balance_automatic` / `white_balance_temperature`（**只有 1–5 五段**）；`gain` 0–255；`power_line_frequency` 預設 50 Hz → **台灣要設 2（60 Hz）**；`sharpness` 維持 0 |
| SSD | SanDisk Extreme Portable 2 TB（USB 3.2 Gen 2，`uas`，Bus 002 5000M），已格式化為 **ext4**，以 UUID 掛載在 **`/mnt/ssd`**；影像根目錄 `/mnt/ssd/3dgs_capture/` |
| 供電 | Aukey PB-Y37（20,000 mAh / 74 Wh，5V 最高 3A），**不使用 UPS HAT**。`/boot/firmware/config.txt` 已加 `usb_max_current_enable=1`（2026-11-28 確認生效，`get_throttled=0x0`） |
| 操作方式 | 筆電在旁邊，以 SSH + 瀏覽器（`http://<Pi IP>:8000`）操作；不使用 VNC |

### 運算端
| 機器 | 規格 | 角色 |
|------|------|------|
| Linux 伺服器 | AMD Ryzen 9 9950X、RAM 64 GB、**NVIDIA RTX PRO 5000 Blackwell 48 GB**（compute capability 12.0 / `sm_120`）、驅動 595.99；**乾淨的 Ubuntu 26.04，只裝了 GPU 驅動，使用者沒有 sudo 權限**；家目錄分割區 916 GB（2026-12-03 `df -h ~` 可用約 **829 GB**）；主機名稱 `immichaipc`；本倉庫位於 `~/115-PracticalComputerVision` | 主運算：COLMAP、3DGS 訓練、評估、匯出；**2026-12-03 起 Claude Code 直接在此執行** |
| Windows 桌機 | i7-13700、RAM 64 GB、RTX 4060 Ti 16 GB、硬碟約 1 TB（原本的開發機） | 網頁檢視、SuperSplat、資料備份 |

注意：
- **伺服器沒有 sudo**：不可使用 `apt`、不可寫入系統目錄、不可掛載 SSD。所有工具裝在家目錄的 conda 環境：
  `gs3d`（Python 3.12、conda 的 GCC 13 + CUDA Toolkit 12.8、PyTorch cu128、gsplat）與 `colmap`（conda-forge CUDA 版，`~/miniconda3/envs/colmap/bin/colmap`；伺服器使用既有的 Miniconda，一律以 conda-forge 頻道安裝）。OpenCV 用 headless 版（沒有 libGL）。拍攝資料以 rsync / scp 從 Pi 傳到專題的 `data/<scene>/<session>/`（或 `~/capture_in/<scene>/`），S6 以 `--source` 指定。
  給使用者的指令一律不能含 `sudo`；需要 root 的事改提替代方案或請使用者洽管理者。
- conda-forge 的 COLMAP 4.2.1 **GPU SIFT 在 `sm_120` 上可用**（2026-12-03 實測：60 張 2048×1536 約 1.6 秒、每張約 1 萬個特徵點；GPU 配對 120 張 exhaustive 約 19 秒）；S8 仍保留失敗時退回 CPU（`colmap.use_gpu: auto`）。
- **COLMAP BA 不能用 GPU（2026-12-03 實測）**：`--Mapper.ba_use_gpu 1` 時記錄出現「Ceres was compiled without cuDSS support. Falling back to CPU-based sparse solvers」——
  conda-forge COLMAP 4.2.1 附帶的 Ceres 沒有編入 NVIDIA cuDSS，BA 只能在 CPU 上跑（box_001 的 mapper 約 64 秒）。S8 仍保留 GPU 參數並從記錄判斷（`gpu_used.mapper`），
  之後換成有 cuDSS 的 Ceres / COLMAP 時不用改程式。特徵擷取與配對的 GPU 正常。
- **COLMAP `--Mapper.max_extra_param`（預設 1）**：|畸變參數| > 1 的相機被當成估計失敗，該相機的影像完全不三角化（記錄只顯示「bad initial pair」）。S3 標定值 k2 ≈ −1.0、k3 ≈ 1.5，固定內參時必須關掉這個檢查（`pipeline.yaml` 的 `mapper_args_calibrated` 已加 `1e9`）。
- 伺服器硬碟已擴增（2026-12-03 可用約 829 GB），空間不再是限制；仍保留「中間 checkpoint 只留最後一個」的設定（`trainer.keep_last_ckpt_only`），原始資料以 SSD 為主、Windows 備份。
- Blackwell 必須用 CUDA 12.8 以上編譯（gsplat、COLMAP 都要），PyTorch 用 cu128 或更新版本。
- **Claude Code 目前在伺服器上執行**（2026-12-03 起），但**所有程式只能由使用者執行**（2026-12-03 使用者要求）：Claude 不執行任何指令（含測試、COLMAP、Python，連唯讀的 shell 指令也不用），
  只用編輯工具讀寫檔案，再告訴使用者要執行的指令與要貼回的輸出。參數名稱等需要確認的事，請使用者執行 `colmap <指令> -h` 等指令並貼回。
  gs3d 目前裝的是 `opencv-python` 4.11（已含 `cv2.aruco`），B6 尚未換成 contrib-headless 版。
- **盡可能使用 GPU**（2026-12-03 使用者要求）：COLMAP 特徵擷取與配對、之後的訓練與評估，凡是支援 GPU 的都用 GPU；只有該步驟在 GPU 上失敗時才改用 CPU，並記錄在該 run 的 stats.json。

---

## 3. 系統架構與步驟（本階段範圍）

### 分階段實作（資料夾 = 階段）
程式依步驟放在各自的資料夾 `S1/`、`S2/`、`S3/`、`S5/`、`S6/` …（S4 是拍攝規劃，沒有程式）。**一次只完成一個階段**：
寫好程式 → 用合成資料測試能測的部分 → 更新該階段的 `README.md`（目標、執行、通過條件、要貼回的資訊）→ **請使用者在實機上驗證** →
使用者回報通過後，才開始下一個階段。不要一次寫完多個階段。

```
1159999_期末專題/
├── CLAUDE.md / Task.md / PATH.md / README.md / requirements*.txt / .gitignore
├── config/            pi.yaml、pipeline.yaml、params.yaml、rig.yaml、board.yaml、scenes/<scene>.yaml
├── common/
│   ├── pi_common.py   Pi 共用（只依賴 numpy / opencv / PyYAML）
│   └── core/          伺服器共用框架：io_utils、step、geometry、colmap_txt、charuco、gs_ply、gs_render
├── S1/ … S14/         各階段程式 + README.md（驗證清單）
├── run_pipeline.py    依序執行 S6–S14
├── web/               網頁檢視器（S14）
├── data/              （不上傳）<scene>/<session>/ = 從 Pi 下載的 session；raw/<scene>/<session>/ = S6 匯入後（硬連結）
└── output/            各步驟 run 資料夾（大型檔不上傳）
```
每個階段腳本開頭以 `sys.path.insert(0, <專題資料夾>)` 後 `from common.xxx import ...`。

```
Pi：S1 檢查 → S2 供電燒機 → S3 標定照片 + Pi 端標定計算（寫入 config/rig.yaml）/ S5 場景拍攝
          │ rsync / scp 傳到伺服器 data/<scene>/<session>/（或 ~/capture_in/<scene>/；伺服器沒有 sudo，不能掛載 SSD）
伺服器：S6 匯入 → S7 前處理 → S8 SfM → S9 對齊 → S10 訓練 → S12 清理 → S11 評估 → S14 網頁匯出
```

| 步驟 | 程式 | 輸入 → 輸出 | 狀態 |
|------|------|------------|------|
| S1 | `S1/check_cameras.py`、`S1/set_controls.py`、`S1/check_env.py`、`S1/cam_web.py`（Flask 預覽 / 拍照工具） | Pi：相機格式、fps、控制項讀回、掃描對焦 / 曝光；伺服器：環境檢查 | **Pi 端通過（2026-11-29）**；伺服器 `check_env.py` 未執行 |
| S2 | `S2/check_power.py` | 燒機測試（電壓旗標、溫度、斷線） | 已寫，未實測 |
| S3 | `S5/capture_rig.py --mode calib` + `common/pi_calib.py`（說明在 `S3/README.md`） | Pi 拍 ChArUco → **Pi 上立即計算**內參 / rig 外參、顯示每組誤差、排除與補拍 → `config/rig.yaml` | **通過（2026-12-02）**，已寫入 `config/rig.yaml` profiles.object |
| S5 | `S5/capture_rig.py --scene box_001` | `group_xxxxx/cam{0,1}.jpg` + `group.json` | **首次實拍完成（2026-12-02，box_001，60 組）**，S5 門檻全過 |
| S6 | `S6/ingest.py` | 下載的 session（`data/<scene>/<session>` 或 `~/capture_in/<scene>/<session>`）→ `data/raw/<scene>/<session>/`（硬連結）、`manifest.csv`、`groups.csv`、縮圖總覽 | **通過（2026-12-03）**：run_20261203_042337，60 組 / 120 張全部完整，12 項檢查全過 |
| S7 | `S7/preprocess.py` | 模糊 / 重複 / 曝光檢查 → `images/cam{i}/`、`frames.csv` | **通過（2026-12-03）**：run_20261203_042856，保留 60/60 組 |
| S8 | `S8/sfm.py` | COLMAP（固定內參，可選 rig）→ `undistorted/`、`sparse_txt/` | **通過（2026-12-03）**：run_20261203_084228（mapper GPU 版本），120/120、0.804 px、1 個模型；BA 因 Ceres 沒有 cuDSS 而用 CPU |
| S9 | `S9/align.py` | ChArUco 三角化 + Umeyama → 公尺、Y 朝上；產生 gsplat 用的 `dataset/` | **通過（2026-12-03）**：run_20261203_085708，88/88 角點、RMS 0.058 mm、相機間距尺度誤差 0.88% |
| S10 | `S10/train.py` | gsplat `simple_trainer.py` → `point_cloud.ply`、val 指標 | **使用者接受（2026-12-03）**：run_20261203_090816，PSNR 22.63 dB < 28（背景漂浮物、電線移動），其餘通過；門檻不變 |
| S12 | `S12/cleanup.py` | 裁切、不透明度 / 尺度過濾、統計式離群點濾除（GPU kNN）→ `cleaned.ply`；GPU 渲染清理前後比較 | **第 2 次通過門檻（run_20261203_103107，49 秒）**；物體區域 PSNR −2.27 dB 警告，逐步診斷確認**全部來自 SOR**；第 3 次（run_20261203_103612，latest）加 SOR 尺寸保護後盒面黑斑消失、SOR 只 −0.06 dB；剩下的 −3.54 dB 來自裁切切掉 y = −1~−2 cm 的桌面（半透明桌面在黑背景上變暗）；使用者決定 crop 底面降到 −0.03 m。第 4 次（run_20261203_104703，latest）物體區域 −4.54 dB、不透明區域 +0.90 dB；使用者同意檢查改用不透明區域 PSNR（門檻不變）。**通過（第 5 次 run_20261203_105257，latest）**：1,273,256 顆、300.5 MB、.splat 40.7 MB，檢查全部 OK（不透明區域 24.13 → 25.03 dB），55 秒 |
| S11 | `S11/evaluate.py` | 沿 S12 → S6 的 input_run 彙整指標；盒子尺寸（高度 > 1 cm 的不透明高斯 → 俯視格點連通區域取最大團 → minAreaRect + 百分位）vs 實測 → `metrics.json`、`summary.md`、`measure_check.jpg` | **通過（2026-12-03，run_20261203_110205）**：盒子 212.5 × 140.9 × 103.2 mm；沒有實測值，尺寸門檻跳過（警告） |
| S14 | `S14/export.py` + `web/index.html` | `cleaned.ply` → `.splat`（排序、讀回驗證、GPU 渲染比較）→ `web/assets/<scene>.splat` + `.json`；網頁檢視器（GaussianSplats3D 0.4.7 + three.js 0.160.0，jsDelivr CDN） | **通過（2026-12-03，run_20261203_111127）**：.splat 40.74 MB，網頁使用者確認可用；第 2 版加 `site/` 靜態網站輸出，等待執行 |
| — | `run_pipeline.py` | 依序執行 S6–S14，門檻未過即停止 | 待實作 |
| — | `common/core/`（io_utils、step、geometry、colmap_txt、charuco、gs_ply、gs_render） | 共用框架 | 已寫（`charuco.py`、`colmap_txt.write_model_bin` 為 S9 新增；`gs_ply.py`、`step.run_cmd` 的 `on_line` / `env` 為 S10 新增；`gs_render.py` 為 S12 新增） |

### 已決定的設計（不要任意更改，要改先問使用者）
- **相機控制用 `v4l2-ctl` 子行程**設定與讀回（OpenCV 屬性對這台相機不可靠）；開始串流**之後**再套用控制項。
- **MJPEG 原始資料**：OpenCV `CAP_PROP_CONVERT_RGB = 0` 取得 JPEG bytes 直接寫檔，不重新壓縮；不支援時才以品質 95 重新編碼並標記 `raw_mjpeg: false`。
- **同步**：觸發後每台各收 3 張，挑時間差最小的組合；超過 `max_skew_ms`（20 ms）標記待重拍。拍攝方式為「停下 → 觸發 → 再走」。
- **尺度與座標（物品場景）**：ChArUco 板平放在**物品旁**（不能被物品蓋住），S9 在去畸變影像上偵測角點、用 SfM 位姿三角化，再以 Umeyama 求相似轉換到板子座標：
  公尺、**Y 軸朝上**（板子座標 → 世界：`BOARD_TO_YUP = [[1,0,0],[0,0,-1],[0,1,0]]`）、原點在板子中心。**在訓練前對齊**，之後所有步驟都在同一座標系。
- **對焦設定檔**：`object`（物品，約 0.5–1 m）/ `room` / `outdoor`；每個設定檔各標定一次內參。拍攝時每組讀回對焦值比對。
  **每台相機有自己的對焦值**（2026-11-29 使用者決定）：`pi.yaml` 的 `profiles.<p>.cameras.<id>.focus_absolute` 優先於共用的 `profiles.<p>.focus_absolute`，由 `pi_common.wanted_controls(cfg, profile, cam_id)` 合併；`apply_controls` 呼叫時一律傳 `cam_id`。
  **對焦用軟體對比度掃描**（`pi_common.software_autofocus`，cam_web「自動對焦並鎖定」），不用相機內建 AF：內建 AF 觸發不穩定、且不回報鏡頭實際位置（讀回值是最後寫入的值）。
- **SfM**：每台相機各自 `feature_extractor`（`--image_list_path` + `--ImageReader.single_camera 1` + 該相機內參），
  `params.sfm.use_rig: true` 時再 `rig_configurator`（場景可覆寫；**box_001 為 false**，見第 10 節）。沒有標定結果時讓 COLMAP 自行估內參（`OPENCV`）。
  固定內參時 mapper 要加 `--Mapper.max_extra_param 1e9`（第 2 節）。rig.yaml 有外參時一律做**外參一致性檢查**（同組兩視幾何 vs rig.yaml，
  `use_rig: true` 時不符 = 門檻失敗）。物品場景用 `exhaustive_matcher`；教室場景以自行產生的「前後 N 組 × 所有相機」配對清單 + `matches_importer`。
  去畸變後轉成 TXT 給後續步驟。
- **訓練資料夾**：S9 輸出 `dataset/images/`（檔名攤平為 `cam0__group_00001.jpg`，硬連結）+ `dataset/sparse/0/*.bin`，直接給 gsplat。
  **必須是二進位格式**（2026-12-03 改）：gsplat 依賴的 pycolmap（`SceneManager`）讀 TXT 的程式是 Python 2 寫法（`np.array(map(...))`）且遇空行即停，Python 3 下讀不出來；
  二進位格式已確認可讀（COLMAP 4 的 images.bin 也相容）。人看與 S11 用的同一個模型另存 TXT（`sparse_aligned/`）。
- **gsplat 會重新正規化座標**：`simple_trainer.py` 的 `normalize_world_space` 預設 True，存出的高斯不在 S9 的公尺座標；S10 的指令樣板已加 `--no-normalize-world-space`，
  並以 gsplat 存的 `cfg.yml` 確認（門檻）。關掉後 `scene_scale` = 相機到相機中心的最大距離（公尺），學習率與增密門檻跟著縮放。
- **gsplat 指令以 `config/pipeline.yaml` 的樣板組成**（版本差異只改設定檔）；若沒產生 `.ply`，從最後的 checkpoint（`splats`：means、scales、quats、opacities、sh0、shN）轉出。
  gsplat v1.5.3 輸出：`ply/point_cloud_<max_steps-1>.ply`、`stats/val_step<N>.json`（psnr、ssim、lpips、num_GS）、`stats/train_step<N>_rank0.json`（mem、ellipse_time = 訓練秒數）、
  `renders/val_step<N>_<i>.png`（實拍 | 渲染）。`data_factor > 1` 時 gsplat 要求 `images_<f>/` 已存在，S10 自行產生 PNG。軌跡影片預設關閉（需要 ffmpeg）。
- **3DGS PLY 格式**（`common/core/gs_ply.py`）：float32，欄位 x y z、f_dc_0–2、f_rest_0–44（依通道排列）、opacity（logit）、scale_0–2（log）、rot_0–3（wxyz），同 Inria 與 gsplat `export_splats`。
- **GPU kNN（S12 SOR）**：
  - 不要用「每批和全部點比」的暴力法，125 萬點時花了 38 分鐘。
  - 做法：點依 Morton 碼排序 → 每批候選只取外框外擴 `knn_radius_m` 內的點 → 第 k 鄰居超出外擴距離的才放大範圍重算。這樣結果精確，並以抽樣暴力法驗證。
  - 距離一律用 `torch.cdist(compute_mode="donot_use_mm_for_euclid_dist")`：mm 展開在 float32、公尺座標下，對 mm 級距離有相消誤差。
- **SOR 要有尺寸保護**（2026-12-03 使用者同意）：
  - SOR 只看高斯中心。沒有紋理的平面（白色盒面、桌面）由又大又扁、中心稀疏的高斯覆蓋，不保護會被誤刪，box_001 物體區域 PSNR 因此掉 2.41 dB。
  - 規則：鄰居平均距離 ≤ `sor_protect_sigma` × 自身最大軸長的不刪。
- **清理前後比較用「不透明區域」PSNR**（清理後 alpha > 0.99；2026-12-03 使用者同意）：
  - 3DGS 的平面（桌面、板子）常是多層半透明高斯，顏色有一部分來自下方或背景。
  - 用 alpha > 0.5 的區域比較時，裁掉背景必然掉分，而且保留越多下降越多，量不到物體有沒有受損。
- **網頁格式**：`.splat`，以 GaussianSplats3D 顯示，用 `python -m http.server` 開啟。
  - 每顆 32 bytes：位置 f32×3、尺度 f32×3（exp）、RGBA u8×4、四元數 u8×4（wxyz × 128 + 128）。
  - 欄位同 antimatter15/splat convert.py；高階 SH 捨棄。
  - 用 `sharedMemoryForWorkers: false` + `gpuAcceleratedSort: false`，因為 http.server 不送 COOP/COEP 標頭。
  - 版本固定：GaussianSplats3D 0.4.7、three.js 0.160.0（jsDelivr import map）。
  - 遠端看網頁用 `ssh -L 8080:localhost:8080`。

---

## 4. 相機標定（參考 1151125）

- 前置作業 [../1151125_3D稀疏點雲](../1151125_3D稀疏點雲/)（README、Task.md、CLAUDE.md）已完成 ChArUco 多相機標定的完整程式：
  `calib_intrinsic.py`（calibrateCamera、逐張剔除）、`calib_extrinsic.py`（solvePnP 初值 + 最大生成樹 + Bundle Adjustment）。
- **沿用程式、不沿用結果**：1151125 是在 Windows / DSHOW 下拍的，對焦與控制項數值和 Pi（V4L2）不同，內參不能直接用。
- 標定板：`config/board.yaml`——**`DICT_5X5_100`、12×9 方格（內角點 11×8 = 88、marker 54 個）、方格 30 mm、ArUco 22.5 mm、板子 360×270 mm**（2026-12-02 依使用者實際板子更新並以實機偵測確認：marker id 2–52、cam0 偵測 84/88 角點；原本自 1151125 複製的 7×5 / 5X5_1000 設定偵測不到此板）。
  方格數 / 字典若與實物不符，用 1151125 的 `detect_board.py` 偵測後更新。
- 流程（**2026-12-02 使用者決定：在 Pi 上拍完立即標定**，看到誤差可即時重拍；原規劃的伺服器端 `S3/calib.py` 不再實作）：
  1. Pi：`python S5/capture_rig.py --mode calib --profile object`，2 台同時拍 20–30 組 ChArUco（涵蓋畫面四角、不同距離與傾斜；兩台重疊區也要有），畫面會顯示每台的角點數。
  2. 同一個網頁按「執行標定」：`common/pi_calib.py` 在 Pi 上計算（Pi 是 OpenCV 5.x、無 scipy，1151125 程式無法直接執行，因此以 OpenCV 內建函式重寫同一流程）：
     ChArUco 偵測（快取於 `<session>/calib/detections_cache.json`）→ 各相機 `calibrateCameraExtended` + 逐張剔除（同 1151125 calib_intrinsic）→
     `stereoCalibrateExtended`（`CALIB_FIX_INTRINSIC`，2 台時等同 1151125 BA）+ 逐組剔除 → 門檻判定、每組「建議重拍」。
     結果存 `<session>/calib/run_<時間>/`（summary.json、per_group_errors.csv、coverage_cam{i}.png），通過才更新 `calib/latest.txt`。
  3. 壞組按「排除」只記錄在 `<session>/calib/exclude.json`（原始影像不刪），以 `--session` 接續同一個 session 補拍後重算。
  4. 通過後按「寫入 config/rig.yaml」（兩次確認）→ `profiles.<profile>`：每台 COLMAP `FULL_OPENCV` 參數、`cam_from_rig` 的 R / t（**公尺**）、
     解析度、對焦值、RMS、基線與實測值、來源 session / run。未通過不允許寫入。rig.yaml 以 git / scp 帶到伺服器。
  - 門檻在 `config/params.yaml` 的 `calib`（沿用 1151125 數值）；游標卡尺實測間距在 `config/pi.yaml` 的 `rig_measured_baseline_mm`（網頁也可輸入）。
  - 合成資料測試：fx / fy 誤差 < 0.5%、基線誤差 0.13%、配錯的組第 1 輪即被剔除。
- **不要修改 1151125 的任何檔案**；只能讀取與以子行程呼叫。1151125 的 `common` 套件與本專題 `common/core` 名稱不同，不要互相 import（需要時以 `importlib` 依檔案路徑載入，例如 `common/board.py`）。
- 門檻沿用 1151125：內參 RMS < 0.5 px、BA 後外參 < 1 px；另加相機間距（游標卡尺實測）誤差 < 2%。

---

## 5. 參考論文與開源程式

### 使用外部程式碼的規則
1. **只從受信任的作者與官方來源取得**：論文作者或其實驗室的官方 GitHub、知名組織（下表）。不使用來路不明的 fork、二次打包或個人重新上傳的版本。
2. **以 `git clone` 到程式外部資料夾（例：`~/gsplat`）並固定版本**（release tag 或 commit hash），把版本記錄在 README 與該 run 的 `config_used.yaml`。不要把外部原始碼複製進本倉庫。
3. **先確認授權**：例如 Inria 原始 3DGS 為非商業研究授權，只能用於本課程研究；gsplat（Apache-2.0）、COLMAP（BSD）可自由使用。授權寫進 README。
4. 新增外部依賴前先在 README「技術與論文」表加一列（用途、來源、版本、授權），並說明為何不用既有工具。
5. 執行外部安裝腳本前先閱讀內容；不要以 `curl ... | sh` 執行未檢視的腳本（Miniforge、NVIDIA 官方等例外，但仍要確認網址是官方網域）。

### 受信任來源（可直接使用）
| 用途 | 來源 | 論文 |
|------|------|------|
| SfM / 去畸變 | `github.com/colmap/colmap`（含 GLOMAP 全域式 SfM） | Schönberger & Frahm, CVPR 2016；Pan et al., ECCV 2024 |
| 3DGS 訓練 | `github.com/nerfstudio-project/gsplat`（**主要**）、`github.com/graphdeco-inria/gaussian-splatting`（原始實作，對照用） | Kerbl et al., ACM TOG 2023；Ye et al., JMLR 2025 |
| 大場景（下一階段） | `github.com/graphdeco-inria/hierarchical-3d-gaussians` | Kerbl et al., ACM TOG 2024 |
| 表面 / 網格（下一階段） | `github.com/hbb1/2d-gaussian-splatting`、`github.com/zju3dv/PGSR` | Huang et al., SIGGRAPH 2024；Chen et al., IEEE TVCG 2024 |
| 壓縮（比較用） | `github.com/YihangChen-ee/HAC-plus` | Chen et al., IEEE TPAMI 2025 |
| 網頁檢視 | `github.com/mkkellogg/GaussianSplats3D`、`github.com/playcanvas/supersplat` | — |
| Unity（下一階段） | `github.com/aras-p/UnityGaussianSplatting` | — |
| 標定 | OpenCV（`cv2.aruco`）、1151125 | Zhang, TPAMI 2000；Garrido-Jurado et al., Pattern Recognition 2014 |

完整論文清單（含期刊分區）見 Task.md「參考資料」與 README「技術與論文」。實作某步驟前，先看對應論文 / 官方程式的做法（例如 3DGS 的訓練設定、COLMAP 的 rig 用法），在 README 記錄「參考了誰的做法、改了什麼、為什麼」。

---

## 6. 資料保存規則（沿用 1151125，並有兩個例外）

1. **原始資料只增不刪**：Pi 拍的每張影像都保存（含模糊、待重拍的組）；剔除只記錄在 `frames.csv`，不刪檔。`data/` 不上傳 GitHub。
2. **每次執行一個新資料夾**：`output/<步驟>/<scene 或 profile>/run_YYYYMMDD_HHMMSS/`，內含 `config_used.yaml`、`run.log`、`stats.json`、`checks.json`、`timing.json`，不覆寫舊結果。
3. **`latest.txt`**：通過 `config/params.yaml` 門檻才更新；下一步預設讀 latest，可用 `--input-run` 指定；確定要採用未過門檻的結果時用 `--force-latest`。
4. **例外 1（影像格式）**：相機輸出本身是 MJPEG，原樣保存的 `.jpg` 就是原始資料（不同於 1151125「一律 PNG」）。標定時轉成 PNG 給 1151125 程式讀取。
   這批相機的原始檔在 EOI（FFD9）之後有 0 填充（UVC 緩衝 4 KB 對齊，2026-12-03 確認），屬正常，**不可裁掉**（會改變 SHA-256）。
   S6 以硬連結把下載的 session 放進 `data/raw/`：兩邊是同一份檔案，不可直接編輯其中的影像。
5. **例外 2（checkpoint）**：伺服器空間有限，訓練中間 checkpoint 只留最後一個；`config_used.yaml`、log、最終 `.ply`、評估結果一律保留。
6. 格式：矩陣 / 設定用 yaml，大量點資料用 npz，統計用 json / csv，點雲與高斯用 ply；**S9 之後長度單位一律公尺**，標定沿用 mm（檔案中註明單位）。
7. GitHub 只上傳程式、設定、文件與小型結果（yaml / json / csv / log / md）；`.ply`、`.splat`、影像、COLMAP 資料庫、checkpoint 都不上傳（需新增本資料夾的 `.gitignore`）。

---

## 7. 實作規範

- Python 3.10+（伺服器 conda 環境 `gs3d`，Python 3.12；Pi 用 conda 環境 `rig`）。各階段腳本放 `S<n>/`，伺服器共用模組放 `common/core/`，Pi 共用模組為 `common/pi_common.py`。
  **Pi 執行的腳本（S1 的 set_controls / check_cameras / cam_web、S2、S5）只能 import `common.pi_common` 與 `common.pi_calib`**（只依賴 numpy、opencv、PyYAML 與系統指令），不可 import `common.core`。例外：`S1/cam_web.py` 另需 Flask。
- 每個伺服器步驟使用 `core.step.Step`：共用參數 `--scene`、`--root`、`--input-run`、`--force-latest`、`--set KEY=VALUE`；
  `step.stage()` 計時、`step.run_cmd()` 執行外部指令並寫 `logs/<name>.log`、`step.check()` 登記門檻、`step.finish()` 決定是否更新 latest。
  結束碼：0 通過、2 未過門檻、1 執行錯誤（`run_pipeline.py` 依此決定是否繼續）。
- **門檻、路徑、工具指令都寫在 `config/`，不寫死在程式**。場景差異放 `config/scenes/<scene>.yaml` 的 `params_override`。
- 路徑用 `pathlib`、相對於專題資料夾；不寫死 `C:\Users\...` 或 `/home/...`。中文路徑讀寫影像用 `core.io_utils.imread/imwrite`。
- 外部指令以 list 傳給 subprocess（不用 shell=True）。
- 程式註解、log、輸出訊息使用**繁體中文**；每支腳本開頭 docstring 寫用途、輸入、輸出、範例指令。
- **程式來源標註（2026-12-03 使用者要求）**：每支新寫的腳本，docstring 都要有「程式來源」段，分三類列出：
  ① **外部套件 / GitHub 倉庫**：名稱、用到的函式或腳本、版本或 commit（例：OpenCV `cv2.imdecode`、COLMAP `feature_extractor`、gsplat `examples/simple_trainer.py` @ v1.5.3）；
  ② **本專題既有模組**：先前階段寫的 `common/core/...`、`common/pi_common.py` 等；
  ③ **本檔自行撰寫**：Claude 撰寫的邏輯。
  程式中呼叫外部套件、或改寫自論文 / 官方程式的段落，加行內註解 `# [引用] <來源>：<說明>`；**沒有標記的程式碼都是自行撰寫**。各階段 README 也要附「程式來源」表。
- **測試由使用者執行**（2026-12-03 起，見第 2 節）：Claude 不自行執行程式。需要合成資料測試時，把測試腳本寫好並告訴使用者執行指令與預期結果；
  測試腳本不放進本資料夾的正式程式中（需要保留時放在階段資料夾的 `tests/`，並在 README 註明）。

---

## 8. 品質門檻（實際值在 `config/params.yaml` 與場景檔）

| 步驟 | 門檻（box_001） |
|------|-----------------|
| S1 | 2 台同時串流 10 分鐘：fps ≥ 24、無效影格 0、重連 0、電壓不足 0 |
| S2 | 燒機 30 分鐘：電壓不足 0、斷線 0、溫度 < 75°C |
| S3 | 內參 RMS < 0.5 px；外參 < 1 px；基線誤差 < 2% |
| S5 | 時間差 ≤ 20 ms 的組 ≥ 95%；掉幀 0；電壓不足 0 |
| S7 | 保留比例 ≥ 80% |
| S8 | 註冊率 ≥ 95%；平均重投影誤差 < 1 px；只有 1 個模型 |
| S9 | ChArUco 方格邊長誤差 < 1%；角點對齊 RMS < 1.5 mm |
| S10 | 測試視角 PSNR ≥ 28 dB、SSIM ≥ 0.85、LPIPS ≤ 0.25；訓練 ≤ 20 分鐘；座標未正規化 |
| S12 | 清理後高斯數 > 0（門檻）；不透明區域 PSNR 下降 ≤ 0.3 dB 等（只警告） |
| S11 | 盒子的尺寸誤差 < 3% |
| S14 | `.splat` < 100 MB |

**結果未達門檻時不要自行放寬門檻**：回報數據與可能原因（例如角度不足、模糊、對焦不對、板子被遮住），由使用者決定。

---

## 9. 工作流程規則

1. 依順序推進：S1 → S2 → S3 → S5 → S6 → … → S14。每完成一步就請使用者在實機上執行一次，檢查輸出與數值合理，再做下一步。
2. 實體操作（插線、拍攝、量物品尺寸、量相機間距、在 Pi / 伺服器上執行指令）由使用者完成；Claude 負責寫程式，並**清楚告訴使用者要執行的指令、要拍什麼、拍幾組、要貼回哪些輸出**。
3. 需要使用者提供資訊時直接列出所需的指令與輸出，使用者表示會盡量提供。
4. **破壞性或不可逆的操作**（格式化、刪除資料、覆寫設定、`git push`）先列出目標並取得使用者確認；格式化等指令要先請使用者貼出 `lsblk` 等確認結果。
5. `../1151125_3D稀疏點雲/` 與 `../class_ppt/` 只能讀取、不可修改。
6. 每完成一個步驟，更新 README.md（執行方式、輸出、實際數據）與本檔案第 3 節的「狀態」欄。
7. 不要自行 commit 或 push，除非使用者要求。

---

## 10. 目前進度與待辦（2026-12-03）

| 階段 | 狀態 |
|------|------|
| S1 環境與相機檢查 | **Pi 端通過（2026-11-29，原廠電源）**：控制項全部 OK；對焦以軟體自動對焦寫入 cam0=150、cam1=140；2 台 10 分鐘串流 29.84 fps、無效 0、重連 0、電壓不足 0、最高 49.6°C。**未達標**：gain 0 時過曝約 10–12%（門檻 < 1%，曝光控制項無作用，待以場景 / 照明處理）。伺服器 `check_env.py` 未執行 |
| S2 供電燒機 | 程式已寫（`S2/check_power.py`），S1 通過後驗證 |
| S3 標定 | **通過（2026-12-02）**：內參 RMS 0.195 / 0.202 px（各 18 張）、外參 RMS 0.933 px（17 組）、基線 340.2 mm（實測 341 mm，誤差 0.22%），session 20261202_172847 / run_20261202_174227。第一次 session 外參 4.7 px，原因是搬動 rig 時其中一台相機相對俯仰跳動約 1°；加固相機後通過。**解析度、兩台對焦值（皆 150）、相機固定方式都不能再改** |
| S5 拍攝 | **box_001 首次實拍（2026-12-02，session `20261202_175718`）**：60 組 / 120 張（2048×1536 原始 MJPEG，平均 264 KB/張，共 32 MB），實際拍攝約 12.5 分鐘（18:52–19:04）；時間差平均 1.9 ms、最大 2.05 ms，待重拍 0、電壓不足 0、斷線 0，對焦讀回皆 150（= 標定值），溫度 44.7–49.1°C → **S5 門檻全過**。組數少於計畫的 80–120 組，夠不夠由 S8 註冊率判斷。已下載到伺服器 `data/box_001/20261202_175718/` |
| S6 匯入 | **通過（2026-12-03，使用者執行）**：run_20261203_042337；硬連結 182 個檔案到 `data/raw/box_001/20261202_175718/`；60 組 / 120 張全部完整、可解碼、2048×1536，時間差最大 2.05 ms，對焦與標定一致，待重拍 0、電壓旗標 0、重複影像 0，12 項檢查全過，32.48 MB |
| S7 前處理 | **通過（2026-12-03，使用者在伺服器執行）**：run_20261203_042856，保留 60/60 組（120 張）；清晰度中位數 cam0 2771 / cam1 3112；過曝標記 1 張（group_00020 cam0，8.9%，只標記）、過暗 0 |
| S8 SfM | **通過（2026-12-03，使用者在伺服器執行）**：run_20261203_051652，120/120 張註冊、平均重投影 0.804 px、3D 點 32653、平均軌跡長度 10.06、1 個模型，總耗時 90 秒（特徵 3 秒、配對 19 秒、mapper 64 秒）；外參一致性警告（兩視 1.36° vs rig.yaml 11.53°，模型 1.17°）。相機軌跡約繞 3/4 圈（左上方較少）。新版（mapper GPU）由使用者再執行一次：**run_20261203_084228**（latest），120/120、0.804 px、32582 點、1 個模型、88 秒；
`gpu_used`：feature_extractor GPU、matcher GPU、**mapper CPU**（Ceres 沒有 cuDSS，見第 2 節），偵測正確。先前Claude 在使用者要求「程式只由使用者執行」之前的開發測試（scratchpad）：sfm.py 預設設定 120/120、0.802 px、32608 點、1 個模型、約 2 分鐘、結束碼 0；開 rig → 外參不一致判門檻失敗、結束碼 2；未標定（OPENCV）→ 0.779 px 通過；找不到 COLMAP → 結束碼 1；GPU 特徵擷取失敗時改用 CPU 已確認可運作（該測試後半被中斷）。開發測試（scratchpad，S7 的 120 張，皆固定 S3 內參）：不加 rig → 120/120、平均重投影 0.80 px、32622 點、1 個模型（三項門檻全過）；rig.yaml 外參 + rig → 1.05 px（未過）；由重建推算外參 + rig → 1.26 px（未過）。**發現 rig.yaml 外參與拍攝不符**：60 組獨立估計的 cam0→cam1 相對旋轉約 1°（兩視幾何中位數 1.29°、無 rig 重建 1.17°），rig.yaml 為 11.53°，差約 10°（偏航）+ 3°（滾轉）；平移方向與基線長相符；內參仍有效（自由估計焦距 2090 / 2080 vs 標定 2092 / 2067）。**使用者決定（2026-12-03）：box_001 不加 rig（`scenes/box_001.yaml` 的 `params_override.sfm.use_rig: false`），之後重新標定 S3 外參確認** |
| S9 對齊 | **通過（2026-12-03，使用者在伺服器執行）**：run_20261203_085708（latest），3 秒；120/120 張看到板子、88/88 角點三角化、s = 0.154189、方格邊長 30.000 mm（0.00%，形狀檢查）、角點殘差 RMS 0.058 mm（最大 0.113 mm）、板面起伏 0.033 mm、相機高度中位數 0.600 m；**獨立尺度檢查：模型中 cam0–cam1 距離 344.0 mm vs 實測 341 mm，誤差 0.88%**。檢查圖正確（板子在 y = 0、原點在板子中心、相機在上方）。盒子在稀疏點俯視圖中不易分辨，S12 拿到尺寸後再收緊 `crop`。`dataset/`（S10 `--data-dir`）已產生 |
| S10 訓練 | **第一次執行未通過（2026-12-03，run_20261203_090816）**：PSNR 22.63 dB（< 28）、SSIM 0.890、LPIPS 0.194、15.8 分鐘、2.98M 高斯、GPU 峰值 4.6 GB、座標未正規化（96.5% 在 S9 範圍內）。盒子與板子渲染良好，誤差來自周邊背景（地板、椅子、隔壁桌只被少數影像看到 → 漂浮物）與移動物體（操作者的鞋、電線）。**使用者決定（2026-12-03）：小規模測試接受此結果，門檻不變**，`latest.txt` 依使用者決定手動指向此 run（checks.json 仍記錄未通過） |
| S12 清理 | **第 1 次（2026-12-03，run_20261203_094137，使用者執行）通過門檻（latest），有 1 個警告**。高斯數 2,984,946 → 裁切 1,462,044 → 不透明度 1,248,889 → 尺度 1,248,850 → SOR 1,226,907（41.1%）；cleaned.ply 289.6 MB、預估 .splat 39.3 MB；裁切框邊界各面 ≤ 0.67%；渲染一致性 22.63 = S10 22.63 dB。**警告：物體區域 PSNR 23.65 → 21.38 dB（−2.27 dB > 0.3）**。檢查圖：盒子完整在框內、形狀正確，但白色盒面有黑斑，框內桌面幾乎沒有高斯（渲染變黑）；推測半透明處原本由後方背景補色，且桌面可能被重建在 y < −0.01 m 而被裁掉。**SOR 的 GPU 暴力法 kNN 花了 38 分鐘**（每批和全部 125 萬點比）。第 2 版：kNN 改為 Morton 排序 + 外擴候選 + 逐級放大（仍精確，加抽樣驗證），加入逐步 PSNR 診斷（整張 / 物體區域 / 不透明區域）與裁切框下方診斷；門檻不變。**第 2 次（run_20261203_103107，latest）**：49 秒（kNN 35 秒），抽樣驗證與暴力法差 0.000 µm，各步數量與第 1 次相同。逐步診斷：裁切後物體區域 +0.14 / 不透明區域 +1.17 dB，不透明度與尺度過濾約 0，**SOR −2.41 / −0.46 dB，整張 −1.07 dB**。下降全部來自 SOR：SOR 只看中心，平面上又大又扁的高斯中心稀疏，被誤刪，對應盒面黑斑與桌面變黑。框下方 −1~−2 cm 被裁掉 24,882 顆（alpha > 0.5 有 19,008）。**使用者決定（2026-12-03）**：採用 SOR 尺寸保護（候選中鄰居平均距離 ≤ `sor_protect_sigma` 3 × 自身最大軸長的不刪），crop 底面維持 −0.01 m，門檻不變。**第 3 次（run_20261203_103612，latest）**：SOR 候選 21,943 顆，保護 18,461 顆（軸長中位數 7.22 mm、不透明度 0.24），刪除 3,482 顆（1.33 mm、0.06）；1,245,368 顆、293.9 MB。物體區域 24.04 → 20.50 dB（−3.54，物體區域因桌面被保留而變成 34.3%）。逐步：裁切 −3.45 / 不透明區域 +0.60，不透明度 0、尺度 −0.03、SOR −0.06。盒面黑斑消失；桌面暗、半透明。剩下的下降來自裁切切掉被重建在 y = −1~−2 cm 的桌面。**使用者決定（2026-12-03）：box_001 crop 底面 −0.01 → −0.03 m**，檢查定義與門檻不變；S11 依高度分出盒子。**第 4 次（run_20261203_104703，latest）**：1,273,256 顆、300.5 MB、.splat 40.7 MB；物體區域 24.39 → 19.85 dB（−4.54，佔畫面 41.5%），不透明區域 24.13 → 25.03 dB（+0.90）。桌面較完整但偏暗；板子部分黑格也變更黑。保留越多，物體區域越大、下降越多（第 2–4 次：27.6/34.3/41.5% ↔ 2.27/3.54/4.54 dB）。推測 S10 的桌面 / 板子是多層半透明高斯，顏色有一部分來自下方，裁切必然變暗（訓練的特性，crop 無法解決）。**使用者決定（2026-12-03）：`max_psnr_drop_db` 改用不透明區域 PSNR（alpha > 0.99），門檻 0.3 dB 不變，物體區域只列出**；**第 5 次（run_20261203_105257，latest）通過**：檢查全部 OK，不透明區域 24.13 → 25.03 dB（+0.90），物體區域只列出（−4.54 dB）；1,273,256 顆、cleaned.ply 300.5 MB、.splat 40.7 MB、範圍 x −0.238–0.382、y −0.013–0.101、z −0.391–0.241 m；55 秒，kNN 與渲染皆 GPU |
| S11 評估 | **通過（2026-12-03，run_20261203_110205，使用者執行）**，不到 1 秒。追溯 S12 → S6 全部找到，S10 標為「未達門檻，使用者採用」。盒子為最大一團，70,332 顆，中心 (x +0.307, z +0.010) m；**量測 長 212.5、寬 140.9、高 103.2 mm**，長邊沿 z 軸。第 2 團是被裁切到的文件夾，高 21 mm。檢查圖：綠框緊貼盒子，側視底部在 y = 0、頂面線正確。目標：PSNR 未達（使用者接受）、尺寸未量測（沒有實測值），其餘達成。S6–S12 合計 19.0 分鐘。**拿到盒子實際尺寸後填入場景檔並重跑 S11** |
| S14 網頁匯出 | **通過（2026-12-03，run_20261203_111127，使用者執行）**：.splat 1,273,256 顆、40.74 MB；讀回位置差 0、RGBA 差 0.49999、旋轉量化中位數 0.43°；不透明區域 PSNR vs 實拍 cleaned.ply 25.03 → .splat 23.61 dB（捨棄高階 SH），渲染圖幾乎看不出差別；使用者回報網頁成功顯示、可操作。**使用者要分享成靜態網站（2026-12-03）**：第 2 版加入 `run_*/site/`（index.html 預設場景改為本場景、assets、.nojekyll），等待執行；部署建議 GitHub Pages、另開 public repo（不放進課程 repo）；公開前提醒使用者確認文件夾上的表格有沒有個資。說明在 `S14/README.md`。GaussianSplats3D 0.4.7 為 npm 最新版（2026-12-03 查 registry），官方 README 表示已不再積極開發、建議 Spark；本階段仍依既定設計使用 GaussianSplats3D |
| run_pipeline | 待實作 |

已完成：
- `config/`：pi.yaml、pipeline.yaml、params.yaml、rig.yaml（S3 已寫入 object）、board.yaml、scenes/box_001.yaml（目前的 P0 場景）、scenes/book_001.yaml（範本）
- `common/pi_common.py`、`common/core/`（io_utils、step、geometry、colmap_txt）
- `S1/`：set_controls.py、check_cameras.py、check_env.py、cam_web.py + cam_web.html（2026-11-29，Flask 即時串流 / 拍照 / 控制項；Pi 實機測試通過：2 台約 30 fps、同步拍照時間差 6.5 ms、原始 MJPEG），README.md；`S2/`、`S5/`：程式 + README
- 合成資料測試已通過：同步挑選、JPEG 完整性、throttled / PMIC / v4l2-ctl 輸出解析、四元數往返（`R_to_qvec` 正負號已修正）、
  Umeyama、DLT 三角化、位姿相似轉換、GPU 架構相容判斷；所有腳本 `--help` 可執行；`check_env.py` 在 Windows 上可產出報告。
- 文件：Task.md、CLAUDE.md、PATH.md、README.md、`.gitignore`

伺服器環境安裝進度（PATH.md B 部分，2026-11-28）：
- B0–B5 完成：Miniconda 位於 `/home/dluser/miniconda3`；`gs3d` 環境 Python 3.12.16、conda GCC 13、CUDA Toolkit 12.8（nvcc 實測可編譯 sm_120 並執行）、
  PyTorch 2.11.0+cu128（含 sm_120）、gsplat v1.5.3（commit 937e299，GPU rasterization 測試通過，numpy 被範例套件固定為 1.26.4，不要升級）；
  `colmap` 環境 COLMAP **4.2.1**（conda-forge，with CUDA，CUDA 12.9 執行環境），rig_configurator 可用，GPU SIFT 參數名稱為 `--FeatureExtraction.use_gpu`。
- gsplat simple_trainer 參數為連字號格式（`--data-dir` 等），pipeline.yaml 已改。COLMAP 是 4.x，S8 實作時要以 `colmap <指令> -h` 確認參數名稱（例如 Mapper 的 rig 相關選項）。
- 硬碟：2026-12-03 `df -h ~` 為 916 GB、可用約 829 GB。尚未完成：B6（專案套件、移除 opencv-python 改裝 opencv-contrib-python-headless）、B10 / `S1/check_env.py` 驗證。

等待使用者提供：
- **盒子的實際尺寸**（長、寬、高，mm）→ `config/scenes/box_001.yaml` 的 `measured.object_dims_mm`（S11 尺寸驗收用）。**2026-12-03：暫時沒有（盒子不在現場）**；S11 在 `object_dims_mm: null` 時要跳過尺寸門檻並以警告提示，不能因此中斷流程，之後拿到尺寸再重跑 S11。
- 伺服器 `S1/check_env.py` 的輸出（S1 伺服器端，尚未執行）。
- S2 燒機測試（`S2/check_power.py --minutes 30`，PB-Y37 供電）；不影響伺服器端開發，可並行。
- **重新標定 S3 外參**（object 設定檔，相機固定方式不變；內參可沿用）：確認 rig 目前的實際轉角，之後拍攝前後都不要碰相機。教室場景要用 rig 約束前必須完成，並以 S8 的外參一致性檢查確認。

已確定的事項：
- 解析度：S3 標定與 box_001 都用 **2048×1536**，標定後不能再改（若要比較 1280×720，要另外標定一次）。
- 相機間距實測 341 mm（S3 基線 340.2 mm，誤差 0.22%）。

待實作（依序，每個階段完成後先請使用者驗證）：
（S9 已通過；S8 的 `colmap.mapper: global` 尚未驗證，選用）
S10 `train.py`（使用者接受）→ S12 `cleanup.py`（通過）→ S11 `evaluate.py`（通過；待實測尺寸後重跑）→ S14 `export.py` + `web/index.html`（通過；第 2 版 site/ 輸出等待執行）→ `run_pipeline.py`。
