# align：尺度與座標對齊（原 S9）

```bash
gs3d run align --scene box_001 [--input-run <sfm 的 run>]
```

## 目的

以桌上的 ChArUco 板把 SfM 模型轉成公尺、Y 軸朝上、原點在板子中心：
1. 在 sfm 的去畸變影像上偵測角點。
2. 用 sfm 的位姿三角化：多視角 DLT，每次剔除重投影誤差最大的觀測。
3. 以 Umeyama 求相似轉換（s、R、t），套用到相機位姿與稀疏點。
4. 產生 gsplat 直接使用的 `dataset/`。

座標定義：
- 世界 = `BOARD_TO_YUP ·（板子座標 − 原點）/ 1000`，即世界 x = 板子 x、世界 y = −板子 z（朝上）、世界 z = 板子 y。
- 原點由場景的 `align.origin` 決定：`board_center` 或 `board_corner`。
- `align.mode: none` 時不對齊，模型原樣輸出（只警告）。

## 輸入

- sfm 的 run：`stats.json` 的 `undistorted_dir`、`sparse_txt`。只接受 PINHOLE / SIMPLE_PINHOLE 模型。
- 設定：`board`、`params.align`、場景的 `align`、`crop`（檢查圖）、`rig.profiles.<profile>.baseline_measured_mm`。
- 影像清單（M6b）：sfm run 的 `input_images.csv`（沒有時依去畸變影像的檔名重建，同 sfm），
  另存一份為本 run 的 `input_images.csv`，train 由此判斷是否為錄影。

## 輸出

| 檔案 | 內容 |
|------|------|
| `dataset/images/cam0__group_00001.jpg`、`dataset/sparse/0/*.bin` | gsplat 的 `--data-dir`。影像硬連結；上游是匯入的 run 時複製 |
| `sparse_aligned/` | 對齊後的模型（COLMAP TXT，公尺、Y 朝上） |
| `alignment.json` | `mode, origin, units, axes, s, R, t, matrix_world_from_sfm, board_to_yup, input_run, square_err_pct, resid_rms_mm, baseline_err_pct, n_corners_triangulated` |
| `detections.csv` | 欄位：`image, n_corners` |
| `corners.csv` | 欄位：`id, n_views, reproj_mean_px, reproj_max_px, x_sfm, y_sfm, z_sfm, x_m, y_m, z_m, x_board_mm, y_board_mm, resid_mm` |
| `detect_sample.jpg`、`align_check.jpg` | 角點最多的影像；俯視 / 側視檢查圖 |
| `input_images.csv` | 用到的影像清單（M6b；格式同 preprocess 的 `images.csv`，見 data_contracts 第 14 節） |

stats.json 的鍵：
- `input_run, mode, n_images, board`
- （charuco）`n_images_with_board, n_corner_ids_detected, n_corners_triangulated`
- （charuco）`scale, square_median_mm, square_err_pct, n_square_pairs, resid_rms_mm, resid_max_mm, board_flatness_mm`
- （charuco）`corner_views_median, corner_reproj_mean_px, baseline_from_model_mm, baseline_measured_mm, baseline_err_pct`
- `camera_height_median_m, camera_height_range_m, n_points3D, mean_reproj_px, dataset_dir, sparse_aligned`
- （`crop: auto`，M6c）`crop, crop_auto`：由本次對齊後的稀疏點（M6e 起 x、z 用相機位置）算出的自動裁切框與計算紀錄
  （docs/steps/cleanup.md），
  畫在 `align_check.jpg`。桌面點不足時只警告（align 照常輸出，之後用到 crop 的步驟會停止），檢查圖不畫框。
  手填方框時沒有這兩個鍵（stats 與原版相同）。
  教室（`type: room`，M7b）用全部稀疏點的百分位算框（docs/steps/cleanup.md「教室的 crop: auto」），點不足時同樣只警告。
- `align_check.jpg` 的範圍（M7b）：相機、板子與裁切框一起算（外擴 15%）；範圍超過 3 m 時比例尺是 1 m，否則 10 cm。
  物品場景的框在相機範圍內，圖與 M7b 之前相同；教室的圖會包含整個框與牆的稀疏點，請確認框有包住整間教室。
- （B0397，M9b）rig.yaml 的 `baseline_measured_mm` 是 `{另一顆: mm}` 時：沒有 `baseline_from_model_mm`、
  `baseline_measured_mm`；改成 `baselines: {"cam<b>": {model_mm, n_groups, measured_mm, err_pct}}`
  （沒有實測值的那一對只有前兩個）；`baseline_err_pct` = 有實測值的各對中最大的誤差（evaluate、sfm_sweep 讀這個鍵）。
  模型中沒有 cam0 時不比較。
- （錄影模式，M6b）`baseline_pairs, baseline_pair_dt_ms_median`：相機間距尺度檢查用的跨相機影像對數與時間差中位數。
- （錄影，M6d）`sessions`：`[{session, n_images, offset_s}]`，各段在模型中的影像數（只列出）；
  `offset_s` 從 sfm stats 帶過來，train 用它切各段的整段留出。單段時也有（一筆）。
  相機間距的影像對要求兩台時間差 ≤ 5 ms，不會跨段。

相機間距尺度檢查用的影像對（`core/image_table.view_pairs`）：
- 照片：同一組的 cam0 與 cam{i}（同原版）。
- 錄影（M6b）：兩台相機沒有同步，取時間差 ≤ `params.align.baseline_pair_max_dt_ms`（預設 5 ms）的影格一對一配對；
  相機移動時時間差會讓兩台的距離有誤差，所以門檻只取很小的時間差。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 三角化角點數 | ≥ `min_corners`（被 ≥ `min_views` 張看到且重投影 ≤ `max_corner_reproj_px`） | |
| 方格邊長 | 相鄰角點距離中位數與實際值的誤差 < `max_square_err_pct` | |
| 角點對齊殘差 | RMS < `max_rms_mm` | |
| 相機在桌面上方 | 相機高度中位數 > `min_camera_height_m` | |
| 相機間距尺度（獨立檢查） | 跨相機影像對 cam0–cam1 距離中位數 vs 實測誤差 ≤ `baseline_check_max_err_pct` | 是 |
| 相機間距尺度 cam0–cam{b}（獨立檢查；B0397，M9b） | 同上，cam0 和每一顆各一項（有實測值的才檢查） | 是 |
| 對齊（mode: none） | — | 是 |

偵測的影像（2026-12-22，PLAN.md 第 5.30 節）：超過 `max_images` 張時先平均抽樣；抽樣中看到板子的少於 `min_board_images` 張時，
其餘影像也全部找一遍（stats 的 `board_search_expanded` 記抽樣張數與找到的張數；4,000 張約 18 秒）。

必要條件（M6e，checks.json 的 `"required": true`；`gs3d pipeline run` 只在這些未過時停止，其他只警告，
docs/pipeline.md 第 2 節）：三角化角點數（不足時決定不了尺度，沒有輸出 sparse_aligned）。

## 程式來源

- 移植自原資料夾 `S9/align.py`。
- 分工：
  - 三角化與模型轉換：`core/alignment.py`；
  - 相似轉換、DLT：`core/geometry.py`；
  - ChArUco 偵測：`core/charuco.py`；
  - 檢查圖：`core/plots.py`；
  - 流程：`steps/align.py`。
- 方法：
  - Umeyama, TPAMI 1991；
  - 多視角 DLT（Hartley & Zisserman）；
  - OpenCV `cv2.aruco`。
