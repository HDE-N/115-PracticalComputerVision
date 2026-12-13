# 修改紀錄

格式依 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)。

## [未發布]

### 新增（P1：拍照、檔案管理，2026-12-13，程式完成，待驗收）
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
  - Pi：拍攝端換成 Raspberry Pi 4 Model B（8 GB，`res4`）。第一次啟動時 cam0 的 by-path 不存在，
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
