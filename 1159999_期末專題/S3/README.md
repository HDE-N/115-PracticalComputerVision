# S3：相機標定（內參 + rig 外參）—— 在 Pi 上拍完立刻計算

> 狀態：**實機標定通過（2026-12-02）**：內參 RMS 0.195 / 0.202 px（各 18 張）、外參 RMS 0.933 px（17 組）、基線 340.2 mm（實測 341 mm，誤差 0.22%），session 20261202_172847 / run_20261202_174227；已寫入 `config/rig.yaml` profiles.object。
> 經驗：第一次外參 4.7 px（單台都 < 0.3 px），逐組相對位姿分析顯示兩台相對俯仰在搬動 rig 後跳動約 1°（間距穩定）→ 相機固定不牢；加固後 0.93 px。外參 RMS 偏高而單台正常時，先檢查相機固定，而不是重拍。

## 目標
求出每台相機的內參（焦距、主點、畸變）與兩台相機的相對位置（rig 外參），寫入 `config/rig.yaml`，供 S8 SfM 固定內參與 rig 約束使用。
**拍完照直接在 Pi 上計算**，看到誤差後可以馬上排除壞組、在同一個 session 補拍再算，不用等傳到伺服器。

## 檔案
| 檔案 | 用途 |
|------|------|
| `../S5/capture_rig.py --mode calib` | 拍 ChArUco 標定照片 + 網頁上的「Pi 端標定」面板 |
| `../common/pi_calib.py` | 標定核心：ChArUco 偵測（快取）、內參、外參、每組誤差、寫入 rig.yaml（只依賴 numpy / opencv / PyYAML） |
| `../config/params.yaml` `calib` | 門檻（沿用 1151125）：內參 RMS < 0.5 px、外參 RMS < 1 px、基線誤差 < 2% |
| `../config/pi.yaml` `rig_measured_baseline_mm` | 游標卡尺實測的兩台相機鏡頭中心距離（mm），網頁上也可輸入 |
| `../config/board.yaml` | 標定板：DICT_5X5_100、12×9 方格（88 個內角點）、方格 30 mm、ArUco 22.5 mm（360×270 mm） |

## 演算法（參考 1151125，改用 OpenCV 內建函式）
Pi 的 `rig` 環境是 OpenCV 5.x、沒有 scipy，1151125 的程式（需要 OpenCV 4.x + scipy）不能直接在 Pi 上跑，因此以相同流程重寫：
1. **偵測**：`cv2.aruco.CharucoDetector`（`tryRefineMarkers`，次像素角點），全解析度灰階影像；結果快取在 `<session>/calib/detections_cache.json`，補拍後只偵測新照片。
2. **內參**（每台相機）：`cv2.calibrateCameraExtended`（Zhang 平面標定，5 個畸變係數）；RMS 超過門檻時**逐張剔除誤差最大的照片**後重算（最多 20%，至少保留 10 張），同 1151125 `calib_intrinsic.py`。
3. **外參**：兩台都看到板子的組，取共同角點，`cv2.stereoCalibrateExtended`（`CALIB_FIX_INTRINSIC`）最小化兩台的重投影誤差；2 台相機時與 1151125 的 Bundle Adjustment 等價。同樣逐組剔除。
4. **判定**：內參 RMS、採用張數、外參 RMS、基線 vs 實測；角點涵蓋率 < 60% 時警告（補拍畫面四角）。
5. **每組建議**：誤差 > 門檻 2 倍、或角點不足 / 共線的組標示「建議重拍」。

合成資料測試（已知 K 與基線 65.1 mm，24 組，2048×1536）：fx / fy 誤差 < 0.5%、基線 65.01 mm（誤差 0.13%），內參 RMS 約 0.22 px、外參 0.31 px；
故意放入一組兩台照片配錯的資料，第 1 輪就被自動剔除並標示建議重拍。Pi 5 上首次計算約 3 秒（24 組），之後有快取約 0.1 秒（不含新照片的偵測）。

## 執行
前置：S1 完成（**解析度、每台相機的對焦值已鎖定**，`config/pi.yaml`）；兩台相機已牢固固定在 rig 上；量好相機間距。
標定與「解析度 + 每台相機的對焦值 + 兩台相對位置」綁定，**標定後這三者都不能再改**，改了要重新標定。

```bash
conda activate rig && cd ~/115-PracticalComputerVision/1159999_期末專題
tmux new -s calib
python S5/capture_rig.py --mode calib --profile object
# 補拍 / 重新計算時接續同一個 session：
python S5/capture_rig.py --mode calib --profile object --session <session 名稱>
```
（cam_web.py 要先關閉，相機一次只能被一支程式開啟。）筆電瀏覽器開 `http://<Pi 的 IP>:8000`。

1. **拍照**（相機固定、移動標定板）：共 20–30 組，按「拍攝」或空白鍵；每組顯示兩台的角點數。
   - 距離 0.4–0.9 m（涵蓋之後拍物體的距離）。
   - 板子輪流出現在畫面**四角、邊緣、中央**；板子要**傾斜**（左右、上下 30–45°），不要每張都正對。
   - **至少一半的組兩台都拍到板子**（外參需要）。按下時板子要靜止。
2. 在「Pi 端標定」面板輸入**相機間距實測值（mm）**，按 **「執行標定」**。
3. 看結果：
   - 綠色「通過」→ 按 **「寫入 config/rig.yaml」**，6 秒內再按一次確認。
   - 未通過 / 有「建議重拍」的組 → 按該組的 cam0 / cam1 連結看照片（綠圈 = 偵測到的角點），按「排除」（**只記錄在 `calib/exclude.json`，原始影像不刪**），
     在相同位置補拍幾組，再按「執行標定」。
   - 角點分布圖的**紅色格子**代表沒有角點，請補拍板子在那些位置的照片。
4. 結束：終端機 `q`（tmux 內），或 Ctrl+C。

## 輸出
`/mnt/ssd/3dgs_capture/calib_object/<session>/`
| 路徑 | 內容 |
|------|------|
| `group_xxxxx/cam{0,1}.jpg`、`group.json` | 原始標定照片（只增不刪） |
| `calib/run_<時間>/summary.json` | 每次計算的完整結果：K、dist、R、T、RMS、每組誤差、門檻、對焦值 |
| `calib/run_<時間>/per_group_errors.csv` | 每組的角點數、誤差、是否採用、原因、是否建議重拍 |
| `calib/run_<時間>/coverage_cam{i}.png` | 角點分布圖 |
| `calib/exclude.json` | 手動排除的組 |
| `calib/latest.txt` | 最近一次通過門檻的 run |

`config/rig.yaml` 的 `profiles.object`：每台相機的 COLMAP `FULL_OPENCV` 參數（fx, fy, cx, cy, k1, k2, p1, p2, k3, k4, k5, k6）、
`cam_from_rig`（R、t，**公尺**，cam0 為 rig 原點）、解析度、對焦值、RMS、基線（公尺）與實測值、來源 session / run。

## 通過條件
| 項目 | 條件 |
|------|------|
| 內參 | 每台 RMS < 0.5 px，採用 ≥ 10 張 |
| 外參 | RMS < 1 px，採用 ≥ 5 組 |
| 基線 | 標定值與游標卡尺實測值誤差 < 2% |
| 涵蓋率 | ≥ 60%（警告，不影響通過） |

## 請貼回給 Claude 的資訊
1. 面板上的結果（通過與否、每台 RMS / 採用張數 / 涵蓋率 / fx fy cx cy、外參 RMS、基線與實測值），或 `calib/run_<時間>/summary.json`。
2. 是否已寫入 `config/rig.yaml`（貼 `profiles.object` 段落）。
3. 若有排除的組，說明原因（例如板子模糊、只拍到一角）。
