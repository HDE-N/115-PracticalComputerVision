# ingest：匯入與完整性檢查（原 S6）

```bash
gs3d run ingest --scene box_001 --source <Pi 下載的 session 資料夾>
gs3d run ingest --scene box_001 --source ../1159999_期末專題/data/box_001/20261202_175718 --set params.ingest.link_mode=copy
```

## 目的

把 Pi 拍攝的 session 匯入工作區 `data/raw/<scene>/<session>/`，並做以下檢查：
- 逐張檢查影像是否完整（大小、SHA-256、JPEG 結構、能否解碼、解析度）。
- 確認拍攝條件與標定（rig.yaml）一致。
- 產生後續步驟使用的 `manifest.csv`。

原始資料只增不刪：
- 已匯入的檔案不覆寫。
- 同名但內容不同視為衝突，整批停止，不做任何變更。
- session 層級的 json（接續拍攝時 Pi 會改寫）的舊版移到 `_history/`。

## 輸入

- `--source`：內含 `session.json`、`session_summary.json`、`group_xxxxx/{cam0.jpg, cam1.jpg, group.json}`。
  - 相對路徑先找目前目錄，找不到再找專案根目錄。
  - 選用的 `SHA256SUMS`：Pi 上 `sha256sum` 的輸出，做傳輸前後的比對。
- 設定：`params.ingest`、`rig.profiles.<session 的 profile>`、場景的 `profile`。

## 輸出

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

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 有影像組 | > 0 組 | |
| 影像檔案完整（大小 = group.json、JPEG 結構、可解碼、解析度） | 有問題 0 張 | |
| 每組都有所有相機的影像與 group.json | 不完整 0 組 | `require_all_cams: false` 時 |
| 匯入後 SHA-256 / 硬連結驗證 | 不符 0 | |
| 與 Pi 端 SHA256SUMS 比對（有檔案時） | 不符 0、缺少 0 | |
| 時間差 ≤ `max_skew_ms` 的組比例 | ≥ `min_skew_ok_ratio` | |
| 解析度與標定相同、對焦讀回與標定相同 | 相同 | `require_calib_match: false` 時 |
| 設定檔已標定 | — | 是（沒有標定時） |
| session 設定檔 = 場景設定檔 | 相同 | `require_calib_match: false` 時 |
| Pi 標記待重拍的組、電壓 / 降頻旗標、完全相同的影像、session_summary.json、data/raw 中有來源沒有的檔案 | — | 是 |

JPEG 結構：這批 UVC 相機的影像在 EOI（FFD9）之後補 0 到 4 KB 對齊，屬正常；EOI 之後有非 0 資料才算損壞。

## 程式來源

- 移植自原資料夾 `S6/ingest.py`。
- 計算的部分在 `core/capture.py`（檔案檢查）與 `core/plots.py`（縮圖總覽）；流程在 `steps/ingest.py`。
