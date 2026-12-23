# 1159999_期末專題_pi — 拍攝端（Raspberry Pi）

一個網頁整合即時串流、自動調整相機參數、拍照、標定、錄影與檔案管理。
伺服器端的分析程式在 `../1159999_期末專題_server/`。規則見 [CLAUDE.md](CLAUDE.md)，計劃與狀態見 [PLAN.md](PLAN.md)。

| 階段 | 內容 | 狀態 |
|------|------|------|
| P0 | 骨架、單一串流、狀態列、相機設定、自動調整 | 驗收通過（2026-12-13，Pi 4 實機） |
| P1 | 拍照、檔案管理 | 驗收通過（2026-12-13，Pi 4 實機；伺服器 ingest 延後到第一次實際傳輸） |
| P2 | 標定、重新標定、寫入 rig.yaml | 驗收通過（2026-12-14 Pi 實機：內參 RMS 0.33 / 0.32 px、外參 0.86 px、基線誤差 0.27%） |
| P3 | 片段錄影（每段最多 1 分鐘） | 驗收通過（2026-12-14 Pi 實機：2 段各約 4 分鐘，fps 29.84、掉幀 0、最高 73°C；連續 10 分鐘待日後確認） |
| P4 | B0397 四鏡頭相機的評估工具（即時預覽對焦、fps / 解析度測試；PLAN.md 第 9 節） | 完成（2026-12-18 Pi 實機執行，第 9.3.1 節） |
| P5a | 改用 B0397：相機、4 格串流、曝光 / 增益 / 白平衡、對焦的清晰度、顯示旋轉（PLAN.md 第 10.12 節） | 驗收通過（2026-12-18 Pi 實機：5 fps、10 分鐘重新啟動 0 次；曝光 8333 µs 消除燈光光柵；下排比上排晚約一幀） |
| P5b | 改用 B0397：拍照（`quad.jpg`、讀回檢查）、檔案頁的 4 格縮圖（PLAN.md 第 10.13 節） | 驗收通過（2026-12-18 Pi 實機） |
| P5c | B0397 的 4 顆標定（3 對外參、3 個基線、4 顆的 rig.yaml；PLAN.md 第 10.14 節） | 驗收通過（2026-12-19 Pi 實機：內參 RMS 0.22–0.30 px、外參 0.89–0.99 px、基線誤差 0.02–0.28%） |
| P5d | B0397 的錄影（`quad.mjpeg`）；刪除 USB 相機的程式（PLAN.md 第 10.15 節） | 驗收通過（2026-12-19 Pi 實機：19 段 1120 秒，每段 fps 5.0、掉幀 0、最高 71.1°C、電壓不足 0；時鐘 sensor） |
| P6 | 教室重錄前的修正：影像的明暗範圍、SSH 斷線不中止、錄影前提醒、錄影附上標定（PLAN.md 第 11 節） | 程式與單元測試已寫，尚未執行檢查與 Pi 實機驗收 |

P5d 起程式只支援 B0397，USB 相機的程式只留在 git 歷史（P5d 之前的 commit）。
檔案區照常可以瀏覽、下載、刪除以前的資料（USB 時的照片、標定、錄影照舊顯示；USB 時的 session 不能接續）。

## 安裝（Pi，系統 Python）

B0397 用 picamera2，它只裝在 Pi 的**系統 Python**（Debian 套件），所以 pi_rig 也改用系統 Python 執行，不用 conda 環境 rig。

```bash
sudo apt install python3-flask python3-opencv python3-yaml    # 第一次（需要 root，由使用者執行）
python3 -c "import cv2, flask, yaml, picamera2; print(cv2.__version__, flask.__version__)"   # 確認
```

需要系統指令 `i2cset`（i2c-tools，切換 HAT 模式）與 `vcgencmd`（Raspberry Pi OS 內建）；使用者要在 `i2c` 群組。

## 使用

```bash
conda deactivate                     # 有開 conda 環境時先關掉
cd 1159999_期末專題_pi
python3 -m pi_rig                    # 依 config/pi.yaml 開啟 B0397，套用 default_profile 的曝光、增益、白平衡
python3 -m pi_rig --profile object --port 8000
```

筆電瀏覽器開 `http://<Pi 的 IP>:8000`（查 IP：`hostname -I`），Ctrl+C 結束。

**SSH 斷線時程式與錄影會繼續**（P6），瀏覽器重新整理就能接著操作。
- 建議在 `tmux` 裡啟動（`tmux new -A -s pi`），重新登入後用同一個指令接回畫面。沒有 `tmux` 也能用。
- 沒用 `tmux` 而斷線後要關掉程式：重新登入，`pgrep -af pi_rig` 找到行程，再 `kill <PID>`。
  程式會先停止錄影、寫完檔案、關閉相機。不要用 `kill -9`。

- **同一時間只有一個分頁能看串流**：重新整理或在另一個分頁開啟時，新的接手，舊的停止（不會留下未釋放的連線）。
- **相機同一時間只能被一支程式開啟**：不要和 `tools/b0397_preview.py`、`tools/b0397_bench.py`、`rpicam-*` 同時執行。
- HAT 的 4 個座都要接相機；啟動時偶爾會逾時（Camera frontend has timed out），程式會自動重新啟動相機（最多 3 次）。
  執行中超過 2 秒沒有影格也會自動重新啟動，次數顯示在相機設定區。

### 畫面與相機設定（B0397）

- 串流是 4 格 2×2：上排 RX0、RX1，下排 RX2、RX3。每格依「顯示旋轉」轉正（只影響畫面，存檔的影像不轉）。
  - 相機設定區每格一個旋轉選單（0 / 90 / 180 / 270），選了立刻套用；按「儲存」寫入 `config/pi.yaml` 的 `quadcam.display_rotation`。
  - 4 合 1 畫面中哪一格是哪個 RX 寫在 `quadcam.tiles`；要改時先關掉 pi_rig，用 `tools/b0397_preview.py` 的單顆畫面確認。
- **4 顆共用**一組曝光時間、類比增益與白平衡（HAT 的限制）：
  - 曝光時間（µs）決定動態模糊，移動拍攝時要短（預設 8333）。上限是影格時間（100000 µs）。
    **用 8333 的整數倍**：台灣 60 Hz 電網的燈光每 1/120 秒閃一次，其他值在捲簾快門下會有光柵。
  - 增益 1–16；越高越亮，雜訊也越多。
  - 白平衡：「自動」會一直調整；「鎖定」固定在目前的值（拍攝中顏色不會漂移）。
- **對焦是手動轉鏡頭**：表格顯示每格的清晰度（中央一半區域，越大越清楚）與最高值，轉到接近最高值時停住；
  換一顆前按「清除最高值」。清晰度和畫面內容有關，不同格的數值不能直接比較。
  - 程式讀不到鏡頭的位置：**標定後鏡頭不能再轉**（建議用膠帶固定），轉了就要重新標定。

- 相機設定區的「色彩」要顯示 **sYCC**（影像的亮度是 0–255）；顯示別的會標成警告色，並在事件列出。
  - P6 之前拍的影像只用到 16–235：黑色偏灰、過曝的比例永遠是 0。換算：新的亮度約為（舊 − 16）× 255 / 219。
  - **P6 前後拍的影像不要放在同一個場景**；P6 之後第一次使用時，要用的設定檔請重新「自動調整」並「儲存」。

### 自動調整（增益與白平衡）

1. 畫面放有紋理的東西，照明調成拍攝時的狀態；先設好曝光時間。
2. 按「自動調整」，約 30 秒：
   - 白平衡：自動 2 秒後鎖定。
   - 增益：依序試 1、1.5、2、3、4、6、8、12、16，取「4 格亮度的中位數 100–150、過曝最多的一格 < 1%」中最小的增益。
3. 看結果與警告；沒問題就按「儲存」（二次確認），寫入 `config/pi.yaml` 的 `profiles.<設定檔>.controls`
   （曝光、增益、白平衡）與 `quadcam.display_rotation`。之後程式啟動時都用這組值。

也可以手動設定曝光與增益，再按「儲存」。

### 拍照

1. 「拍照」區輸入場景名稱（英數字、`_`、`-`；要和伺服器的 `configs/scenes/<場景>.yaml` 同名），按「開始拍照」。
   - 會先做儲存檢查，不通過就不開始。
   - 存檔位置：`<storage.root>/photo/<場景>/<YYYYMMDD_HHMMSS>/`。
2. 按「拍攝」或空白鍵拍一組：取按下後 B0397 的下一張 4 合 1 畫面，原樣存成 `quad.jpg`（4 顆同一張，不用挑同步）。
   每組都會檢查以下項目，不符合就標記「待重拍」，照片照樣保存，伺服器匯入後會剔除：
   - 這張的曝光、增益、白平衡（鎖定時）讀回和設定相差 > 2%，或讀不到這張的相機設定；
   - 電壓不足。
3. 按「結束拍照」：寫入 `session_summary.json` 與 `SHA256SUMS`（伺服器匯入時逐檔比對）。
   - 程式結束（Ctrl+C）時，開著的 session 會自動結束。
   - 已結束的 session 可以在「檔案」區「接續拍攝」，組號接著編；設定檔與曝光、增益、白平衡都要和這個 session 相同。

**拍照 session 開著時，不能自動調整、換設定檔、改曝光 / 增益 / 白平衡**：同一個 session 的外觀要一致。
顯示旋轉、「清除最高值」與「儲存」照樣可用（只影響畫面，或寫入不變的值）。

連續 3 組電壓不足時，這個 session 停止拍攝；請結束 session、檢查供電後再開新的。

格式（PLAN.md 第 10.13 節）：`session.json`（`format_version: 2`、`camera: "B0397"`、4 顆的切格位置 `cameras[].rect`）、
`group_xxxxx/{quad.jpg, group.json}`、`session_summary.json`。檔案區的縮圖依拍攝時的顯示旋轉排成 2×2，下載的是原始 4 合 1。
伺服器 M9a 起 `gs3d run ingest` 可以讀這個格式；USB 時的照片（`cam0.jpg`、`cam1.jpg`）照舊可讀。

### 錄影

B0397 的 4 合 1 JPEG（編碼器輸出，不解碼、不重新壓縮）依序寫入 `quad.mjpeg`，約 5 fps、每秒約 9.4 MB（10 分鐘約 5.6 GB）。
每個片段最多 1 分鐘（`record.segment_s`），時間到自動換下一段，直到按停止。

1. 「錄影」區輸入場景名稱，按「開始錄影」。以下情況會拒絕開始：
   - 儲存檢查不通過，或剩餘空間不足；
   - B0397 沒有影格；
   - 拍照或標定 session 開著。
   標定狀態不是「已標定」時只警告。
   以下情況會在錄影區提醒，按「開始錄影」時再確認一次，仍可以錄（P6）：
   - 白平衡是自動（錄影中顏色會變）；
   - 目前畫面的亮度不在 100–150（`tuning.brightness_min`、`brightness_max`）。
2. 錄影中：
   - 相機設定鎖定，也不能拍照、標定、自動調整；
   - 預覽降到 2 fps（`record.preview_fps`），也不計算 4 格的亮度與清晰度（減少 CPU 與溫度）；
   - 網頁顯示：
     - 目前片段與已錄秒數；
     - fps、掉幀、讀回不同的張數；
     - 剩餘空間與還能錄幾分鐘；
     - 溫度、電壓、警告。
3. 按「停止錄影」。
   - 影格收到時比拍攝晚約 0.35 秒，所以停止時會等最多 2 秒，讓按下停止前拍到的影格寫完。
   - 剩餘空間低於 `storage.min_free_gb` 或寫入失敗時會自動停止；程式結束時也會先停止錄影。

建議的拍攝方式（原資料夾 REFACTOR_PLAN 第 4 節）：
- 錄影前後用「拍照」各拍幾組標定板，確認相機沒被碰到；
- 慢慢移動（每秒不超過約 10–15 cm，轉彎更慢），或走走停停。
  - 下排（RX2、RX3）比上排晚約一幀（0.1–0.2 秒），移動時上下兩排拍到的位置不同。
  - 捲簾快門下移動快也會變形與模糊。
- 繞桌子 3 圈以上，高度不同；ChArUco 板平放在桌面；
- 拍攝期間場景不能動；
- 溫度接近 75°C 時（狀態列變紅），Pi 要加散熱。

**錄影格式**（`<storage.root>/video/<場景>/<session>/`，PLAN.md 第 10.15 節）：

```
session.json      mode: video、format_version: 2、camera: B0397、quad（格的位置、顯示旋轉）、cameras[].rect（切格位置）、
                  設定檔、曝光 / 增益 / 白平衡的設定與讀回、時鐘（sensor 或 monotonic）與檢查結果；
                  P6 起多 quad.colour_space（sYCC）與 rig_file
rig.yaml          開始錄影時的 config/rig.yaml（原樣複製，P6 起；沒有標定檔時沒有這個檔案）
seg_0001/
  quad.mjpeg      4 合 1 JPEG 依序相接（可用 VLC 或 ffplay -f mjpeg 播放）
  quad.csv        frame,t_ns,t_read_ns,offset,bytes
  segment.json    影格數、fps、掉幀、最大間隔、和上一段的間隔、讀回不同與對不到 metadata 的張數、相機重新啟動；
                  溫度、電壓旗標；結束原因
  SHA256SUMS      本片段各檔的 SHA-256（在片段資料夾內執行 sha256sum -c SHA256SUMS）
seg_0002/ …
notes.txt、session_summary.json
```

- `t_ns`：感光元件時間（SensorTimestamp，ns，和 `time.monotonic_ns()` 同一個時鐘）。
  開始時檢查不可用（例：比收到時間早超過 `record.sensor_lag_max_ms`）就改用收到時間，網頁警告。
  `t_read_ns`：程式收到影格的 `time.monotonic_ns()`。
- 掉幀：影格時間 T = 1 / `quadcam.expected_fps`（200 ms）。相鄰兩張間隔 > 1.5 T 時，掉幀數 = round(間隔 / T) − 1；
  比例 = 掉幀數 / (影格數 + 掉幀數)。
- 每張用這張的 metadata 比對曝光、增益、白平衡（鎖定時）：相差 > 2% 或對不到 metadata 只計數與警告，照樣寫入。
- 片段沒有 `segment.json` 表示沒有正常結束（例：斷電）。已 fsync 的部分（每 5 秒一次）可用；以 CSV 中 offset + bytes 不超過檔案長度的列為準。
- USB 時的錄影（`cam0.mjpeg`、`cam1.mjpeg`）在檔案區照舊顯示。

### 檔案

- **列表**：照片、標定、錄影 session，以及每個 session 的組數或片段數、待重拍數、大小、備註、是否已結束。
- **內容**：
  - 照片與標定：每組的曝光 / 增益讀回、待重拍原因、4 格合成的縮圖（USB 時是時間差與兩台縮圖），點縮圖看大圖。
  - 錄影：
    - 片段表：影格數、fps、掉幀、和上一段的間隔、讀回不同、溫度、電壓；
    - 每個片段第一張 / 最後一張的縮圖（B0397 是 4 格合成）。
- **下載**：單一檔案（原檔），包括錄影的 `.mjpeg` 與 `.csv`。
- **備註**：寫入 session 的 `notes.txt`。
- **刪除**：整個 session，要二次確認；開著或正在錄影的 session 不能刪。錄影也可以刪單一片段（二次確認，輸入片段名稱）。
- **傳到伺服器**：網頁顯示 rsync 指令，把 `<伺服器資料夾>` 換成伺服器上的位置後，在伺服器執行，例：
  ```bash
  rsync -av --progress <Pi 帳號>@<Pi IP>:/mnt/ssd/3dgs_capture/photo/<場景>/<session>/ <伺服器資料夾>/<場景>/<session>/
  gs3d run ingest --scene <場景> --source <伺服器資料夾>/<場景>/<session>
  ```

錄影的 rsync 指令相同（路徑是 `video/<場景>/<session>/`）。伺服器端讀取：USB 的錄影在 M6a；B0397 的錄影（`quad.mjpeg`）在 M9c（P5d 驗收後另寫）。

所有檔案操作都限制在 `<storage.root>/photo/`、`calib/`、`video/` 之內。標定 session 也列在檔案區（種類：標定）。

### 標定

P5c 起用 B0397：cam0–cam3 = RX0–RX3 的 4 格，以 cam0（RX0）為 rig 原點，和其他每一顆各算一對外參（3 對，不串接）。
標定和「格的位置（`quadcam.tiles`）+ 每顆鏡頭的對焦 + 支架上的位置」綁定：**標定後不能再轉鏡頭或移動相機**（改了要重新標定）。
鏡頭對焦與支架位置程式讀不到，只能靠人注意。
狀態列顯示目前設定檔的標定狀態：已標定 / 需要重新標定（USB 時的標定、相機數或解析度不同、`tiles` 改過）/ 未標定。

1. 先用游標卡尺量 RX0 到 RX1、RX2、RX3 的鏡頭中心距離（mm，3 個值）。
2. 「標定」區按「開始標定」：用目前的設定檔建立標定 session（`<storage.root>/calib/<設定檔>/<時間>/`）。
   拍攝期間相機設定鎖定。每組存一張 `quad.jpg`（同拍照）。
3. 拍 25–30 組 ChArUco，按「拍攝」或空白鍵，每組顯示 4 格的角點數（1/2 尺寸，只用於提示）。
   - 距離 0.4–0.9 m；
   - 板子輪流出現在畫面四角、邊緣、中央，並且要傾斜（30–45°）；
   - 盡量讓 4 格同時看到板子（cam0 和每一顆至少 5 組）；
   - **板子要放穩、完全靜止**：下排（RX2、RX3）比上排晚約一幀，板子在動時那兩對的外參會不準（這種組會被逐組剔除並建議重拍）。
4. 輸入 3 個實測間距，按「執行標定」（背景計算；每格全解析度偵測）。
5. 看結果：4 顆的 RMS、採用張數、角點分布圖（紅色格子是沒有角點的位置，要補拍）；3 對的外參 RMS、基線誤差；每組的誤差。
   - 外參表另顯示每一顆相對 cam0 的滾轉角與建議的顯示旋轉（只顯示並記在 rig.yaml，不自動改 pi.yaml）。
   - 誤差大的組可以「排除」：只記錄，不刪照片，排除後自動重算。也可以在同一個 session 補拍再算。
   - 每組的「cam<i>」連結：從 `quad.jpg` 切出該格、畫上角點，依顯示旋轉轉正。
   - **重新標定**：刪除這次標定的所有照片與結果，開新的 session 從頭拍（二次確認；已寫入的 rig.yaml 不受影響）。
6. 通過門檻後按「寫入 rig.yaml」（二次確認）：舊檔先備份到 `config/rig_history/`。
   門檻見 `config/calib.yaml`（不變）：4 顆內參 RMS < 0.5 px（各 ≥ 10 張）、3 對外參 RMS < 1 px（各 ≥ 5 組）、
   3 個基線誤差 < 2%（沒有輸入實測值的那一對只警告）。
7. 按「結束標定」。

`config/pi.yaml` 的 `rig_measured_baseline_mm` 是 `{1: …, 2: …, 3: …}`（RX0 到 RX1、RX2、RX3，mm；null = 沒有實測值），網頁上可覆寫。

計算、排除與寫入都只對「目前開著的標定 session」。程式重新啟動後，從檔案區對該標定 session 按「接續拍攝」，就能接著補拍與計算
（只能接續目前設定檔的標定 session）。

Pi 上寫入的 `config/rig.yaml`（與自動調整寫入的 `config/pi.yaml`）要回到倉庫時，在伺服器用網頁顯示的 scp 指令拿回來，再 commit；
之後 Pi 上執行 `git checkout -- config/` 再 `git pull`（先在 Pi 上用 `sha256sum` 確認倉庫裡的版本和 Pi 上的相同，否則會蓋掉新的標定）。
伺服器的 `configs/rig.yaml` 要另外換（2026-12-14 的 object 標定已換上）。
2026-12-17：倉庫的 `config/pi.yaml`、`config/rig.yaml` 已更新成 Pi 上 2026-12-14 標定後的版本（sha256 與 Pi 相同）。

## B0397 評估工具（`tools/`，PLAN.md 第 9 節）

Arducam B0397（4 顆 IMX477 + Camarray HAT）用的獨立工具，和 pi_rig 網頁無關。

**注意**：
- picamera2 只裝在**系統 Python**，執行前要 `conda deactivate`，用 `python3`。
- HAT 的 **4 個座都要接相機**才會輸出影像，就算只用其中 2 顆。
- HAT 用 Type-C 另外供電；接排線前要斷電。

```bash
conda deactivate
cd 1159999_期末專題_pi
python3 -m tools.b0397_preview                 # 即時預覽（12-bit、8 fps）：筆電開 http://<Pi IP>:8001，Ctrl+C 結束
# fps / 解析度測試，結果在 /mnt/ssd/3dgs_capture/bench/bench_<時間>/summary.md
# ① 掃 fps：不存檔，找出 HAT 穩定的最高 fps（超過模式上限的 fps 會合併，約 23 項 × 14 秒，約 6 分鐘）
python3 -m tools.b0397_bench --configs full,binned --encoders none --bit-depths 10,12 \
    --fps-list 6,8,10,12,14,20,30 --duration 10
# ② 測存檔：fps 用 ① 中重試 0、掉幀低的最高值（例：10）（4 × 2 項 × 約 18 秒，約 3 分鐘）
python3 -m tools.b0397_bench --encoders jpeg,mjpeg --fps-list 10
# 加上手動曝光，檢查是否鎖住
python3 -m tools.b0397_bench --configs full --encoders none --fps-list 8 --exposure-us 10000 --gain 2
```

**即時預覽（對焦）**：
- 上方按鈕切換「4 合 1」或單顆 RX0–RX3（切換時相機重新啟動約 1 秒）。
- 「放大」以某一格的中心裁切成 1:1 像素。
- 轉鏡頭時看表格的「清晰度」：越大越清楚，「最高」記錄到目前為止的最大值；轉到最高值附近停住。換一顆前按「清除最高值」。
- 4 合 1 的格子位置：0 左上、1 右上、2 左下、3 右下；對應哪個 RX 座，用單顆畫面確認。

**fps / 解析度測試**：
- 4 種設定（full、top、half、binned）× 位元深度 × fps × 3 種編碼器（none、jpeg、mjpeg），每項 15 秒。
- 每項記錄：感光元件 fps、掉幀、啟動重試次數、實際存檔 fps、每張大小、CPU、溫度、曝光與增益。
- fps 高時 HAT 啟動容易逾時（Camera frontend has timed out）：工具會自動重新啟動，最多 3 次；
  3 次都失敗會記錄錯誤，換下一項。
- 結果在 `bench_<時間>/summary.md`（表格）、`results.json`、`samples/`（每項第一張）。
- 只跑部分項目：`--configs full,top --encoders jpeg`。
- 結束時 HAT 會改回 4 合 1。

## 設定檔

| 檔案 | 內容 |
|------|------|
| `config/pi.yaml` | B0397（`quadcam`：感光元件模式、影格時間、JPEG 品質、4 格對應的 RX、顯示旋轉、固定的控制項）、設定檔（`profiles.<p>.controls`：曝光、增益、白平衡）、儲存位置（`storage`）、網頁、自動調整的參數、拍照（`capture`）、錄影（`record`）、標定板檔名與相機間距實測值。USB 相機的段落（`cameras`、`stream`、`controls`）P5d 起刪除；舊檔還留著時讀取會忽略 |
| `config/board.yaml` | ChArUco 標定板（複製原資料夾） |
| `config/calib.yaml` | 標定門檻（原資料夾 `params.yaml` 的 `calib` 段，數值不變） |
| `config/rig.yaml` | 標定結果（網頁「寫入 rig.yaml」更新；第一版複製原資料夾，對焦 150 時的標定）；`config/rig_history/` 是寫入前的備份 |

`storage.root` 要在 SSD 上；確認方式見 CLAUDE.md 第 3 節。

## 測試（伺服器，gs3d 環境）

```bash
cd 1159999_期末專題_pi
pip install flask                    # 第一次
ruff check .
python -m pytest
```

測試使用假相機（B0397 用假的 picamera2），不需要實際相機與 Pi。

## 程式來源

| 模組 | 來源 |
|------|------|
| `pi_rig/cameras.py` | 原資料夾 `common/pi_common.py`（decode_reduced、sharpness）；P5d 起只留共用的影格與影像函式（USB 的 Camera、v4l2 已刪除） |
| `pi_rig/config.py` | 原資料夾 `common/pi_common.py`（load_yaml）；P5d 起刪除 USB 的 wanted_controls、write_camera_controls |
| `pi_rig/quadcam.py` | 自行撰寫；picamera2（create_video_configuration、post_callback、JpegEncoder、Output；時間戳的算法依其原始碼 `Encoder._timestamp`）、Arducam CamArray 文件（HAT 模式切換）；啟動重試同 `tools/b0397_lib.py` |
| `pi_rig/tuning.py` | gain 的規則來自原資料夾 `S1/README.md` 第 4 步（P5a 改成類比增益、4 格合成；USB 的對焦掃描已刪除） |
| `pi_rig/system.py` | 原資料夾 `common/pi_common.py`（get_throttled、read_temp_c、read_mem_used_mb） |
| `pi_rig/calib.py` | 原資料夾 `common/pi_calib.py`（偵測、內參、外參、每組建議、分布圖、寫入 rig.yaml；計算方式不變，測試對照原版）與 `common/pi_common.py`（BoardCounter） |
| `pi_rig/photo.py` | 原資料夾 `common/pi_common.py`（pick_synchronized；只改 lambda 的變數綁定，測試對照原版結果相同）與 `S5/capture_rig.py`（拍一組、待重拍判斷、session 檔案格式） |
| `pi_rig/recorder.py` | 自行撰寫（原資料夾沒有錄影程式；保存原始 MJPEG 的規則來自原資料夾 `REFACTOR_PLAN.md` 第 4 節） |
| `pi_rig/stream.py`、`storage.py`、`files.py`、`app.py`、`web/index.html` | 自行撰寫（網頁的版面參考原資料夾 `S1/cam_web.html`；拍照的提示音同 `S5/capture_rig.py`） |
| `tools/b0397_lib.py`、`b0397_preview.py`、`b0397_bench.py` | 自行撰寫；picamera2（串流輸出參考其範例 `mjpeg_server.py`）、Arducam CamArray 文件（HAT 模式切換）；清晰度同 `pi_rig/cameras.py`，系統狀態用 `pi_rig/system.py` |
| 外部 | picamera2（JpegEncoder、Output、metadata 的 SensorTimestamp）、OpenCV（`imdecode`、`Laplacian`、ChArUco）、Flask、PyYAML、`i2cset`、`vcgencmd`。USB 時（P0–P3）另用 OpenCV V4L2 擷取與 `v4l2-ctl` |
