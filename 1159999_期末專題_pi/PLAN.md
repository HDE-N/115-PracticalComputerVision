# 計劃書：拍攝端程式 `1159999_期末專題_pi`

> 狀態：**使用者同意（2026-12-13：「同意，六項都照建議，開始寫 P0」）。P0（骨架、串流、自動調整）2026-12-13 驗收通過（Pi 4 實機，第 5 節）。P1（拍照、檔案管理，第 6 節）使用者同意（2026-12-13：「同意，五項都照建議，開始寫 P1」），2026-12-13 Pi 實機驗收通過（第 6.6 節；伺服器 ingest 延後到第一次實際傳輸）。P2（標定，第 7 節）使用者同意（2026-12-13：「同意，六項都照建議，開始寫 P2」），程式與單元測試完成，2026-12-13 伺服器檢查通過（ruff 全過、pytest 93 通過）；2026-12-14 Pi 實機標定驗收通過（第 7.6 節：內參 0.33 / 0.32 px、外參 0.86 px、基線誤差 0.27%）。P3（錄影，第 8 節）使用者同意（2026-12-13：「同意，七項都照建議，開始寫 P3」），程式與單元測試完成，2026-12-13 伺服器檢查通過（ruff 全過、pytest 112 通過），2026-12-14 Pi 實機驗收通過（第 8.7 節：使用者決定通過；連續 10 分鐘的溫度待日後確認）**。
> 第 4 節的 6 項都採用建議值。
> 來由（2026-12-13 使用者）：
> 1. Pi 的程式單獨放在 `1159999_期末專題_pi`。
> 2. 要包含標定、錄影等功能，最後整合到一個網頁：拍攝、標定、錄影（一個片段最多 1 分鐘，自動存檔並開始新片段）、
>    即時串流、檔案讀寫刪等。單次標定結果不好時，要能重新標定（刪除舊資料）。
> 3. 檔案存到 Pi 的 SSD（實際情況之後再確認，先寫 CLAUDE.md）；錄完後由使用者把影片傳回伺服器分析，可能有多個片段。
> 4. 功能盡量簡約；只允許單一網頁串流（避免重新整理後，原本占用的資源沒有釋放）。
> 5. 自動調整對焦等參數：自動判斷影像清晰度，取清晰度最高的參數後儲存並固定；兩台相機的參數可能不同（第 2.4 節）。

---

## 1. 範圍

**要做**（全部在同一個網頁）
| 功能 | 內容 |
|------|------|
| 即時串流 | 兩台相機並排的預覽；顯示 fps、亮度、過曝比例、中央清晰度 |
| 自動調整相機參數 | 每台相機各自調整：對焦取清晰度最高的值，gain 取亮度合適的最小值；調整後固定，並儲存到 `pi.yaml`（二次確認）。兩台的值可以不同（第 2.4 節） |
| 相機設定 | 套用 `pi.yaml` 的控制項與對焦設定檔；也可以手動微調對焦值與 gain |
| 拍照 | 兩台同步拍一組（挑時間差最小的影格），格式同原資料夾 S5，伺服器 ingest 可直接讀 |
| 標定 | 拍 ChArUco 組 → 在 Pi 上計算內參與外參 → 顯示誤差、可排除壞組 → 通過後寫入 `rig.yaml`；結果不好時**重新標定**（刪除這次的照片與結果） |
| 錄影 | 兩台同時錄；**每個片段最多 1 分鐘**，時間到自動存檔並開始下一段，直到按停止 |
| 檔案 | 瀏覽 session / 片段、預覽縮圖、下載單一檔案、寫備註、刪除（二次確認）；顯示傳到伺服器的 rsync 指令 |
| 狀態 | 溫度、電壓旗標、SSD 剩餘空間、記憶體；錄影時另顯示片段編號、長度、各台 fps 與掉幀 |

**不做**：GPIO 按鈕與蜂鳴器、終端機鍵盤操作、上傳檔案、多人同時操作、帳號密碼（只在區網內使用）、自動關機（需要 root）。

## 2. 架構

```
1159999_期末專題_pi/
├── CLAUDE.md、PLAN.md、README.md、CHANGELOG.md
├── requirements.txt          numpy、opencv-python-headless、PyYAML、Flask（Pi 的 conda 環境 rig 已有）
├── config/
│   ├── pi.yaml               相機、控制項、對焦設定檔、storage、錄影與網頁設定（由原資料夾 config/pi.yaml 複製，加 storage、record）
│   ├── board.yaml            ChArUco 板（複製）
│   ├── calib.yaml            標定門檻（原資料夾 params.yaml 的 calib 段，數值不變）
│   └── rig.yaml              標定結果（寫入前備份到 config/rig_history/）
├── pi_rig/                   Python 套件
│   ├── app.py                Flask 網頁與 API；python -m pi_rig 啟動
│   ├── cameras.py            相機執行緒、控制項（移植自原資料夾 common/pi_common.py）
│   ├── tuning.py             自動調整：對焦掃描、gain 掃描、寫回 pi.yaml（對焦移植自 pi_common.software_autofocus）
│   ├── stream.py             單一串流：合成預覽、接手與釋放
│   ├── photo.py              同步拍一組（照片與標定共用，移植自 S5/capture_rig.py）
│   ├── calib.py              Pi 端標定（移植自 common/pi_calib.py，計算方式不變）
│   ├── recorder.py           錄影：每台一個寫入執行緒、片段切換、時間戳
│   ├── files.py              檔案管理：session 列表、內容、縮圖、下載、備註、刪除（P1）
│   ├── storage.py            根目錄檢查、路徑限制、剩餘空間、fsync 寫檔
│   └── system.py             溫度、vcgencmd get_throttled、記憶體
├── web/index.html            單一頁面（原生 JavaScript，不用前端框架）
└── tests/                    單元測試（假相機，不需要實際相機）
```

- 一個行程：啟動時開相機，各功能共用；**同一時間只做一件事**（拍照、標定計算、錄影互斥），網頁按鈕依狀態停用。
- 原資料夾的程式碼**複製後修改**並標註來源；原資料夾不改。
- 移植的計算（同步挑影格、自動對焦、標定）結果要和原版相同：單元測試以原版的合成資料測試對照。

### 2.1 單一串流
- `/stream` 每次連線分到一個新的序號；只有最新序號的連線會繼續送影格，舊連線在下一個影格就結束並釋放。
  重新整理或開第二個分頁時，舊的畫面停止，新的接手。
- 預覽在伺服器端合成：兩台各取最新影格，以 `IMREAD_REDUCED_COLOR_4` 縮小解碼後並排，壓成小 JPEG。
  預設 10 fps，錄影中降到 5 fps（錄影本身不解碼，CPU 主要花在預覽）。
- 沒有連線時不做任何解碼。

### 2.2 錄影格式（第 4 節決定 1 已同意；欄位細節見第 8.3 節）

每台相機每個片段一個檔案：MJPEG 影格依序接在一起（`.mjpeg`），另存一份索引 CSV。
- 原始 bytes 不變。ffmpeg（`-f mjpeg`）與 VLC 可以直接播放；伺服器依索引無損切出每一張 JPEG。
- 檔案數少（1 分鐘 2 台 = 4 個檔），連續寫入對 SSD 最有效率。

```
<storage.root>/video/<scene>/<session>/
├── session.json              mode: video、scene、profile、相機（by-path、解析度、fps、控制項讀回、對焦）、時鐘來源、開始時間、程式版本
├── seg_0001/
│   ├── cam0.mjpeg            原始 MJPEG 影格依序相接
│   ├── cam0.csv              frame, t_ns, t_read_ns, offset, bytes（t_ns：時間戳，兩台同一個時鐘；第 8.3 節）
│   ├── cam1.mjpeg、cam1.csv
│   └── segment.json          開始 / 結束時間、各台影格數、實際 fps、掉幀、溫度、電壓旗標、是否正常結束
├── seg_0002/ …
├── notes.txt                 備註（網頁上寫）
└── session_summary.json      停止錄影時寫入：片段數、總長、各台統計
```
- 片段切換：以錄影開始的時間為基準，每 `record.segment_s`（預設 60，上限 60）秒一個邊界；兩台各自在第一個時間戳超過邊界的影格切換。
  兩台在同一個時間點切換，不會漏掉影格。
- 時間戳：優先用 V4L2 緩衝的時間（OpenCV `CAP_PROP_POS_MSEC`），同時記錄讀到影格時的 `time.monotonic_ns()`。
  P3 驗收時在 Pi 上確認緩衝時間是否可用、兩台是否同一時鐘；不可用時只用 monotonic，並在 session.json 註明。
- 掉幀：相鄰時間戳間隔 > 1.5 倍影格時間就計入。
- 照片與標定沿用原資料夾 S5 的格式：`photo/<scene>/<session>/group_xxxxx/{cam0.jpg, cam1.jpg, group.json}`、
  `calib/<profile>/<session>/…`（含 `calib/run_<時間>/` 結果）。

### 2.3 標定與重新標定
- 流程同原資料夾 S3：拍 20–30 組 → 「執行標定」（背景計算，網頁顯示進度）→ RMS、基線、每組誤差、涵蓋率圖 →
  可排除壞組後重算（只記錄在 `exclude.json`，不刪照片）→ 通過門檻後「寫入 rig.yaml」（二次確認，先備份）。
- **重新標定**：刪除這次標定 session 的所有照片與計算結果（二次確認），開一個新的 session 從頭拍。
  已寫入的 `rig.yaml` 不受影響，下次寫入時才會被取代（舊檔留在 `config/rig_history/`）。
- 門檻沿用原資料夾（`calib.yaml`）：內參 RMS < 0.5 px、外參 < 1 px、基線誤差 < 2%（實測間距在網頁輸入或寫在 `pi.yaml`）。

### 2.4 自動調整相機參數（2026-12-13 使用者要求）

使用者要求：自動調整對焦等參數，判斷影像清晰度，取清晰度最高的參數後儲存並固定；兩台相機的參數可能不同。

**只有對焦以清晰度挑選**，其他參數不用清晰度：
- gain 越高雜訊越多，`sharpness` 會加銳化。兩者都會讓清晰度指標（Laplacian 變異數）變高，畫質卻變差，銳化的光暈也會影響 3DGS。
- 曝光、白平衡的控制項實測沒有作用（CLAUDE.md 第 2 節），不調整。

| 參數 | 怎麼挑 | 來源 |
|------|--------|------|
| `focus_absolute` | 清晰度最高的值。先粗掃 0–1023（間隔 50），再在最佳值 ±40 細掃（間隔 5）。每個值等鏡頭穩定後，取 2 張影格中央區域清晰度的中位數 | 移植原資料夾 `pi_common.software_autofocus`，做法不變 |
| `gain` | 亮度 100–150、過曝 < 1% 的最小 gain（gain 越小雜訊越少）。依序試 0、16、32、48、64、96、128，每個值等 3 張影格後計算 | 原資料夾 S1 README 第 4 步的規則（原本是手動），改成自動 |
| `sharpness`、曝光、白平衡 | 固定用 `pi.yaml` 的值（`sharpness` 0） | — |

**流程**（網頁上一個按鈕「自動調整」）
1. 使用者把 ChArUco 板或有紋理的物體放在拍攝距離（object 約 0.5–1 m）、畫面中央，兩台都要看得到。
2. 先調 gain，再調對焦（亮度會影響清晰度的數值）。兩台相機各自掃描、各自取最佳值，網頁即時顯示進度與清晰度曲線。
3. 完成後**固定**在最佳值（關閉自動對焦，設定手動值）並讀回確認。網頁顯示每台的結果與警告：
   - 清晰度曲線太平（畫面缺少紋理）；
   - 最佳值在掃描邊界；
   - 固定後清晰度低於峰值的 85%（物體或相機在掃描中移動）；
   - 讀回值與設定不同；
   - gain 0 仍過曝，或 gain 最大仍太暗（要調整照明）。
4. 使用者確認後按「儲存」（二次確認），寫入 `pi.yaml` 的 `profiles.<profile>.cameras.<id>`（`focus_absolute`、`gain`）。
   寫入後重新讀取驗證，失敗就還原。掃描曲線存在 `<storage.root>/tuning/<時間>.json`。
5. 之後程式啟動、拍照、標定、錄影都用儲存的值，不會自動再調。

**和標定的關係**：內參與對焦綁定。對焦值和 `rig.yaml` 標定時記錄的值不同時，網頁在標定與錄影頁面顯示警告（「對焦已改變，需要重新標定」）。
gain 不影響內參，不警告。錄影中不能執行自動調整。

### 2.5 檔案管理
- 列表：`photo/`、`calib/`、`video/` 下的 session，顯示建立時間、張數 / 片段數、大小、備註。
- 預覽：照片組的縮圖；錄影片段的第一張與最後一張影格。
- 下載：單一檔案（照片、片段的 `.mjpeg` 與 `.csv`、json）。整批傳到伺服器建議用 rsync，網頁顯示可直接複製的指令。
- 寫：session 的備註（`notes.txt`）。
- 刪除：整個 session 或單一錄影片段，二次確認；正在錄影或計算中的 session 不能刪。
- 所有路徑都檢查在 `storage.root` 之內。

## 3. 階段（一次一個，使用者在 Pi 上驗收後才做下一個）

| 階段 | 內容 | 驗收（使用者在 Pi 上執行） |
|------|------|------|
| **P0 骨架與串流** | 設定檔與儲存檢查、相機執行緒、單一串流、狀態列、相機設定、**自動調整相機參數** | 網頁看得到兩台畫面；重新整理 10 次、開第二個分頁後，執行緒數與 CPU 回到原值（網頁顯示）；儲存檢查能擋下 SD 卡路徑；自動調整後兩台都沒有警告、儲存後重新啟動程式，讀回值相同 |
| **P1 拍照與檔案** | 同步拍一組、檔案管理（瀏覽、預覽、下載、備註、刪除） | 拍 5 組，時間差 ≤ 20 ms；伺服器 `gs3d run ingest` 能讀這個 session；刪除與路徑限制正常 |
| **P2 標定** | 標定拍攝、Pi 上計算、排除、重新標定、寫入 rig.yaml | 實際標定 object 設定檔（含重新標定外參）：內參 < 0.5 px、外參 < 1 px、基線誤差 < 2%；重新標定會刪除舊資料 |
| **P3 錄影** | 片段錄影、時間戳、統計、片段的檔案管理 | 連續錄 10 分鐘（10 個片段）：各台 fps ≥ 24、掉幀比例、溫度 < 75°C、電壓不足 0；片段之間沒有漏影格；伺服器能讀（M6a 之後） |

- 每個階段：先寫文件（README 的使用方式、格式），再寫程式與單元測試；使用者在伺服器跑單元測試（需要在 gs3d 環境加裝 Flask），
  再把程式帶到 Pi 驗收。
- P0 開始前，先依 CLAUDE.md 第 3 節確認 SSD 的實際狀況。
- 伺服器端 M6（錄影匯入與挑影格等）排在 P3 之後；錄影格式以本計劃第 2.2 節為準。

## 4. 需要使用者決定（建議值寫在前面）

1. **錄影檔案格式**：
   - 建議：每台每個片段一個 `.mjpeg`（原始影格相接）+ 索引 CSV（第 2.2 節）。不重新壓縮、檔案少、可直接播放、伺服器可無損切影格。
   - 另一個選項：每個影格一個 JPEG 檔。最直觀，但 1 分鐘就有 3,600 個檔案，傳輸與刪除都慢。
   - 另一個選項：用 ffmpeg 錄 `.mkv`。要另外開相機給 ffmpeg，就不能同時預覽，時間戳也要另外確認。
2. **網頁框架**：建議 Flask（Pi 上已安裝，原資料夾 `cam_web.py` 用過）。另一個選項是 Python 標準函式庫 `http.server`，不需要套件，但程式較長。
3. **錄影中是否預覽**：建議保留低 fps 預覽（5 fps），才看得到是否拍到想拍的位置；也可以錄影時關閉預覽，降低 CPU 與溫度。
4. **自動調整的範圍**（第 2.4 節）：
   - 建議：對焦用清晰度挑，gain 用亮度規則挑，其他控制項固定。
   - 另一個選項：只自動調整對焦，gain 手動調。
   - 不建議用清晰度挑 gain 或 `sharpness`：指標會被雜訊與銳化騙到。
   - 亮度範圍 100–150、過曝 < 1% 是原資料夾 S1 的手動規則，改成自動判斷的門檻，需要你同意。
5. **檔案管理的「寫」**：建議只做 session 備註。不做重新命名（伺服器與 log 以 session 名稱對照，改名容易對不上）、不做上傳。
6. **階段順序**：建議先完成 P0–P3，再做伺服器 M6（錄影匯入、挑影格等），因為伺服器端需要實際的錄影檔驗收。

**使用者的決定**（2026-12-13：「同意，六項都照建議，開始寫 P0」）
1. 錄影：每台每個片段一個 `.mjpeg` + 索引 CSV。
2. 網頁框架：Flask。
3. 錄影中保留 5 fps 預覽。
4. 自動調整：對焦用清晰度、gain 用亮度規則（亮度 100–150、過曝 < 1% 的最小 gain），其他控制項固定。
5. 檔案的「寫」只做 session 備註。
6. 先完成 P0–P3，再做伺服器 M6。

## 5. P0 細節（2026-12-13，驗收通過）

**啟動**：在專案資料夾執行 `python -m pi_rig [--config config/pi.yaml] [--profile object] [--port 8000]`。
- 開相機 → 等第一張影格 → 等 0.5 秒後套用控制項與設定檔（同原資料夾：開始串流之後再套用）→ 啟動網頁。
- 設定檔預設 `pi.yaml` 的 `default_profile`（object）。Ctrl+C 或 SIGTERM 時關閉相機後結束。
- 儲存檢查不通過時照樣啟動（串流與自動調整不需要寫檔），網頁狀態列顯示原因；P1 之後的拍照、標定、錄影會拒絕開始。

**模組**（第 2 節的架構，P0 只寫以下幾個）
| 模組 | 內容 |
|------|------|
| `config.py` | 讀 `pi.yaml`、補預設值、檢查必要欄位；`wanted_controls`（controls → 設定檔 → 該相機覆寫，同原版）；寫回每台相機的值到 `profiles.<p>.cameras.<id>`（以文字方式修改、保留註解，寫入後重新讀取驗證，失敗就還原；移植原版 `write_profile_camera_controls`，改成合併既有的鍵） |
| `cameras.py` | 相機執行緒（移植原版 `Camera`，加每秒 fps）、`v4l2-ctl` 設定與讀回、JPEG 完整性、縮小解碼、清晰度與影像統計 |
| `system.py` | 溫度、`vcgencmd get_throttled`、記憶體、本行程 CPU 使用率與執行緒數 |
| `storage.py` | 儲存檢查（CLAUDE.md 第 3 節的規則）、限制在根目錄內的路徑 |
| `stream.py` | 單一串流（第 2.1 節）：每次連線拿一個新序號，只有最新的連線繼續送影格；記錄目前開著的串流數 |
| `tuning.py` | 自動調整（第 2.4 節）：gain 掃描 → 對焦粗掃與細掃 → 固定並驗證；判斷與警告是純函式，可用假相機測試 |
| `app.py` | `Rig`（相機、設定、目前工作狀態，同一時間只做一件事）與 Flask 路由 |
| `web/index.html` | 串流、狀態列、每台相機的對焦與 gain、套用設定檔、自動調整（進度、清晰度曲線、警告）、儲存 |

**網址**
| 網址 | 內容 |
|------|------|
| `GET /` | 網頁 |
| `GET /stream?tab=<分頁代號>` | MJPEG 串流（兩台並排，1/4 尺寸）；新的連線接手，舊的結束 |
| `GET /api/status` | 狀態：系統、儲存、各相機（fps、影格數、亮度、過曝、清晰度、控制項讀回）、目前串流的分頁、工作狀態、自動調整進度、訊息 |
| `POST /api/control` | 手動設定某台相機的 `focus_absolute` 或 `gain`（自動調整中拒絕） |
| `POST /api/profile` | 套用設定檔的控制項 |
| `POST /api/tune` | 開始自動調整（背景執行） |
| `POST /api/save` | 把各台目前的 `focus_absolute`、`gain`（讀回值）寫入 `pi.yaml`；網頁上二次確認 |

- 網頁每秒讀一次狀態。另一個分頁接手串流時，本分頁顯示「串流已在其他分頁開啟」與「在這裡開啟」按鈕。
- 亮度、過曝、清晰度以 1/2 尺寸解碼計算（同原版與自動調整），每台最多每 0.5 秒算一次，只在有人看狀態時才計算。
- 自動調整的掃描紀錄存到 `<storage.root>/tuning/tune_<時間>.json`。儲存檢查不通過時不存，網頁顯示警告。

**gain 的挑法**（純函式，單元測試）
1. 亮度在 100–150 且過曝 < 1% 的 gain 中，取最小的。
2. 沒有時，在過曝 < 1% 的 gain 中，取亮度最接近 100–150 的，並警告「沒有完全符合的 gain，請調整照明」。
3. 每個 gain 都過曝時取 0，並警告「gain 0 仍過曝，請調暗照明」。
4. 各 gain 的亮度差 < 5 時警告「亮度不隨 gain 改變」，相機可能仍在自動曝光。

**測試**（在伺服器的 gs3d 環境執行，需要先 `pip install flask`）：設定檔讀寫、儲存檢查、路徑限制、單一串流、gain 與對焦的判斷、
用假相機跑完整的自動調整、網址（Flask 測試用戶端）。

**P0 驗收**（使用者）
1. 伺服器：`ruff check` 與 `pytest` 全過。
2. Pi：依 CLAUDE.md 第 3 節貼回 SSD 的資訊，確認 `pi.yaml` 的 `storage.root`。
3. Pi：`python -m pi_rig`，瀏覽器開網頁：
   - 兩台畫面、fps 約 30；
   - 重新整理 10 次、再開第二個分頁：狀態列的「串流連線」回到 1，執行緒數與 CPU 回到原值；
   - 把 `storage.root` 暫時改到 SD 卡上的資料夾，狀態列顯示儲存檢查不通過；
     （2026-12-13 使用者決定不實測：由單元測試，加上 Pi 上 SSD 判斷為「OK」驗證）
   - 把 ChArUco 板放在畫面中按「自動調整」：對焦固定後清晰度 ≥ 掃描峰值的 85%，且沒有對焦警告；
     gain 的警告如果和掃描數據一致（例：gain 0 仍過曝），就算功能正常。
     按「儲存」後重新啟動程式，對焦與 gain 讀回值相同。
     - 2026-12-13 使用者決定：原本要求「兩台都沒有警告」，改成「功能正常即可」。
       理由：「當前環境不可避免的會拍攝到玻璃或其他會反光的物品」。

## 6. P1 細節：拍照與檔案管理（2026-12-13，驗收通過）

### 6.1 拍照（移植原資料夾 S5/capture_rig.py 的場景模式）

**session 的開始與結束**（S5 是一次執行一個 session；本專案程式常駐，改成網頁上開始 / 結束）
1. 網頁輸入場景名稱，按「開始拍照」。
   - 場景名稱：英數字、`_`、`-`，1–64 字，第一個字是英數字。伺服器以同名的 `configs/scenes/<scene>.yaml` 匯入。
   - 開始前做儲存檢查（含寫入測試）。不通過就拒絕，並顯示原因。
   - 建立 `<storage.root>/photo/<scene>/<YYYYMMDD_HHMMSS>/`，寫入 `session.json`。
2. 按「拍攝」或空白鍵拍一組（第 6.2 節）。
3. 按「結束拍照」：寫入 `session_summary.json` 與 `SHA256SUMS`。
   - 程式結束（Ctrl+C、SIGTERM）時，如果還有開著的 session，會自動結束並寫入這兩個檔，`stopped_reason` 填「程式結束」。
   - 斷電時沒有 `session_summary.json`，伺服器 ingest 只會警告，已拍的組都還在（每張都 fsync）。
4. **接續**：檔案頁可以對已結束的拍照 session 按「接續拍攝」。組號接著編，另寫 `session_resume_<時間>.json`，`session.json` 保留第一次的內容（同 S5）。
   結束時重寫 `session_summary.json` 與 `SHA256SUMS`。

**session 開著時鎖定相機設定**：自動調整、套用設定檔、手動改對焦與 gain 都拒絕，要先結束 session。
同一個 session 的對焦必須一致，內參和對焦綁定。

**檔案格式**：和 S5 相同，伺服器 `gs3d run ingest` 可以直接讀。欄位名稱不變，只多加幾個欄位。
```
<storage.root>/photo/<scene>/<session>/
├── session.json          created、mode: "scene"、scene、profile、session、stream、
│                         cameras（id、name、device、opened_size）、controls（每台：設定值、讀回值、不同的項目）、
│                         pi_config（設定檔快照）；新增 program: "pi_rig <版本>"
├── session_resume_<時間>.json   接續時的紀錄（同 session.json 的欄位）
├── group_00001/
│   ├── cam0.jpg、cam1.jpg   相機的 MJPEG 原始影格（不解碼、不重新壓縮；EOI 之後的 0 填充保留）
│   └── group.json        group、t_trigger_wall、time、skew_ms、
│                         frames（cam、file、t_mono、t_wall、bytes、raw_mjpeg）、throttled、throttled_text、temp_c、
│                         focus_readback / focus_wanted（{"cam0": …}）、retake、retake_reasons
├── notes.txt             備註（檔案頁寫入）
├── session_summary.json  ended、groups_total、groups_ok_this_run、groups_retake_this_run、stopped_reason、
│                         runtime_min、camera_disconnects
└── SHA256SUMS            結束時寫入：session 內所有檔案（不含 SHA256SUMS 本身）的 sha256sum 格式清單
```
- `SHA256SUMS` 是伺服器 ingest 已支援的選用檔，傳輸前後逐檔比對。
- `notes.txt` 在結束後還可以修改，所以不列入 `SHA256SUMS`。伺服器把它當成一般檔案匯入。

### 6.2 拍一組（移植 S5 `Capturer.capture`，判斷方式不變）
1. 記下觸發時間，每台各收觸發之後的 3 張影格（`capture.frames_after_trigger`，逾時 2 秒）。
   有相機沒有影格時，這組不存檔，網頁顯示錯誤。
2. `pick_synchronized`（原 `common/pi_common.py`；只把 lambda 的迴圈變數改成預設參數綁定（ruff B023），測試對照原版）：以 cam0 的每張為基準，其他相機各取時間最接近的一張，
   取時間差最小的組合。
3. 每張原始 bytes 寫檔並 fsync，再寫 `group.json`，最後 fsync 資料夾。
4. 標記「待重拍」的條件，同 S5：
   - 時間差 > `capture.max_skew_ms`（20 ms）；
   - 電壓不足（`vcgencmd get_throttled` 目前旗標）；
   - 對焦讀回與設定不同（每組以 `v4l2-ctl` 讀回）。

   待重拍的組照樣保存，伺服器 preprocess 會剔除。
5. 連續 `power.stop_after_undervoltage`（3）組電壓不足時，這個 session 停止拍攝，網頁顯示原因。要結束 session、處理供電後再開新的。
6. 拍攝前檢查剩餘空間，低於 `storage.min_free_gb` 時拒絕。
7. 網頁顯示：組號、時間差、待重拍原因、溫度，以及最近一組兩台的縮圖。提示音同 S5：成功短音、警告中音、失敗低音。

**不移植**：GPIO 按鈕與蜂鳴器、終端機按鍵（第 1 節「不做」）、運行時間提醒、自動關機。

`pi.yaml` 新增兩段，數值複製自原資料夾 `config/pi.yaml`：
```yaml
capture:
  frames_after_trigger: 3
  timeout_s: 2.0
  max_skew_ms: 20
  focus_check: true
power:
  check_throttled: true
  stop_after_undervoltage: 3
```

### 6.3 檔案管理（第 2.5 節；P1 做照片，標定與錄影在 P2、P3 接上同一套）
| 功能 | 內容 |
|------|------|
| 列表 | `photo/<scene>/<session>`：建立時間、組數、待重拍數、大小、備註第一行、是否已結束（有 `session_summary.json`）、是否開著 |
| 內容 | 每組：時間差、待重拍原因、兩台縮圖（1/8 尺寸解碼）。點縮圖開大圖（1/2 尺寸） |
| 下載 | 單一檔案（jpg、json、notes.txt、SHA256SUMS），原檔原樣送出 |
| 傳到伺服器 | 顯示可直接複製的 rsync 指令。Pi 的使用者名稱取自程式，IP 取自瀏覽器連線的位址，伺服器目的地留 `<伺服器資料夾>` 由使用者替換：`rsync -av --progress user4@<Pi IP>:/mnt/ssd/3dgs_capture/photo/<scene>/<session>/ <伺服器資料夾>/<scene>/<session>/` |
| 備註 | `notes.txt`，上限 10 KB，寫入後 fsync |
| 刪除 | 整個 session，網頁二次確認，請求要帶上 session 名稱，伺服器端核對後才刪。開著的 session 不能刪。刪除後在訊息區記錄 |

- 所有路徑以 `safe_path` 限制在 `storage.root/photo/` 之內：拒絕 `..`、絕對路徑、指到外面的符號連結。
  列表只認 `<scene>/<session>` 兩層，名稱符合規則的資料夾。
- `storage.root` 下原資料夾 S5 留下的舊資料夾，不在 `photo/` 之下，不會列出也不會被刪。

### 6.4 模組與網址
| 模組 | 內容 |
|------|------|
| `photo.py` | `pick_synchronized`（移植，不改）、`PhotoSession`（開始、拍一組、結束、接續；寫檔格式第 6.1 節） |
| `files.py` | session 列表、內容、縮圖、下載路徑檢查、備註、刪除 |
| `app.py` | 新增下表的網址；`status` 加上拍照狀態；session 開著時拒絕改相機設定 |
| `web/index.html` | 新增「拍照」與「檔案」兩區 |

| 網址 | 內容 |
|------|------|
| `POST /api/photo/start` | `{scene}`：開始拍照 session |
| `POST /api/photo/capture` | 拍一組 |
| `POST /api/photo/end` | 結束 session |
| `POST /api/photo/resume` | `{scene, session}`：接續拍攝 |
| `GET /api/files` | 照片 session 列表 |
| `GET /api/files/session?scene=&session=` | 內容（每組資訊）、rsync 指令 |
| `GET /files/thumb?path=&scale=` | 縮圖（JPEG） |
| `GET /files/download?path=` | 下載單一檔案 |
| `POST /api/files/notes` | `{scene, session, text}`：寫入備註 |
| `POST /api/files/delete` | `{scene, session, confirm}`：`confirm` 必須等於 session 名稱 |

### 6.5 測試（伺服器 gs3d 環境）
- `pick_synchronized` 對照原版：以檔案路徑唯讀載入原資料夾 `common/pi_common.py`，用隨機的候選影格比較兩版結果，必須完全相同。
  找不到原資料夾時略過。
- 拍照（假相機）：
  - 開始 → 拍 3 組 → 結束：檔案齊全；`group.json` 的 `bytes` = 檔案大小；`SHA256SUMS` 與實際檔案一致。
  - `session.json` 有伺服器 ingest 讀取的所有欄位。
  - 待重拍：時間差（假相機時間戳錯開）、對焦讀回不同、電壓不足（替換 `get_throttled`）；連續 3 組電壓不足就停止。
  - 接續：組號接著編，寫入 `session_resume_*.json`。
  - 拒絕的情況：場景名稱不合規則、儲存檢查不通過、session 開著時改相機設定。
- 檔案：
  - 列表與內容、縮圖、下載；
  - 路徑限制：`..`、絕對路徑、符號連結指到外面、不在 `photo/` 之下；
  - 備註上限；
  - 刪除：`confirm` 不符、刪除開著的 session 都會被拒絕。
- 網址：Flask 測試用戶端跑完整流程。

### 6.6 P1 驗收（使用者）
1. 伺服器：`ruff check` 與 `pytest` 全過。
2. Pi：`python -m pi_rig`。
   - 場景填 `p1_test`，開始拍照，拍 5 組：每組時間差 ≤ 20 ms，沒有待重拍；結束。
   - 檔案頁：看得到這個 session（5 組、縮圖）；下載一張 jpg；寫備註。
   - 再開一個 session，拍 1 組、結束、刪除，列表中消失。
   - session 開著時按「自動調整」會被拒絕。
3. 傳到伺服器（網頁上的 rsync 指令），伺服器匯入：
   - 新增 `configs/scenes/p1_test.yaml`：從 `_template_tabletop.yaml` 複製，`name` 改成 `p1_test`。只供驗收，之後可刪。
   - `gs3d run ingest --scene p1_test --source <資料夾> --set params.ingest.require_calib_match=false`：
     影像完整、與 `SHA256SUMS` 比對、時間差、`session_summary.json` 都通過。
   - 加 `require_calib_match=false` 的原因：對焦已由自動調整改成 130 / 140，`rig.yaml` 是 150 時的標定。
     不加的話「對焦讀回與標定相同」會失敗，這是正確的行為，要等 P2 重新標定才會一致。
     這個覆寫只用在這次格式驗收，不改 `params.yaml`。

**驗收結果**（2026-12-13）
- 伺服器：ruff 全過，pytest 76 通過。
- Pi 4 實機（第 2 項）正常（使用者回報）：
  - 拍 5 組、session 開著時鎖定相機設定；
  - 檔案的列表、縮圖、下載、備註、刪除。
- 第 3 項（傳到伺服器、ingest）延後。使用者決定：「等全部拍攝完之後，我再自己傳輸即可」。
  - 格式由單元測試確認：欄位同 S5，`SHA256SUMS` 可驗證。
  - 第一次實際傳輸到伺服器時，再以 ingest 確認。
  - 驗收用的 `configs/scenes/p1_test.yaml` 不再需要。

### 6.7 需要使用者決定（建議值寫在前面）
1. **session 開著時鎖定相機設定**：
   - 建議鎖定（第 6.1 節）。
   - 另一個選項：不鎖定，只靠每組的對焦讀回標記待重拍。
2. **照片的刪除範圍**：
   - 建議只能刪整個 session。壞的組已標記待重拍，伺服器會剔除；刪單一組會讓組號中斷，也和「原始資料只增不刪」的原則衝突。
   - 另一個選項：也可以刪單一組。
3. **`SHA256SUMS`**：
   - 建議結束 session 時寫入，讓伺服器 ingest 驗證傳輸是否完整。在 Pi 4 上計算 5 組約 3 MB，不到 1 秒。
   - 另一個選項：不寫。
4. **接續拍攝**：
   - 建議保留（同 S5），程式意外結束後可以接著拍同一個 session。
   - 另一個選項：不做，每次都開新的 session。
5. **伺服器驗收用的場景檔與覆寫**：驗收時在伺服器專案新增 `configs/scenes/p1_test.yaml`，ingest 加 `--set params.ingest.require_calib_match=false`（第 6.6 節）。
   伺服器專案依規則只有你同意才改；這個覆寫也不改門檻定義，只用在這次驗收。

**使用者的決定**（2026-12-13：「同意，五項都照建議，開始寫 P1」）
1. session 開著時鎖定相機設定。
2. 照片只能刪整個 session。
3. 結束 session 時寫 `SHA256SUMS`。
4. 保留接續拍攝。
5. 驗收時在伺服器新增 `configs/scenes/p1_test.yaml`，ingest 加 `--set params.ingest.require_calib_match=false`。

## 7. P2 細節：標定與重新標定（2026-12-13，使用者同意，伺服器檢查通過，待 Pi 實機標定）

### 7.1 現況與目標
- 目前的標定：原資料夾 2026-12-02，Pi 5，對焦 150 / 150，存在原資料夾與伺服器的 `rig.yaml` 的 `profiles.object`。
- 之後改變了三件事，所以 **object 要重新標定內參與外參**：
  - 換成 Pi 4；
  - 自動調整把對焦改成 130 / 140；
  - 相機曾被轉動，外參已經不可信。
- 標定和「解析度 + 每台的對焦值 + 兩台的相對位置」綁定。標定後這三者都不能再改。

### 7.2 流程（移植原資料夾 S3：`S5/capture_rig.py --mode calib` + `common/pi_calib.py`）
1. 「標定」區按「開始標定」：用目前的設定檔（例：object）建立標定 session。
   - session 開著時，相機設定同樣鎖定。
   - 同一時間只能開一個拍照或標定 session。
2. 拍 20–30 組 ChArUco：
   - 拍攝方式同拍照，空白鍵也可以。
   - 每組顯示兩台的角點數。角點 < 6 時提示，照片照樣保存。
   - 拍攝要點同原資料夾 S3 README：距離 0.4–0.9 m；四角、邊緣、中央都要有；板子要傾斜；至少一半的組兩台都拍到板子；按下時板子要靜止。
3. 輸入游標卡尺實測的相機間距，按「執行標定」。
   - 在背景計算，網頁顯示進度。計算中不能拍攝。
   - 計算方式和原版完全相同：
     - ChArUco 偵測，結果快取，補拍後只偵測新照片；
     - 內參：`calibrateCameraExtended`，逐張剔除；
     - 外參：`stereoCalibrateExtended`，固定內參，逐組剔除；
     - 判定門檻；
     - 每組「建議重拍」。
4. 看結果：
   - 每台的 RMS、採用張數、涵蓋率與分布圖、fx fy cx cy；
   - 外參 RMS；
   - 基線與實測值的誤差；
   - 每組的誤差。每組可以看偵測到的角點，也可以「排除 / 取消排除」：只記錄在 `exclude.json`，不刪照片；排除後自動重算。
5. 不夠好時有兩條路：
   - **補拍**：同一個 session 繼續拍，再算。
   - **重新標定**：二次確認後，刪除這次標定 session 的所有照片與結果，再開一個新的 session 從頭拍。
     已寫入的 `rig.yaml` 不受影響。
6. 通過門檻後按「寫入 rig.yaml」，二次確認。
   - 先把舊檔備份到 `config/rig_history/rig_<時間>.yaml`，再更新 `config/rig.yaml` 的 `profiles.<設定檔>`。
   - 寫入後重新讀取驗證。
   - 未通過不能寫入。
7. 按「結束標定」：寫 `session_summary.json` 與 `SHA256SUMS`，同拍照。

**門檻**（`config/calib.yaml`，數值同原資料夾 `params.yaml` 的 `calib`，不改）：
- 內參 RMS < 0.5 px，採用 ≥ 10 張；
- 外參 RMS < 1 px，採用 ≥ 5 組；
- 基線誤差 < 2%；
- 涵蓋率 < 60% 只警告。

**對焦與標定的對照**：狀態列顯示目前設定檔的標定狀態，拍照區也同樣顯示。
- 「已標定，對焦一致」；
- 「對焦和標定時不同（cam0 130 ≠ 150），需要重新標定」；
- 「未標定」。

### 7.3 檔案
```
<storage.root>/calib/<profile>/<session>/          標定 session（格式同拍照；session.json 的 mode: "calib"、scene: "calib_<profile>"）
├── group_xxxxx/{cam0.jpg, cam1.jpg, group.json}     group.json 另有 charuco_corners（每台的角點數，同 S5）
└── calib/
    ├── detections_cache.json、exclude.json、latest.txt
    └── run_<時間>/summary.json、per_group_errors.csv、coverage_cam{i}.png   （同原版）
config/board.yaml           標定板（複製原資料夾，不改）
config/calib.yaml           門檻（原資料夾 params.yaml 的 calib 段，不改）
config/rig.yaml             標定結果（第一版複製原資料夾，也就是目前對焦 150 的標定；格式同原版）
config/rig_history/         每次寫入前的備份
```
- 標定 session 也列在「檔案」區（種類：標定），可以下載、寫備註、刪除。
- 伺服器 ingest 只收 `mode: scene`，標定 session 不能誤當場景匯入。
- `pi.yaml` 新增兩個鍵，值同原資料夾：`board_yaml: board.yaml`、`rig_measured_baseline_mm`。實測值在網頁上可以每次覆寫。

### 7.4 模組與網址
| 模組 | 內容 |
|------|------|
| `calib.py` | 移植 `pi_calib.py`：CalibBoard、偵測與快取、內參、外參、每組建議、分布圖、角點圖、排除、`run_calibration`、`rig_profile_from_summary`、`write_rig_yaml`（加備份）；移植 `pi_common.BoardCounter`（拍攝時數角點） |
| `photo.py` | `PhotoSession` 加上 `mode`（scene / calib）與存放位置；calib 模式每組數角點、不標記待重拍（同 S5） |
| `files.py` | 列表與操作擴充到 `calib/<profile>/<session>` |
| `app.py`、`web/index.html` | 新增「標定」區與下表的網址；狀態加上標定狀態與對焦對照 |

| 網址 | 內容 |
|------|------|
| `POST /api/calib/start` | 開始標定 session（目前的設定檔） |
| `POST /api/calib/resume` | `{scene, session}`：接續已結束的標定 session（scene 是設定檔名稱，必須是目前的設定檔；程式重新啟動後可接著補拍、計算） |
| `POST /api/calib/capture`、`/api/calib/end` | 拍一組、結束（同拍照） |
| `POST /api/calib/run` | `{baseline_mm}`：背景執行標定 |
| `POST /api/calib/exclude` | `{group, exclude}` |
| `POST /api/calib/restart` | 重新標定：`{confirm}` 等於 session 名稱時，刪除目前的標定 session 並開新的 |
| `POST /api/calib/save` | 寫入 `config/rig.yaml`（通過門檻才可以） |
| `GET /api/calib/summary` | 最近一次計算的完整結果 |
| `GET /calib/image?kind=coverage&cam=` / `?kind=group&group=&cam=` | 角點分布圖 / 畫出角點的照片 |

- 檔案區的網址（第 6.4 節）加參數 `kind`（`photo` 預設 / `calib`）；標定 session 的 `scene` 是設定檔名稱。
- 標定的計算、排除、寫入只對「目前開著的標定 session」；已結束的 session 要先接續。

### 7.5 測試（伺服器 gs3d 環境）
- **對照原版**：
  - 以合成資料產生標定 session：已知 K、畸變與兩台的相對位置，把 ChArUco 板投影成照片，約 15 組，其中 1 組故意配錯。
  - 原版 `pi_calib.run_calibration` 以檔案路徑唯讀載入，不寫 .pyc；新版各跑一次。
  - `summary.json` 的數值（K、dist、R、T、RMS、每組誤差、剔除順序）必須相同。
  - `rig_profile_from_summary` 的輸出也必須相同，`source.tool` 文字除外。
- **合成資料的正確性**：fx / fy 誤差 < 0.5%、基線誤差 < 0.5%；配錯的組會被剔除並標記建議重拍。
- **寫入 rig.yaml**：保留其他設定檔、先備份、寫入後驗證；未通過時拒絕。
- **重新標定**：`confirm` 不符時不刪；符合時刪除舊 session、開新的。
- **網址**：完整流程用假相機拍合成的標定照片。
- **對焦對照**：一致、不同、未標定三種狀態。

### 7.6 P2 驗收（使用者）
1. 伺服器：`ruff check` 與 `pytest` 全過。
2. Pi：先用游標卡尺量相機間距。相機被轉動過，間距可能也變了。
3. 測重新標定：開始標定，拍 3 組，按「重新標定」。舊 session 從檔案列表消失，新的 session 開始。
4. 實際標定 object：拍 20–30 組，執行標定，必須達到：
   - 每台內參 RMS < 0.5 px（≥ 10 張）；
   - 外參 RMS < 1 px（≥ 5 組）；
   - 基線誤差 < 2%。

   通過後寫入 `rig.yaml`，`config/rig_history/` 要有備份。結束標定。
5. 重新啟動程式：狀態列顯示「已標定，對焦一致」。

**驗收結果**（2026-12-14，Pi 4 實機，使用者回報 `config/rig.yaml`）：**通過**
- 拍攝前發現串流有往上浮動的暗色橫帶（燈光閃爍），關掉部分燈具後正常（CLAUDE.md 第 2 節）；在該燈光下重新自動調整。
- 重新標定（刪除舊 session、開新的）正常；狀態列在重新啟動後顯示「已標定，對焦一致」。
- object 設定檔（標定時間 2026-12-14T13:52:53）：
  - 內參 RMS：cam0 0.3334 px（25 張）、cam1 0.3186 px（25 張），門檻 < 0.5 px；
  - 外參 RMS 0.8578 px，門檻 < 1 px；
  - 基線：標定 371.0 mm、實測 370.0 mm（相機被移動過，原本 341 mm），誤差 0.27%，門檻 < 2%；
  - 對焦 cam0 130、cam1 145（自動調整後）。
- `config/rig_history/` 有寫入前的備份（`rig_20261214_135221.yaml`、`rig_20261214_135300.yaml`：寫入兩次，最後一次為準）。

### 7.7 需要使用者決定（建議值寫在前面）
1. **標定 session 的位置**：
   - 建議 `calib/<profile>/<session>/`（第 2.2 節已列）。原資料夾的 `calib_object/` 舊資料不動。
2. **`config/rig.yaml` 的第一版**：
   - 建議複製原資料夾，也就是目前對焦 150 的標定。這樣啟動時就能顯示「對焦不同，需要重新標定」，第一次寫入時也有舊檔可備份。
   - 另一個選項：從空的開始，顯示「未標定」。
3. **新的標定怎麼到伺服器**：
   - 建議 P2 只寫 Pi 專案的 `config/rig.yaml`，伺服器的 `configs/rig.yaml` 先不換。
     伺服器的 box_001 對照測試與重新處理都依賴目前對焦 150 的標定，直接取代會讓它們失敗。
     伺服器怎麼依 session 使用對應的標定（例：保留歷史版本、或 session 帶標定快照），放在 M6 計劃。
   - Pi 上寫入的 `rig.yaml`、`pi.yaml` 回到倉庫的方式：請你在伺服器用 scp 從 Pi 拿回這兩個檔，放到 `1159999_期末專題_pi/config/`，授權 commit；
     Pi 再 `git checkout -- config/` 後 `git pull`。網頁顯示可以直接複製的 scp 指令。
4. **相機間距實測值**：
   - 建議驗收前重新量。`pi.yaml` 先填原資料夾的 341.0 mm，網頁上可以改。
5. **對焦和標定不同時**：
   - 建議只警告，不阻止拍照。伺服器 ingest 本來就會擋。
   - 另一個選項：對焦和標定不同時拒絕開始拍照。
6. **重新標定的範圍**：
   - 建議刪除「目前這個標定 session」的照片與所有計算結果，再開新的 session（第 2.3 節）。
   - 其他已結束的標定 session 不動，要刪就從檔案區刪。

**使用者的決定**（2026-12-13：「同意，六項都照建議，開始寫 P2」）：6 項都採用建議值。
- 使用者說明：「當前暫時無法標定，需要先把程式撰寫完成之後才能測試標定」。
- 因此程式與單元測試先完成；第 7.6 節的 Pi 實機標定，等使用者可以標定時再做。

## 8. P3 細節：片段錄影（2026-12-13，使用者同意，伺服器檢查通過，待 Pi 實機驗收）

### 8.1 現況與目標
- 已決定（第 2.2 節、第 4 節決定 1 與 3、CLAUDE.md 第 4 節）：
  - 每台每個片段一個 `.mjpeg`（原始 bytes 相接）+ 索引 CSV；
  - 片段最多 1 分鐘，時間到自動換下一段，直到按停止；
  - 錄影中預覽降到 5 fps；
  - 剩餘空間不足就結束目前片段並停止。
- 原資料夾沒有錄影程式（`S5/capture_rig.py` 只有拍照與標定），所以 `recorder.py` 是**自行撰寫**。
  - 相機讀取沿用 `cameras.py`；
  - 錄影規則沿用原資料夾 `REFACTOR_PLAN.md` 第 4 節：保存原始 MJPEG、不重新壓縮。
- 資料量：2048×1536 MJPEG 兩台約 16 MB/s，1 分鐘約 1 GB，10 分鐘約 10 GB、36,000 張。
- 伺服器端讀取在 M6a（伺服器 PLAN 第 5.6 節），格式以本節為準。M6 計劃等 P3 格式確定後再同步更新。

### 8.2 流程
1. 「錄影」區輸入場景名稱（規則同拍照），按「開始錄影」。開始前檢查以下各項，任一不符就拒絕並顯示原因：
   - 儲存檢查（同拍照）；
   - 剩餘空間 ≥ `storage.min_free_gb`；
   - 兩台都有影格，而且是原始 MJPEG；
   - 目前沒有開著的拍照或標定 session，也沒有其他工作。
2. 開始後：
   - 相機設定鎖定，同拍照。
   - 對焦和標定時不同時只警告，同 P2 決定 5。
   - 建立 `video/<scene>/<session>/`（session 名稱用開始時間，同拍照），寫入 `session.json`。
3. 錄影中：
   - 每台相機一個寫入執行緒，把每張影格接到目前片段的 `.mjpeg`，並寫一行 CSV。
   - 片段邊界：以開始時間 t0 為基準，每 `record.segment_s` 秒一個邊界。每台各自在第一張時間戳 ≥ 邊界的影格切換到下一段。
   - 兩台都切換後，寫入上一段的 `segment.json` 與 `SHA256SUMS`。
   - 監看執行緒每 `record.check_every_s` 秒檢查一次：剩餘空間、溫度、`vcgencmd get_throttled`、各台佇列長度、相機重新連線。
   - 預覽降到 `record.preview_fps`（5）。
4. 按「停止錄影」：
   - 停止接收影格，寫完佇列裡已收到的影格；
   - 結束最後一段；
   - 寫入 `session_summary.json`。
   - 程式結束（Ctrl+C、SIGTERM）時也走同一個流程，由單元測試驗證，不列入驗收。
5. 自動停止的情況（網頁顯示原因，`session_summary.json` 也記錄）：
   - 剩餘空間 < `storage.min_free_gb`；
   - 寫入失敗，例如 SSD 拔掉或 I/O 錯誤。
6. 建議的拍攝方式（寫進 README，不是程式功能），沿用原資料夾 REFACTOR_PLAN 第 4 節：
   - 錄影前後用「拍照」各拍幾組標定板，確認相機沒被碰到；
   - 慢慢移動；繞桌子 3 圈以上，高度不同；
   - ChArUco 板放桌面；場景不能動。

### 8.3 檔案（第 2.2 節的細節）
```
<storage.root>/video/<scene>/<session>/
├── session.json
├── seg_0001/
│   ├── cam0.mjpeg、cam0.csv、cam1.mjpeg、cam1.csv
│   ├── segment.json
│   └── SHA256SUMS            本片段的 4 個檔與 segment.json（決定 4）
├── seg_0002/ …
├── notes.txt
└── session_summary.json
```
- **`cam<i>.csv`**：標題列 `frame,t_ns,t_read_ns,offset,bytes`。
  - `frame`：片段內從 0 開始的序號。
  - `t_ns`：採用的時間戳，整數 ns，兩台同一個時鐘（決定 1）。
  - `t_read_ns`：讀到影格時的 `time.monotonic_ns()`。
  - `offset`、`bytes`：這張 JPEG 在 `.mjpeg` 裡的位置與長度。
  - 影格原樣寫入，EOI 後補的 0 也保留（CLAUDE.md 第 2 節）。
- **`session.json`**：
  - `mode: "video"`、scene、session、profile、建立時間、程式版本；
  - `segment_s`、`clock`（`v4l2_buffer` 或 `monotonic`）與時鐘檢查結果（各台緩衝時間比讀到時間早多少 ms，取中位數）；
  - 每台相機：by-path、實際解析度、設定 fps、控制項讀回、對焦；
  - 開始時的標定狀態文字（第 7.2 節的對焦對照）。
- **`segment.json`**：
  - 片段編號、邊界 [開始, 結束) 秒、寫入時間；
  - `ended`：`segment_end`（時間到）、`stopped`（按停止）、`disk_low`、`write_error`；
  - 每台：
    - 影格數、第一張與最後一張的 `t_ns`、長度、實際 fps；
    - 掉幀數與比例、最大間隔（決定 2）；
    - 佇列滿丟掉的張數、重新連線次數、位元組數；
    - 和上一段最後一張的間隔（ms）；
  - 片段中的最高溫度、`get_throttled` 出現過的旗標、片段結束時的剩餘空間。
- **`session_summary.json`**：
  - 片段數、總長；
  - 每台的總影格數、總掉幀、平均 fps；
  - 結束原因、結束時間。
- **程式中途意外結束時**（例：斷電）：
  - 最後一段沒有 `segment.json`，檔案區顯示「未正常結束」。
  - 已 fsync 的部分可用。CSV 與 `.mjpeg` 可能差最後幾張，伺服器以「CSV 的 offset + bytes 不超過檔案長度」為準。
  - 不做修復工具。

### 8.4 錄影的設計（`recorder.py`）
- **影格來源**：`Camera` 的讀取迴圈加上「訂閱」。
  - 每讀到一張有效影格，就以不等待的方式放進錄影佇列（每台 `record.queue_frames` 張，預設 60，約 2 秒）。
  - 佇列滿時丟掉這張，並計入「佇列滿丟掉」。
  - 現在的 ring（6 張）只給預覽與拍照用。錄影不從 ring 取影格，所以不會漏。
- **時間戳**：
  - `Frame` 加一個欄位 `t_buf`：讀完影格後立刻讀 `CAP_PROP_POS_MSEC`，也就是 V4L2 緩衝的時間；讀不到時是 0。
  - 開始錄影時，用兩台 ring 裡最近的影格決定整個 session 的時鐘（決定 1）：
    - 兩台的緩衝時間都 > 0、遞增，而且比讀到時間早 0–`record.buffer_lag_max_ms` ms：採用 `v4l2_buffer`；
    - 否則採用 `monotonic`。
  - 錄影中不換時鐘。
  - uvcvideo 的緩衝時間預設是 CLOCK_MONOTONIC，和 `time.monotonic_ns()` 同一個時鐘。P3 驗收時以 `t_read_ns − t_ns` 的分布確認。
- **片段切換**：由影格的 `t_ns` 決定，不看系統時間。
  - 片段編號 = ⌊(t_ns − t0) / segment_s⌋ + 1。
  - 邊界前後的影格一定落在相鄰兩段，所以不會漏、也不會重複。
- **掉幀**（決定 2）：
  - 影格時間 T = 1 / `stream.fps`。
  - 相鄰兩張間隔 > 1.5 T 時，這個間隔的掉幀數 = round(間隔 / T) − 1。
  - 掉幀比例 = 掉幀數 / (影格數 + 掉幀數)。
  - 片段的第一張和上一段最後一張的間隔，算在新的片段。
- **寫入**：
  - `.mjpeg` 與 `.csv` 用一般緩衝寫入。
  - 每 `record.fsync_every_s` 秒 flush + fsync 一次；片段結束時也一次，再 fsync 資料夾（決定 3）。
  - 寫入時同時更新 SHA-256，片段結束時不需要重讀檔案（決定 4）。
- **異常**（決定 5）：
  - 電壓不足：記錄並警告，不停止。
  - 相機斷線：照樣錄，斷線期間計入掉幀。重新連線後重新套用目前設定檔的控制項並讀回，讀回不同時警告；事件記入 `segment.json`。
  - 佇列滿：計數並警告。
  - 寫入失敗：結束並停止。
- **狀態**（`/api/status` 的 `record`）：
  - session、目前片段與已錄秒數、總長；
  - 每台的 fps、影格數、掉幀、佇列長度；
  - 剩餘空間與可錄的分鐘數；
  - 溫度、電壓旗標、時鐘來源、警告。

### 8.5 模組與網址
| 模組 | 內容 |
|------|------|
| `cameras.py` | `Frame` 加 `t_buf`；`Camera` 加 `subscribe` / `unsubscribe`（錄影佇列）；`info()` 加緩衝時間是否可用 |
| `recorder.py`（新） | `Recorder`（開始、停止、狀態、監看）、每台的寫入執行緒、片段檔案、`choose_clock`、`count_drops`、`segment_index`、讀取片段的第一 / 最後一張 |
| `stream.py` | 串流的 fps 改成每次讀取（錄影中 5 fps，停止後回到 10） |
| `files.py` | 種類加 `video`：列表（片段數、總長、大小、是否正常結束）、內容（片段表）、片段預覽、刪除單一片段 |
| `app.py`、`web/index.html` | 新增「錄影」區、下表的網址、狀態的 `record`；檔案區顯示片段表；程式結束時先停止錄影 |
| `config/pi.yaml` | 新增 `record` 段（決定 6） |

| 網址 | 內容 |
|------|------|
| `POST /api/record/start` | `{scene}`：開始錄影 |
| `POST /api/record/stop` | 停止錄影 |
| `GET /files/frame?kind=video&scene=&session=&seg=&cam=&which=first\|last` | 片段第一張 / 最後一張的縮圖 |
| `POST /api/files/delete_segment` | `{scene, session, seg, confirm}`：`confirm` 等於片段名稱（例：`seg_0003`）才刪；正在錄影的 session 不能刪 |

- 檔案區既有的網址加上 `kind=video`。
  - 下載 `.mjpeg`、`.csv`、json 沿用 `/files/download`。
  - 刪除整個 session、備註、rsync 指令沿用既有網址。

### 8.6 測試（伺服器 gs3d 環境）
- **假相機**：直接把合成影格（不同大小、帶 EOI 後補 0 的 JPEG）與指定的時間戳送進錄影佇列，不用等真實時間；`segment_s` 設成 2 秒。
- **片段切換**：
  - 每張影格落在正確的片段，兩台在同一個邊界切換；
  - 所有片段的 CSV 接起來 = 送進去的全部影格，不漏不重複。
- **索引**：依 CSV 的 offset / bytes 切出的 bytes 和原始影格完全相同；`SHA256SUMS` 和重新計算的相同。
- **掉幀**：拿掉指定的影格，掉幀數、比例、最大間隔、跨片段的間隔都正確。
- **佇列滿**：寫入變慢時，計數正確，程式不卡住。
- **時鐘**：緩衝時間可用 → `v4l2_buffer`；是 0、不遞增、差太多 → `monotonic`。
- **停止**：
  - 按停止、空間不足、寫入失敗、程式結束時，最後一段的 `segment.json` 與 `session_summary.json` 都正確，`ended` 也正確；
  - fsync 的次數符合設定。
- **檔案**：
  - 列表與片段表正確；
  - 沒有 `segment.json` 的片段顯示「未正常結束」；
  - 片段預覽正確；
  - 刪除單一片段時 `confirm` 不符就不刪；
  - 正在錄影的 session 不能刪。
- **網址**：
  - 開始 / 停止；
  - 錄影中不能拍照、標定、改相機設定、自動調整；
  - 預覽 fps 錄影中是 5，停止後回到 10。

### 8.7 P3 驗收（使用者）
1. 伺服器：`ruff check` 與 `pytest` 全過。
2. Pi：開始錄影，連續錄 10 分鐘以上（至少 10 個片段）。可以照第 8.2 節的拍攝方式繞桌子走。按停止。
3. 網頁的片段表（每段、每台）必須達到：
   - fps ≥ 24；
   - 掉幀比例 ≤ 決定 2 的門檻；
   - 片段之間的間隔 ≤ 1.5 T，也就是沒有漏影格；
   - 最高溫度 < 75°C；
   - 電壓不足 0 次。
4. 時鐘：`session.json` 的 `clock` 是 `v4l2_buffer`。如果是 `monotonic`，請貼回時鐘檢查結果，再決定怎麼做。
5. 檔案區：
   - 片段的第一張 / 最後一張預覽正常；
   - 下載一個 `cam0.mjpeg`，在筆電用 VLC 或 `ffplay -f mjpeg` 播放；
   - 另錄一段 1 分鐘的測試 session，刪除其中一個片段；
   - 錄影中嘗試刪除正在錄的 session，會被拒絕。
6. 伺服器能讀：等 M6a 完成後，由你傳輸時一起驗收。

**驗收結果**（2026-12-14，Pi 4 實機，場景 table_001；數據讀自傳到伺服器的 session_summary.json、segment.json）：
**使用者決定通過**（「我覺得這樣就可以了」）
- 2 段正式錄影：20261214_140136（247 秒、5 段、每台 7,375 張）、20261214_140957（231 秒、4 段、每台 6,892 張）。
- 兩台 fps 29.84、掉幀 0、佇列滿 0、重新連線 0；片段之間的間隔 33.3–33.7 ms（沒有漏影格）。
- 最高溫度 73.0°C（門檻 < 75°C，接近上限）；電壓不足 0 次；時鐘 `v4l2_buffer`；對焦讀回 130 / 145 與標定相同。
- 與第 3 項不同：每段錄影約 4 分鐘，沒有連續 10 分鐘；第 5 項檔案區的操作沒有回報。
  使用者決定以此通過；**之後找機會連續錄 10 分鐘，確認溫度不超過 75°C**。
- 傳到伺服器：使用者以 rsync（Pi 的 SSH 埠 22204）傳輸，共 5.7 GB。

### 8.8 需要使用者決定（建議值寫在前面）
1. **時間戳來源**：
   - 建議開始錄影時自動判斷：V4L2 緩衝時間可用就用，否則用 monotonic。CSV 兩個時間都存（`t_ns` 是採用的、`t_read_ns` 是讀到時間）。
     緩衝時間由驅動程式在收影格時記錄，不受 Python 執行緒排程影響，比讀到時間準。
   - 另一個選項：只用 monotonic。比較簡單，但有幾 ms 的排程抖動。
2. **掉幀的算法與驗收門檻**：
   - 算法建議如第 8.4 節：間隔 > 1.5 T 時，掉幀數 = round(間隔 / T) − 1；比例 = 掉幀數 / (影格數 + 掉幀數)。
   - 第 3 節的驗收只寫「掉幀比例」，沒有數值。建議門檻 ≤ 1%，也就是 1 分鐘最多約 18 張。這是新的門檻，需要你決定。
   - 另一個選項：只記錄、不設門檻。
3. **fsync 間隔**：
   - 建議每 5 秒一次，片段結束時也一次。斷電時最多損失約 5 秒。
   - 另一個選項：只在片段結束時。損失最多 1 分鐘。
4. **`SHA256SUMS`**：
   - 建議每個片段一份，寫入時同時計算。
     - 刪除片段時一起刪掉，不影響其他片段。
     - Pi 4 沒有 SHA 硬體加速，16 MB/s 估計約占一個 CPU 核心的 15–20%。驗收時如果 fps 因此不足，再改成不算。
   - 另一個選項：停止時一次算整個 session。10 GB 約需 1–2 分鐘，網頁要等。
   - 另一個選項：不寫。
5. **錄影中的異常**：
   - 建議：
     - 電壓不足只記錄、警告，不停止（停止會失去整段錄影，伺服器可依旗標決定要不要用）；
     - 相機斷線照樣錄，重新連線後重新套用控制項並讀回；
     - 空間不足、寫入失敗就停止。
   - 另一個選項：電壓不足連續 N 秒就停止，類似拍照連續 3 組停止。
6. **`pi.yaml` 的 `record` 段**：
   - `segment_s: 60`（上限 60）
   - `queue_frames: 60`（每台約 2 秒）
   - `fsync_every_s: 5`
   - `preview_fps: 5`
   - `check_every_s: 1`
   - `buffer_lag_max_ms: 200`（緩衝時間比讀到時間早超過這個值，就不採用緩衝時間）
7. **刪除單一片段**：
   - 建議保留（第 1、2.5 節已列）。錄影片段很大，有人入鏡等壞的片段可以刪掉省空間；伺服器依時間戳接片段，中間缺一段不影響。
   - 另一個選項：同照片，只能刪整個 session。

**使用者的決定**（2026-12-13：「同意，七項都照建議，開始寫 P3」）：7 項都採用建議值。
1. 時間戳：開始錄影時自動判斷，CSV 兩個時間都存。
2. 掉幀算法如第 8.4 節；驗收門檻 ≤ 1%。
3. fsync：每 5 秒一次，片段結束時也一次。
4. `SHA256SUMS`：每個片段一份，寫入時同時計算。
5. 異常：電壓不足只記錄與警告；相機斷線照樣錄，重新連線後重新套用控制項並讀回；空間不足或寫入失敗就停止。
6. `pi.yaml` 的 `record` 段用上列的值。
7. 可以刪除單一片段。

**撰寫時補充的細節**（不改上列決定）：
- 每個片段的 `SHA256SUMS` 路徑相對於片段資料夾，在片段資料夾內可以直接執行 `sha256sum -c SHA256SUMS`。
- 某台相機整個片段都沒有影格時（例：斷線），照樣建立只有標題列的 CSV 與空的 `.mjpeg`，每個片段的檔案結構一致。
- 按停止之後才到的影格（時間戳晚於按下停止的時間）不寫入。最後一段是「按下停止的時間所在的片段」，
  某台在這一段沒有影格時同樣建立空檔。
- 採用 V4L2 緩衝時間時，個別影格讀不到緩衝時間（例：重新連線後的第一張）就改用讀到時間，`segment.json` 記錄張數（`t_fallback`）。
- 程式結束時的停止，`ended` 也是 `stopped`；`session_summary.json` 的停止原因寫「程式結束」。
