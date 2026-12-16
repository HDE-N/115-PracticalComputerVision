# train_sweep：訓練設定實驗（原 tools/train_sweep.py，實驗步驟，GPU）

```bash
gs3d run train_sweep --scene box_001                                         # params.sweep.presets（8 組）
gs3d run train_sweep --scene box_001 --presets baseline,mcmc,bilagrid
gs3d run train_sweep --scene box_001 --resume run_20261211_130000            # 接續中斷的實驗（全部完成時只重算比較）
gs3d run train_sweep --scene box_001 --reuse baseline=run_20261203_090816    # 沿用已訓練好的 train run
```

## 目的

依序以不同的 gsplat 設定組訓練，全部訓練完後，用同一組測試視角比較。

每一組以 `--set pipeline.trainer.preset=<名稱>` 執行 train；這個 `--set` 優先於場景檔的 `train_preset`（M7c），
所以教室場景比較時，各組照樣用各自的設定組。

比較項目：
- gsplat 的整張指標（PSNR、SSIM、LPIPS，同 train 的門檻）。
- **物體區域 PSNR**：
  - 各組的 PLY 先以場景的 `crop` 裁切。
  - 取「所有組的 alpha 都大於 `opaque_alpha`」的像素交集（`mask_mode: intersect`）。
- 顏色校正後的 PSNR：每張先做 3×4 顏色仿射校正（最小平方法），排除整體亮度與白平衡的差異。
- 不透明覆蓋率：各組自己裁切後，alpha > `opaque_alpha` 的像素佔畫面的比例。比例低代表有破洞。
- 多尺度（`eval_scales`，預設 1、0.5、0.25）：
  - K 等比例縮放，實拍以 INTER_AREA 縮小，每個尺度另取共同遮罩。
  - 抗鋸齒的差別主要出現在縮小或拉遠時。

說明：
- 每組都用自己訓練時的光柵化模式渲染（classic / antialiased），否則不透明度的補償不一致。
- `mask_mode: ref` 只用基準組的不透明區域。基準組自己的破洞被排除、其他組的破洞被算進去，所以基準組必勝，只保留供對照。

**不是門檻**：
- 各組的 train 檢查照常記錄。PSNR 未達門檻時結束碼是 2，屬於預期。
- 各組以 `--no-latest` 執行，train 的 latest.txt 不變。
- 選定設定後，正式執行：`gs3d run train --scene … --set pipeline.trainer.preset=<名稱>`。

## 執行方式

每一組各用一個子行程執行，同原版：

```
python -m gs3d_pipeline --root … --workspace … run train --scene … --no-latest \
    --input-run <align run> [使用者的 --set …] --set pipeline.trainer.preset=<名稱>
```

- **主要上游**：align run 在第一組要訓練時解析一次（`--input-run`，或當時的 latest），各組都用同一個。
- **找出該組的 train run**：manifest.json 的 `pid` 等於子行程 pid 的那一個。
- **一組失敗**（結束碼 1，或沒有 `point_cloud.ply`）：記錄後繼續下一組。
- **硬碟空間**：每組開始前確認剩餘空間 ≥ `min_free_gb`；不足時停止，可以之後 `--resume`。
- **接續與沿用**：
  - `--resume <sweep run>`：沿用該 sweep run 中已完成、且 `point_cloud.ply` 還在的組。
  - `--reuse 名稱=<train run>`：沿用已訓練好的 train run。
- **Ctrl+C**：子行程一起結束，sweep run 記為中斷（結束碼 130）。
- **GPU 的使用**：
  - 訓練由各組子行程的 gsplat 執行。
  - 本行程在訓練期間不佔 GPU；比較階段以 gsplat 在 GPU 上渲染，每組比較完就釋放快取。
- **比較的前提**：只比較與基準組使用同一個 align run、同一個 `test_every` 的組；
  兩組都有 `test_views.txt`（M6b）時，清單也要相同。測試視角依基準組的 `test_views.txt`，沒有時依 `test_every`。
- **比較階段出錯**：某一組出錯只略過該組；沒有 CUDA 時只列 gsplat 指標（警告）。

## 設定

- `pipeline.trainer.presets`：設定組。
  - `strategy`：default 或 mcmc。
  - `args`：gsplat 參數。
  - `steps_scaler`：步數倍率。
- `params.sweep`：
  - `presets`、`ref_preset`
  - `opaque_alpha`、`mask_mode`
  - `compare_views`：每組對照圖的視角數
  - `eval_scales`、`min_free_gb`
- 場景檔的 `crop`。`crop: auto`（M6c）時由基準組使用的 align run 計算，stats.json 另記 `crop, crop_auto`。

## 輸出

| 檔案 | 內容 |
|------|------|
| `sweep_summary.md` / `.csv` | 各組指標與和基準組的差（欄位同原版） |
| `compare_<名稱>.jpg` | 測試視角「實拍 \| 基準組 \| 本組」，裁到物體周邊 |
| `sweep_state.json` | 各組狀態與對應的 train run（docs/data_contracts.md 第 12 節） |
| `logs/train_<名稱>.log` | 各組子行程的完整輸出 |

各組的 train run 在 `runs/10_train/<scene>/`（latest.txt 不變）。

CSV 欄位（同原版）：
- 各組資訊：`preset, status, settings, s10_run, rasterize_mode, exit_code, s10_passed, minutes`
- gsplat 指標：`psnr, ssim, lpips, cc_psnr`
- 物體區域：`roi_psnr, roi_cc_psnr, coverage`
- 和基準組的差：`d_psnr, d_roi_psnr, d_roi_cc_psnr`
- 多尺度（每個縮小的尺度各一組）：`roi_cc_psnr_x<s>, d_roi_cc_psnr_x<s>`
- 其他：`num_gaussians, n_cropped, ply_mb, train_minutes, peak_gpu_mem_gb`

stats.json 的鍵（同原版）：
`presets, ref_preset, s9_run, test_every, mask_mode, mask_ratio, eval_scales, rasterize_modes, state, summary, gpu_used`。

## 檢查

| 檢查 | 條件 | 只警告 |
|------|------|--------|
| 各設定組完成 | 全部完成 | 是 |
| 有完成的設定組 | 至少一組完成；沒有時結束碼 2 | |
| 各組使用相同的資料 | 與基準組的 align run、test_every 相同（都有 `test_views.txt` 時清單也相同） | 是 |
| 物體區域比較 | 有 GPU、基準組渲染成功（原版名稱「盒子區域比較」，條件不變） | 是 |

## 和原版的差異

- 執行方式從 `python tools/train_sweep.py` 改成 `gs3d run train_sweep`。
- 子行程從「執行腳本路徑」改成 `python -m gs3d_pipeline run train …`。
- 用 pid 找出各組的 train run。
- 各組使用同一個 align run。
- 用語：「盒子區域」改成「物體區域」（md、log、檢查名稱）；CSV 欄名不變。
- md 標題用本專案的步驟名稱。
- 計算與比較表的資料列都不變。

## 程式來源

- 移植自原資料夾 `tools/train_sweep.py`。
- 分工：
  - 顏色校正、遮罩外框、裁切、K 縮放：`core/compare.py`
  - 對照圖：`core/plots.py`
  - 渲染：`core/render.py`
  - 測試視角與渲染模式：`steps/_runs.py`
  - 設定組、子行程、接續：`steps/_sweep.py`
- 外部：
  - gsplat v1.5.3 `gsplat.rasterization`
  - NumPy `np.linalg.lstsq`
  - OpenCV `cv2.resize`（INTER_AREA）
- 方法：多尺度測試參考 Mip-Splatting（Yu et al., CVPR 2024）。
