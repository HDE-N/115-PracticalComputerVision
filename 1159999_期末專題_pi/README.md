# 1159999_期末專題_pi — 拍攝端（Raspberry Pi）

一個網頁整合即時串流、自動調整相機參數、拍照、標定、錄影與檔案管理。
伺服器端的分析程式在 `../1159999_期末專題_server/`。規則見 [CLAUDE.md](CLAUDE.md)，計劃與狀態見 [PLAN.md](PLAN.md)。

| 階段 | 內容 | 狀態 |
|------|------|------|
| P0 | 骨架、單一串流、狀態列、相機設定、自動調整 | 驗收通過（2026-12-13，Pi 4 實機） |
| P1 | 拍照、檔案管理 | 程式完成，待驗收（2026-12-13） |
| P2 | 標定、重新標定、寫入 rig.yaml | — |
| P3 | 片段錄影（每段最多 1 分鐘） | — |

## 安裝（Pi，conda 環境 `rig`）

```bash
conda activate rig
pip install -r requirements.txt      # numpy、opencv-python-headless、PyYAML、Flask（已有的不會重裝）
```

需要系統指令 `v4l2-ctl`（v4l-utils）與 `vcgencmd`（Raspberry Pi OS 內建）。

## 使用

```bash
cd 1159999_期末專題_pi
python -m pi_rig                     # 依 config/pi.yaml 開啟相機，套用 default_profile 的控制項
python -m pi_rig --profile object --port 8000
```

筆電瀏覽器開 `http://<Pi 的 IP>:8000`（查 IP：`hostname -I`），Ctrl+C 結束。

- **同一時間只有一個分頁能看串流**：重新整理或在另一個分頁開啟時，新的接手，舊的停止（不會留下未釋放的連線）。
- **相機同一時間只能被一支程式開啟**：不要與原資料夾的 `S1/cam_web.py`、`S5/capture_rig.py` 同時執行。

### 自動調整相機參數

1. 把 ChArUco 板或有紋理的物體放在拍攝距離（object 約 0.5–1 m）、畫面中央的框內，兩台都要看得到；拍攝期間不要移動。
2. 按「自動調整」，約 1–2 分鐘。兩台相機各自調整：
   - gain：亮度 100–150、過曝 < 1% 中最小的值（gain 越小雜訊越少）；
   - 對焦：清晰度最高的值（粗掃 0–1023，再在最佳值附近細掃）。
3. 看每台的結果與警告；沒問題就按「儲存」（二次確認），寫入 `config/pi.yaml` 的 `profiles.<設定檔>.cameras`。
   之後程式啟動時都用這組值，不會自動再調。
4. **對焦改變後，相機內參要重新標定**（P2）。

也可以在網頁上手動調整每台的對焦與 gain，再按「儲存」。

### 拍照

1. 「拍照」區輸入場景名稱（英數字、`_`、`-`；要和伺服器的 `configs/scenes/<場景>.yaml` 同名），按「開始拍照」。
   - 會先做儲存檢查，不通過就不開始。
   - 存檔位置：`<storage.root>/photo/<場景>/<YYYYMMDD_HHMMSS>/`。
2. 按「拍攝」或空白鍵，兩台同步拍一組。每組都會檢查以下項目，不符合就標記「待重拍」，照片照樣保存，伺服器匯入後會剔除：
   - 時間差 > 20 ms；
   - 電壓不足；
   - 對焦讀回與設定不同。
3. 按「結束拍照」：寫入 `session_summary.json` 與 `SHA256SUMS`（伺服器匯入時逐檔比對）。
   - 程式結束（Ctrl+C）時，開著的 session 會自動結束。
   - 已結束的 session 可以在「檔案」區「接續拍攝」，組號接著編。

**拍照 session 開著時，不能自動調整、換設定檔或改對焦與 gain**：同一個 session 的對焦必須一致。

連續 3 組電壓不足時，這個 session 停止拍攝；請結束 session、檢查供電後再開新的。

格式和原資料夾 S5 相同（`session.json`、`group_xxxxx/{cam0.jpg, cam1.jpg, group.json}`、`session_summary.json`），伺服器 `gs3d run ingest` 直接讀取。

### 檔案

- **列表**：照片 session，以及每個 session 的組數、待重拍數、大小、備註、是否已結束。
- **內容**：每組的時間差、待重拍原因、兩台縮圖；點縮圖看大圖。
- **下載**：單一檔案（原檔）。
- **備註**：寫入 session 的 `notes.txt`。
- **刪除**：整個 session，要二次確認；開著的 session 不能刪。
- **傳到伺服器**：網頁顯示 rsync 指令，把 `<伺服器資料夾>` 換成伺服器上的位置後，在伺服器執行，例：
  ```bash
  rsync -av --progress piuser@<Pi IP>:/mnt/ssd/3dgs_capture/photo/<場景>/<session>/ <伺服器資料夾>/<場景>/<session>/
  gs3d run ingest --scene <場景> --source <伺服器資料夾>/<場景>/<session>
  ```

所有檔案操作都限制在 `<storage.root>/photo/` 之內。

## 設定檔

| 檔案 | 內容 |
|------|------|
| `config/pi.yaml` | 相機（by-path）、解析度、控制項、對焦設定檔與每台相機的值、儲存位置（`storage`）、網頁、自動調整的參數、拍照（`capture`：觸發後收幾張、時間差上限、對焦檢查）、供電（`power`：電壓不足幾組就停止） |

`storage.root` 要在 SSD 上；確認方式見 CLAUDE.md 第 3 節。

## 測試（伺服器，gs3d 環境）

```bash
cd 1159999_期末專題_pi
pip install flask                    # 第一次
ruff check .
python -m pytest
```

測試使用假相機，不需要實際相機與 Pi。

## 程式來源

| 模組 | 來源 |
|------|------|
| `pi_rig/cameras.py` | 原資料夾 `common/pi_common.py`（Camera、v4l2_set / v4l2_get、decode_reduced、sharpness、is_valid_jpeg） |
| `pi_rig/config.py` | 原資料夾 `common/pi_common.py`（wanted_controls、write_profile_camera_controls） |
| `pi_rig/tuning.py` | 原資料夾 `common/pi_common.py`（software_autofocus）；gain 的規則來自原資料夾 `S1/README.md` 第 4 步 |
| `pi_rig/system.py` | 原資料夾 `common/pi_common.py`（get_throttled、read_temp_c、read_mem_used_mb） |
| `pi_rig/photo.py` | 原資料夾 `common/pi_common.py`（pick_synchronized；只改 lambda 的變數綁定，測試對照原版結果相同）與 `S5/capture_rig.py`（拍一組、待重拍判斷、session 檔案格式） |
| `pi_rig/stream.py`、`storage.py`、`files.py`、`app.py`、`web/index.html` | 自行撰寫（網頁的版面參考原資料夾 `S1/cam_web.html`；拍照的提示音同 `S5/capture_rig.py`） |
| 外部 | OpenCV（V4L2 擷取、`imdecode`、`Laplacian`）、Flask、PyYAML、`v4l2-ctl`、`vcgencmd` |
