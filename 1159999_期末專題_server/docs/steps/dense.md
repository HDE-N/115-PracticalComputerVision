# dense：稠密重建（原 S11 dense，幾何參考）

```bash
gs3d run dense --scene box_001 [--input-run <align 的 run>]
gs3d run dense --scene box_001 --dry-run                          # 只組 COLMAP 指令並用 -h 檢查參數名稱
gs3d run dense --scene box_001 --reuse-dense <之前的 dense run>   # 沿用之前的 dense/（不重跑 COLMAP），只重做裁切與分析
gs3d run dense --scene box_001 --set "pipeline.dense.meshers=[poisson]"
```

## 目的

3DGS 適合看，幾何不一定準。以 COLMAP 的 PatchMatch 多視角立體產生稠密點雲與網格：
1. 第二個物體尺寸量測來源（和 evaluate 的 3DGS 量測互相驗證）；
2. 獨立驗證 align 的對齊（板子範圍的稠密點應在 y = 0）；
3. 網格。

不在正式流程（`PIPELINE_ORDER`）中，不影響 cleanup / export。量測參數沿用 `params.evaluate`。

## 流程與 GPU

1. 參數名稱檢查：`colmap <指令> -h`。delaunay_mesher 不符時只警告並略過 Delaunay 網格；其他不符就停止。
2. `image_undistorter`（CPU）→ 工作區 `dense/`。
3. `patch_match_stereo`（GPU，沒有 CPU 版）。進度寫到 status.json。
4. `stereo_fusion`（CPU）→ `dense/fused.ply`。
5. 裁切到場景 crop → `fused_crop.ply`。
6. 網格（CPU）：`poisson_mesher`（輸入依 `poisson_input`：crop 或整個 fused.ply）、`delaunay_mesher`（需要 COLMAP 編入 CGAL，失敗只警告）。
7. 物體量測（同 evaluate 的做法）、與 evaluate latest 的 3DGS 量測比較、物體周圍桌面高度、板子平面。
   桌面高度的來源同 evaluate（M6a：`table_y_m: null` 時由 `board.yaml` 的 `thickness_mm` 推得）。
8. 3DGS（cleanup latest）↔ 稠密點距離（GPU）、測試視角的點投影檢查圖（GPU）。沒有 GPU 時略過並警告。

`--reuse-dense <run>`：沿用該 run 的 `dense/`（必須有 `fused.ply`），跳過 1–4 與網格的產生。
`--dry-run`：組出第 1–6 步的 COLMAP 指令寫到 `commands.txt`，執行參數名稱檢查，不執行處理。

測試視角：
- train latest 的 `input_run` 是本次的 align run，且它有 `test_views.txt`（M6b）時，依這份清單。
- 否則用 `test_every`：train latest 的 stats.json（它的 `input_run` 必須是本次的 align run），否則用 `pipeline.trainer.test_every`。

## 輸出

| 檔案 | 內容 |
|------|------|
| `dense/` | COLMAP 工作區（images、sparse、stereo/ 深度圖與法向量圖、fused.ply、meshed-*.ply） |
| `fused_crop.ply` | crop 內的稠密點（含法向量與顏色） |
| `mesh_poisson_crop.ply`、`mesh_delaunay_crop.ply` | crop 內的網格 |
| `components.csv` | 欄位同 evaluate |
| `dense_measure.jpg`、`dense_compare.jpg` | 量測檢查圖、測試視角「實拍 \| 稠密點 \| 網格」 |
| `commands.txt` | 只有 `--dry-run` |

stats.json 的鍵（同原版）：`input_run, dataset, reuse_dense, workspace, workspace_gb, n_fused, n_crop, meshes, object,
vs_3dgs, table_ring, board_plane, nn, components, gpu_used, keep_depth_maps`。
`dataset`、`workspace` 相對於工作區（沿用其他 run 的 dense/ 時為該處的路徑）。
`crop: auto`（M6c）時由本次的 align run 計算，另記 `crop, crop_auto`（docs/steps/cleanup.md）；手填方框時沒有這兩個鍵。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| COLMAP 參數名稱 | 全部存在（delaunay_mesher 除外） | |
| crop 內稠密點數 | ≥ `min_points_in_crop` | |
| 網格 | 至少一種網格在 crop 內有面 | `meshers` 為空時 |
| 找到物體 | 最大的一團 ≥ 100 點 | |
| 物體尺寸 vs evaluate（3DGS） | 最大差 ≤ `max_dim_diff_pct` | 是 |
| 板子平面高度（align 對齊驗證） | 板子範圍內 y 中位數的絕對值 ≤ `board_plane_max_offset_mm` | 是 |

## 程式來源

- 移植自原資料夾 `S11/dense.py`。
- 分工：COLMAP 指令與 `-h` 檢查 `adapters/colmap.py`（`DenseCommands`）；點雲與網格 `core/pointcloud.py`；
  最近鄰 `core/knn.py`；量測 `core/measure.py`；檢查圖 `core/plots.py`；流程 `steps/dense.py`。
- 外部：COLMAP 4.2.1 `image_undistorter`、`patch_match_stereo`、`stereo_fusion`、`poisson_mesher`、`delaunay_mesher`。
- 方法：PatchMatch MVS（Schönberger et al., ECCV 2016）；Screened Poisson（Kazhdan & Hoppe, ACM TOG 2013）。
