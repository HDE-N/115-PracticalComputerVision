# sfm：COLMAP 位姿估計（原 S8）

```bash
gs3d run sfm --scene box_001 [--input-run <preprocess 的 run>]
gs3d run sfm --scene box_001 --dry-run                       # 只組指令並用 -h 檢查參數名稱，不執行
gs3d run sfm --scene box_001 --no-latest --set pipeline.colmap.preset=guided
```

## 目的

以 COLMAP 估計每張影像的相機位姿與稀疏點雲，再輸出去畸變的 PINHOLE 影像與模型（3DGS 需要無畸變的針孔模型）。

- 有標定（`rig.profiles.<場景的 profile>`，且相機、解析度相符）時：
  - 固定內參（`colmap.camera_model_calibrated`）；
  - 否則讓 COLMAP 自行估計（`camera_model_uncalibrated`）。
  - rig.yaml 是哪一份：場景檔的 `rig_file`（M9b；省略 = `configs/rig.yaml`，[data_contracts.md](../data_contracts.md) 第 23 節）。
  - B0397（M9b）：設定檔的 `camera` 要是 B0397、`tiles` 要和 preprocess stats 的 `tiles`（session 的 4 格位置）相同；
    USB 的設定檔不適用於 B0397 的資料，反之亦然。
- `params.sfm.use_rig: true` 時以 rig 外參固定同組影像的相對位姿。box_001 為 false。
  B0397 的照片照樣套用（4 格同一時刻）；`rig_config.json` 有 4 個 sensor，cam0 為參考
  （COLMAP 文件 rigs：一個 rig 可以有 2 台以上的相機，同一組的影像在各相機資料夾中檔名相同）。
- rig.yaml 有外參時，另以同組 cam0 / cam{i} 的兩視幾何檢查外參是否仍符合（B0397：cam0→cam1、cam2、cam3 各一項；
  鏡頭裝的方向有 90°、180° 的滾轉，「拍攝時相對旋轉」會很大，比的是和 rig.yaml 的差異）。
- 影像與組依 preprocess 的影像清單 `images.csv`（M6a，[data_contracts.md](../data_contracts.md) 第 14 節）；
  上游沒有這份清單（匯入的原版 run、M6a 之前的 run）時依 `images/cam<i>/<組名>.jpg` 重建，結果與原版依檔名分組相同。
  用到的清單另存一份為本 run 的 `input_images.csv`（本步驟的 `images.csv` 是原版的註冊結果，格式不同）。
- 錄影模式（M6b；`images.csv` 每列都沒有 `group`）：
  - 每張影像都要有 `t_s`，缺少時結束碼 1。
  - 不使用 rig（兩台相機沒有硬體同步、相機在移動；`params.sfm.use_rig` 不適用，log 會寫明）。
  - 外參一致性檢查用「跨相機影像對」代替組：cam0 的每張與另一台時間最接近、
    時間差 ≤ `params.align.baseline_pair_max_dt_ms` 的影格一對一配對（`core/image_table.view_pairs`）。
    `rig_check.csv` 的 `group` 欄是該對 cam0 影像的檔名主幹。
  - B0397 的錄影（M9c，PLAN.md 第 5.25 節決定 1）：4 格的時間都是 4 合 1 的時間，所以同一張 4 合 1 的 4 格自然配成
    cam0→cam1/2/3 的影像對。下排（cam2、cam3）實際比上排晚約一幀，相機在移動時這兩對的數值包含移動量
    （錄影時外參一致性只警告）。不用 rig 時每張影像各自估位姿，這個時間差不影響重建。

## 配對方式（`colmap.matcher`）

- `auto`：object 場景且影像數 ≤ `colmap.exhaustive_max_images`（預設 400）時用 exhaustive，否則 sequential（M6b）。
  box_001（照片 30 組 × 2 台 = 60 張）仍是 exhaustive，指令與原版相同。
- sequential 的配對清單 `match_pairs.txt`（`matches_importer --match_type pairs`）：
  - 照片：前後 `colmap.sequential_overlap` 組 × 所有相機（同原版）。
  - 錄影：同一台相機前後 `colmap.time_overlap` 張，加上兩台之間時間差 ≤ `colmap.time_cross_window_s` 秒的影格
    （`core/rig.time_pairs`）。
  - 多段錄影（M6d）：上面兩種配對都只在同一段（`images.csv` 的 `session`）內；各段之間只靠詞彙樹迴路偵測連起來。
    stats 另有 `sessions`：每段的影像數、註冊張數（只列出；門檻「模型數 1 個」不變，沒連起來就未通過），
    以及從 preprocess stats 帶過來的 `offset_s`（給 align、train）。錄影模式單段時也有這個鍵（一筆）。
- 迴路偵測：`colmap.vocab_tree_path` 有值時，sequential 另跑 `vocab_tree_matcher`。
  - 預設是 COLMAP 官方的 SIFT 詞彙樹 URI（`網址;檔名;sha256`），COLMAP 4.2.1 第一次使用時自行下載到
    `~/.cache/colmap/`，之後重用。寫成檔案路徑時依專案根目錄解析；`null` = 不做迴路偵測。

## 流程與 GPU

1. 參數名稱檢查：本次用到的每個指令都執行 `colmap <指令> -h`，參數名稱不符就停止，結束碼 1。
2. 特徵擷取：每台相機各一次（`--image_list_path` + `--ImageReader.single_camera 1` + 該相機的內參）。
3. （use_rig）`rig_configurator`。
4. 配對：exhaustive，或 sequential（配對清單 + `matches_importer`，可加 `vocab_tree_matcher`），見上節。
5. 外參一致性檢查（兩視幾何；照片 = 同組，錄影 = 跨相機影像對）。
6. 重建：`mapper`（incremental）或 `global_mapper`（global）。
7. 轉檔與去畸變：`model_converter`（TXT）、`image_undistorter`、`model_converter`。

GPU 的處理：
- 特徵擷取、配對、重建都先用 GPU（`colmap.use_gpu: auto`）。各自只在該步失敗時改用 CPU。
- COLMAP 的 Ceres 沒有編入 cuDSS 時不會報錯，而是自行改用 CPU。這種情況從 mapper 記錄判斷，結果寫在 `gpu_used`、`mapper_gpu_log`。

## `--dry-run`

- 照常建立 run 資料夾並讀上游。
- 組出所有指令寫到 `commands.txt`，並執行 `-h` 參數檢查（輸出在 `logs/help_<指令>.log`）。
- 不執行特徵擷取等任何處理，不更新 latest.txt，結束碼 0，狀態 `dry_run`。
- 指令以 GPU 版列出。重建後的路徑以 `sparse/0`（第一個模型）列出。
- sequential 時 `match_pairs.txt` 也會寫出（M6b），可直接檢查配對清單。

## 輸出

| 檔案 | 內容 |
|------|------|
| `undistorted/images/`、`undistorted/sparse/` | 去畸變影像與模型（train 的 `--data-dir` 來源） |
| `sparse_txt/` | 去畸變模型的文字格式（align 讀取） |
| `sparse/<k>/`、`sparse_raw_txt/` | 原始（含畸變）模型 |
| `database.db`、`image_list_cam{i}.txt`、`rig_config.json`（use_rig）、`match_pairs.txt`（sequential） | COLMAP 的輸入與資料庫 |
| `images.csv` | 欄位：`image, cam, group, registered, n_points3D` |
| `input_images.csv` | 用到的影像清單（M6a；格式同 preprocess 的 `images.csv`，見 data_contracts 第 14 節） |
| `rig_check.csv` | 欄位：`group, cam, n_inliers, rot_deg, rot_diff_deg, dir_diff_deg` |
| `rig_drift.csv` | 不用 rig 時才有；欄位：`session, cam, n, n_outlier, offset_deg, spread_deg`（見下方「鏡頭移位」） |
| `camera_path.jpg` | 相機軌跡俯視圖 |
| `commands.txt` | 只有 `--dry-run` |

stats.json 的鍵：
- `input_run, images_dir, cameras, n_groups, n_input_images, n_registered, registered_ratio, registered_per_cam, unregistered`
- `n_models, model_sizes, model_used, n_points3D, mean_track_length, mean_reproj_px, points_per_image_median`
- `calibrated, profile, camera_model, use_rig, rig_config, preset, preset_settings, feature_cpu_by_preset`
- `matcher, mapper, gpu_used{feature_extractor,matcher,mapper}, mapper_gpu_log, features`
- `rig_check{two_view,model}, undistorted_dir, undistorted_cameras, sparse_txt, colmap`
- 錄影模式另加（M6b；照片模式的鍵與原版相同）：`mode: "video", n_view_pairs, n_match_pairs, vocab_tree`。
- `--dry-run` 時為 `input_run, dry_run: true, commands, preset, matcher, mapper, calibrated, use_rig, camera_model`；
  錄影模式另加 `mode, n_match_pairs, n_view_pairs`。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| COLMAP 參數名稱 | 全部存在（不符時直接停止） | |
| rig 設定 | rig_configurator 成功 | 是（失敗時改為不使用 rig） |
| 外參一致性 cam0→cam{i} | 旋轉差中位數 ≤ `rig_check_max_rot_deg`、平移方向差中位數 ≤ `rig_check_max_dir_deg` | `use_rig: false` 時 |
| 鏡頭移位（不用 rig 時；2026-12-22，PLAN.md 第 5.30 節） | 每段錄影、每顆鏡頭相對 rig.yaml 的角度偏移 ≤ `rig_drift_max_deg` | 是 |
| 註冊比例 | ≥ `min_registered_ratio` | |
| 平均重投影誤差 | < `max_mean_reproj_px` | |
| 模型數 | 1（`require_single_model: true` 時） | |

必要條件（M6e，checks.json 的 `"required": true`；`gs3d pipeline run` 只在這些未過時停止，其他只警告，
docs/pipeline.md 第 2 節）：mapper 沒有產生任何模型時的「註冊比例」。有模型時的註冊比例、重投影誤差、模型數是品質門檻。
COLMAP 參數名稱不符時本來就是執行錯誤（結束碼 1）。

**鏡頭移位**（`rig_drift.csv`、stats 的 `rig_drift`；每段錄影 × 每顆鏡頭一列）：
- `offset_deg`：該段「cam_i 相對 cam0 的旋轉」的平均和 rig.yaml 差幾度；`spread_deg`：各組離平均的角度（中位數）；
  `n`、`n_outlier`：採用的組數、算錯而不計的組數（離中心 > 15°）。
- 判斷為移動過：組數 ≥ 20、偏移 > `rig_drift_max_deg`，而且大於散布的 2 倍（散布大代表位置算得不準，不能判斷）。
- 只警告：不用 rig 的重建沒有使用鏡頭之間的角度，不受影響。看到時請鎖緊鏡頭、重新標定；這份資料之後不能用 rig 約束。

## 程式來源

- 移植自原資料夾 `S8/sfm.py` 與 `common/core/colmap_cli.py`。
- 分工：
  - COLMAP 指令的組成、`-h` 檢查、記錄解析：`adapters/colmap.py`；
  - 資料庫讀取：`core/colmap_db.py`；
  - 外參檢查與配對清單（含錄影的 `time_pairs`，M6b）：`core/rig.py`；
  - 跨相機影像對（`view_pairs`，M6b）：`core/image_table.py`；
  - 軌跡圖：`core/plots.py`；
  - 流程：`steps/sfm.py`。
- 方法：
  - 增量式 SfM（Schönberger & Frahm, CVPR 2016）；
  - 全域式 SfM（Pan et al., ECCV 2024，GLOMAP）；
  - 由 COLMAP 4.2.1 執行。
