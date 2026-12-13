# train：3DGS 訓練（原 S10）

```bash
gs3d run train --scene box_001 [--input-run <align 的 run>]
gs3d run train --scene box_001 --dry-run                       # 只組指令並檢查參數名稱，不訓練
gs3d run train --scene box_001 --force-latest                  # 未過門檻也採用（box_001 的 bilagrid_aa 即是如此）
gs3d run train --scene box_001 --no-latest --set pipeline.trainer.preset=mcmc
gs3d run train --scene box_001 --set pipeline.trainer.data_factor=2   # 影像縮小一半（較快）
```

## 目的

讀 align 的 `dataset/`（去畸變影像 + 公尺、Y 朝上的二進位模型），以 gsplat `examples/simple_trainer.py` 訓練 3D Gaussian Splatting。

- 指令加 `--no-normalize-world-space`：高斯留在 align 的公尺座標，之後的步驟直接使用。
- 以測試視角（依攤平後的檔名排序，每 `test_every` 張取 1 張，同 gsplat）的 PSNR / SSIM / LPIPS 驗收。
- 設定組（`pipeline.trainer.preset`）：可指定策略（default / mcmc）、額外參數、`steps_scaler`（`--steps-scaler`，步數與增密排程一起乘上倍率）。

## 流程與 GPU

1. 檢查 dataset 完整（`sparse/0/{cameras,images,points3D}.bin`、`images/`）。
2. GPU 檢查：gsplat 只能在 CUDA GPU 上訓練，沒有 CPU 版；沒有 GPU 時結束碼 1（`--dry-run` 不需要 GPU）。
3. `data_factor > 1` 時先產生縮小的影像（`data/images_<f>/*.png`，INTER_AREA；gsplat 要求這個資料夾已存在）。
4. 參數名稱檢查：執行 `simple_trainer.py <策略> --help`，指令中的 `--參數` 都要出現在說明中，否則停止（結束碼 1）。
   說明輸出在 `logs/help_simple_trainer.log`。
5. 訓練（`logs/gsplat_train.log`）。進度寫到 status.json；終端機每 `params.train.progress_every_s` 秒一行。
6. 讀 gsplat 的輸出（檔名用「實際步數 − 1」）：`ply/point_cloud_<N>.ply`，沒有時由最後的 checkpoint 轉出。
   `trainer.keep_last_ckpt_only: true` 時刪除較早的 checkpoint。
7. 座標檢查、PLY 統計、檢查圖。

## `--dry-run`

- 照常建立 run 資料夾並讀上游；`data_factor > 1` 時不產生縮小的影像（指令中的路徑照實際執行時列出）。
- 組出指令寫到 `commands.txt`，執行第 4 步的參數名稱檢查。
- 不訓練，不需要 GPU，不更新 latest.txt，結束碼 0，狀態 `dry_run`。

## 輸出

| 檔案 | 內容 |
|------|------|
| `point_cloud.ply` | 3DGS PLY（公尺、Y 朝上），cleanup / export 的輸入。由 gsplat 的 PLY 硬連結 |
| `gsplat/` | gsplat 原始輸出：`cfg.yml`、`ckpts/`（只留最後一個）、`ply/`、`stats/`、`renders/`、`tb/` |
| `val_compare.jpg` | 測試視角「實拍 \| 渲染」對照（gsplat 的 renders） |
| `gaussians_check.jpg` | 高斯中心（不透明度 > 0.5）的俯視 / 側視圖；綠 = 板子、藍 = cleanup 的裁切範圍 |
| `data/` | 只有 `data_factor > 1` 時產生 |
| `commands.txt` | 只有 `--dry-run` |

stats.json 的鍵（同原版）：
- `input_run, dataset_dir, n_images, n_train, n_val, test_every`
- `preset, preset_args, steps_scaler, max_steps_effective, strategy, max_steps, data_factor, rasterize_mode`
- `psnr, ssim, lpips, cc_psnr, cc_ssim, cc_lpips, num_gaussians, num_gaussians_gsplat, n_init_gaussians, scene_scale`
- `train_minutes, wall_minutes, peak_gpu_mem_gb, render_s_per_image, ply, ply_from, ply_mb`
- `opacity_gt_0p5_ratio, axis_max_median_m, axis_max_p99_m, means_p1_m, means_p99_m, in_sparse_bounds_ratio, in_crop_ratio`
- `normalize_world_space, val_compare_images, gpu, gpu_used{train,eval}, gsplat_dir, gsplat_commit, command, gsplat_exit_code`
- （`crop: auto`，M6c）`crop, crop_auto`：由 align run 算出的自動裁切框（訓練前先算，算不出來時結束碼 1、不開始訓練）；
  只用在 `in_crop_ratio` 與 `gaussians_check.jpg`。手填方框時沒有這兩個鍵。
- `dataset_dir` 相對於工作區（原版相對於原資料夾根目錄）。
- `--dry-run` 時為 `input_run, dry_run: true, command, preset, strategy, max_steps_effective, data_factor, test_every`。

`rasterize_mode`：gsplat `cfg.yml` 的 `antialiased: true` → `antialiased`，否則 `classic`。cleanup、export、網頁都依此選擇渲染模式。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| gsplat 參數名稱 | 全部存在（不符時直接停止） | |
| gsplat 結束碼與 PLY | 結束碼 0 且有 PLY | |
| 座標未正規化 | `cfg.yml` 為 `normalize_world_space: false` | |
| 相機模型 | gsplat 沒有回報「not PINHOLE」（有回報時才登記） | 是 |
| 測試視角 PSNR | ≥ `psnr_min` | |
| 測試視角 SSIM | ≥ `ssim_min` | |
| 測試視角 LPIPS | ≤ `lpips_max`（AlexNet） | |
| 訓練時間 | gsplat 記錄的訓練秒數 ≤ `max_minutes` | |
| 高斯在 S9 座標範圍內 | 中心落在 align 稀疏點 1–99 百分位外擴 25% 內的比例 ≥ `coord_check_min_ratio`（檢查名稱沿用原版） | 是 |

## 程式來源

- 移植自原資料夾 `S10/train.py`。
- 分工：
  - 指令組成、`--help` 檢查、記錄解析、輸出檔位置、checkpoint 轉 PLY、縮小影像：`adapters/gsplat.py`；
  - GPU 資訊：`core/gpu.py`；PLY：`core/gs_ply.py`；檢查圖：`core/plots.py`；
  - 流程：`steps/train.py`。
- 外部：gsplat v1.5.3（commit 937e299，Apache-2.0）`examples/simple_trainer.py`，以子行程執行。
- 方法：3DGS（Kerbl et al., ACM TOG 2023）、gsplat（Ye et al., JMLR 2025）；設定組的方法見 `configs/pipeline.yaml`。
