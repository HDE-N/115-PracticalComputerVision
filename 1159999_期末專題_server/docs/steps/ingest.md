# ingest：匯入與完整性檢查（照片 / 錄影；原 S6）

```bash
gs3d run ingest --scene <scene> --source <Pi 下載的 session 資料夾>
gs3d run ingest --scene box_001 --source ../1159999_期末專題/data/box_001/20261202_175718 --set params.ingest.link_mode=copy
```

`session.json` 的 `mode` 決定模式：
- `scene`：照片（第 1 節，原 S6）。
- `video`：錄影（第 2 節，M6a）。

兩種模式共用匯入規則、SHA-256 與標定比對（`steps/_import.py`）。

## 1. 照片模式

### 目的

把 Pi 拍攝的 session 匯入工作區 `data/raw/<scene>/<session>/`，並做以下檢查：
- 逐張檢查影像是否完整（大小、SHA-256、JPEG 結構、能否解碼、解析度）。
- 確認拍攝條件與標定（rig.yaml）一致。
- 產生後續步驟使用的 `manifest.csv`。

原始資料只增不刪：
- 已匯入的檔案不覆寫。
- 同名但內容不同視為衝突，整批停止，不做任何變更。
- session 層級的 json（接續拍攝時 Pi 會改寫）的舊版移到 `_history/`。

### 輸入

- `--source`：內含 `session.json`、`session_summary.json`、`group_xxxxx/{cam0.jpg, cam1.jpg, group.json}`。
  - 相對路徑先找目前目錄，找不到再找專案根目錄。
  - 選用的 `SHA256SUMS`：Pi 上 `sha256sum` 的輸出，做傳輸前後的比對。
- 設定：`params.ingest`、`rig.profiles.<session 的 profile>`、場景的 `profile`。

### 輸出

| 檔案 | 內容 |
|------|------|
| `<工作區>/<ingest.raw_root>/<scene>/<session>/` | 原始資料。hardlink 模式下同一檔案系統用硬連結，否則複製 |
| `manifest.csv` | 每張影像；欄位：`group, cam, file, status, reason, bytes, bytes_expected, pad_bytes, sha256, jpeg_ok, width, height, raw_mjpeg, t_wall, skew_ms, retake, throttled, group_status, focus_readback, focus_calib` |
| `groups.csv` | 每組；欄位：`group, time, n_images_ok, skew_ms, skew_ok, retake, retake_reasons, throttled, temp_c, files_present, status, reasons` |
| `contact_sheet_pNN.jpg` | 縮圖總覽（每組 cam0 \| cam1；綠 = 正常、橘 = 待重拍、紅 = 有問題） |

stats.json 的鍵：
- `scene, session, profile, source, raw_dir, same_place, cameras, image_size`
- `n_groups, n_images, n_groups_ok, n_groups_retake, n_groups_bad, n_images_bad, n_images_missing`
- `skew_ms{mean,max,ok_ratio}, throttled_groups, duplicates, focus_mismatch, calibrated`
- `total_mb, mean_kb_per_image, pad_bytes_max, capture_first, capture_last, session_summary`
- `import{linked,copied,exists,updated}, extra_files_in_raw, sha256sums, contact_sheets`

`raw_dir` 相對於工作區（見 [data_contracts.md](../data_contracts.md) 第 8 節）。

### 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 有影像組 | > 0 組 | |
| 影像檔案完整（大小 = group.json、JPEG 結構、可解碼、解析度） | 有問題 0 張 | |
| 每組都有所有相機的影像與 group.json | 不完整 0 組 | `require_all_cams: false` 時 |
| 匯入後 SHA-256 / 硬連結驗證 | 不符 0 | |
| 與 Pi 端 SHA256SUMS 比對（有檔案時） | 不符 0、缺少 0 | |
| 時間差 ≤ `max_skew_ms` 的組比例 | ≥ `min_skew_ok_ratio` | |
| 解析度與標定相同、對焦讀回與標定相同 | 相同 | `require_calib_match: false` 時 |
| 拍攝時的標定與場景相同（session 有記錄標定時才有這一項，見下面） | 標定時間相同 | `require_calib_match: false` 時 |
| 設定檔已標定 | — | 是（沒有標定時） |
| session 設定檔 = 場景設定檔 | 相同 | `require_calib_match: false` 時 |
| Pi 標記待重拍的組、電壓 / 降頻旗標、完全相同的影像、session_summary.json、data/raw 中有來源沒有的檔案 | — | 是 |

必要條件（M6e，checks.json 的 `"required": true`；`gs3d pipeline run` 只在這些未過時停止，其他只警告，
docs/pipeline.md 第 2 節）：有影像組、影像檔案完整、匯入後 SHA-256 / 硬連結驗證、與 Pi 端 SHA256SUMS 比對、
拍攝時的標定與場景相同。

**每個資料集用自己的標定**（2026-12-22，PLAN.md 第 5.28 節；照片、錄影都檢查）：
- 拍攝當時的標定時間在 `session.json` 的 `rig_state`，場景的標定時間在 rig.yaml 設定檔的 `calibrated`；兩者要相同。
  重新標定後解析度、相機型號、4 格位置都不變，只有這一項看得出來。
- 不同時流程停止：在場景檔的 `rig_file` 指定拍攝當時的那一份（`configs/rig_history/`），再重跑 ingest。
- 沒有記錄標定的 session（照片、還沒標定時的錄影）只在 log 提醒，checks.json 沒有這一項。

JPEG 結構：這批 UVC 相機的影像在 EOI（FFD9）之後補 0 到 4 KB 對齊，屬正常；EOI 之後有非 0 資料才算損壞。

### B0397 四鏡頭相機（M9a，2026-12-18；PLAN.md 第 5.23 節）

`session.json` 有 `format_version: 2` 時是 B0397 的照片 session（格式見 [data_contracts.md](../data_contracts.md) 第 22 節）；
沒有這個欄位是 USB 相機（上面的說明，輸出與檢查不變）；其他值直接停止（結束碼 1）。

每組只有一張 4 合 1 的 `quad.jpg`，cam0–cam3（= RX0–RX3）各是其中 `cameras[].rect` 的那一格。ingest 不切格（raw 只保存 Pi 的原檔），
切格在 preprocess。和 USB 不同的地方：
- 輸入：`group_xxxxx/{quad.jpg, group.json}`；`session.json` 的 `quad`、`cameras[].rect` 不完整時停止（結束碼 1）。
- 每組檢查 `quad.jpg` 一次：大小 = group.json、SHA-256、JPEG 結構、可解碼、解析度 = `quad.size`。
- `manifest.csv`：每組 4 列（cam 0–3），`file` 都是 `group_xxxxx/quad.jpg`，最後多一欄 `crop`（`x,y,寬,高`）；
  `width, height` 是 `quad.jpg` 的解析度；`skew_ms, focus_readback, focus_calib` 空白（B0397 沒有）。
- `groups.csv`：沒有 `skew_ms, skew_ok`；最後多三欄 Pi 讀回的 `exposure_us, analogue_gain, colour_gains`（只記錄，不檢查，
  決定 4；Pi 已依讀回標記待重拍）。
- 完全相同的影像：以 `quad.jpg` 計（同一檔案的 4 格不算重複）。
- 縮圖總覽：每組 4 格依 `display_rotation` 順時針轉正（只給人看），各放在 `contact_thumb_width` 見方的格子中央。
- 標定：rig.yaml 的設定檔要是 B0397（`camera: B0397`）、`tiles` 和 session 的 `quad.tiles` 相同（M9b）、
  有 cam0–cam3、解析度 = 格的大小，才算已標定（同 sfm 的判斷，[data_contracts.md](../data_contracts.md) 第 23 節）；
  否則「設定檔已標定」只警告、說明原因（例：「是 USB 相機的標定」「4 格的位置…不同」），sfm 讓 COLMAP 自行估內參。
- stats.json：`camera: "B0397"`、`quad{size, tile, rects{cam<i>: [x, y, 寬, 高]}, display_rotation, tiles}`
  （`tiles` 是 M9b 加的，session 的 `quad.tiles`）；`image_size` = 格的大小；
  沒有 `skew_ms`。其他鍵同 USB。
  - `n_images` 與有問題 / 缺少的張數以相機計（一個 `quad.jpg` = 4 張）；`total_mb`、`mean_kb_per_image` 以檔案計（每個 `quad.jpg`）。

檢查（決定 3）：
- 不做「時間差 ≤ `max_skew_ms` 的組比例」（4 格是同一張畫面）與「對焦讀回與標定相同」（B0397 讀不到對焦），checks.json 不列。
- 新增「4 格的位置（session.json 的 rect）」：每格在畫面內、大小 = `quad.tile`、4 格不重複。必要條件（`required`）。
- 其他檢查與門檻同 USB。

## 2. 錄影模式（M6a）

### 目的

匯入 Pi 的錄影 session（格式見 [data_contracts.md](../data_contracts.md) 第 13 節），逐張檢查影格，並確認錄影品質：
- 每台每個片段的 fps 與掉幀；
- 兩台錄影時間的重疊；
- 片段是否正常結束、片段之間的空檔。

匯入規則同照片模式：只增不刪，同名不同內容整批停止。

### 輸入

- `--source`：內含 `session.json`（`mode: video`）、`session_summary.json`、`seg_NNNN/{cam<i>.mjpeg, cam<i>.csv, segment.json, SHA256SUMS}`。
- 設定：`params.ingest`（`decode_check`、`require_all_cams`、`require_calib_match`、`contact_sheet`…）與 `params.ingest.video`。

### 做法

1. SHA-256、匯入（同照片模式）；各片段的 `SHA256SUMS`（路徑相對於片段資料夾）與實際檔案比對。
2. 每個片段、每台相機：
   - 讀 `cam<i>.csv` 索引。`offset + bytes` 超過 `.mjpeg` 長度的列（停電時最後幾張）與寫一半的列不用，只警告。
   - 相鄰兩列必須首尾相接，否則是索引問題。
   - 依索引切出每張 JPEG：檢查結構（同照片模式），並批次解碼（`decode_batch` 張一批）。
     - 有 GPU 時用 nvJPEG（torchvision）；GPU 不能解的那張改用 CPU（OpenCV）再試，張數記在 `decode.cpu_retry`。
     - 解碼後檢查解析度 = `session.json` 的 `stream`。
3. 時間：`t_s` = (`t_ns` − `session.json` 的 `t0_ns`) / 1e9。
   - 每台每個片段算 fps 與掉幀，算法同 Pi 端：間隔 > 1.5 T 時掉 round(間隔 / T) − 1 張，T = 1 / 設定 fps。
   - 相鄰片段（編號連續）之間的間隔算在後一段；不相鄰（中間的片段被刪除）列為空檔，只警告。
   - 短於 1 秒的片段不判定 fps。
4. 重疊：所有相機都在錄的時間 / 任一台在錄的時間（各台各片段的 [第一張, 最後一張]）。
5. 縮圖總覽：每 `contact_every_s` 秒一列，各台取時間最近的影格。

### 輸出

| 檔案 | 內容 |
|------|------|
| `<工作區>/<ingest.raw_root>/<scene>/<session>/` | 原始資料（同照片模式） |
| `manifest.csv` | 每張影格；欄位：`segment, cam, frame, t_ns, t_s, offset, bytes, pad_bytes, status, reason, width, height` |
| `segments.csv` | 每片段每台；欄位：`segment, name, cam, frames, duration_s, fps, drops, drop_ratio, max_gap_ms, gap_from_prev_ms, gap_before_s, non_increasing, ended, frames_expected, n_beyond, n_bad_rows, holes, n_bad_frames, bytes` |
| `contact_sheet_pNN.jpg` | 縮圖總覽（每 `contact_every_s` 秒一格；兩台都有影格 = 綠） |

stats.json 的鍵：
- `mode: "video"`、`scene, session, profile, source, raw_dir, same_place, cameras, image_size, fps_setting`
- `t0_ns, clock, clock_check, n_segments, segments, duration_s`
- `n_frames, n_images`（= n_frames）、`n_frames_bad, n_frames_unused_index`
- `per_cam{cam<i>{frames,drops,drop_ratio,fps_mean,max_gap_ms,non_increasing,recorded_s}}, overlap_ratio, gaps`
- `unfinished_segments, throttled_segments, missing_files, index_problems, focus_mismatch, calibrated`
- `decode{checked,device,cpu_retry}, total_mb, mean_kb_per_image, pad_bytes_max, session_summary`
- `import{linked,copied,exists,updated}, extra_files_in_raw, sha256sums, contact_sheets`

### 檢查

門檻（2026-12-13 使用者同意，M6 計劃書第 5.6 節決定 3）在 `params.ingest.video`。

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 有錄影片段 | > 0 個片段、> 0 張影格 | |
| 影像檔案完整（索引、JPEG 結構、可解碼、解析度） | 有問題 0 張、索引問題 0、張數與 segment.json 相同 | |
| 每個片段都有所有相機的檔案 | 缺少 0 | `require_all_cams: false` 時 |
| 匯入後 SHA-256 / 硬連結驗證 | 不符 0 | |
| 與 Pi 端 SHA256SUMS 比對（各片段） | 不符 0、缺少 0、有 segment.json 但沒有 SHA256SUMS 0 | |
| 時間戳遞增 | 不遞增 0 次 | |
| 每台每個片段 fps | ≥ `min_fps`（24） | |
| 每台掉幀比例 | ≤ `max_drop_ratio`（1%） | |
| 兩台錄影時間重疊（2 台以上時） | ≥ `min_overlap_ratio`（95%） | |
| 解析度與標定相同、對焦讀回（`session.json` 的 `controls`）與標定相同、session 設定檔 = 場景設定檔 | 相同 | `require_calib_match: false` 時 |
| 每個片段都正常結束、索引超過檔案長度而不用的影格、片段之間的空檔、時鐘是 V4L2 緩衝時間、電壓 / 降頻旗標、session_summary.json、data/raw 中有來源沒有的檔案 | — | 是 |

另有「拍攝時的標定與場景相同」（2026-12-22，同照片模式的說明）。

必要條件（M6e）：有錄影片段、影像檔案完整、匯入後 SHA-256 / 硬連結驗證、與 Pi 端 SHA256SUMS 比對（各片段）、拍攝時的標定與場景相同。

### B0397 四鏡頭相機（M9c，2026-12-19；PLAN.md 第 5.25 節）

`session.json` 的 `format_version: 2` 且 `mode: video` 時（格式見 [data_contracts.md](../data_contracts.md) 第 24 節）：

- 每段讀 `quad.csv` / `quad.mjpeg`（一個串流），索引、SHA256SUMS、影格數的檢查同 USB；解析度要等於 `quad.size`。
- 時間：fps 門檻 `min_fps_b0397`（4.5；決定 3）；掉幀以 T = 1 / `quad.expected_fps`（200 ms）計，門檻 `max_drop_ratio` 不變。
  短於 1 秒的片段不判定 fps（同 USB）。
- 沿用 M9a / M9b：「4 格的位置（session.json 的 rect）」（必要條件）、標定比對（camera、tiles）。
- **不列**：「兩台錄影時間重疊」「對焦讀回與標定相同」（決定 5）、「時鐘是 V4L2 緩衝時間」（USB 的時鐘）。
  改成只警告的「時鐘是感光元件時間」（`clock: sensor`；`monotonic` 時時間戳較不準）。
- 只記錄：`segments.csv` 多 `controls_mismatch`、`md_missing`、`restarts`（Pi 的 segment.json）；
  stats 的 `camera`、`quad`（含 `frame_duration_us`、`tiles`）、`clock_check`；`per_cam` 只有 `quad` 一筆。
- 縮圖總覽：每 `contact_every_s` 秒一列，4 格依 `display_rotation` 轉正（同 M9a）。

## 程式來源

- 照片模式移植自原資料夾 `S6/ingest.py`。
- 計算的部分在 `core/capture.py`（檔案檢查）與 `core/plots.py`（縮圖總覽）；B0397 的 4 格位置與轉正在 `core/quad.py`（M9a）；
  錄影的索引、掉幀、重疊在 `core/video.py`，GPU 解碼在 `core/jpeg_gpu.py`。
- 流程在 `steps/ingest.py`（照片）、`steps/ingest_video.py`（錄影）；共用的匯入與標定比對在 `steps/_import.py`。
- 掉幀算法同 Pi 專案 `pi_rig/recorder.py`。
