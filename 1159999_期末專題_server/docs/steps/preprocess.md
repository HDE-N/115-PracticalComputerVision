# preprocess：模糊、重複、曝光檢查（原 S7）

```bash
gs3d run preprocess --scene box_001 [--input-run <ingest 的 run>]
```

## 目的

讀 ingest 的 `manifest.csv`，逐張計算三個量：
- 清晰度：縮圖的 Laplacian 變異數；
- 平均亮度；
- 過曝比例。

以「組」為單位決定保留或剔除（rig 約束需要整組），保留的影像放到 `images/cam{i}/<group>.jpg` 給 sfm。
原始檔不動，所有決定與原因寫在 `frames.csv`。

判定規則（參數在 `params.preprocess`）：
1. ingest 判定有問題的組一律剔除；Pi 標記「待重拍」的組在 `reject_flagged: true` 時剔除。
2. 模糊：Laplacian 變異數 < `blur_abs_min`，或 < 該相機中位數 × `blur_rel_ratio`。
3. 同一組中模糊影像數 ≥ `group_reject_bad` 時整組剔除。
4. 重複：與「上一個保留組」各相機縮圖的平均灰階絕對差 < `dedupe_min_diff` 時剔除。
5. 曝光：過曝（≥ 250 的像素比例 > `saturated_max_ratio`）、過暗（平均亮度 < `dark_mean_min`）只標記，不剔除。

## 輸入

- ingest 的 run：`manifest.csv`，以及 `stats.json` 的 `raw_dir`、`cameras`、`image_size`、`profile`。

## 輸出

| 檔案 | 內容 |
|------|------|
| `images/cam{i}/<group>.jpg` | 保留的影像。硬連結到 raw；上游是匯入的 run 時改為複製 |
| `frames.csv` | 欄位：`group, cam, file, keep, reason, flags, lap_var, lap_rel, mean, sat_ratio, blurry, saturated, dark, note` |
| `groups.csv` | 欄位：`group, keep, reason, s6_status, n_blurry, diff_prev_kept` |
| `rejected_pNN.jpg` | 被剔除（紅框）或被標記（橘框）的影像縮圖；有才產生 |

stats.json 的鍵：
- `input_run, raw_dir, cameras, image_size, profile`
  - `raw_dir` 沿用 ingest 記錄的值（相對於工作區）；上游是匯入的 run 時記錄絕對路徑（docs/data_contracts.md 第 8 節）。
- `n_groups, n_kept, keep_ratio, rejected{S6,待重拍,模糊,幾乎相同}, kept_groups, n_images_kept`
- `sharpness{cam<i>{median,min,min_rel}}, diff_prev_kept_min, n_saturated, n_dark, sat_ratio_max`
- `images_dir, sheets`

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 保留比例 | ≥ `min_keep_ratio` | |
| 過曝的影像、過暗的影像 | 0 張 | 是 |

## 程式來源

- 移植自原資料夾 `S7/preprocess.py`。
- 量測在 `core/capture.py`，縮圖總覽在 `core/plots.py`，流程在 `steps/preprocess.py`。
- 「Laplacian 變異數」清晰度指標：Pech-Pacheco et al., ICPR 2000。
