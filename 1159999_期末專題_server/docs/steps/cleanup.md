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

## 上游

- train 的 run（預設 latest）：`point_cloud.ply`、stats.json 的 `input_run`（align run）、`test_every`、`psnr`、`rasterize_mode`。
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

## 程式來源

- 移植自原資料夾 `S12/cleanup.py`。
- 分工：PLY `core/gs_ply.py`；kNN `core/knn.py`；渲染 `core/render.py`；測試視角 `core/views.py`；檢查圖 `core/plots.py`；
  流程 `steps/cleanup.py`。
- 外部：gsplat v1.5.3 `gsplat.rasterization`；PyTorch `torch.cdist`、`torch.topk`。
- 方法：統計式離群點濾除（Rusu et al., RAS 2008）；Morton 碼（F. Giesen, 2009）。
