# evaluate：評估（原 S11 evaluate）

```bash
gs3d run evaluate --scene box_001 [--input-run <cleanup 的 run>]
gs3d run evaluate --scene box_001 --set params.evaluate.object_min_height_m=0.02
```

## 目的

1. 從 cleanup 的 run 沿 stats.json 的 `input_run` 往回追 train → align → sfm → preprocess → ingest，
   彙整各步的通過與否、主要指標、耗時，以及專題目標（註冊率、重投影誤差、尺度、PSNR、物體尺寸、網頁大小）是否達成。
2. 從 `cleaned.ply`（公尺、Y 朝上）量測桌上物體的長、寬、高：
   不透明（≥ `object_min_alpha`）且高於桌面 `object_min_height_m` 的高斯 → 俯視格點 → 連通區域取最大一團 →
   最小外接矩形求方向 → 長、寬、高取 `dim_percentile` 百分位範圍。有實測尺寸（場景檔 `measured.object_dims_mm`）時檢查誤差。
   - 桌面高度（M6a）：`params.evaluate.table_y_m` 有填數值時照用；`null`（預設）時 charuco 場景 = −`board.yaml` 的
     `thickness_mm` / 1000，`align.mode: none` = 0（[data_contracts.md](../data_contracts.md) 第 15 節）。
     來源寫在 log 與 summary.md 的方法說明。
3. 多物體（M6c，2026-12-13；場景檔 `measured.objects: [{name, dims_mm}]`，與 `object_dims_mm` 擇一）：
   - 所有 ≥ 100 顆高斯的連通區域都量（不受 `list_components` 限制），全部列在 log 與 `components.csv`。
   - 配對成本 = 兩邊各自由大到小排序後三邊誤差的最大值（%）；以 scipy `linear_sum_assignment` 求一對一配對。
   - 每個物體一項檢查「物體尺寸：<名稱>」；沒配到的物體不通過；多出來的區域只列出。
   - 側視圖、物體周圍桌面高度、`metrics.json` 的 `object`（網頁顯示的尺寸）仍是最大的一團。
   - 物體之間要隔開約 2 cm 以上（5 mm 格點 + 閉運算），否則會連成一團。

```bash
gs3d run evaluate --scene box_001 --no-latest --set scene.measured.object_dims_mm=null \
  --set 'scene.measured.objects=[{name: box, dims_mm: [210, 140, 105]}]'
```

GPU：物品場景不使用（數萬顆高斯的 NumPy / OpenCV 運算；彙整只讀 json）；教室模式的格點計數用 GPU（見下面「教室模式」）。

## 教室模式（場景 `type: room`，M7d，PLAN.md 第 5.21 節）

```bash
gs3d run evaluate --scene room_001
gs3d run evaluate --scene table_001 --no-latest --set scene.type=room     # 冒煙測試（數值沒有意義）
```

教室不量物體，改量房間，並輸出平面圖與可走範圍（`core/room.py`）。追溯各步、目標達成表照舊。

1. 地板高度：同桌面高度（`table_y_of`；板子平放在地板上，= −板厚）。
2. 只用不透明度 ≥ `object_min_alpha` 的高斯。
3. 牆的方向：地板以上 `room_wall_y_m`（0.3–2.0 m）的高斯抽樣 `room_sample`（20 萬，固定種子）顆，
   旋轉角 −45°～+45° 每 `room_yaw_step_deg`（0.5°）算一次 x、z 的 `room_dim_percentile`（1–99）百分位方框面積，
   取面積最小的角度。板子沒有和牆平行也量得準。
4. 長、寬：轉正後 x、z 的百分位範圍（長邊叫長）；高：所有不透明高斯 y 的上百分位 − 地板。
5. 與場景檔的 `measured.room_dims_m: [長, 寬, 高]`（公尺）比較：長寬依大小配對，高另外比。**只列出，不當門檻**。
6. 平面圖格點：場景的裁切框範圍（`crop: auto` 時用 cleanup 記錄的框）內、`floor_cell_m`（5 cm）的俯視格子，
   align 的座標軸（x 向右、z 向下）。
   - 每格數地板以上 `obstacle_y_m`（0.1–1.8 m）的不透明高斯；≥ `obstacle_min_count`（5）= 障礙。
     計數用 GPU（PyTorch bincount），沒有 GPU 時用 NumPy（結果相同），stats 的 `gpu_used.floor_grid` 記錄。
   - 可走 = 不是障礙、離障礙 ≥ `walk_clearance_m`（0.25 m），而且和相機位置（align run 的相機中心，人走過的地方）連通。
     相機旁邊就是桌椅時，以相機周圍 `walk_clearance_m` 內的可走格子為準。

輸出（教室模式；不寫 `components.csv`、`measure_check.jpg`）：

| 檔案 | 內容 |
|------|------|
| `floorplan.png` | 俯視平面圖：障礙（深灰）、可走（淺綠）、相機路線（橘點）、板子（綠框）、量到的房間方框（藍）、1 m 比例尺、長寬高 |
| `room_check.jpg` | 轉正後的兩個側視圖（長–高、寬–高）：不透明高斯（抽樣）、地板（綠）、天花板（紅）、牆（藍） |
| `walkable.json` | 可走範圍（[data_contracts.md](../data_contracts.md) 第 20 節）；M7e 網頁走動時擋牆用 |

metrics.json：`object` 為 null，另加 `room`（data_contracts.md 第 20 節）；目標達成表的「物體尺寸誤差」換成
「房間尺寸誤差」（判定「只列出」）；summary.md 的物體一節換成房間一節。stats.json 另加 `room`、`gpu_used`。

| 檢查（教室模式） | 門檻 | 只警告 |
|------|------|--------|
| 找到房間 | 不透明高斯 ≥ `room_min_gaussians`（10,000）、長寬 ≥ `room_min_side_m`（1.0 m）、高 ≥ `room_min_height_m`（1.5 m） | |
| 房間尺寸 | 有實測值時列出誤差；沒有時提醒填入 | 是 |
| 相機位置在空地上 | 相機中心所在的格子不是障礙的比例 ≥ `camera_free_min_ratio`（0.9）；不通過代表障礙門檻太低或有漂浮物 | 是 |

參數是依教室尺度估計的初始值；room_001 的結果出來後，要改需經使用者同意。

## 輸出

| 檔案 | 內容 |
|------|------|
| `metrics.json` | `scene, generated, s11_run, runs, steps, targets, object, components, pipeline_total_s`；多物體時另有 `objects` |
| `summary.md` | 目標達成表、物體尺寸、各步驟摘要；多物體時另有「各物體」表 |
| `components.csv` | 欄位：`rank, n, center_x_m, center_z_m, length_mm, width_mm, height_mm, yaw_deg, measured`；多物體時另有 `name, err_pct_max` |
| `measure_check.jpg` | 量測檢查圖；多物體時配對到的區域也畫綠框（圖上只畫編號 #n，OpenCV 不能畫中文；名稱對照在 summary.md） |

stats.json 的鍵（同原版）：`input_run, runs, object, targets, pipeline_total_s`；多物體時另有 `objects`。

`objects` 每個元素：`name, dims_mm`（場景檔的實測值）、`component`（配對到的編號，1 起算；沒配到為 null）、
`measured_mm`（量到的長寬高）、`err_pct`（排序後三邊誤差）、`ok`。

`crop: auto`（M6c）時，檢查圖的裁切框用 cleanup stats.json 記錄的框。

- 追溯時每一步的狀態：通過 / 未達門檻，流程自動採用（manifest 的 `adopted.by` 是 pipeline，M6e）/
  未達門檻，使用者採用（該 run 是 latest）/ 未達門檻 / 沒有 checks.json。
- 摘要的指標（M6e）：錄影模式的 S6 列 session、片段數、影格數、總長、有問題的影格、兩台重疊；
  S7 列保留 / 影格數、各台張數、合併的段數（照片模式不變）。
- 多段錄影（preprocess 的 stats 有 `input_runs`）時 S6 每一段一列（依時間排序），
  `metrics.json` 的 `runs.S6` 是逗號連接的各段 run；耗時合計包含每一段的 ingest。
- 目標未達時的備註由該步的 checks.json 與 latest.txt 判斷。
- 追溯中斷（上游 run 找不到）時只警告，相關目標顯示「未量測」。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 上游各步通過門檻 | 全部通過且追溯完整 | 是 |
| 找到物體 | 最大的一團 ≥ 100 顆高斯 | |
| 物體尺寸 | 兩邊各自由大到小排序後的最大誤差 ≤ `max_dim_err_pct`；沒有實測值時只警告 | 沒有實測值時 |
| 物體尺寸：<名稱>（多物體，M6c） | 配對到一個區域，且最大誤差 ≤ `max_dim_err_pct` | |

目標達成表的「物體尺寸誤差」：多物體時顯示所有物體的最大誤差與配對數（例：`最大 1.20%（配對 3/3）`），全部配對到且都達標才算達成。

## 程式來源

- 移植自原資料夾 `S11/evaluate.py`。
- 分工：量測與多物體配對 `core/measure.py`；PLY `core/gs_ply.py`；追溯、目標達成表與 summary.md `steps/evaluate.py`。
- 外部：OpenCV（形態學、連通區域、最小外接矩形）、NumPy、scipy `linear_sum_assignment`（多物體配對）。
