# S5：同步拍攝

> 狀態：**box_001 首次實拍完成（2026-12-02），S5 門檻全過**（數據見下方「實際數據」）。S2 燒機尚未執行。S3（標定）也使用本程式的標定模式拍照。

## 目標
每次觸發時 2 台相機各存一張 MJPEG 原始影像，記錄時間差、電壓、溫度、對焦讀回值，有問題時提示重拍。

## 檔案
| 檔案 | 在哪裡執行 | 用途 |
|------|-----------|------|
| `capture_rig.py` | Pi | 同步拍攝（場景 / 標定模式），筆電網頁預覽與操作 |

## 執行
```bash
tmux new -s rig
python S5/capture_rig.py --mode calib --profile object          # S3 標定照片 + Pi 端標定（見 ../S3/README.md）
python S5/capture_rig.py --scene box_001 --profile object        # 拍盒子（P0 場景）
```
筆電瀏覽器開 `http://<Pi 的 IP>:8000`：按「拍攝」或空白鍵；終端機 Enter 也可拍攝，`q` 結束。
結束後執行 `sudo shutdown -h now` 再拔電。

## 輸出
`/mnt/ssd/3dgs_capture/<scene>/<session>/`：`session.json`、`group_xxxxx/cam{0,1}.jpg`、`group_xxxxx/group.json`、`session_summary.json`。
標定模式另有 `calib/`（每次計算的結果，見 [../S3/README.md](../S3/README.md)）。

結束：終端機 `q`、Ctrl+C 或 `kill` 都會正常關閉相機並寫出 `session_summary.json`（收尾期間忽略重複的中斷）。

## 通過條件
時間差 ≤ 20 ms 的組 ≥ 95%、掉幀 0、電壓不足 0。

## 實際數據
| 項目 | box_001，session `20261202_175718`（2026-12-02） |
|------|------|
| 組數 / 張數 | 60 組 / 120 張（計畫 80–120 組；夠不夠由 S8 註冊率判斷） |
| 影像 | 2048×1536 原始 MJPEG（`raw_mjpeg: true`），平均 264 KB/張，共 32 MB；檔尾 EOI 之後有 0 填充（UVC 緩衝 4 KB 對齊），屬正常 |
| 拍攝時間 | 第 1 組 18:52:14 → 第 60 組 19:04:43（約 12.5 分鐘；程式開啟共 68.5 分鐘） |
| 時間差 | 平均 1.9 ms、最大 2.05 ms（門檻 20 ms）→ 100% 合格 |
| 待重拍 / 電壓不足 / 相機斷線 | 0 / 0 / 0 |
| 對焦讀回 | 兩台每組皆 150（= S3 標定值） |
| Pi 溫度 | 44.7–49.1°C |
| 擺放 | 白色紙盒 + ChArUco 板平放在桌上（板子在盒子旁、未被遮住） |

資料已下載到伺服器 `data/box_001/20261202_175718/`，下一步以 S6 匯入（[../S6/README.md](../S6/README.md)）。
