# preprocess：模糊、重複、曝光檢查；錄影模式挑清晰的影格（原 S7）

```bash
gs3d run preprocess --scene <scene> [--input-run <ingest 的 run>]
gs3d run preprocess --scene <scene> --input-run <第 1 段的 ingest run> --input-run <第 2 段的 ingest run>   # 多段錄影（M6d）
```

ingest 的 `stats.json` 有 `mode: video` 時是錄影模式（第 2 節，M6a），否則是照片模式（第 1 節，原 S7）。
兩種模式都輸出影像清單 `images.csv`（[data_contracts.md](../data_contracts.md) 第 14 節），sfm 依它辨認影像。

## 1. 照片模式

### 目的

讀 ingest 的 `manifest.csv`，逐張計算三個量：
- 清晰度：縮圖的 Laplacian 變異數；
- 平均亮度；
- 過曝比例。

以「組」為單位決定保留或剔除（rig 約束需要整組），保留的影像放到 `images/cam{i}/<group>.jpg` 給 sfm。
原始檔不動，所有決定與原因寫在 `frames.csv`。

判定規則（參數在 `params.preprocess`）：
1. ingest 判定有問題的組一律剔除；Pi 標記「待重拍」的組在 `reject_flagged: true` 時剔除。
2. 模糊：Laplacian 變異數 < `blur_abs_min`，或 < 該相機中位數 × `blur_rel_ratio`。
3. 同一組中模糊影像數 ≥ `group_reject_bad` 時整組剔除。
4. 重複：與「上一個保留組」各相機縮圖的平均灰階絕對差 < `dedupe_min_diff` 時剔除。
5. 曝光：過曝（≥ 250 的像素比例 > `saturated_max_ratio`）、過暗（平均亮度 < `dark_mean_min`）只標記，不剔除。

### 輸入

- ingest 的 run：`manifest.csv`，以及 `stats.json` 的 `raw_dir`、`cameras`、`image_size`、`profile`。

### 輸出

| 檔案 | 內容 |
|------|------|
| `images/cam{i}/<group>.jpg` | 保留的影像。硬連結到 raw；上游是匯入的 run 時改為複製 |
| `images.csv` | 影像清單（M6a）：`t_s` = `t_wall` − 全部影像中最早的 `t_wall` |
| `frames.csv` | 欄位：`group, cam, file, keep, reason, flags, lap_var, lap_rel, mean, sat_ratio, blurry, saturated, dark, note` |
| `groups.csv` | 欄位：`group, keep, reason, s6_status, n_blurry, diff_prev_kept` |
| `rejected_pNN.jpg` | 被剔除（紅框）或被標記（橘框）的影像縮圖；有才產生 |

stats.json 的鍵：
- `input_run, raw_dir, cameras, image_size, profile`
  - `raw_dir` 沿用 ingest 記錄的值（相對於工作區）；上游是匯入的 run 時記錄絕對路徑（docs/data_contracts.md 第 8 節）。
- `n_groups, n_kept, keep_ratio, rejected{S6,待重拍,模糊,幾乎相同}, kept_groups, n_images_kept`
- `sharpness{cam<i>{median,min,min_rel}}, diff_prev_kept_min, n_saturated, n_dark, sat_ratio_max`
- `images_dir, sheets`

### 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 保留比例 | ≥ `min_keep_ratio` | |
| 過曝的影像、過暗的影像 | 0 張 | 是 |

### B0397 四鏡頭相機（M9a，2026-12-18；PLAN.md 第 5.23 節）

ingest 的 `stats.json` 有 `camera: "B0397"` 時，每組的 4 張影像都在同一個 `quad.jpg`（manifest 的 `crop` 是各格的位置）：
1. 量測：每組灰階解碼 `quad.jpg` 一次，依 `crop` 切成 4 格，每格的清晰度、平均亮度、過曝比例算法同 USB（每格當成一台相機）。
   判定規則與門檻不變。
2. 輸出（決定 1、2）：保留的組彩色解碼一次、切格，重新壓成 JPEG（品質 100、色彩不降取樣 4:4:4；
   OpenCV `IMWRITE_JPEG_QUALITY`、`IMWRITE_JPEG_SAMPLING_FACTOR_444`），寫成 `images/cam<i>/<組>.jpg`（新檔，不是硬連結）。
   - 不能無損裁切原 JPEG：寬 2028 不是 16 的倍數，右邊兩格的起點不在 JPEG 區塊邊界上。
   - 格不轉正（方向交給標定與 sfm；`display_rotation` 只給人看）。
   - 每張寫完後解碼，和原圖切出的格比 PSNR（只記錄）。
   - 檔名、`images.csv`、`frames.csv`、`groups.csv` 的格式同 USB，sfm 以後的步驟不用改。
3. 解碼與編碼用 CPU（OpenCV）：照片每組只有 1 張（組數少），與 USB 照片模式相同；4:4:4 取樣只有 OpenCV 的編碼器能設定。

stats.json 另有：`camera: "B0397"`、`tile_jpeg{quality, sampling, source, n, psnr_db{min, mean}, total_mb}`
（`psnr_db` 是重新壓縮後與原圖切格的 PSNR；完全相同時為 null）。

## 2. 錄影模式（M6a）

### 目的

錄影每台每秒 30 張，相鄰影格幾乎相同，也有晃動造成的模糊。從每台相機的影格中挑出**清晰、畫面有變化、時間上分散**的影格，
寫成 `images/cam{i}/<毫秒>.jpg` 給 sfm（M6b）。兩台分開挑，不需要同時刻成對。

### 做法（參數在 `params.preprocess.video`；`thumb_width`、`blur_abs_min`、`dedupe_min_diff`、`saturated_max_ratio`、`dark_mean_min` 沿用照片模式）

1. 量測：每台每張 ingest 判定正常的影格，依索引從 `.mjpeg` 讀出，批次（`decode_batch` 張）解碼。
   - 有 GPU 時用 nvJPEG（torchvision）並在 GPU 上算；GPU 不能解的那張改用 CPU（OpenCV）再試，張數記在 `measure.cpu_retry`。
   - 清晰度 = 縮到寬 `thumb_width` 的灰階圖的 Laplacian 變異數；另算平均亮度、過曝比例，與寬 `diff_width` 的灰階小圖。
2. 小窗：依時間切成 `window_s` 秒的小窗，每窗取清晰度最高的一張當候選。
3. 模糊：候選的清晰度 < `blur_abs_min`，或 < 前後 `local_window_s` 秒內所有影格清晰度的中位數 × `local_ratio` → 不要。
   用局部中位數是因為場景、光線、距離會讓清晰度的量級隨時間改變。
4. 去重複：和上一張保留的影格比，小圖的平均灰階絕對差 < `dedupe_min_diff` → 畫面沒變（相機停著）；
   兩張只留較清晰的。
5. 上限：每台保留 > `max_per_cam` 張時，小窗乘 1.25 倍，從第 2 步重算（最多 60 次）。
   M6e（2026-12-16）：變成 ≤ 上限後，在最後兩個小窗長度（超過的、沒超過的）之間二分搜尋 8 次，
   取「保留張數 ≤ 上限」中最多的那個（一樣多時取小窗較短的）；第一次就沒超過上限時結果不變。
   （原因：M6d 兩段合併時 cam0 從 > 850 一次掉到 711，兩台差 136 張。）
6. 曝光：過曝、過暗只標記，不剔除（同照片模式）。

保留的影像是從 `.mjpeg` 依索引切出的原始 bytes（不重新壓縮），檔名是相對於錄影開始的毫秒（補零到 9 位，依檔名排序 = 依時間排序）。

### 輸出

| 檔案 | 內容 |
|------|------|
| `images/cam{i}/<t_ms 補零 9 位>.jpg` | 保留的影格 |
| `images.csv` | 影像清單：`t_s`、`segment`、`frame` |
| `frames.csv` | 每張有效影格一列；欄位：`cam, segment, frame, t_s, window, lap_var, lap_rel_local, mean, sat_ratio, flags, keep, reason, file` |
| `timeline.jpg` | 每台一列，橫軸時間：灰點 = 清晰度、橘點 = 模糊門檻、綠線 = 保留；紅底 = 連續 ≥ `max_gap_warn_s` 秒沒有保留；深灰底 = 沒有錄影 |

- `frames.csv` 的 `lap_rel_local` = 清晰度 / 局部中位數（只有候選有）；`flags`：`S` 過曝、`D` 過暗。
- `reason`：`同一小窗有更清晰的影格`、`模糊（…）`、`畫面與 t=… 幾乎相同（…）`、`無法解碼：…`；保留的是空白。

stats.json 的鍵：
- `mode: "video"`、`input_run, raw_dir, cameras, image_size, profile`（`raw_dir` 的寫法同照片模式）
- `n_frames, n_frames_per_cam, n_kept, keep_ratio, n_kept_per_cam, n_images_kept`
- `window_s{cam<i>}`（最後的小窗長度）、`rejected{window,blurry,same,decode}`
- `longest_gap_s{cam<i>{gap_s,at_s}}, sharpness{cam<i>{median}}, n_saturated, n_dark`
- `measure{device,cpu_retry,n_decode_failed}, images_dir, image_table, timeline`

### 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 每台保留張數 | ≥ `min_kept_per_cam`（200） | |
| 時間覆蓋：連續沒有保留影格的時間 | ≤ `max_gap_warn_s`（5 秒） | 是 |
| 量測時無法解碼的影格 | 0 張 | 是 |
| 過曝的影像、過暗的影像 | 0 張 | 是 |

門檻 2026-12-13 使用者同意（M6 計劃書第 5.6 節決定 3、第 5.8 節決定 1）。

### 多段錄影（M6d，2026-12-15；PLAN.md 第 5.10 節）

同一場景分幾次錄影時，`--input-run` 給多次，每個都是一段錄影的 ingest run，合成一份影像清單。
run 名稱不能含逗號（流程內部以逗號連接多個 run）；其他步驟只能給一個 `--input-run`（結束碼 1）。
只給一個時挑出的影像與 M6d 之前完全相同，只多了第 4 點的 `session` 欄與 stats 的 `sessions`。
照片模式的 ingest run 不能和其他 run 合併（結束碼 1）。

1. 合併前檢查，任一項不符就停止（結束碼 1）：
   - 都是錄影模式、同一個場景；
   - `profile`、`cameras`、`image_size`、`fps_setting` 相同；
   - 對焦讀回（各段 raw 資料夾 `session.json` 的 `controls.cam<i>.readback.focus_absolute`）相同；
   - 各段 ingest 用的 rig.yaml SHA-256（ingest run 的 `manifest.json` 的 `config.sources.rig.sha256`）相同；
   - 時間不重疊（位移後各段的 [最早, 最晚] 影格）。
2. 時間軸：第 k 段的影格 `t_s` 加上位移 = 第 k 段的 `started` − 第一段的 `started`
   （ingest stats 的 `session_summary.started`；沒有時用 raw 資料夾 `session.json` 的 `created`）。
   各段依 `started` 排序，與 `--input-run` 的順序無關。檔名照舊是 `t_s` 的毫秒，所以各段不會同名。
3. 挑影格：每台每段各自做第 2–4 步（小窗、局部清晰度、去重複都不跨段）；
   第 5 步的上限 `max_per_cam` 以各段合計計算，各段用同一個小窗長度一起加大（與二分搜尋，M6e）。
4. `images.csv` 的 `session` 欄 = 各段的 session 名稱（單段也填）；`frames.csv` 最後多一欄 `session`。
5. `timeline.jpg`：各段之間沒有錄影的時間照舊畫深灰底。

stats.json 另有：
- `sessions`：每段一筆 `{session, input_run, raw_dir, offset_s, duration_s, n_frames, n_kept_per_cam{cam<i>}}`
  （單段也有一筆，`offset_s` 為 0）；sfm、align 的 stats 把 `offset_s` 往下帶，train 用它切各段的整段留出；
- 多段時 `input_runs`（全部 ingest run，依時間排序）；`input_run` 是第一段。

### B0397 四鏡頭相機（M9c，2026-12-19；PLAN.md 第 5.25 節）

ingest stats 的 `camera: B0397`（錄影）時，以**整張 4 合 1** 為單位挑（決定 2）：

0. 早於錄影開始的影格（`t_s < 0`：按下開始前已曝光、開始後才收到，第 1 段開頭的 1–2 張）不用：
   檔名是 `t_s` 的毫秒，負的會變成 0、兩張會同名。張數記在 stats 的 `n_quads_before_t0`。
1. 量測：每張 4 合 1 GPU（nvJPEG）灰階解碼一次，依 manifest 的 `crop` 切 4 格，每格算清晰度、亮度、過曝、差異小圖
   （算法與參數同 USB 錄影）。
2. 每格的局部中位數：該格前後 `local_window_s` 秒內所有影格清晰度的中位數。
   任何一格低於 `blur_abs_min`，或低於該格局部中位數 × `local_ratio` → 整張是模糊（原因寫哪一格）。
3. 分數 = 4 格中最差的一格（各格清晰度 ÷ 該格局部中位數）。每 `window_s` 秒的小窗取分數最高的一張當候選；
   候選模糊就不要（同 USB 的第 2 步）。
4. 去重複：4 格的差異小圖接在一起，和上一張保留的比平均灰階差 < `dedupe_min_diff` → 只留分數高的（走走停停時停下來的影格只留一張）。
5. 上限 `max_per_cam` = 保留的 4 合 1 張數（4 格同時保留），超過時小窗加大重算（同 USB，M6e）。多段合併（M6d）照舊。

輸出：`images/cam<i>/<t_ms 補零 9 位>.jpg` 4 格同名（同一張 4 合 1，`t_s` 都是 4 合 1 的時間），
切出的格重新壓成 JPEG（品質 100、4:4:4，同照片模式的 B0397）；`frames.csv` 每張 4 合 1 各 4 列，`keep` 相同，
`lap_rel_local` 是該格的清晰度 ÷ 該格局部中位數。stats 另有 `camera`、`tiles`、`tile_jpeg`（sfm 比對標定用 `tiles`）。
檢查與門檻同 USB 錄影（每台保留張數 = 保留的 4 合 1 張數）。

## 程式來源

- 照片模式移植自原資料夾 `S7/preprocess.py`；量測在 `core/capture.py`，縮圖總覽在 `core/plots.py`，流程在 `steps/preprocess.py`。
  B0397 的切格、重新壓縮與 PSNR 在 `core/quad.py`（M9a）。
- 錄影模式：挑影格在 `core/video.py`（`select_frames`），GPU 量測在 `core/jpeg_gpu.py`，時間軸圖在 `core/plots.py`
  （`draw_timeline`），流程在 `steps/preprocess_video.py`；影像清單在 `core/image_table.py`。
- 「Laplacian 變異數」清晰度指標：Pech-Pacheco et al., ICPR 2000。
