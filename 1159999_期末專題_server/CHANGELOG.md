# 修改紀錄

格式依 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號依語意化版本。

## [未發布]

### 新增（教室重錄的路線與檢查表，2026-12-23）
- `docs/room_capture.md`、`docs/images/room_capture_route.svg`；PLAN.md 第 5.26 節補上兩個短測試的結果。只有文件，沒有改程式。
- README「教室場景」更換標定的步驟已過期（照做會覆蓋 table_001 使用的 `rig_20261214.yaml`），改成先確認備份、用新日期存檔。

### 新增（把地板壓平的計算模組，2026-12-23；測試通過，還沒有接到 cleanup）
- 計劃 PLAN.md 第 5.33 節。`core/floor.py`：地板平面擬合與判定、代表位置（GPU）、沿視線壓平、俯視深度。
- 測試 `tests/unit/test_core_floor.py`、`tests/gpu/test_gpu_floor.py`。
- 目前沒有任何步驟使用它，所有場景的輸出不變。接上 cleanup 與新參數等 park 的重建跑完。

### 修正（room_001 地板的洞，2026-12-23）
- `configs/scenes/room_001.yaml`：`crop_auto.room_y_min_m` −0.7 → −1.5，保留被重建在實際地板下方的地板（PLAN.md 第 5.26 節）。
  參數預設值、教室範本與其他場景不變。
- 同檔的導覽點改從「沙發區」開始（原本是「入口」，那裡的地板偏低、看得出凹陷）；順序不變，數字鍵跟著改。
- 同檔的 `measured.room_dims_m` 填入使用者提供的 10.95 × 8.74 × 3.00 m（只比較，不當門檻）。

### 新增（park_001、park_002 的場景檔與重建腳本，2026-12-23；待執行）
- 計劃 PLAN.md 第 5.32 節。`configs/scenes/park_001.yaml`、`park_002.yaml`、`scripts/rebuild_park.sh`（check / run / status）。
- 程式、門檻與參數預設值都沒有改。

### 新增（M11c-2：品質地圖頁面，2026-12-23；待驗收）
- 計劃 PLAN.md 第 5.31 節 O（使用者：「同意，照建議分級」）。「我的場景」新增「品質地圖」：俯視圖、每一格的數字與建議、到 3D 看那一格。
- 依點的大小分四級；原訂的「和實拍的差異」驗證沒有通過，不用來分級。物品場景只顯示相對大小，不分級。
- 可以從網站開始計算（`quality_map.MapRunner`，另一個程序、只用 CPU）。檢視器新增網址參數 `look=x,z`。

### 新增（M11c-1：看懂訓練與結果，2026-12-23；待驗收）
- 計劃 PLAN.md 第 5.31 節 O。工作頁：訓練曲線、8 個步驟的進度、預計完成的時刻、別人使用顯示卡的提醒、完成時的瀏覽器通知。
- 失敗說明 `#/problem/…`（`webui/failures.py`）：發生什麼事、有沒有可用的模型、建議的設定，可以直接重新排入。
- 版本比較 `#/compare/<場景>/<A>/<B>`：3D 左右滑動、相機同步（檢視器的 `pair=1`）；同一張測試照片的比較。
- `webui/quality_map.py`：品質地圖的計算與驗證。分級與頁面等驗證後再做（M11c-2）。
- 新網站不再把其他使用者的程式名稱送到網頁。
- `core/colmap_model`：新增逐張讀取的 `iter_images_bin`、`read_cameras_bin`、`read_points_xyz_bin`；`read_model_bin` 的結果不變。

### 新增（M11b：從錄影建立場景，2026-12-23；使用者看過：「網站正常」；實際重建與 Pi 下載待驗）
- 計劃 PLAN.md 第 5.31 節 N。新頁面 `#/new`：選錄影、自動檢查、描述、建立，之後接到原有的建立頁與排程。
- `webui/intake.py`（檢查、建立場景）、`webui/fetching.py`（從 Pi 下載）、`app_next/create.js`。
- 檢查沿用現有的門檻；沒有標準的項目（亮度、清晰度）只列數字。
- 新場景依相機與標定板高度帶入 `max_per_cam`、`table_y_m`、`room_y_min_m`（`scenes.new_scene` 的 `overrides`）。
- 第一次重建列出同類型場景實際花的時間；「我的場景」說明還沒選定版本的情況。

### 變更（M11a：新網站換成「掃描」風格，2026-12-23；使用者看過：「網站正常」）
- 計劃 PLAN.md 第 5.31 節 K（使用者：「捲動很順，請把這套外觀搬到正式頁面」）。後端與 API 沒有改。
- 選單改為 4 項：探索、我的場景、新增、工作；原理、挑戰、錄影資料、參數說明移到頁尾，網址不變。
- 每一頁分成幾段，一段一個畫面（`app_next/flow.js`）；背景是目前場景的點雲，全站共用（`world.js`、`cloud.js`）；
  準星、弧線與「特效」開關（`effects.js`）。
- 場景頁新增「清晰度」（地板上每個點的大小，由瀏覽器從目前的模型計算）與「地點」。
- 只有深色。
- 3D 檢視器（`web_next/`）換成同樣的外觀：載入畫面、按鈕、對話框、游標；地圖加上離標定板的距離圈，左下顯示目前距離。
  移動、擋牆、傳送與模型的畫面沒有改（使用者看過：「檢視器正常」）。
- 3D 檢視器的函式庫改放在 `web_next/vendor/`，沒有外部網路也能開；版本不變。
- 網站的時間改成瀏覽器的時區（`/api/` 回應加上標頭 `X-Gs3d-Utc-Offset`）；拍攝與標定的時間照原樣顯示。
- 移除 M9a 驗收用的場景 `p5b_test`（資料移到 `workspace/archive/`）。

### 新增（鏡頭移位提醒、訓練中途存檔與異常停止、標定板搜尋，2026-12-22）
- 計劃 PLAN.md 第 5.30 節（使用者：「按建議進行」）；起因是 room_001：RX1 錄影中逐漸偏了 2.4°–6.0°（第 5.29 節）。
- sfm：新檢查「鏡頭移位」（只警告）：每段錄影、每顆鏡頭相對 rig.yaml 的角度偏移（`rig_drift.csv`、`sfm.rig_drift_max_deg: 1.5`）。
- train：依影像數拉長的訓練在 25%、50%、75% 存檔並評估（`train.mid_evals: 3`、stats 的 `progress_eval`），中斷時保留最後的模型；
  模型壞掉時自動停止（`train.abort_when_broken: true`）。
- align：抽樣中看到板子的影像少於 `align.min_board_images: 20` 張時，其餘影像也找一遍。

### 變更（每個資料集用自己的標定；教室改用 bilagrid_aa，2026-12-22；單元測試、parity、GPU 測試通過）
- 計劃 PLAN.md 第 5.28 節（使用者：「可以，請你先做1、2」）。
- ingest 新增必要條件「拍攝時的標定與場景相同」：錄影記錄的標定時間和場景的 rig.yaml 不同時停止；
  沒有紀錄的 session 只提醒、不加檢查項目（box_001 不變）。
- 網頁新建場景時寫明 `rig_file`（依錄影當時的標定；沒有錄影時用目前的標定，並在 `rig_history/` 留一份）。
- `room_001`、教室範本的 `train_preset`：`room` → `bilagrid_aa`；設定組 `room` 保留，註明不建議使用。

### 新增（room_001 的導覽點，2026-12-22；使用者看過：「目前感覺還不錯」）
- `configs/scenes/room_001.yaml` 的 `viewer.tour`：9 個地點（入口、書櫃、標定板圓桌、沙發區、玻璃牆、高腳桌、橘色大樹、森林壁畫、吧台），
  都在可走範圍內、附近有同方向的實拍照片。重跑 export 後生效。

### 新增（M10e：豐富新網站的內容，2026-12-22；待驗收）
- 計劃 PLAN.md 第 5.27 節 J。內容都來自實際的錄影與結果；全部唯讀。
- 首頁：可以拖曳的「實拍 / 3D 模型」比較、探索進度、累計數字。新的「挑戰」（實拍還是模型？）與「原理」頁（製作過程、名詞小辭典）。
- 結果頁：多個角度的比較、每一步花多少時間。「參數說明」移到頁尾、建立頁與原理頁的連結。
- 新增 `webui/showcase.py`（測試視角依相機姿態轉正）、`app_next/showcase.js`；檢視器的探索紀錄加存探索度。
  測試：`tests/unit/test_webui_next_showcase.py`。

### 新增（M10c-1：新網站可以建立重建、排程、選擇版本，2026-12-22；待驗收）
- 計劃 PLAN.md 第 5.27 節 I。不修改流程會讀的現有程式與設定。
- 建立頁：選錄影、品質（標準 / 快速預覽）、調參數（預設是該場景目前的值）；自動找出從哪一步開始、預估時間。
- 排程：順序、暫停、最早開始時間、取消、停止、重新排入（接著沒完成的步驟）；伺服器持續空閒 15 秒才開始下一個。
- 版本：重建結果存成新版本，不更新 latest 與 `web/assets/`；在結果頁先看過，再按「使用這個版本」。
- 新增 `webui/rebuild.py`、`rebuild_run.py`、`schedule.py`、`versions.py`、`app_next/build.js`；
  `python -m gs3d_pipeline.webui.preview` 加 `--read-only`。測試：`tests/unit/test_webui_next_schedule.py`。

### 修正（room_001 的對齊，2026-12-21）
- `configs/scenes/room_001.yaml`：`align.max_images: 4800`（預設 300 張只抽到 3 張有板子）、
  `evaluate.table_y_m: -0.52`（由稀疏點的地板層量得，原本是目測值）。

### 新增（M10b：新網站的排程、結果、資料、參數說明頁，2026-12-20；驗收通過）
- 計劃 PLAN.md 第 5.27 節 H。只新增檔案；全部唯讀。
- `configs/param_help.yaml`：每個可調參數的白話說明（用途、調高 / 調低、建議範圍、影響、從哪一步重跑）。
- `webui/param_help.py`、`webui/phrases.py`、`webui/overview.py`；預覽伺服器加對應的 GET 路由。
- 測試：`tests/unit/test_webui_next_pages.py`（說明檔和 schema 的鍵必須完全一致）。

### 新增（M10a：新網站的探索介面與唯讀預覽，2026-12-20；待驗收）
- 計劃 PLAN.md 第 5.27 節（使用者：「同意，都照建議，開始寫 M10a」）。只新增檔案，現有網頁、檢視器與流程不變。
- 新檢視器 `web_next/`：全螢幕、真實顏色的俯視地圖、點擊傳送、地點、探索度、物品場景的飛行視角、環繞模式。
- 唯讀預覽：`python -m gs3d_pipeline.webui.preview`（預設 http://127.0.0.1:8091），首頁是場景卡片（`webui/app_next/`）。
- 測試：`tests/unit/test_webui_next.py`。

### 新增（M9c：讀取 B0397 四鏡頭相機的錄影，2026-12-19；待驗收）
- 細節計劃 PLAN.md 第 5.25 節（使用者：「同意，1–6 都照建議」）。USB 錄影與照片的輸出、檢查與門檻不變。
- ingest：`format_version: 2` + `mode: video` 讀 B0397 的錄影（每段一個 4 合 1 串流 `quad.mjpeg / quad.csv`）。
  - 新門檻 `ingest.video.min_fps_b0397: 4.5`；fps、掉幀以 4 合 1 串流判定（檢查名稱加「（B0397 4 合 1）」）。
  - 必要條件「4 格的位置（session.json 的 rect）」；不列「兩台錄影時間重疊」「對焦讀回與標定相同」；
    時鐘不是感光元件時間時警告。
  - manifest.csv 每張 4 列加 `crop`；segments.csv 的 cam 是 `quad`，加 Pi 的 `controls_mismatch, md_missing, restarts`；
    stats 有 `camera`、`quad`，沒有 `overlap_ratio`；縮圖總覽 4 格轉正。
- preprocess：整張 4 合 1 一起挑（任何一格模糊 → 整張不要；分數取最差的一格；去重複比 4 格），
  保留的格重新壓成 JPEG（品質 100、4:4:4）寫成 `images/cam<i>/<t_ms>.jpg`，4 格同名、同時間；早於 t0 的影格不用。
  新模組 `steps/preprocess_video_quad.py`；`core/jpeg_gpu.measure_jpeg_tiles`、`core/video.quad_scores`，
  `select_frames` 加選填的 `blur`。sfm（錄影不用 rig）、align（3 對相機間距，只警告）、train 不用改。
- evaluate：摘要的 B0397 錄影寫 4 合 1 的張數、fps、掉幀。
- 場景檔 `configs/scenes/table_002.yaml`（`rig_file: rig_history/rig_20261219.yaml`、`max_per_cam: 500`、`use_rig: false`）。
- 測試：`tests/unit/test_steps_quad_video.py`；`test_steps_quad.py` 拿掉「錄影不支援」的情況。
- 文件：docs/data_contracts.md 第 24 節、docs/steps/ingest.md、preprocess.md、sfm.md「B0397」、README「rig.yaml」。

### 新增（M9b：4 顆的 rig.yaml，2026-12-18；檢查通過 2026-12-18：707 單元測試、parity 20；實際 rig.yaml 待 Pi P5c 標定後驗收）
- 細節計劃 PLAN.md 第 5.24 節（使用者：「同意，四項都照建議，開始寫 M9b」）。USB 的判斷、檢查、門檻與 stats 不變。
- 場景檔新增選填鍵 `rig_file`：這個場景讀 `configs/` 底下指定的 rig.yaml（省略 = `configs/rig.yaml`）；
  路徑要在 `configs/` 內、檔案要存在；`--set scene.rig_file` 報錯。table_001 → `rig_history/rig_20261214.yaml`、
  box_001 → `rig_history/rig_20261202.yaml`；兩個範本加 `rig_file: null`。
- 標定比對（ingest、sfm 的 `select_rig_profile`）：設定檔的 `camera` 要和資料相同（沒有 = USB），B0397 時 `tiles` 也要相同；
  ingest stats 的 `quad` 加 `tiles`、preprocess stats 加 `tiles`。
- align：rig.yaml 的實測間距是 `{另一顆: mm}`（B0397）時，cam0 和每一顆各一項「相機間距尺度 cam0–cam<b>」（只警告，門檻不變）；
  stats 的 `baselines`，`baseline_err_pct` 取各對中最大。evaluate 的目標達成表說明跟著改。
- sfm：4 台的 rig 設定與外參一致性檢查照原本的程式（cam0 為參考）；補 4 台的測試，COLMAP 文件 rigs 確認可用 2 台以上。
- 測試：`tests/unit/test_rig_quad.py`；`test_steps_quad.py` 加 B0397 已標定的流程（sfm 使用 rig）。
- 文件：docs/data_contracts.md 第 23 節、docs/steps/ingest.md、sfm.md、align.md、README「rig.yaml」。

### 新增（M9a：讀取 B0397 四鏡頭相機的照片，2026-12-18，驗收通過 2026-12-18：695 單元測試、parity 20、p5b_test ingest / preprocess）
- 細節計劃 PLAN.md 第 5.23 節（使用者：「都照建議」）。USB 相機的 session 輸出、檢查與門檻不變。
- ingest：`session.json` 有 `format_version: 2` 時讀 B0397 的照片 session（每組一個 4 合 1 的 `quad.jpg`）。
  - `manifest.csv` 每組 4 列，多一欄 `crop`；`groups.csv` 多 Pi 讀回的 `exposure_us, analogue_gain, colour_gains`（只記錄）。
  - 不做「時間差比例」與「對焦讀回與標定相同」；新增必要條件「4 格的位置（session.json 的 rect）」。
  - 標定要有 4 顆、解析度 = 格才算（同 sfm），目前只警告、sfm 讓 COLMAP 自行估內參。
  - 縮圖總覽的 4 格依 `display_rotation` 轉正。stats 有 `camera`、`quad`，`image_size` = 格的大小。
- preprocess：B0397 的每組切成 4 格量測（規則與門檻不變），保留的格重新壓成 JPEG（品質 100、4:4:4）寫成
  `images/cam<i>/<組>.jpg`（不轉正），stats 的 `tile_jpeg` 記錄與原圖切格的 PSNR。sfm 以後不用改。
- 新模組 `core/quad.py`；`core/capture.py` 拆出 `measure_gray`（算法不變）。
- 文件：docs/steps/ingest.md、docs/steps/preprocess.md「B0397」、docs/data_contracts.md 第 22 節。
- `configs/scenes/p5b_test.yaml`：驗收用（Pi P5b 驗收時拍的 6 組），驗收後可刪。

### 新增（M7e：網頁走動模式，2026-12-16，驗收通過 2026-12-18：675 單元測試、parity 20、gpu 16、table_001 物體模式不變、教室模式瀏覽器確認；手機與 room_001 待補）
- 細節計劃 PLAN.md 第 5.22 節（使用者：「同意，都照建議」）。物品場景的網頁、網頁設定 json 與 .splat 不變；門檻不變。
- 教室場景（`type: room`）的網頁（`web/index.html`）：
  - 走動模式（預設）：眼睛高度固定；電腦 WASD / 方向鍵、滑鼠拖曳轉頭、Shift 加速；手機左下角搖桿、單指拖曳；
    用 `walkable.json` 擋牆與桌椅、沿牆滑動；沒有可走範圍時只限制在裁切框內。
  - 環繞模式（three.js OrbitControls）可以切換；導覽點；右下角小地圖（點一下移過去）；目前座標與「複製這個位置」。
- export：教室場景的網頁設定加 `type`、`room`、`walk`、`tour`，`walkable.json` 複製成 `<scene>_walkable.json`
  放進 `web/assets/` 與 `site/`（部署一起複製）；新檢查「可走範圍」「可走範圍與模型一致」「導覽點在可走範圍內」（都只警告）；
  `params.export.evaluate_run`（null = latest）。
- 場景檔 `viewer` 新增選填鍵 `eye_height_m`、`walk_speed_mps`、`fov_deg`、`tour`；`_template_room.yaml` 加上這些鍵。
- **行為改變**：`gs3d run export --no-latest` 不再更新 `web/assets/`（只產生 run 內的 `site/`；物品場景也一樣）。
- 文件：docs/steps/export.md「教室場景」、docs/data_contracts.md 第 21 節、docs/deploy.md、docs/api.md、README「教室場景」。
- **parity 比法改變**（2026-12-18 使用者同意）：export 的 `site/index.html` 原本要「M6a 的兩行換回原版後逐位元組相同」，
  M7e 把物品場景的程式移進 `else` 區塊後不可能相同；改成「原版的每一行（檔頭註解以外）都依原順序出現在新版」
  （新版只多出行，物品場景的程式一字不改）。`.splat`、網頁設定、stats 的比對不變。

### 新增（M7d：房間量測與平面圖，2026-12-16，驗收通過 2026-12-16：663 單元測試、parity 20、gpu 16、table_001 物體模式不變、教室模式試跑；room_001 待拍）
- 細節計劃 PLAN.md 第 5.21 節（使用者：「同意，六項都照建議，開始寫 M7d」）。物品場景的 evaluate 結果不變；
  其他步驟的做法、檢查與門檻不變；export 不改（M7e）。
- 場景 `type: room` 時 evaluate 不量物體，改量房間（新模組 `core/room.py`）：
  - 牆的方向：地板以上 0.3–2.0 m 的不透明高斯（抽樣 20 萬顆，固定種子）旋轉找百分位方框面積最小的角度；
  - 長、寬：轉正後 1–99 百分位；高：y 的 99 百分位 − 地板；與場景檔 `measured.room_dims_m` 比較，只列出。
  - 平面圖：裁切框內 5 cm 格點，地板以上 0.1–1.8 m 有 ≥ 5 顆不透明高斯 = 障礙（GPU 計數，沒有 GPU 時 NumPy）；
    可走 = 離障礙 ≥ 0.25 m 且和相機位置連通。
  - 輸出 `floorplan.png`、`room_check.jpg`、`walkable.json`；metrics / stats 的 `object` 為 null，另加 `room`；
    目標達成表的物體一項換成「房間尺寸誤差」（只列出）。
  - 檢查：找到房間（品質門檻）、房間尺寸（只警告）、相機位置在空地上（只警告）。
- `params.yaml` 的 `evaluate` 新增 12 個教室模式的鍵；場景檔新增 `measured.room_dims_m`（`_template_room.yaml` 預設 null）。
- 網頁與 catalog：evaluate 的產出與指標加上教室模式的檔案與鍵（只列存在的）。
- 文件：docs/steps/evaluate.md 教室模式一節、docs/data_contracts.md 第 20 節、README「教室場景」。
- 修正（驗收時發現）：平面圖只畫格點範圍內的相機（範圍外的會蓋到標題與比例尺）；測試的 ruff RUF059。

### 新增（M7c：教室的訓練設定組，2026-12-16，驗收通過 2026-12-16：639 單元測試、parity 20、gpu 15、table_001 試跑；table_001 的比較已執行，只當觀察，見 PLAN.md 開頭）
- 細節計劃 PLAN.md 第 5.20 節（使用者：「同意，三項都照建議，開始寫 M7c」）。門檻不變；sfm 不改。
- 場景檔新增選填鍵 `train_preset`：優先順序 `--set pipeline.trainer.preset` > 場景檔（含 `--set scene.train_preset`）
  > `pipeline.yaml`；在載入設定時決定，名稱錯誤時訊息指出場景檔。train_sweep 的各組照樣用各自的設定組。
- `pipeline.yaml` 新增設定組 `room`：MCMC 上限 300 萬顆 + 雙邊網格 + 抗鋸齒；`_template_room.yaml` 加 `train_preset: room`。
- train 的 stats：場景檔有 `train_preset` 時加 `preset_source`（`scene` / `--set`），沒有時與原本相同。
- 文件：docs/steps/train.md、train_sweep.md、architecture.md、data_contracts.md、README「教室場景」。
- 修正（驗收時發現）：單元測試的 `project` fixture 會沿用本專案 pipeline.yaml 的 `deploy.target_dir`，
  部署測試因此寫進使用者的部署資料夾；`tests/conftest.py` 改為把複製的 `target_dir` 設回 null。

### 新增（M7b：教室的自動裁切框，2026-12-16，驗收通過 2026-12-16：單元測試、parity、gpu、table_001 align 的框與原本相同；room_001 待拍）
- 細節計劃 PLAN.md 第 5.19 節（使用者：「同意，六項都照建議，開始寫 M7b」）。物品場景的框、stats、檢查圖不變；
  align、cleanup 的做法、檢查與門檻不變。
- 場景 `type: room` 的 `crop: auto`（`core/crop.py` 的 `auto_crop_room`）：x、z = 全部稀疏點的 0.5–99.5 百分位
  外擴 0.10 m；高度上限 = 框內點 y 的 99.5 百分位 + 0.10 m；底面固定板面下 0.05 m；稀疏點 < 1,000 時報錯。
  stats 的 `crop_auto` 記 `method: room`、框外點數、框比相機範圍多出的距離（`reach_m`）。
- `params.yaml` 的 `crop_auto` 新增 `room_xz_percentile`、`room_y_percentile`、`room_margin_m`、`room_y_min_m`、
  `room_min_points`（schema 檢查百分位範圍、底面 < 0）。
- `steps/_runs.py` 的 `crop_of`、`auto_crop_of_points` 依場景類型分開；align、train、train_sweep、cleanup、dense 傳入 `type`。
- `align_check.jpg`：框超出相機與板子的範圍時，圖的範圍擴大到包含框；寬度 > 3 m 時比例尺 1 m（否則 10 cm）。
- 文件：docs/steps/align.md、cleanup.md、data_contracts.md、README「教室場景」、`_template_room.yaml` 的註解。

### 新增（M8d：部署到 GitHub Pages，2026-12-16，驗收通過 2026-12-16：627 單元測試，table_001 部署到測試資料夾，網頁部署頁由使用者確認；push 到 GitHub 待建立儲存庫）
- 細節計劃 PLAN.md 第 5.18 節（使用者：「同意，六項都照建議，開始寫 M8d」）；從 M7e 提前。不改任何步驟的計算、檢查與門檻。
- `gs3d deploy --scene S [--run R] [--dry-run]`：把 export run 的 `site/` 複製到 `deploy.target_dir/<場景>/`
  （GitHub Pages 儲存庫的本機資料夾），更新首頁場景列表與 `gs3d_deploy.json`，export run 寫 `deploys.jsonl`；
  最後印出網址與 git 指令，push 由使用者執行。
- 部署前檢查：export run passed、`site/` 完整、不是匯入的 run；目標已設定、不在本專案或其他 git 儲存庫裡面；
  不覆蓋不是 gs3d 部署的資料夾；單檔 ≤ 100 MiB、網站 ≤ 1 GB（GitHub 的限制）、剩餘空間；任何一項沒過就不寫任何檔案。
- `configs/pipeline.yaml` 新增 `deploy:`（target_dir、base_url，預設 null）。
- 網頁：部署頁 `#/deploy`（試跑 → 確認部署 → 網址與 git 指令）；部署不排隊（同採用）；`GET /api/deploy`。
- export 的 log 提示改成 `gs3d deploy`。
- 文件：新增 docs/deploy.md；docs/webui.md 第 5 節、docs/api.md 第 6、8 節、docs/data_contracts.md 第 19 節、
  docs/architecture.md、README「部署到 GitHub Pages」。
- 測試：新增 `tests/unit/test_pipeline_deploy.py`。

### 新增（M8c 追加：網頁刪除場景檔，2026-12-16，驗收通過 2026-12-16：613 單元測試，網頁刪除由使用者確認）
- 細節計劃 PLAN.md 第 5.17 節（使用者：「同意，四項都照建議，開始寫刪除功能」）；M8 決定 5 加註此變更。
- 場景編輯頁最下面「刪除這個場景檔」：輸入場景名稱確認後，檔案移到
  `workspace/config_backups/scenes/<場景>/<時間>_deleted.yaml`（可複製回去復原）。
- 只能刪還沒有任何 run 或流程紀錄的場景；box_001、範本、有排隊或執行中工作的場景不能刪。run、incoming 的 session 照舊不刪。
- HTTP：`POST /api/scene-delete/<場景>`；`GET /api/scene-file/<場景>` 多回傳 `deletable`、`delete_reason`（docs/api.md 第 7 節）。

### 新增（M8c：資料集、從 Pi 下載、新建 / 修改場景，2026-12-16，驗收通過 2026-12-16：611 單元測試，網頁新建、修改、備份由使用者確認；Pi 下載待 Pi 能用時驗收）
- 細節計劃 PLAN.md 第 5.16 節（使用者：「同意，七項都照建議，開始寫 M8c」）。不改任何步驟的計算、檢查與門檻。
- `gs3d pi list [--json]`：Pi 上（讀 Pi 網頁的 `/api/files`）與伺服器上（`workspace/incoming/`）的 session、是否已下載 / 已匯入。
- `gs3d pi fetch --scene S --session X [--kind video|photo]`：以 rsync（ssh 金鑰、BatchMode）下載到
  `incoming/<場景>/.partial_<session>/`，成功才改名；已下載過時只補檔（不加 `--delete`）；下載前檢查是否已結束、剩餘空間。
- `configs/pipeline.yaml` 新增 `pi:`（host、user、ssh_port、web_port、data_root、timeout_s；沒有密碼）。
- 網頁：
  - 資料頁 `#/data`：伺服器上的 session（已匯入的 ingest run、「建立場景」或「執行流程」），
    Pi 上的 session（「下載」先預覽指令再確認，排隊後到工作頁）；
  - 新建場景 `#/scene-new`：由物品或教室範本建立，只改名稱、說明、設定檔、裁切框、物品尺寸，其他內容與註解照範本；
  - 修改場景檔 `#/scene-edit/<場景>`：YAML 文字 →「檢查」看驗證結果與差異 →「存檔」（比對 SHA-256、
    舊檔備份到 `workspace/config_backups/scenes/<場景>/`）；box_001 唯讀；場景有工作或 run 執行中時不能存；
  - 執行頁可帶入 session（`#/exec/<場景>/<session>`）。
- 排隊：下載有自己的佇列（一次一個），和 GPU 工作同時進行；要下載的 session 正被 GPU 工作使用時等待，反之亦然。
- 新檔：`adapters/pi.py`、`pipeline/datasets.py`、`webui/scenes.py`；`config/loader.load_config` 加 `scene_text`（驗證還沒存檔的場景檔）。
- 文件：docs/webui.md 第 4 節、docs/api.md 第 6、7 節、docs/data_contracts.md 第 18 節、docs/architecture.md、README。
- 測試：新增 `tests/unit/test_adapters_pi.py`、`tests/unit/test_webui_scenes.py`；`test_webui_jobs.py` 加下載的佇列。

### 新增（M8b：從網頁執行工作，2026-12-16，驗收通過 2026-12-16：566 單元測試；網頁試跑、cleanup 執行、進度更新由使用者確認）
- 細節計劃 PLAN.md 第 5.15 節（使用者：「同意，六項都照建議，開始寫 M8b」）。不改任何步驟的計算、檢查與門檻。
- 網頁只組 `gs3d` 指令並以子程序執行（流程、流程接續、單一步驟、試跑、採用），結果與在終端機執行相同：
  - 新頁：執行頁 `#/exec/<場景>`（流程、單一步驟的表單；能試跑的先試跑，其他先預覽指令，再確認執行）、
    工作頁 `#/jobs`、`#/job/<工作>`（狀態、指令、結束碼、相關的 run、輸出、停止 / 取消）；
  - 流程頁的「接續」（先試跑）、run 頁的「採用此 run」（取代 M8a 只顯示指令）。
- 排隊：流程與單一步驟一次一個，終端機啟動的 run 或流程也算；網頁伺服器重開後排隊的工作繼續。
- 停止：SIGINT 給整個 process group（同 Ctrl+C），30 秒後還沒結束送 SIGTERM；排隊中的直接取消。
- 工作紀錄 `workspace/jobs/job_*/`，全部保留（docs/data_contracts.md 第 17 節）。
- 新檔：`webui/jobs.py`（欄位檢查、紀錄、排隊、停止）、`webui/jobrun.py`（包裝程式，與網頁伺服器分開執行）。
- 安全：
  - 參數由表單欄位組成，後端逐項檢查：場景、步驟、上游 run、`incoming/<場景>/` 的 session、`--set`（同 config check）；
  - POST 一律要是 JSON、帶 `X-Gs3d: 1`、Host 是本機名稱，否則 403。
- 文件：docs/webui.md、docs/api.md 第 6 節、docs/data_contracts.md 第 17 節、docs/architecture.md 第 6 節、README。
- 測試：新增 `tests/unit/test_webui_jobs.py`（用真的包裝程式執行假的指令）。

### 新增（M8a：網頁介面（唯讀），2026-12-16，驗收通過 2026-12-16：524 單元測試，網頁由使用者確認；執行中進度於 M8b 驗收時確認）
- 細節計劃 PLAN.md 第 5.14 節（使用者：「同意，四項都照建議，開始寫 M8a」）。不改任何步驟的計算、檢查與門檻。
- `gs3d serve [--port 8090] [--host 127.0.0.1]`：Flask 網頁介面，只聽本機（`--host` 只接受 127.0.0.1、localhost、::1），
  從自己的電腦以 `ssh -L` 連線（docs/webui.md）。
- 新子套件 `webui/`（第 6 層，與 diagnostics 同層）：
  - `app.py`：只有 GET 路由（docs/api.md 第 5 節）；
  - `readers.py`：讀 run、流程、系統狀態，不依賴 Flask；
  - `static/`：單一頁面，原生 JavaScript。
- 頁面：
  - 場景列表、場景（步驟表、歷史 run、流程、未過的品質門檻）；
  - run（檢查表依必要條件 / 品質門檻 / 只提醒分色、摘要、檢查圖、數字、耗時、log、事件、執行中的進度）；
  - 流程、模型（嵌入現有檢視器）、系統（GPU、使用 GPU 的程式、磁碟、`gs3d doctor`）。
  - 有東西在執行時每 2 秒自動更新。
- 安全：
  - 不寫入任何檔案；
  - `/files/` 只送 jpg、png、csv、md、json、txt、log；
  - 路徑不能含 `..`、不能是絕對路徑；步驟、場景、run 要存在；
  - 由原資料夾匯入的 run（符號連結）照常可以讀。
- `gs3d doctor` 在網頁中以子程序執行（它會初始化 CUDA）。
- 相依套件：`pyproject.toml` 新增 `[web]`（flask>=3.0）與 package-data；`envs/gs3d.yml` 加 `flask==3.1.3`（已安裝，不用重裝）。
- 文件：新增 docs/webui.md；docs/api.md 第 5 節；docs/architecture.md 分層與第 6 節；README。
- 測試：新增 `tests/unit/test_webui.py`；`test_layering.py` 加 webui。

### 新增（M7a：教室場景的拍攝準備，2026-12-16，驗收通過 2026-12-16：500 單元測試、config check --all 通過）
- 計劃書 PLAN.md 第 5.12 節（M7 教室場景）、第 5.13 節（M8 伺服器網頁操作介面）（使用者：「同意，全部照建議，開始寫 M7a」）。
- `configs/scenes/_template_room.yaml`：教室範本（`type: room`、`profile: room`、`crop: auto`、錄影場景的訓練設定、
  站在板子旁的初始視角）。`capture_plan` 寫了拍攝要點：room 標定（板子約 1.2–2 m）、板子放地板且邊與牆平行、繞圈路線、
  白牆、光線、反光、先拍約 5 分鐘的測試資料。
- README：新增「教室場景」一節（拍攝重點、room 標定後 rig.yaml 的換檔與比對方式）；狀態表補上 M6d、M6e、M7、M8。
- 單元測試：`test_template_valid_after_rename` 兩個範本都檢查。
- 不改程式。M7b 完成前，教室的 `crop: auto` 仍是物品的做法。
- 驗收後補充（2026-12-16，使用者：之後會像桌子一樣分多次錄）：範本 `capture_plan` 第 12 點與 README 加上分段錄影的注意事項
  （段間不自動調整、不重新標定；每段頭尾繞板子；下一段從上一段結束處接著拍）。只改說明文字。
- 更正（2026-12-16）：範本、README、PLAN 的「燈全開」改成「燈光明亮穩定，會閃爍的燈要關掉」
  （Pi 專案 CLAUDE.md 第 2 節：燈光閃爍會在捲簾快門的畫面上造成浮動的暗色橫帶）。

### 變更（M6e：流程不因門檻停止、錄影場景整理，2026-12-16，驗收通過 2026-12-16：499 單元測試，parity 20、gpu 15 項通過；table_001 裁切框邊界 1.46% → 0.00%、挑影格 cam0 711 → 850）
- 計劃書 PLAN.md 第 5.11 節（使用者：「同意，七項都照建議，開始寫 M6e」）。門檻數值與判定方式都不變。
- **流程不因品質門檻停止**（docs/pipeline.md 第 2 節；使用者：「我期望不要因為門檻達不到就停止執行，只要輸出警告即可」）：
  - 檢查分「必要條件」（checks.json 的 `"required": true`；只在 True 時寫這個鍵）與「品質門檻」（其他）。
    必要條件：ingest 的有影像組 / 有錄影片段、影像檔案完整、SHA-256、SHA256SUMS；sfm 沒有模型；align 三角化角點數；
    train 的 gsplat 結束碼與 PLY、座標未正規化；cleanup 清理後高斯數；export 三項讀回。
  - `gs3d pipeline run`：只有品質門檻未過 → 警告、自動採用為 latest（manifest `adopted` 記 `by: pipeline`、
    `failed_checks`）、繼續；步驟狀態 `warned`；全部跑完狀態 `passed_with_warnings`、結束碼 0，摘要列出未過的項目。
    必要條件未過 → 照舊停止（結束碼 2）。多段錄影的 ingest 也一樣（每段各自判斷）。
  - 單獨的 `gs3d run` 不變（未過 → 結束碼 2、不更新 latest）。CLAUDE.md 第 3 節加註流程例外。
  - `gs3d pipeline status` 列出未過的品質門檻；`StepContext.check(required=)`、`adopt_run(by=, failed_checks=)`。
- **自動裁切框**（`core/crop.py`）：x、z 改用相機位置的範圍向內縮 `crop_auto.camera_inset_m`（0.05 m，新參數）；
  相機少於 2 個或內縮後沒有範圍時用原本的桌面點百分位。`crop_auto` 紀錄新增 `xz_source` 等鍵。手填框（box_001）不受影響。
- **evaluate 摘要**：錄影模式的 S6 / S7 改列錄影的指標（不再出現「None 組」）；多段錄影時 S6 每段一列，
  `metrics.json` 的 `runs.S6` 以逗號連接；流程自動採用的 run 顯示「未達門檻，流程自動採用」。只改文字，不改檢查。
- **挑影格的上限**（`core/video.grow_window`）：超過 `max_per_cam` 後，在最後兩個小窗長度之間二分搜尋 8 次，
  取 ≤ 上限中最多的。沒超過上限時結果不變。
- 錄影場景的 train 門檻維持 25 dB / 0.85 / 0.25（使用者決定；流程中未過只警告）。

### 新增（M6d：同一場景的多段錄影合併，2026-12-15，驗收通過 2026-12-16：486 單元測試，parity 20、gpu 15 項通過，單段結果不變，table_001 兩段合併跑完全流程）
- 計劃書 PLAN.md 第 5.10 節（使用者：決定 1–3 照建議）。照片模式與單段錄影挑出的影像不變。
- **preprocess**（docs/steps/preprocess.md「多段錄影」）：`--input-run` 可重複給（其他步驟仍只能一個）。
  - 合併前檢查：錄影模式、場景、profile、相機、影像尺寸、fps 設定、對焦讀回、rig.yaml SHA-256 相同，時間不重疊。
  - 時間軸：各段依 `session_summary.started`（沒有時 `session.json` 的 `created`）位移；檔名是合併後的毫秒。
  - 挑影格每段各自做，`max_per_cam` 以各段合計、各段同一個小窗一起加大（`core/video.select_frames_parts`）。
  - `images.csv` 新增 `session` 欄（舊檔讀成空白）、`frames.csv` 最後多一欄 `session`；
    stats 新增 `sessions`（單段也有一筆）、多段時 `input_runs`。
- **sfm**：依時間配對只在同一段內（`core/rig.time_pairs` 的 `sessions`）；stats 的 `sessions` 有各段註冊張數與位移。
- **align**：錄影模式 stats 新增 `sessions`（各段在模型中的張數、位移）。
- **train**：整段留出每段各自從該段開始起算（`session_windows`）；多段時 stats 的 `holdout.sessions`。
- **pipeline**：`gs3d pipeline run --source` 可重複；ingest 每段各一次，preprocess 合併；
  `request.sources`、`results.ingest.run` 以逗號連接；接續時這些 run 都還在且最後一個是 latest 才算完成。
- `runtime/context.StepContext.upstreams()`；manifest 的 `upstream.ingest.runs`。
- `configs/scenes/table_001.yaml`：`preprocess.video.max_per_cam: 850`（兩段合計約 1,700 張；決定 2）。

### 變更（第一份正式錄影 table_001 的準備，2026-12-14）
- `configs/rig.yaml` 換成 Pi 專案在 Pi 上的新標定（2026-12-14T13:52:53；object：對焦 130 / 145、內參 RMS 0.33 / 0.32 px、
  外參 0.86 px、間距 371.0 mm vs 實測 370.0 mm）。使用者同意方案 A。
  - 舊檔（box_001 拍攝時，對焦 150）原樣存為 `configs/rig_history/rig_20261202.yaml`。
  - parity 測試（front、back、sweep）改用 `tests/conftest.py` 的 `copy_parity_configs` 複製設定，rig.yaml 換成上述舊檔；
    比對的內容與門檻不變。
- 新增場景 `configs/scenes/table_001.yaml`（由錄影範本複製；3 本打開的書與相機腳架，沒有量尺寸；`crop: auto`）。

### 新增（M6b：錄影的位姿與訓練，2026-12-14，程式驗收通過：475 單元測試，parity 20、gpu 15 項通過，box_001 的 sfm、train 指令不變；實際錄影待 Pi 實機錄影後與 M6a 一起驗收）
- 計劃書 PLAN.md 第 5.9 節（使用者：「執行完畢，照建議」）。照片模式（box_001）的指令與 stats 不變。
- **sfm 錄影模式**（docs/steps/sfm.md）：
  - 讀錄影的 preprocess run（不再以錯誤結束）；每張要有 `t_s`；不使用 rig。
  - `colmap.matcher: auto`：object 場景且影像數 ≤ `exhaustive_max_images`（400）用 exhaustive，否則 sequential。
  - 錄影的配對清單：同一台前後 `time_overlap`（10）張 + 兩台 ±`time_cross_window_s`（1.0 秒）（`core/rig.time_pairs`）。
  - 迴路偵測：`colmap.vocab_tree_path` 預設為 COLMAP 官方 SIFT 詞彙樹的 URI（COLMAP 4.2.1 自動下載並快取）。
  - 外參一致性檢查改用「跨相機影像對」（`core/image_table.view_pairs`：照片 = 組；錄影 = 時間差 ≤ 5 ms 一對一）。
  - `--dry-run` 也寫出 `match_pairs.txt`。
- **align**：讀 sfm 的 `input_images.csv` 並存一份；相機間距尺度檢查依跨相機影像對，錄影模式 stats 另加
  `baseline_pairs`、`baseline_pair_dt_ms_median`（`params.align.baseline_pair_max_dt_ms`）。
- **train**（docs/steps/train.md）：
  - 錄影的整段留出（`core/holdout.py`、`params.train.video_holdout`）：測試段前後排除，另建重新命名的 `dataset/`，
    讓 gsplat 的 `--test-every` 切分剛好是整段留出。
  - 步數依訓練影像數放大（`steps_per_image`、`max_steps_scaler`；`adapters/gsplat.auto_steps_scaler`），預設不放大。
  - 訓練時間檢查可只警告（`max_minutes_warn_only`）。
  - 兩種模式都輸出測試清單 `test_views.txt`（data_contracts 第 16 節）。
- **下游**：cleanup、export、train_sweep、dense 依 train 的 `test_views.txt` 取測試視角（`steps/_runs.views_of_train`）；
  沒有清單的 run 依 `test_every` 重算（同原版）。train_sweep 兩組都有清單時要相同才比較。
- 錄影範本 `_template_tabletop.yaml`：訓練時間只警告、PSNR 25 dB、每張 200 步、倍率上限 20；`params.yaml` 預設不變。
- `runtime/layout.py`：align 的 `input_images.csv`；train 的 `max_steps_effective`、`holdout.*` 指標與 `test_views.txt`、`dataset/`。
- 測試：`test_core_holdout.py`（新）；`test_core_image_table.py`（`is_video`、`view_pairs`）、`test_core_colmap_db_rig.py`
  （`time_pairs`、錄影影像對）、`test_core_views.py`、`test_adapters_gsplat.py`（步數倍率、指令覆寫）、
  `test_steps_video.py`（sfm 錄影 `--dry-run`）、`test_steps_front.py`、`test_steps_back.py`（train 錄影留出、太短時退回、
  訓練時間只警告；照片模式的 `test_views.txt`）。
- 驗收時修正：train、align 的變數改名（mypy）；測試資料的模型名稱改成同 align；錄影的 `test_views.txt` 依攤平後的檔名排序。

### 新增（M6a：錄影匯入、挑影格，2026-12-13，程式驗收通過：447 單元測試，parity 20、gpu 15 項通過；實際錄影待 Pi 實機錄影後隨 M6b 驗收）
- 計劃書 PLAN.md 第 5.8 節（使用者同意：「同意，六項都照建議，開始寫 M6a」）。
- **共通整理（第 0 項）**：
  - 影像清單 `images.csv`（`core/image_table.py`；data_contracts 第 14 節）：preprocess 兩種模式都輸出；sfm 改用清單分組，
    存一份為自己 run 的 `input_images.csv`（sfm 原本的 `images.csv` 是註冊結果，不改）。沒有清單的舊 run 依檔名重建，結果同原版。
  - 板子厚度：`board.yaml` 加 `thickness_mm: 2.4`；`params.evaluate.table_y_m` 預設改成 `null`（charuco 場景 = −厚度，
    none = 0；`steps/_runs.table_y_of`，evaluate、dense 共用，來源寫進 log 與 summary.md）。範本拿掉 box_001 推得的覆寫；
    box_001 保留明確的 −0.0024（結果不變）。
  - 單元測試改用合成場景 `unit_scene`（`tests/conftest.py`），不依賴 box_001.yaml 的數值；實際設定檔另檢查合法。
  - ingest、preprocess 的 `run()` 拆成小函式（行為、檢查、stats 鍵不變）；匯入與標定比對移到 `steps/_import.py`。
  - 環境檔 `envs/gs3d.yml`、`envs/colmap.yml`；`tests/unit/test_environment.py` 比對已安裝版本。
  - `pyproject.toml` 的 ruff `src` 拿掉不存在的 `tools`；`.gitignore` 加 `*.egg-info/`。
  - 網頁 `web/index.html` 拿掉 box_001 預設場景：沒有 `?scene=` 時顯示提示。parity 的 `site/index.html` 比對把這兩行
    換回原版後逐位元組相同（決定 6）。
- **ingest 錄影模式**（`steps/ingest_video.py`；docs/steps/ingest.md 第 2 節）：
  - 匯入 Pi P3 格式的錄影 session（`seg_NNNN/cam<i>.mjpeg + .csv`），檢查索引、JPEG 結構、解碼（GPU nvJPEG 批次，
    不能解的那張改用 CPU 再試並記錄）、解析度、各片段 SHA256SUMS。
  - 每台每片段 fps、掉幀（算法同 Pi 端）、兩台重疊、片段空檔、未正常結束的片段；`manifest.csv`、`segments.csv`、縮圖總覽。
  - 門檻在 `params.ingest.video`：fps ≥ 24、掉幀 ≤ 1%、重疊 ≥ 95%。
- **preprocess 錄影模式**（`steps/preprocess_video.py`；docs/steps/preprocess.md 第 2 節）：
  - GPU 批次量測清晰度、曝光、差異小圖（`core/jpeg_gpu.py`），每台依 0.25 秒小窗取最清晰的一張，
    以局部中位數判斷模糊、去掉畫面沒變的（留較清晰的）、超過上限時加大小窗（`core/video.py` 的 `select_frames`）。
  - 輸出 `images/cam<i>/<毫秒>.jpg`（從 .mjpeg 原樣切出）、`images.csv`、`frames.csv`、`timeline.jpg`（`core/plots.py` 的 `draw_timeline`）。
  - 門檻在 `params.preprocess.video`：每台保留 ≥ 200 張；連續 5 秒沒有保留只警告。
- sfm 遇到錄影模式的 preprocess 以錯誤結束（錄影的 sfm 在 M6b 實作；M6b 已取消這個限制）。
- `runtime/layout.py`：ingest、preprocess、sfm 的 catalog 指標與產出加上錄影與清單的檔案。
- 測試：`test_core_video.py`、`test_core_image_table.py`、`test_steps_video.py`（合成錄影 session 端對端，含掉幀、fps、
  時間戳、損壞、SHA256SUMS、未正常結束、空檔）、`test_steps_runs.py`、`test_environment.py`（新）；
  `tests/gpu/test_jpeg_gpu.py`（GPU 與 CPU 量測一致）；`test_steps_front.py`（照片模式的 `images.csv`、sfm 的 `input_images.csv`）。
- 驗收時修正 ruff / mypy 指出的寫法（數值不變）；`pyproject.toml` 的 mypy 忽略清單加 `torchvision.*`。

### 新增（M6c：清理、量測、匯出，2026-12-13，驗收通過：395 單元測試，parity、gpu 測試沒有失敗；box_001 以 `--no-latest` 試跑三項功能）
- M6 計劃書（PLAN.md 第 5.6 節）使用者同意；Pi 暫時不能用，子階段順序改成 M6c → M6a → M6b。細節在第 5.7 節。
- **`crop: auto`**：場景檔 `crop` 可寫 `auto`（需要 `align.mode: charuco`），由 align 後的稀疏點計算裁切框
  （`core/crop.py`；參數在 `params.yaml` 新區段 `crop_auto`，不是門檻）。
  - align、train、train_sweep、cleanup、dense 共用 `steps/_runs.py` 的 `crop_of`，從同一個 align run 算出相同的框；
    evaluate 用 cleanup 記錄的框。
  - align 把框畫在 `align_check.jpg`；train 在訓練前先算，算不出來時不開始訓練。
  - 桌面點不足時停止並提示改用手填方框（align 只警告）。
- **多物體量測**：場景檔 `measured.objects: [{name, dims_mm}]`（與 `object_dims_mm` 擇一）。
  - evaluate 量所有 ≥ 100 顆的區域，以 scipy `linear_sum_assignment` 依尺寸一對一配對（`core/measure.py` 的 `match_objects`），
    每個物體一項檢查「物體尺寸：<名稱>」（門檻同 `max_dim_err_pct`）；多出來的區域只列出。
  - `components.csv` 加 `name, err_pct_max`；`metrics.json` 加 `objects`；`summary.md` 加「各物體」表；
    `measure_check.jpg` 配對到的區域畫綠框（只畫編號）。
- **export 裁減**：`export.trim_to_max_size: true`，.splat 會超過 `max_size_mb` 時依重要度只保留上限內的高斯
  （`core/splat.py` 的 `trim_count`），以只警告的檢查「裁減到大小上限」記錄捨棄比例；stats.json 加 `trim`。
- 新功能只在使用時才加鍵或欄位：box_001（手填方框、`object_dims_mm`、45.8 MB）的輸出與原版相同。
- schema：`crop` 接受 `auto`、`MeasuredObject`、`CropAutoParams`、`ExportParams.trim_to_max_size`；名稱重複、
  `objects` 與 `object_dims_mm` 同時寫、`auto` + `align.mode: none` 都在執行前報錯。
- 範本 `_template_tabletop.yaml`：`crop: auto` 與 `measured.objects` 的寫法、物體間距與桌面紋理的拍攝提醒。
- 測試：`tests/unit/test_core_crop.py`（新）；`test_core_measure.py`（配對）、`test_core_gs_ply_splat.py`（`trim_count`）、
  `test_config.py`（M6c 設定檢查）、`test_steps_back.py`（train / cleanup / dense 的 `crop: auto`、evaluate 多物體、export 裁減）。
  既有測試 `test_export_fails_size_keeps_web` 加 `trim_to_max_size=false`（測的是大小檢查不通過）。

### 新增（M5：實驗工具，2026-12-13，驗收通過：370 單元、20 parity、12 gpu 測試；box_001 sfm_sweep、train_sweep 短版本完成）
- 實驗步驟 `gs3d run sfm_sweep`、`gs3d run train_sweep`，移植自原資料夾 `tools/sfm_sweep.py`、`tools/train_sweep.py`。
  - 比較方法、比較表欄位、`sweep_state.json` 格式不變；原版的 sweep run 可以 `--resume`。
  - 說明在 `docs/steps/sfm_sweep.md`、`docs/steps/train_sweep.md`；`sweep_state.json` 見 data_contracts 第 12 節。
  - 各組以子行程執行 `python -m gs3d_pipeline run …`（`--no-latest`），以 manifest.json 的 `pid` 找出該組建立的 run。
  - 主要上游在第一組執行前解析一次，各組使用同一個 run。
  - sfm_sweep 新增 `--resume`。
  - 用語「盒子區域」改成「物體區域」（CSV 欄名不變）；md 標題用本專案的步驟名稱。
- `core/compare.py`：顏色仿射校正、遮罩外框、`nanmean`、裁切、K 縮放與影像縮小（原 train_sweep）。
- `core/plots.py`：`draw_sweep_compare`（原 train_sweep 的對照圖）。
- `runtime/commands.py`：`CommandResult.pid`。
- `runtime/layout.py`：兩個實驗步驟的 catalog 指標與產出。
- 測試：`tests/unit/test_core_compare.py`、`tests/unit/test_sweeps.py`（假的子行程）；
  `tests/parity/test_parity_sweep.py`（接續原版的 sweep run，不啟動子行程；比較表與原版相同，
  sfm_sweep 含「既有 latest」列，train_sweep 的 GPU 渲染欄位容許差 0.001）。
- 驗收時修正：ruff 3 項、mypy 2 項（只改寫法與變數名稱，結果不變）；接續訊息改成「沿用已完成的組：a、b」。
- 驗收方式：使用者決定不再以手動 Ctrl+C 驗收中斷與接續，改由單元測試與 parity 驗證（接續功能保留）。

### 新增（M4：流程與前端準備，2026-12-13，驗收通過：336 單元、18 parity、12 gpu 測試；box_001 從 ingest 經 adopt 接續到 export 完成）
- `gs3d pipeline run --scene … [--source …] [--from …] [--to …] [--dry-run]`：依序執行 ingest → export，
  未達門檻、錯誤、Ctrl+C 時停止；`--resume` 接續（略過 run 仍是 latest 的步驟）。說明在 `docs/pipeline.md`。
  - 開始前檢查（設定、範圍、`--source`、上游的 latest、COLMAP / gsplat / CUDA），錯誤一次列完。
  - 主要上游在本次流程中有執行時，以 `--input-run` 指定本次產生的 run。
  - 流程紀錄 `workspace/pipelines/<scene>/run_*/`（pipeline.json、status.json、events.jsonl、pipeline.log）與流程鎖。
- `gs3d pipeline status`：流程目前的狀態與目前步驟的進度。
- `gs3d runs adopt --scene … --step … <run>`：看過數據後採用未達門檻的 run（設為 latest，記錄在 manifest 或 imports.json）。
- `gs3d catalog [--scene …] [--json] [--output …]`：給前端的總表（data_contracts 第 11 節）。
  - 驗收時修正：`build_catalog` 回傳前用 `to_builtin` 轉成 JSON 型別（設定值的 tuple 改成 list），記憶體中的結果與 `--json` 一致。
- `runtime/layout.py` 的 `StepInfo` 加 `metrics`、`outputs`（catalog 列出的主要指標與產出）。
- manifest.json 加 `pid`、`adopted`；`runs list` / catalog 把行程已不存在的 running 顯示為 `interrupted`。
- `runtime/events.py`：事件類型與 status 欄位可由呼叫端擴充（流程紀錄用）；接著既有的 events.jsonl 往下編號。
- `runtime/logs.py`：`setup_logger` 可指定 logger 名稱與檔名（流程的 `pipeline.log`）。
- `steps/base.py`：`execute_step` 加 `on_start` 回呼。
- `core/gpu.py`：`release_cuda_cache()`。
- `gs3d run` 遇到同一場景的流程正在執行時印警告。
- 文件：`docs/pipeline.md`、`docs/api.md`（前端要讀的檔案）；data_contracts 第 2、3、7 節補充與新的第 10、11 節。
- 測試：
  - `tests/unit/test_pipeline.py`：假的步驟（注入 registry，經過真的 execute_step）測試順序、上游傳遞、未達門檻 / 錯誤 /
    Ctrl+C / 程式錯誤時停止、接續（含 adopt 後、手動改 latest、全部完成、設定改過）、開始前檢查、dry-run、流程鎖
    （含過期與其他主機）、interrupted 判斷、`runs adopt`、catalog；真的 ingest → preprocess 經 CLI 執行與接續。
  - `tests/unit/test_layout_paths.py`：每一步的 catalog 指標與產出都有定義。
  - `tests/parity/test_parity_back.py`（gpu）：`pipeline run --from cleanup --to export` 的 cleaned.ply、components.csv、
    .splat 與原版位元組相同。

### 新增（M3：後段步驟，2026-12-13，驗收通過：308 單元、17 parity、12 gpu 測試；工作區 train → export 全部完成）
- 步驟：`gs3d run train | cleanup | evaluate | export | dense`，移植自原資料夾 S10、S12、S11、S14、S11/dense，
  檢查、門檻、CSV 欄位、stats 鍵不變。說明在 `docs/steps/<步驟>.md`。
- `adapters/gsplat.py`：組 gsplat 訓練指令（`TrainPlan`，不執行就能比對）、`simple_trainer.py --help` 參數名稱檢查（新增）、
  訓練記錄解析、輸出檔位置、checkpoint 轉 PLY、縮小影像。
- `adapters/colmap.py` 加 `DenseCommands`（稠密重建的指令）。
- `core/gpu.py`：GPU 資訊；`core/plots.py` 加 train / cleanup / export / dense 的檢查圖；`core/pointcloud.py` 加距離統計。
- `steps/_runs.py`：讀 run 資料夾的共用小工具（板子外框、測試視角、渲染模式）。
- `ctx.upstream(step, ref=…)`：指定某一步的某個 run；`--dry-run` 支援 train、dense。
- 訓練與稠密重建的進度寫到 status.json。
- `web/index.html`：自原資料夾原樣複製。
- 測試：
  - `tests/unit/test_adapters_gsplat.py`：各設定組的指令（bilagrid_aa 與原版排列相同）、`--help` 比對、記錄解析、
    輸出檔位置、checkpoint 轉 PLY、縮小影像。
  - `tests/unit/test_adapters_colmap.py` 加 `DenseCommands` 與稠密重建的進度行。
  - `tests/unit/test_steps_back.py`：
    - 假的 `simple_trainer.py`（環境變數 `GS3D_FAKE_GSPLAT`）端對端執行 train，包含 dry-run、參數不符、沒有 GPU、訓練失敗、
      只有 checkpoint 等情況。
    - 合成資料上的 cleanup、evaluate、export、dense（`--reuse-dense` 與 `--dry-run`）；GPU 部分以 monkeypatch 關掉。
  - `tests/parity/test_parity_back.py`：與原資料夾 box_001 對照。
    - train：指令與原版 stats.json 的 `command` 逐字相同，且通過 gsplat `--help`。
    - cleanup（gpu）：cleaned.ply 位元組相同，PSNR 差 < 0.001 dB。
    - evaluate：metrics / stats / summary.md 相同，components.csv 位元組相同。
    - export（gpu）：.splat 與 site/ 位元組相同。
    - dense：`--reuse-dense` 的裁切點雲與網格位元組相同。
  - conftest 的 `PARITY_RUNS` 加 dense 的兩個 run；假 COLMAP 加稠密重建的參數。
- `gs3d run <步驟> --dry-run` 不支援的步驟，錯誤訊息列出支援的步驟（sfm、train、dense）。

### 新增（M2：前段步驟，2026-12-12，驗收通過：269 單元、11 parity 測試；工作區 sfm 0.803 px、align 通過門檻）
- 步驟：`gs3d run ingest | preprocess | sfm | align`，移植自原資料夾 S6–S9，檢查、門檻、CSV 欄位、stats 鍵不變。
  說明在 `docs/steps/<步驟>.md`。
- `adapters/colmap.py`：組 COLMAP 指令（`SfmCommands.planned()`，不執行就能比對）、`-h` 參數名稱檢查、mapper 記錄的 GPU 判斷。
- `core/`：
  - `capture`：session 檔案檢查、清晰度量測；
  - `colmap_db`：讀 COLMAP 資料庫；
  - `rig`：外參一致性、sequential 配對清單；
  - `alignment`：角點三角化、模型轉換；
  - `plots` 加縮圖總覽、相機軌跡圖、對齊檢查圖。
- `runtime/`：
  - `io` 加 `save_csv` / `load_csv` / `link_or_copy`；
  - `run` 加 `recorded_path`：stats.json 中的路徑，匯入的 run 以原資料夾為基準。
- `gs3d run <步驟> --dry-run`：只組指令、檢查參數名稱，不執行、不更新 latest，狀態 `dry_run`。目前只有 sfm 支援。
- 測試：
  - `tests/unit/test_core_capture.py`、`test_core_colmap_db_rig.py`、`test_core_alignment.py`、`test_adapters_colmap.py`。
  - `tests/unit/test_steps_front.py`：合成 session（10 組 × 2 台相機）端對端執行
    ingest → preprocess → sfm --dry-run，以及合成 sfm run 上的 align（`align.mode: none`）。
  - 假的 COLMAP（conftest 的 `fake_colmap`，只回應 `-h`）。
  - `tests/parity/test_parity_front.py`：與原資料夾 box_001 的 S6–S9 結果對照
    （CSV 逐位元組、stats.json、COLMAP 指令與原版 run.log 逐字、align 的模型檔）。
  - 既有測試補上 `save_csv` / `load_csv` / `link_or_copy`、`recorded_path`、`ws_rel`、dry-run 狀態。

### 新增（M1：核心模組，2026-12-12，驗收通過：214 單元、12 gpu、7 parity 測試）
- `core/`：自原資料夾 `common/core/` 移植，數值運算不變（對照表見 PLAN.md 第 5.1 節、docs/migration.md）。
  - `geometry`、`charuco`、`gs_ply`、`knn`、`measure`、`pointcloud`、`plots`、`views`：同名模組。
  - `colmap_model`（原 `colmap_txt`）：新增 `read_model_bin`，讀 COLMAP 二進位模型。
  - `render`（原 `gs_render`）：`render_mode_of(s10_run)` 改成純函式 `render_mode_from(stats, cfg_yml_text)`。
  - `splat`：原本在 `S14/export.py` 的 .splat 轉換，另加 `read_splat` / `write_splat`。
  - `images`：原本在 `io_utils.py` 的 `imread` / `imwrite`。
  - 讀 run 資料夾的部分（`test_views(s9_run)`、`board_outline_of_run`、`render_mode_of`）拆出純函式，讀檔留到 M3 的步驟。
- 測試：
  - `tests/unit/test_core_*.py`（CPU、合成資料）。
  - `tests/gpu/`（`pytest -m gpu`）：GPU kNN / 最近點 = 暴力法、單顆高斯渲染位置、點投影。
  - `tests/parity/`（`pytest -m parity`）：讀原資料夾 box_001 的結果（只讀），PLY、.splat 位元組相同，物體量測、模型、測試視角、渲染 PSNR 相同。
    路徑可用環境變數 `GS3D_PARITY_OUTPUT` 指定，找不到時跳過。
- pyproject：mypy 把 `imageio_ffmpeg`、`tensorly` 也視為 Any（`follow_imports = "skip"`）。

### 新增（M0：專案骨架，2026-12-12）
- 專案結構：`pyproject.toml`（src layout，CLI `gs3d`）、README、CLAUDE.md、CONTRIBUTING、NOTICE、docs/。
- `config/`：
  - pydantic schema 驗證 pipeline / params / board / rig / 場景設定。
  - 合併場景覆寫與 `--set` 後再驗證。
  - 記錄每個設定檔的 SHA-256 與合併後的雜湊。
- `runtime/`：
  - 工作區與專案路徑；步驟與輸出資料夾編號（沿用原資料夾）。
  - run 資料夾、`latest.txt`、原子寫入。
  - `manifest.json`、`status.json`、`events.jsonl`。
  - 品質檢查、例外與結束碼、子行程執行。
  - `StepContext`：取代原資料夾的 `common/core/step.py`。
- CLI：`gs3d --version`、`doctor`、`config check [--all] / show`、`runs list / import`、`run`（M2 起有步驟）。
  - 參數錯誤的結束碼為 1（argparse 預設 2，會和「未達門檻」混淆）。
- `steps/base.py`：步驟介面 `StepDef`（`run(ctx, cfg, args) -> stats`）與 `execute_step`；註冊表目前是空的。
- 設定檔：`configs/` 的數值同原資料夾（2026-12-12），結構差異見 docs/migration.md。
  - pipeline.yaml、params.yaml 的鍵在 schema 中都是必填，數值只放在 yaml 一處。
- 測試（`tests/unit/`）：檔案讀寫、run 管理與匯入、設定驗證（含錯誤訊息）、StepContext、子行程、CLI、步驟清單與路徑、分層檢查。
- `scripts/check.sh`：ruff lint、mypy、pytest（不含 gpu / parity）。

- `configs/rig.yaml`、`configs/board.yaml`：自原資料夾複製（2026-12-12）。

### 修正（M0 驗收時發現）
- 原子寫入的檔案權限：`tempfile.mkstemp` 固定建立 0600，改名後其他帳號讀不到；改為與 `open()` 相同（0666 去掉 umask）。
- 測試中 `pytest.raises(match=…)` 的字串改為跳脫寫法（ruff RUF043）。

### 與計劃書不同之處（M0 實作時決定，2026-12-12 使用者同意；見 PLAN.md 開頭）
- 分層順序 `core → runtime → config → adapters → steps → pipeline → diagnostics → cli`。
- 不使用 `ruff format`（保留對齊的行內註解）。
- 沒有 `CheckFailed` 例外（未達門檻由 `ctx.check()` 記錄）。
