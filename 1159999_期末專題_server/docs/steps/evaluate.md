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

GPU：不使用（數萬顆高斯的 NumPy / OpenCV 運算；彙整只讀 json）。

## 輸出

| 檔案 | 內容 |
|------|------|
| `metrics.json` | `scene, generated, s11_run, runs, steps, targets, object, components, pipeline_total_s` |
| `summary.md` | 目標達成表、物體尺寸、各步驟摘要 |
| `components.csv` | 欄位：`rank, n, center_x_m, center_z_m, length_mm, width_mm, height_mm, yaw_deg, measured` |
| `measure_check.jpg` | 量測檢查圖 |

stats.json 的鍵（同原版）：`input_run, runs, object, targets, pipeline_total_s`。

- 追溯時每一步的狀態：通過 / 未達門檻，使用者採用（該 run 是 latest）/ 未達門檻 / 沒有 checks.json。
- 目標未達時的備註由該步的 checks.json 與 latest.txt 判斷。
- 追溯中斷（上游 run 找不到）時只警告，相關目標顯示「未量測」。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 上游各步通過門檻 | 全部通過且追溯完整 | 是 |
| 找到物體 | 最大的一團 ≥ 100 顆高斯 | |
| 物體尺寸 | 兩邊各自由大到小排序後的最大誤差 ≤ `max_dim_err_pct`；沒有實測值時只警告 | 沒有實測值時 |

## 程式來源

- 移植自原資料夾 `S11/evaluate.py`。
- 分工：量測 `core/measure.py`；PLY `core/gs_ply.py`；追溯、目標達成表與 summary.md `steps/evaluate.py`。
- 外部：OpenCV（形態學、連通區域、最小外接矩形）、NumPy。
