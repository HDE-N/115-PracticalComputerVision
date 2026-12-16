# cleanup：模型清理（原 S12）

```bash
gs3d run cleanup --scene box_001 [--input-run <train 的 run>]
gs3d run cleanup --scene box_001 --set params.cleanup.sor_std_ratio=3.0
gs3d run cleanup --scene box_001 --set params.cleanup.sor_protect_sigma=0     # 關掉尺寸保護（對照用）
```

## 目的

train 的模型含整個房間的背景與漂浮雜點。依場景的 `crop` 只留物體周圍，再刪掉幾乎透明、過大、孤立的高斯，輸出 `cleaned.ply`。
以 gsplat 在 GPU 上渲染測試視角，比較清理前後「不透明區域」的 PSNR，確認清理沒有傷到物體。

順序：裁切 → 不透明度 → 尺度 → 統計式離群點（SOR）。

- SOR 只看高斯中心：k 個鄰居的平均距離 > 全體平均 + n·σ 的是候選。
- 尺寸保護：鄰居平均距離 ≤ `sor_protect_sigma` × 自身最大軸長的不刪（沒有紋理的平面由大而扁、中心稀疏的高斯覆蓋，不保護會被誤刪）。
- 不透明區域 = 清理後 alpha > `opaque_alpha` 的像素。物體區域（alpha > 0.5）只列出：半透明處的顏色有一部分來自被裁掉的背景，清理後必然變暗。

### `crop: auto`（M6c，2026-12-13）

場景檔的 `crop` 可以寫方框（`min`、`max`），或寫 `auto`（需要 `align.mode: charuco`）。`auto` 時由 align 後的稀疏點
與相機位置計算（`core/crop.py`，參數在 `params.yaml` 的 `crop_auto`）：

1. 桌面點：|y| ≤ `table_band_m` 的稀疏點（桌面與板子）；少於 `min_table_points` 時停止（結束碼 1），請改用手填方框。
2. x、z（M6e，2026-12-16 使用者同意）：align 模型中所有相機中心的 x、z 範圍，各邊向內縮 `camera_inset_m`
   （物體在相機繞的圈內）。相機少於 2 個或內縮後沒有範圍時，改用 M6c 的做法：桌面點的 `xz_percentile` 百分位，
   各邊外擴 `xz_margin_m`。
   - 原因：M6c 的桌面點百分位會被拍到的遠處桌面撐大（table_001 兩段合併時 x −1.082～+0.469 m），
     同一側又切到物體（「裁切框邊界」x_max 1.46%）；相機範圍是 x −0.778～+0.837、z −0.745～+0.772 m。
   - 相機只繞半圈時，物體可能在範圍的邊上而被切到：看「裁切框邊界」與 `cleanup_check.jpg`，必要時改手填方框。
3. 高度上限：x、z 在範圍內、y 在 (`table_band_m`, `max_height_m`] 的點取 `height_percentile` 百分位 + `height_margin_m`；
   沒有這種點時用 `max_height_m`。高於 `max_height_m` 的點（天花板、燈）不用。
4. 底面：`y_min_m`（−0.03 m）。

- 純函式、沒有隨機：align、train、train_sweep、cleanup、dense 都從同一個 align run 算出相同的框，舊的 align run 不用重跑。
  cleanup 用 train 使用的 align run。
- 框畫在 `align_check.jpg`（align 以 `crop: auto` 執行時）與 `cleanup_check.jpg`，請確認有包住所有物體；
  物體被切到時由「裁切框邊界」警告。
- 桌面沒有紋理時，桌面點只剩板子附近，框會太小；此時改用手填方框。

```bash
gs3d run cleanup --scene box_001 --set scene.crop=auto --no-latest      # 不改場景檔，試用自動裁切框
```

### 教室的 `crop: auto`（M7b，2026-12-16，PLAN.md 第 5.19 節）

場景檔 `type: room` 時改用教室的做法（`core/crop.py` 的 `auto_crop_room`）；`object`、`outdoor` 照上面的做法，框與紀錄不變。
教室的相機在房間中間，牆、桌椅、天花板都在相機範圍外面，所以不用相機範圍，也不需要地板上的點：

1. x、z：align 後**全部**稀疏點的 `room_xz_percentile`（0.5、99.5）百分位，各邊外擴 `room_margin_m`（0.10 m）。
   窗外零星的點（對面的大樓、樹）不會撐大框。
2. 高度上限：x、z 在範圍內的點，y 的 `room_y_percentile`（99.5）百分位 + `room_margin_m`（天花板、燈都包進去）。
3. 底面：`room_y_min_m`（−0.05 m，板面下 5 cm；地板在板面下約一個板厚 2.4 mm）。地板反光造成的「地板下方的點」不影響。
4. 稀疏點少於 `room_min_points`（1,000）時停止（結束碼 1；align 只警告），請改用手填方框。

- 計算紀錄另有 `method: room`、框外的點數、相機範圍，以及框比相機範圍各邊多出幾公尺（`reach_m`）。
  多出很多（例：某一邊 > 6 m）通常是窗外的點撐大了框：看 `align_check.jpg`，必要時改手填方框（用捲尺量教室，各邊外擴約 0.1 m）。
- 清理的做法與參數不變（M7b 決定 6）；room_001 的結果出來後再看要不要另訂。

## 上游

- train 的 run（預設 latest）：`point_cloud.ply`、stats.json 的 `input_run`（align run）、`test_every`、`psnr`、`rasterize_mode`。
  - 測試視角依 train run 的 `test_views.txt`（M6b）；沒有這個檔（匯入的原版 run 等）時依 `test_every` 重算，結果相同。
- 該 train run 所用的 align run（`ctx.upstream("align", ref=…)`）：`sparse_aligned/`（相機）、`dataset/images/`（實拍）、`alignment.json`（板子外框）。

## GPU

- SOR 的 kNN：GPU（Morton 排序 + 外擴候選 + 逐級放大，結果與暴力法相同，並抽樣驗證）；GPU 失敗時才用 CPU。
- 渲染比較：gsplat，沒有 CPU 版；沒有 GPU 時跳過比較並警告。
- 渲染模式依 train 的 `rasterize_mode`（classic / antialiased），記在 stats.json，export 沿用。

## 輸出

| 檔案 | 內容 |
|------|------|
| `cleaned.ply` | 清理後的 3DGS PLY（evaluate / export 的輸入） |
| `filter_steps.csv` | 欄位：`step, removed, remaining, rule`；有 GPU 時另加 `psnr_full_db, psnr_object_db, psnr_opaque_db`（每一步之後的渲染） |
| `cleanup_check.jpg` | 深色背景的俯視 / 側視圖；紅 = 被裁切框切到的高斯 |
| `render_compare.jpg` | 「實拍 \| 清理前 \| 清理後」 |

stats.json 的鍵（同原版）：
- `input_run, align_run, n_input, n_cleaned, keep_ratio, filter_steps, ply, ply_mb, splat_mb_estimate`
- `crop, crop_edge_ratio, bounds_p1_m, bounds_p99_m`
- `psnr_full_before, psnr_object_before, psnr_object_after, psnr_opaque_before, psnr_opaque_after, n_test_views, psnr_by_step`
- `below_crop, knn, rasterize_mode, gpu_used{knn,render}`
- `crop_auto`（只有 `crop: auto` 時才有；M6c）：`source, align_run, n_points, n_table, n_above, n_above_max_height,
  height_percentile_m`；M6e 起另有 `xz_source`（`cameras` 或 `table`）、`n_cameras`、`camera_inset_m`、
  `camera_xz_range{min,max}`（[x, z]）。`crop` 是實際使用的框。
  教室（`type: room`，M7b）：`source, align_run, method: room, n_points, xz_percentile, y_percentile, margin_m, y_min_m,
  n_outside_xz, n_cameras, camera_xz_range{min,max}, reach_m{x_min,x_max,z_min,z_max}`（框比相機範圍各邊多出的公尺）。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| kNN 抽樣驗證 | 與暴力法的最大差 < 1 µm | 是 |
| 清理後高斯數 | > 0 | |
| 裁切框邊界 | 桌面以上的不透明高斯貼在任一面 `crop_edge_band_m` 內的比例 ≤ `crop_edge_max_ratio` | 是 |
| 預估網頁模型大小 | 顆數 × 32 bytes ≤ `export.max_size_mb` | 是 |
| 清理前後渲染比較 | 沒有 GPU 時登記為未執行 | 是 |
| 渲染一致性 | 原始模型的測試視角 PSNR 與 train 記錄的差 < 0.1 dB | 是 |
| 不透明區域 PSNR | 清理前後下降 ≤ `max_psnr_drop_db` | 是 |

必要條件（M6e，checks.json 的 `"required": true`；`gs3d pipeline run` 只在這些未過時停止，docs/pipeline.md 第 2 節）：
清理後高斯數。其他都是只警告。

## 程式來源

- 移植自原資料夾 `S12/cleanup.py`。
- 分工：PLY `core/gs_ply.py`；kNN `core/knn.py`；渲染 `core/render.py`；測試視角 `core/views.py`；檢查圖 `core/plots.py`；
  自動裁切框 `core/crop.py` + `steps/_runs.py` 的 `crop_of`（M6c，自行撰寫）；流程 `steps/cleanup.py`。
- 外部：gsplat v1.5.3 `gsplat.rasterization`；PyTorch `torch.cdist`、`torch.topk`。
- 方法：統計式離群點濾除（Rusu et al., RAS 2008）；Morton 碼（F. Giesen, 2009）。
