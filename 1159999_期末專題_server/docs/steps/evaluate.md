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

GPU：不使用（數萬顆高斯的 NumPy / OpenCV 運算；彙整只讀 json）。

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
