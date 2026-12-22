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
- 場景檔的設定組（M7c）：場景檔可以寫 `train_preset: <名稱>`（教室範本是 `bilagrid_aa`）。優先順序：
  1. `--set pipeline.trainer.preset=…`（手動指定；train_sweep 每一組也是這樣指定）；
  2. 場景檔的 `train_preset`（也可以 `--set scene.train_preset=…`）；
  3. `pipeline.yaml` 的 `trainer.preset`（目前 `bilagrid_aa`）。
  - 在載入設定時決定（`config/loader.py`），config_used.yaml 的 `pipeline.trainer.preset` 就是實際用的設定組。
  - 名稱不在 `pipeline.yaml` 的 `trainer.presets` 中時，結束碼 1，訊息指出場景檔。
- 教室的設定組 `room`（M7c，PLAN.md 第 5.12 節決定 6、第 5.20 節）：3DGS as MCMC（上限 300 萬顆）+ 雙邊網格 + 抗鋸齒。
  - 300 萬顆 × 32 bytes ≈ 96 MB，export 不用裁減。
  - gsplat 的 `mcmc` 子指令自動帶入 `init_opa 0.5`、`init_scale 0.1`、`opacity_reg 0.01`、`scale_reg 0.01`。
  - 已知風險：box_001 的比較（原資料夾 HQ_PLAN.md）中，MCMC 讓裁切後的桌面變半透明（不透明覆蓋率 18.6% vs bilagrid 48.1%）。
  - **不建議使用**（2026-12-22，PLAN.md 第 5.28 節）：room_001（訓練 3,846 張、60 萬步）約 9 萬步起幾乎 100% 的高斯
    不透明度低於 0.005，15 萬步時顯示卡記憶體用完。教室改用 `bilagrid_aa`；這一組只留著對照。
- 測試清單寫成 `test_views.txt`（M6b，每行一個 COLMAP 影像名稱）。cleanup、export、train_sweep、dense 依這份清單取測試視角
  （`steps/_runs.views_of_train`）；沒有這個檔的 run（匯入的原版 run、M6b 之前的 run）依 `test_every` 重算，結果相同。

## 錄影模式（M6b）

align run 的 `input_images.csv` 是錄影（沒有組）時：

1. **整段留出**（`params.train.video_holdout`）：
   - 從第 `offset_s` 秒起，每 `every_s` 秒取 `length_s` 秒當測試段（預設 15 s 起每 30 s 取 1 s）。
   - 多段錄影（M6d）：每段各自從該段的開始起算 `offset_s`，測試段不跨段。
     該段的開始 = preprocess 合併時的位移（preprocess → sfm → align 的 stats `sessions[].offset_s` 一路帶下來；
     沒有記錄時用該段最早影格的時間）。stats 的 `holdout.sessions` 列出每段的時間範圍與測試段數。
     單段時與 M6d 之前相同。
   - 測試段前後 `guard_s` 秒內的影格不訓練也不測試（避免與測試影格幾乎相同的影格進入訓練）。
   - gsplat 沒有參數可指定測試清單，所以本 run 另建 `dataset/`（影像硬連結、模型只留用到的影像），
     依「1 張測試 + m 張訓練」的順序重新命名為 `<序號 6 位>__<攤平的原名>`，`--test-every m+1`，
     gsplat 的切分就剛好是整段留出（`core/holdout.py`）。
   - m = ⌈訓練張數 ÷ 測試張數⌉；測試影格多於 ⌈訓練張數 ÷ m⌉ 時，多出來的平均挑掉（不訓練也不測試，記在 stats）。
   - 錄影太短（沒有測試段或沒有訓練影格）時警告，改回每 `test_every` 張取 1 張。
2. **步數依影像數放大**（`params.train.steps_per_image`，預設 0 = 不放大；錄影範本設 200）：
   總步數 = max(`max_steps` × 設定組倍率, `steps_per_image` × 訓練影像數)，以 `--steps-scaler` 傳給 gsplat
   （增密排程跟著縮放），倍率上限 `max_steps_scaler`。照片模式也適用，但預設 0，box_001 指令與原版相同。
3. 訓練時間檢查可設為只警告（`params.train.max_minutes_warn_only`；錄影範本為 true）。
4. **中途存檔與評估**（2026-12-22，PLAN.md 第 5.30 節；`params.train.mid_evals`，預設 3 = 25%、50%、75%）：
   只用在依影像數放大步數的訓練，box_001 的指令不變。
   - 每次的品質記在 stats 的 `progress_eval`（step、psnr、ssim、lpips、num_GS；最後一筆是最終結果）；跑完後刪除中途的模型與對照圖。
   - 中斷時保留最後一次的模型：`gsplat 結束碼與 PLY` 未通過、流程停止，看過後可以 `gs3d runs adopt`。
   - **不能從中途接續訓練**：gsplat 的 checkpoint 沒有最佳化器與增密的狀態。
5. **模型壞掉時停止**（`params.train.abort_when_broken`）：誤差變成 nan，或 MCMC 連續 5 次重新配置都有 > 90% 的高斯失效
   （總步數的 5% 之後才判斷），結束碼 1 並說明原因。高斯數低於初始的 20%、顯示卡記憶體用到 80% 以上時只警告一次
   （`adapters/gsplat.py` 的 `TrainHealth`、`gpu_memory_ratio`）。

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
| `test_views.txt` | 測試視角的 COLMAP 影像名稱，每行一個（M6b） |
| `dataset/` | 只有錄影模式整段留出時產生（重新命名的影像 + 子模型，gsplat 的 `--data-dir`；`--dry-run` 也產生） |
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
- `test_views`（M6b）：`"test_views.txt"`。
- （場景檔有 `train_preset` 時，M7c）`preset_source`：`scene`（用了場景檔的設定組）或 `--set`
  （被 `--set pipeline.trainer.preset` 蓋過）。場景檔沒有這個鍵時不加（box_001 的 parity 比對鍵名）。
- （錄影模式，M6b）`mode: "video", holdout`：整段留出的設定與結果
  （`every_s, length_s, offset_s, guard_s, n_images, n_no_time, n_windows, duration_s, n_test_in_windows, n_guard, n_train, applied`；
  套用時另有 `n_test, n_dropped, dropped, test_every, windows`）。
- （步數放大時，M6b）`steps_auto`：`steps_per_image, n_train, max_steps_scaler, preset_scaler`。
- `dataset_dir` 相對於工作區（原版相對於原資料夾根目錄）。
- `--dry-run` 時為 `input_run, dry_run: true, command, preset, strategy, max_steps_effective, data_factor, test_every`；
  錄影模式另加 `holdout`；場景檔有 `train_preset` 時另加 `preset_source`（M7c）。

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
| 訓練時間 | gsplat 記錄的訓練秒數 ≤ `max_minutes` | `max_minutes_warn_only: true` 時（M6b） |
| 高斯在 S9 座標範圍內 | 中心落在 align 稀疏點 1–99 百分位外擴 25% 內的比例 ≥ `coord_check_min_ratio`（檢查名稱沿用原版） | 是 |

必要條件（M6e，checks.json 的 `"required": true`；`gs3d pipeline run` 只在這些未過時停止，其他只警告，
docs/pipeline.md 第 2 節）：gsplat 結束碼與 PLY、座標未正規化。PSNR / SSIM / LPIPS、訓練時間是品質門檻
（錄影場景照舊用 25 dB / 0.85 / 0.25，2026-12-16 使用者決定；流程中未過只警告）。

## 程式來源

- 移植自原資料夾 `S10/train.py`。
- 分工：
  - 指令組成、`--help` 檢查、記錄解析、輸出檔位置、checkpoint 轉 PLY、縮小影像：`adapters/gsplat.py`；
  - GPU 資訊：`core/gpu.py`；PLY：`core/gs_ply.py`；檢查圖：`core/plots.py`；
  - 整段留出（M6b）：`core/holdout.py`；步數放大：`adapters/gsplat.auto_steps_scaler`；
  - 流程：`steps/train.py`。
- 外部：gsplat v1.5.3（commit 937e299，Apache-2.0）`examples/simple_trainer.py`，以子行程執行。
- 方法：3DGS（Kerbl et al., ACM TOG 2023）、gsplat（Ye et al., JMLR 2025）；設定組的方法見 `configs/pipeline.yaml`。
