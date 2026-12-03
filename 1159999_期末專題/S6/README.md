# S6：資料匯入與完整性檢查

> 狀態：**通過（2026-12-03，使用者在伺服器執行）**：run_20261203_042337，硬連結 182 個檔案到 `data/raw/box_001/20261202_175718/`，
> 60 組 / 120 張全部完整，12 項檢查全過（時間差最大 2.05 ms、對焦與標定一致、待重拍 0、電壓旗標 0、重複影像 0），共 32.48 MB，耗時 < 1 秒。

## 目標
把從 Pi 下載的拍攝 session 匯入 `data/raw/<scene>/<session>/`，逐張確認影像完整、計算 SHA-256，
並確認拍攝條件（解析度、設定檔、對焦值）與 S3 標定一致，產生 S7 之後使用的 `manifest.csv`。
**原始資料只增不刪**：已匯入的檔案不覆寫；同名但內容不同視為衝突，整批停止、不做任何變更。

## 依賴的前期結果
- S5 的 session（`session.json`、`group_xxxxx/{cam0.jpg, cam1.jpg, group.json}`），已下載到伺服器（[PATH.md](../PATH.md) B7）
- `config/rig.yaml`（S3 標定的解析度與每台對焦值）、`config/params.yaml` 的 `ingest`、`config/scenes/<scene>.yaml`

## 檔案
| 檔案 | 用途 |
|------|------|
| `ingest.py` | 匯入、檢查、產生 manifest / groups / 縮圖總覽 |

## 執行（伺服器）
```bash
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S6/ingest.py --scene box_001 --source data/box_001/20261202_175718
```
- `--source` 指到 `<scene>/<session>` 這一層（內有 `session.json`）。可以是 `data/<scene>/<session>`、`~/capture_in/<scene>/<session>` 或 `data/raw/...` 本身（只檢查、不複製）。
- 接續拍攝（Pi 上以 `--session` 追加組）後，重新下載同一個 session 再執行一次即可：只會加入新的組；`session.json`、`session_summary.json` 的舊版保存在 `data/raw/.../_history/`。
- 共用參數：`--input-run`、`--force-latest`、`--set KEY=VALUE`（例：`--set params.ingest.link_mode=copy`）。

### 選用：傳輸前後的 SHA-256 端到端比對
Pi 不會自動產生雜湊。想確認傳輸過程沒有任何位元錯誤時，下載**前**在 Pi 上執行（coreutils 內建 `sha256sum`，不需要改程式）：
```bash
cd /mnt/ssd/3dgs_capture/box_001/<session>
find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
```
S6 看到 `SHA256SUMS` 時會逐一比對（多一項門檻）。沒有這個檔案時，以「檔案大小 = `group.json` 記錄的大小」與 JPEG 結構檢查來發現傳輸不完整。

## 檢查項目
| 檢查 | 類型 | 說明 |
|------|------|------|
| 場景、模式 | 錯誤（結束碼 1） | `session.json` 的 `scene` 必須等於 `--scene`、`mode` 必須是 `scene`（標定照片不匯入） |
| 檔案衝突 | 錯誤（結束碼 1） | `data/raw` 已有同名但內容不同的影像 / group.json → 什麼都不改，停止 |
| 影像檔案完整 | 門檻 | 大小 = `group.json` 的 `bytes`；開頭 SOI（FFD8）、有 EOI（FFD9）且之後只有 0 填充；OpenCV 能完整解碼；解析度 = `session.json` |
| 每組都有所有相機的影像與 group.json | 門檻 | `ingest.require_all_cams` |
| 匯入後驗證 | 門檻 | 硬連結：確認是同一個檔案；複製：重新計算 SHA-256 |
| 與 Pi 端 SHA256SUMS 比對 | 門檻（有檔案時） | 不符 0、缺少 0 |
| 時間差 ≤ 20 ms 的組比例 | 門檻 | ≥ 95%（S5 門檻再確認一次） |
| 解析度、對焦讀回與標定相同 | 門檻 | 與 `config/rig.yaml` 該設定檔比較；不同代表內參無效（`ingest.require_calib_match`） |
| session 設定檔 = 場景設定檔 | 門檻 | `session.json` 的 `profile` vs `config/scenes/<scene>.yaml` 的 `profile` |
| 待重拍、電壓 / 降頻旗標、完全相同的影像、session_summary.json | 警告 | 只提醒；待重拍的組由 S7 剔除 |

## 輸出
| 路徑 | 格式 | 內容 |
|------|------|------|
| `data/raw/<scene>/<session>/` | 原檔 | 原始資料（預設**硬連結**：與下載的資料夾共用同一份檔案、不佔額外空間；跨檔案系統時自動改為複製） |
| `output/06_ingest/<scene>/run_*/manifest.csv` | csv | 每張影像：`file`（相對於 raw 資料夾）、狀態、原因、大小、0 填充、SHA-256、解碼尺寸、時間差、待重拍、對焦讀回 / 標定值 |
| `.../groups.csv` | csv | 每組：時間、時間差、待重拍與原因、電壓旗標、溫度、狀態（ok / retake / bad） |
| `.../contact_sheet_pNN.jpg` | jpg | 縮圖總覽，每組 cam0 \| cam1；綠框正常、橘框待重拍、紅框檔案有問題（不上傳 GitHub） |
| `.../stats.json` | json | `raw_dir`（**S7 由此找到影像**）、組數、時間差統計、檔案大小、拍攝起訖時間、匯入數量 |
| `.../checks.json`、`timing.json`、`config_used.yaml`、`run.log` | — | 框架共用 |

**硬連結注意**：`data/<scene>/<session>/` 與 `data/raw/...` 是同一份檔案，**不要直接編輯其中的影像**（另一邊也會變）。
刪掉下載的資料夾不影響 `data/raw`。想要完全獨立的副本時用 `--set params.ingest.link_mode=copy`。

## 通過條件
上表所有「門檻」通過（結束碼 0，更新 `output/06_ingest/<scene>/latest.txt`）。

## 程式來源
| 類別 | 內容 |
|------|------|
| 外部套件（只呼叫函式，未複製外部原始碼） | Python 標準函式庫 `hashlib.sha256`、`os.link`、`shutil.copy2`、`shutil.disk_usage`、`concurrent.futures.ThreadPoolExecutor`；OpenCV 4.11 `cv2.imdecode`、`cv2.resize`、`cv2.rectangle`、`cv2.putText`；NumPy。`SHA256SUMS` 採 GNU coreutils `sha256sum` 的輸出格式 |
| 本專題既有模組 | `common/core/step.py`（Step 框架、門檻、latest.txt、結束碼）、`common/core/io_utils.py`（json / csv 讀寫、中文路徑 `imwrite`、路徑工具） |
| 本檔自行撰寫 | session / group 解析與檢查、JPEG 結構檢查（含 UVC 0 填充判斷）、大小比對、只增不刪的匯入規劃與衝突偵測、`_history/` 保存、匯入後驗證、與 rig.yaml 的比對、重複影像偵測、manifest / groups 格式、縮圖總覽排版 |
| 沒有使用 GitHub 倉庫的程式碼 | — |

## 測試紀錄（2026-12-03，伺服器，輸出寫到 scratchpad）
| 測試 | 結果 |
|------|------|
| box_001 真實資料（60 組 / 120 張，跨檔案系統 → 複製） | 12 項檢查全部通過；時間差最大 2.05 ms；0.4 秒；縮圖總覽 60 組皆綠框 |
| 故意損壞的副本：截斷 1 張、刪 1 張、改 1 組對焦讀回、標 1 組待重拍 + 電壓旗標、複製 1 張成重複影格，並附損壞前的 SHA256SUMS | 結束碼 2；影像有問題 2 張（截斷、重複影格大小不符）、不完整 1 組、SHA256SUMS 不符 4 / 缺少 1、對焦不符 1 → 門檻失敗；待重拍、電壓、重複影像列為警告 |
| 重新匯入同一來源 | 182 個檔案皆「已存在」，沒有重複複製 |
| 來源中一張影像被換成不同內容 | 結束碼 1，列出衝突檔案，`data/raw` 未被改動 |
| 接續拍攝（新增 1 組、改寫 session_summary.json 與 SHA256SUMS） | 新組以硬連結加入，舊的 session 層級檔案移到 `_history/` |
| 來源 = `data/raw` 內的資料夾 | 只檢查、不複製 |
| 場景不符 / 來源不是 session | 結束碼 1，訊息指出原因 |
| 硬連結 | 來源與 raw 的 inode 相同、連結數 2 |

## 執行後請回報
1. 終端機最後的檢查結果（`[OK]` / `[!!]` / `[??]` 各行）與結束碼。
2. `output/06_ingest/box_001/latest.txt` 指向的 run 名稱。
3. 打開 `contact_sheet_p01.jpg` 看一下：有沒有紅框 / 橘框、哪些組沒拍到盒子或板子。

## 備註
- Task.md 原規劃的「快速覆蓋檢查」（抽樣做低解析度 SfM）不在本階段實作：物品場景只有約 120 張，S8 完整 SfM 只要幾分鐘，直接看 S8 結果；教室場景（下一階段）再視需要加入。
- 這批相機的 MJPEG 原始檔在 EOI 之後有 0 填充（UVC 緩衝 4 KB 對齊，最多約 4 KB），屬正常，不可裁掉（裁掉會改變 SHA-256）；`manifest.csv` 的 `pad_bytes` 記錄填充長度。
