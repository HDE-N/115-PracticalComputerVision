# 修改紀錄

格式依 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)。

## [未發布]

### 新增（P0：骨架、串流、自動調整，2026-12-13，程式完成，待驗收）
- 專案建立：CLAUDE.md（規則、Pi 硬體事實、SSD 確認方式）、PLAN.md（計劃書，使用者 2026-12-13 同意）、README.md。
- `python -m pi_rig`：一個行程持有相機，Flask 網頁。
- 單一串流：同一時間只有一個連線送影格，新的連線接手，舊的在下一個影格結束。
- 狀態列：溫度、電壓旗標、記憶體、本行程 CPU 與執行緒數、串流連線數、儲存檢查、各相機 fps 與影像統計。
- 自動調整相機參數：每台各自調整 gain（亮度規則）與對焦（清晰度），固定並可儲存到 `config/pi.yaml`。
- 手動調整對焦與 gain、套用設定檔。
- 儲存檢查：根目錄存在且可寫、不在 SD 卡的根檔案系統上、剩餘空間足夠。
- 測試：假相機的單元測試（設定檔、儲存、串流、自動調整、網址）。
- 驗收紀錄（2026-12-13）：
  - 伺服器：pytest 45 通過；ruff 3 個 PTH 錯誤，已修正（`Path.exists`、`Path.replace`、`Path.stat`），待重跑。
  - Pi：SSD 確認，`storage.root` 維持 `/mnt/ssd/3dgs_capture`（CLAUDE.md 第 3 節）。
