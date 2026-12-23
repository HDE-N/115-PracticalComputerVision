# 修改紀錄

格式依 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)。

## [未發布]

### 修正與新增（P6：教室重錄前的修正，2026-12-23；尚未執行檢查與實機驗收）
- **影像的明暗範圍**（`pi_rig/quadcam.py`）：設定 picamera2 時指定 `ColorSpace.Sycc()`。以前沒有指定，picamera2 對大於 720p 的錄影設定
  選 Rec709（亮度 16–235），JPEG 卻以 0–255 解讀，所以黑色偏灰、過曝比例永遠是 0。門檻不變。
  - 啟動後讀回實際的色彩格式：網頁相機設定區與 `session.json` 的 `quad.colour_space` 都有；不是 sYCC 時列為事件。
- **SSH 斷線**（`pi_rig/app.py`）：忽略 SIGHUP，程式與錄影繼續；啟動訊息印出行程編號（結束用 `kill <PID>`）。
- **錄影前的提醒**：白平衡是自動，或亮度不在 100–150 時，錄影區提醒、按「開始錄影」要再確認；照樣錄時寫進 session 的警告。
- **錄影附上標定**（`pi_rig/recorder.py`）：開始錄影時把 `config/rig.yaml` 原樣存成 session 的 `rig.yaml`，`session.json` 加 `rig_file`。
- 測試：以上各項（假相機）。測試與文件中的帳號、主機名稱、IP 改成佔位符或範例位址（資安規則見倉庫根目錄的 CLAUDE.md）。

### 驗收（P5d，2026-12-19 Pi 實機）
- 連續錄影 19 段、1120 秒、5605 張：每段 fps 5.0、掉幀 0、片段間隔 200 ms、最高溫度 71.1°C、電壓不足 0 次；
  時鐘用感光元件時間（延遲中位數 358.9 ms）；讀回不同、metadata 對不到、相機重新啟動都是 0。
  檔案頁的縮圖、播放、刪除片段、錄影中拒絕刪除、舊 USB 錄影都正常（PLAN.md 第 10.15 節實作紀錄）。

### 新增（P5d：B0397 錄影、刪除 USB 程式，2026-12-19；伺服器檢查通過：ruff 全過、pytest 159 通過）
- `pi_rig/recorder.py`：改成 B0397（PLAN.md 第 10.15 節）。
  - 一個寫入執行緒；每段 `quad.mjpeg`（4 合 1 JPEG 依序相接、原始 bytes）與 `quad.csv`（欄位同 P3：
    `frame,t_ns,t_read_ns,offset,bytes`）；`segment.json`、`SHA256SUMS` 照舊。
  - 時鐘（決定 1）：開始時用最近的影格檢查感光元件時間（都 > 0、遞增、比收到時間早 0–`record.sensor_lag_max_ms`），
    可用時 `t_ns` = 感光元件時間，否則用收到時間並警告；結果記在 `session.json` 的 `clock`、`clock_check`。
  - 每張的讀回（決定 2）：相差 > 2% 或對不到 metadata 只計數（`controls_mismatch`、`md_missing`）與警告，照樣寫入。
  - 停止時先等收到一張時間戳晚於停止時間的影格（最多 2 秒），按下停止前曝光的影格不會漏。
  - 相機重新啟動：記錄事件（片段的 `restarts`），收到新影格後比對讀回；中斷期間計入掉幀。
  - 掉幀依 `quadcam.expected_fps`（T = 200 ms）；讀取已錄片段時，USB 時代的 `cam<i>` 照樣可讀。
- `pi_rig/app.py`：錄影改用 B0397；錄影中預覽 `record.preview_fps`（2 fps）、不算 4 格統計（決定 3，狀態的
  `quad.stats_paused`）；時鐘改用收到時間時網頁警告。刪除 USB 相機的程式（`legacy_cams`、`read_controls`、
  狀態的 `legacy`、`not_yet`、`cameras`）。
- `pi_rig/cameras.py`：刪除 USB 相機（`Camera`、`open_cameras`、V4L2 等），只留共用的 `Frame` 與影像函式（決定 4）。
- `pi_rig/config.py`、`config/pi.yaml`：刪除 USB 的段落與函式（`cameras`、`stream`、`controls`、`wanted_controls`、
  `write_camera_controls`）；舊檔留著這些鍵時忽略。`record` 加 `preview_fps: 2`、`sensor_lag_max_ms: 1000`；
  `profiles.room`、`outdoor` 改成空的（用 `quadcam.default_controls`）。
- `pi_rig/files.py`：B0397 錄影片段的縮圖合成 4 格；片段的影格來源依 CSV 的檔名主幹（`quad` 或 `cam<i>`）。
- 網頁：錄影區啟用；fps 的顏色標示依相機（B0397 4.5、USB 24）；片段表加讀回不同、metadata 對不到、重新啟動。
- 測試：錄影改用假 B0397（片段、時鐘選擇與改用、停止時等在途影格、讀回計數、相機重新啟動、空間不足、寫入失敗、
  佇列滿、fsync、舊的 USB 錄影可讀）；刪除假 USB 相機與 USB 設定的測試。

### 驗收（P5c，2026-12-19 Pi 實機）
- 4 顆內參 RMS 0.27 / 0.30 / 0.29 / 0.22 px（25–26 張）；cam0 對 cam1–3 的外參 RMS 0.92 / 0.89 / 0.99 px；
  基線 383.9 / 414.8 / 359.9 mm，和實測 385 / 415 / 360 mm 差 0.28 / 0.05 / 0.02%，都達到門檻。
  `config/rig.yaml` 從 Pi 取回（4 顆、`camera: B0397`）。cam1 的顯示旋轉 180、建議 270，只記錄（PLAN.md 第 10.14 節）。
- 重新標定（刪除舊 session）、重新啟動後狀態列顯示「已標定」都正常（使用者確認）。
- 同日 16:07 重新標定（RX0 被動到：3 對的滾轉角都變約 3°、基線變約 8 mm），`config/rig.yaml` 換成新的
  （外參 RMS 0.95 px、基線誤差 0.14 / 0.28 / 0.75%；PLAN.md 第 10.14 節）。

### 新增（P5c：4 顆標定改用 B0397，2026-12-18；伺服器檢查通過：ruff 全過、pytest 161 通過）
- `pi_rig/calib.py`：
  - `session.json` 有 `format_version: 2` 時，每組的 `quad.jpg` 解碼一次、依 `cameras[].rect` 切格，每格全解析度偵測
    （快取鍵 `group_xxxxx/quad.jpg#cam<i>`）。USB（2 台）的計算與輸出不變（對照原版的測試照舊）。
  - 外參：cam0 和其他每一顆各一對（3 對）；基線：每對一個實測值；每對的問題前加「cam0–cam<i>：」。
  - 由外參算每一顆相對 cam0 的滾轉角與建議的顯示旋轉（只顯示、記錄）。
  - `summary.json` 的 `extrinsic`、`baseline`、每組的 `stereo` 改成以另一顆為鍵；另加 `camera`、`tiles`、
    `display_rotation`、`suggested_rotation`；`per_group_errors.csv` 每對 4 欄。
  - `rig.yaml`：`camera: B0397`、`tiles`、每顆的顯示旋轉與建議值；`stereo_rms_px`、`baseline_*` 以另一顆為鍵；不記對焦。
  - `rig_state`：改成 B0397 的條件（camera、4 顆、解析度 = 格的大小、tiles 相同）；USB 的對焦對照刪除。
  - 新增 `draw_tile_detection`（切格、畫角點、依顯示旋轉轉正）。
- `pi_rig/photo.py`：標定也用 `QuadShot`，每組 `quad.jpg` 以 1/2 尺寸解碼一次、4 格各數角點；
  刪除 `UsbShot`、`pick_synchronized`（USB 的拍照與標定不再使用）；USB 的 session 不能接續。
- `pi_rig/app.py`：標定不需要 USB 相機；實測間距 3 個值；角點圖切格；狀態列用新的 `rig_state`。
- `config/pi.yaml`：`rig_measured_baseline_mm` 改成 `{1: null, 2: null, 3: null}`（USB 時的 341.0 不適用）。
- 網頁：標定區啟用；3 個實測間距；4 顆內參表、3 對外參表（含滾轉角與建議旋轉）、每組 4 格 + 3 對；
  固定提醒「轉動鏡頭或移動支架後要重新標定」。
- 測試：合成 4 顆十字排列（一顆滾轉 90°、一顆上下顛倒、下排晚一幀的組）的標定照片；精度、剔除、滾轉角、
  rig.yaml、標定狀態、網址流程；USB 的拍照測試刪除，檔案測試改用假 B0397。

### 驗收（P5b，2026-12-18 Pi 實機）
- 拍照、讀回檢查、拍照中的鎖定、4 格縮圖與下載、接續、刪除都正常（使用者回報；PLAN.md 第 10.13 節）。

### 新增（P5b：拍照與檔案改用 B0397，2026-12-18；伺服器檢查通過：ruff 全過、pytest 165 通過）
- `pi_rig/photo.py`：`PhotoSession` 的相機部分拆成 `QuadShot`（B0397）與 `UsbShot`（USB，P5c 前標定仍用）。
  - 拍照取觸發後的第 1 張 4 合 1，原樣存成 `quad.jpg`。
  - 讀回檢查：這張的曝光、增益、白平衡（鎖定時）和設定相對差 > 2%，或對不到 metadata → 待重拍。
  - `session.json`：`format_version: 2`、`camera: "B0397"`、`quad`（尺寸、格位置、顯示旋轉等）、
    4 顆邏輯相機的切格位置 `cameras[].rect`、共用的 `controls`；`group.json` 記 `t_sensor` 與讀回值。
  - 接續：設定檔、曝光、增益、白平衡都相同才可以；USB 與 B0397 的 session 不能互相接續。
- `pi_rig/files.py`：B0397 照片的縮圖依 session.json 的格位置與顯示旋轉排成 2×2（`quad_thumbnail`）；每組加讀回值。
- `pi_rig/stream.py`：`compose_quad` 加 `box` 參數（縮圖不畫清晰度的框）。
- `pi_rig/app.py`：拍照改用 B0397，不需要 USB 相機；session.json 記目前畫面用的顯示旋轉。
- `config/pi.yaml`、`config.py`：`capture.controls_check: true`。
- 網頁：拍照區啟用；最近一組與檔案頁顯示 4 格縮圖與曝光 / 增益讀回。
- 測試：B0397 拍照（檔案格式、原始 bytes、讀回檢查、逾時、電壓不足、接續條件）、4 格縮圖的位置與旋轉、網頁流程。
- 伺服器的 ingest 還讀不了新格式（P5b 驗收後另寫伺服器計劃）。

### 驗收（P5a，2026-12-18 Pi 實機）
- 7 步通過 / 完成（PLAN.md 第 10.12 節）：5 fps、10 分鐘執行中重新啟動 0 次、重新整理後執行緒回到原值、
  `quadcam.tiles` 預設值正確、顯示旋轉 90 / 180 / 270 / 0、對焦、自動調整選增益 6；下排比上排晚約一幀（第 10.8 節）。
- 燈光光柵：曝光 10000 µs 時有、8333 µs（1/120 秒）時沒有 → `quadcam.default_controls` 的曝光改成 8333（使用者決定）。
- `config/pi.yaml`：取回 Pi 儲存的值（顯示旋轉、object 的曝光 8333 / 增益 6 / 白平衡）；註解更新（tiles 已確認、曝光原因）。
- 修正：`write_camera_controls`（USB）找 cameras 區塊結尾時，區塊後的註解行也保留（原本只保留空行）。
- CLAUDE.md：Pi 的套件版本、B0397 的燈光閃爍與曝光。

### 新增（P5a：串流與相機設定改用 B0397，2026-12-18）
- `pi_rig/quadcam.py`（新）：`QuadCamera`，picamera2 取 4 合 1 畫面（4056×3040 12-bit、影格時間 100 ms、實際 5 fps）、
  JpegEncoder 品質 90；啟動沒有影格就重試、執行中沒有影格就重新啟動；每張的感光元件時間與 metadata 對應；
  `set_controls` / `readback` / `wait_controls`（等 metadata 顯示新值）。純函式 `tile_rect`、`split_tiles`、`rotate` 等。
- `config.py`：`quadcam` 區塊的預設值與檢查、`quad_controls`、`write_yaml_value`（寫入一行 `鍵: {…}`，保留註解，讀回驗證）。
- `pi.yaml`：`quadcam` 區塊、`profiles.object.controls`（曝光 10000 µs、增益 4.0）、`tuning` 改成類比增益與白平衡、
  `web.preview_fps` 5。
- `tuning.py`：`QuadTuner`（白平衡自動 2 秒後固定 → 掃類比增益 → 4 格合成：亮度取中位數、過曝取最大）；刪 USB 的對焦掃描。
- `stream.py`：`compose_quad`（4 格排成 2×2、每格顯示旋轉、標清晰度與最高值），取代 `compose_preview`。
- `app.py`：`/api/quad/control`、`/api/quad/awb`、`/api/quad/rotation`、`/api/quad/peaks/reset`；`/api/profile`、
  `/api/tune`、`/api/save` 改成 B0397（儲存寫 `profiles.<設定檔>.controls` 與 `quadcam.display_rotation`）；刪 `/api/control`。
  拍照、標定、錄影改寫前（P5b–P5d）只能用 USB 相機（`legacy_cams`，單元測試用），Pi 上回覆「尚未改成 B0397」。
- 網頁：相機設定改成曝光、增益、白平衡、每格旋轉與清晰度表；自動調整的結果表；拍照、標定、錄影停用並顯示說明。
- 測試：`test_quadcam.py`（新，假的 picamera2）、`FakeQuad`；`test_tuning`、`test_stream`、`test_config`、`test_app` 改寫。
- 執行環境改成 Pi 的系統 Python（apt 安裝 Flask、OpenCV、PyYAML）；CLAUDE.md、README、requirements.txt 更新。

### 計劃（P5：pi_rig 改用 B0397，2026-12-18；待使用者同意第 10.11 節）
- PLAN.md 第 9.5 節：記錄使用者的決定（4 顆都用、方向不轉正、存 4 合 1 原始 JPEG、以 B0397 取代 USB 相機）。
- PLAN.md 第 10 節（新）：P5 計劃。系統 Python 執行、`quadcam.py` 取代 `cameras.py`、4 格的串流與顯示旋轉、
  共用的曝光 / 增益 / 白平衡、手動對焦的清晰度顯示、`quad.jpg` / `quad.mjpeg` 格式、4 顆標定（RX0 為原點）、
  上下兩排時間差的量測、伺服器需要的修改、P5a–P5d 子階段與 7 項待決定。

### 修正（P4：bench 的 top 裁切位置，2026-12-18）
- Pi 實測：輸出 4056×1520 時，影格 metadata 的 ScalerCrop 是置中的一塊 `(8, 776, 4056, 1520)`，不是整張感光元件；
  `top` 取它的上半，裁到畫面中間。
- `b0397_bench.py`：改用 `camera_controls["ScalerCrop"]` 的最大值（picamera2 手冊），啟動前設定；結果多記
  `scaler_crop_max`、`scaler_crop_frame`。`b0397_preview.py` 放大的基準也改用它。
- PLAN.md 9.3.1：記錄 bench 結果（實際 fps 是設定值的一半、mjpeg 不能用、全解析度最高約 5.9 fps）。
  重跑後：手動曝光鎖得住、top 裁切正確；相機在支架上的位置與對焦回報。9.5 第 1、4 項的建議依結果更新。

### 修正（P4：B0397 工具在 Pi 上卡住，2026-12-18）
- Pi 實測：fps 高時 HAT 啟動容易逾時（Camera frontend has timed out）；picamera2 不會自己重新啟動，
  預覽工具在 `capture_metadata` 一直等，畫面卡住。rpicam-hello 實測限制 8 fps 時各模式都沒有逾時。
- `tools/b0397_lib.py`：加 `start_with_retry`（3 秒沒有影格就停止再啟動，最多 3 次）、`parse_fps_list`、`fps_plan`、
  `frame_duration_us`；Markdown 表加位元、要求 fps、重試次數。
- `b0397_preview.py`：用 `start_with_retry`；畫面與 metadata 改在 post_callback 取得，不呼叫會等待影格的函式；
  預設改成 12-bit、8 fps（`--fps`）。
- `b0397_bench.py`：用 `start_with_retry`；加 `--bit-depths`（預設 12）、`--fps-list`（預設 `8,max`）、`--start-tries`；
  每項記錄要求的 fps 與重試次數；每項預設 15 秒。
- 測試：fps 清單、fps 計劃、重試（模擬啟動沒有影格）、新的表格欄位與預設值。
- PLAN.md 9.1～9.3、README、CLAUDE.md 第 2 節同步。

### 新增（P4：B0397 評估工具，2026-12-18；待伺服器檢查與 Pi 實機執行）
- `tools/`（新，和 pi_rig 網頁無關；系統 Python 執行，因為 picamera2 只在系統 Python）：
  - `b0397_preview.py`：即時預覽（埠 8001）。切換 4 合 1 / 單顆 RX0–RX3、1:1 放大，
    顯示每格清晰度與最高值、亮度、過曝、曝光、增益、溫度。用於手動對焦。
  - `b0397_bench.py`：fps / 解析度測試。4 種設定 × 3 種編碼器，記錄感光元件 fps、掉幀、存檔 fps、
    每張大小、CPU、溫度、曝光與增益；可加手動曝光，檢查是否鎖住。
  - `b0397_lib.py`：共用計算（不依賴 picamera2）。
- 測試：`tests/test_b0397_tools.py`（新）。
- `pyproject.toml`：ruff 的 src 與 isort 加入 `tools`。
- PLAN.md 第 9 節：B0397 的實測事實、兩個工具、相機方向的處理計劃（待使用者同意）。
- CLAUDE.md 第 2 節：加系統版本與 B0397 的事實。README：使用方式。

### 變更（設定檔同步，2026-12-17）
- `config/pi.yaml`、`config/rig.yaml` 換成 Pi 上 2026-12-14 標定後的版本（cam1 對焦 140 → 145；object 標定 2026-12-14，
  基線 371.0 mm）。換之前在 Pi 上用 sha256sum 確認，與伺服器 `workspace/incoming/pi_config/` 的副本位元組相同。
- README：同步設定檔前要先比對 sha256；更正「伺服器的 rig.yaml 目前不換」（伺服器已換上新標定）。
- 測試：`pi_yaml` fixture 的 rig.yaml 改用固定的 `tests/fixtures/rig_focus150.yaml`（換之前的 config/rig.yaml 原文，
  對焦 150 / 150），不再複製 config/rig.yaml；`test_calib_flow`、`test_photo.py` 的兩個測試（`test_session_files`、
  `test_retake_reasons`）的對焦改和 pi.yaml 的值比對，不寫死 140。
  檢查內容不變，只是讓「對焦不一致」的測試不受之後重新標定影響。

### 新增（P3：片段錄影，2026-12-13；2026-12-14 Pi 實機驗收通過）
- 網頁「錄影」區：開始 / 停止，顯示片段、fps、掉幀、剩餘空間與可錄分鐘數、溫度、電壓、警告。
- 錄影格式（PLAN.md 第 8.3 節）：`video/<場景>/<session>/seg_xxxx/{cam<i>.mjpeg, cam<i>.csv, segment.json, SHA256SUMS}`。
  - 原始 MJPEG 相接；CSV 欄位 `frame,t_ns,t_read_ns,offset,bytes`。
  - 片段邊界依影格時間戳切換，兩台在同一個邊界切換。
  - 時鐘：開始時判斷 V4L2 緩衝時間（`CAP_PROP_POS_MSEC`）是否可用，不可用時用 monotonic。
- 錄影中：預覽 5 fps；每秒檢查剩餘空間、溫度、電壓、相機重新連線（重新連線後重新套用控制項並讀回）；每 5 秒 fsync。
- 檔案區：種類加「錄影」；片段表、片段第一張 / 最後一張縮圖、刪除單一片段（二次確認）。
- `pi.yaml` 新增 `record` 段。
- 程式：
  - `recorder.py`（新）：`Recorder`、每台的寫入執行緒、片段檔案、時鐘判斷、掉幀計算、讀取片段影格。
  - `cameras.py`：`Frame` 加 `t_buf`（V4L2 緩衝時間）；`Camera` 加 `subscribe` / `unsubscribe`、`recent`。
  - `stream.py`：串流 fps 可以是函式（錄影中 5 fps）。
  - `photo.py`：種類加 `video`（檔案區用）；拍照 session 只接受 photo / calib。
  - `files.py`、`app.py`、`web/index.html`：錄影的網址、狀態、檔案區。
- 測試：`test_recorder.py`（新）；`test_files.py`、`test_app.py`、`test_stream.py` 加錄影的測試。
- 伺服器檢查（2026-12-13）：
  - 第一次：ruff 9 個（RUF046：`int(round(x))` 的 `int` 多餘，`round` 已回傳整數；拿掉 `int`，結果不變）；
    pytest 111 通過、1 失敗（`test_segments_index_and_files`：測試在 6.0 秒按停止，屬於第 4 段，
    程式依規則建立了空的第 4 段；測試的停止時間改成 5.5 秒，程式不改）。
  - 重跑：ruff 全過、pytest 112 通過。
- Pi 實機驗收（PLAN.md 第 8.7 節）：2026-12-14 使用者決定通過（2 段各約 4 分鐘：fps 29.84、掉幀 0、最高 73°C、
  時鐘 v4l2_buffer）；連續 10 分鐘的溫度待日後確認。

### 新增（P2：標定、重新標定，2026-12-13；2026-12-14 Pi 實機驗收通過：內參 RMS 0.33 / 0.32 px、外參 0.86 px、基線 371.0 vs 實測 370.0 mm）
- 網頁「標定」區：
  - 拍 ChArUco，每組顯示角點數；
  - 背景執行標定（移植原資料夾 `pi_calib.py`，計算方式不變）；
  - 每組誤差、排除、重新標定；
  - 寫入 `config/rig.yaml`，先備份到 `config/rig_history/`。
- 狀態列顯示標定狀態：對焦與標定時是否一致。
- `config/board.yaml`、`config/calib.yaml`、`config/rig.yaml` 複製自原資料夾，數值不變。
- `pi.yaml` 新增 `board_yaml`、`rig_measured_baseline_mm`（341.0）。
- 程式：
  - `calib.py`：移植 `pi_calib.py` 與 `pi_common.BoardCounter`；`write_rig_yaml` 加備份；新增 `rig_state`（對焦對照）。
  - `photo.py`：同一個類別處理拍照與標定（`kind`）；標定每組數角點，不標記待重拍（同 S5）。
  - `files.py`：列表與操作擴充到 `calib/<設定檔>/<session>`；開著的 session 以 (種類, 資料夾, session) 識別。
  - `app.py`：標定網址、背景計算、排除後自動重算、重新標定、寫入 rig.yaml、scp 指令；接續標定 `POST /api/calib/resume`。
  - `web/index.html`：「標定」區、狀態列與拍照區的標定狀態、檔案區顯示種類。
- 測試：
  - `synth_calib.py`：合成 ChArUco 照片（已知 K、畸變、兩台相對位置，16 組，其中 1 組故意配錯）。
  - `test_calib.py`：對照原版 `run_calibration`（summary 數值與輸出檔相同）、`rig_profile_from_summary`（只差 `source.tool`）、
    `BoardCounter`；合成資料的 fx / fy、基線誤差 < 0.5%；配錯的組第 1 輪剔除；排除；基線不符；寫入 rig.yaml 的備份與驗證；標定狀態。
  - `test_photo.py`、`test_files.py`、`test_app.py`：標定 session、檔案區的種類、標定的完整網址流程、重新標定。
- 伺服器檢查（2026-12-13）：
  - 第一次：pytest 93 通過；ruff 1 個（I001：conftest 中 import 後的註解前空 3 格，改成 2 格）。
  - 重跑 ruff：全過。
- Pi 實機標定（PLAN.md 第 7.6 節）：等使用者可以標定時再做。

### 新增（P1：拍照、檔案管理，2026-12-13，驗收通過）
- 拍照 session：在網頁開始、拍攝、結束、接續。
  - 格式同原資料夾 S5，伺服器 ingest 直接讀取；結束時另寫 `SHA256SUMS`。
  - 同步挑影格與待重拍的判斷移植自 S5。
  - session 開著時鎖定相機設定。
- 檔案管理：照片 session 的列表、內容與縮圖、下載單一檔案、備註、刪除整個 session（二次確認）、rsync 指令。
- `pi.yaml` 新增 `capture`、`power` 兩段，數值複製自原資料夾。
- 測試：
  - `test_photo.py`：`pick_synchronized` 對照原版（唯讀載入原資料夾，不寫 .pyc）、session 檔案格式、待重拍、電壓停止、接續。
  - `test_files.py`：列表、內容、路徑限制、縮圖、備註、刪除。
  - `test_app.py`：拍照與檔案的完整網址流程、程式結束時自動結束 session。
- 伺服器檢查（2026-12-13）：
  - 第一次：ruff 1 個（SIM105），pytest 4 個失敗。
    - 修正 API 回應的 `ok` 被 session 資訊的 `ok`（正常組數）蓋掉：改名為 `groups_ok` / `groups_retake`，`ok` 放最後。
    - 假相機的時間戳改以觸發時間為準：依序產生影格時，模糊運算讓第二台晚了約 190 ms。
  - 重跑：ruff 全過、pytest 76 通過。
- Pi 4 實機驗收（2026-12-13）：
  - 拍照（5 組、session 開著時鎖定相機設定）與檔案管理（列表、縮圖、下載、備註、刪除）正常。
  - 伺服器 ingest 由使用者決定延後到第一次實際傳輸。

### 新增（P0：骨架、串流、自動調整，2026-12-13，驗收通過）
- 專案建立：CLAUDE.md（規則、Pi 硬體事實、SSD 確認方式）、PLAN.md（計劃書，使用者 2026-12-13 同意）、README.md。
- `python -m pi_rig`：一個行程持有相機，Flask 網頁。
- 單一串流：同一時間只有一個連線送影格，新的連線接手，舊的在下一個影格結束。
- 狀態列：溫度、電壓旗標、記憶體、本行程 CPU 與執行緒數、串流連線數、儲存檢查、各相機 fps 與影像統計。
- 自動調整相機參數：每台各自調整 gain（亮度規則）與對焦（清晰度），固定並可儲存到 `config/pi.yaml`。
- 手動調整對焦與 gain、套用設定檔。
- 儲存檢查：根目錄存在且可寫、不在 SD 卡的根檔案系統上、剩餘空間足夠。
- 測試：假相機的單元測試（設定檔、儲存、串流、自動調整、網址）。
- 驗收紀錄（2026-12-13）：
  - 伺服器：pytest 45 通過；ruff 3 個 PTH 錯誤，已修正（`Path.exists`、`Path.replace`、`Path.stat`）。
  - Pi：SSD 確認，`storage.root` 維持 `/mnt/ssd/3dgs_capture`（CLAUDE.md 第 3 節）。
  - Pi：拍攝端換成 Raspberry Pi 4 Model B（8 GB）。第一次啟動時 cam0 的 by-path 不存在，
    已將 `pi.yaml` 的兩台相機路徑改成 Pi 4 的 USB 孔 1.3、1.4，並更新 CLAUDE.md 第 2 節的硬體事實。
  - ruff 重跑全過；pytest 45 通過。
  - Pi 4 實機：
    - 左右相機正確。
    - 串流連線：重新整理或開新分頁時短暫變成 2，隨後回到 1；執行緒數一直是 5；本行程 CPU 約 50%（100% = 一核）。
    - 自動調整（`tune_20261213_154541.json`）：
      - cam0 對焦 130、固定後清晰度為峰值的 100%；
      - cam1 對焦 140、99.8%；
      - 兩台 gain 0。gain 0 時亮度 140、136，但過曝 11.6%、10.6%（畫面有玻璃反光），所以各有 1 個過曝警告。
      - 使用者決定這一項以「功能正常」驗收（PLAN.md 第 5 節）。
    - 兩台 fps 約 30（Pi 4 兩台共用 USB 2.0，頻寬足夠）。
    - 儲存後重新啟動，讀回值相同（cam0 130 / 0、cam1 140 / 0）。
      倉庫的 `pi.yaml` 改成這組實測值，`test_config` 改成不依賴檔案裡的每台值。
    - SD 卡拒絕：使用者決定不實測，由單元測試，加上 Pi 上 SSD 判斷為「OK」驗證。
  - 改 `test_config` 後重跑：ruff 全過、pytest 45 通過。**P0 驗收通過。**
