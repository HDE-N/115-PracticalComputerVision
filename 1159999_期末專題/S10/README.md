# S10：3DGS 訓練（gsplat）

> 狀態：**使用者接受（2026-12-03）**：run_20261203_090816 的 PSNR 22.63 dB 未達 28 dB，其餘門檻通過；
> 使用者決定小規模測試接受此結果（拍攝時電線等物體被動到），**門檻不變**，以手動寫入 `latest.txt` 的方式採用（等同 `--force-latest`）。原因分析見文末「測試紀錄」。

## 目標
以 S9 輸出的 `dataset/`（去畸變影像 + 公尺座標的 COLMAP 二進位模型）訓練 3D Gaussian Splatting，
輸出 `point_cloud.ply`（**仍在 S9 的座標：公尺、Y 朝上、原點 = 板子中心**），並以測試視角的 PSNR / SSIM / LPIPS 驗收。

## 依賴的前期結果
- S9：`output/09_align/<scene>/<latest>/dataset/`（`images/cam0__group_00001.jpg` …、`sparse/0/*.bin`）、`sparse_aligned/`（座標檢查用）
- gsplat v1.5.3（`~/gsplat`，commit 937e299，PATH.md B5）與 gs3d 環境的 PyTorch cu128
- `config/pipeline.yaml` 的 `trainer`、`config/params.yaml` 的 `train`（box_001 覆寫：PSNR ≥ 28 dB、訓練 ≤ 20 分鐘）

## 檔案
| 檔案 | 用途 |
|------|------|
| `train.py` | 檢查 GPU → 組 gsplat 指令並執行（顯示進度）→ 讀取指標 → 檢查座標 → 輸出 `point_cloud.ply` 與檢查圖 |
| `../common/core/gs_ply.py`（新） | 3DGS PLY 讀寫（gsplat / Inria 格式）、由 checkpoint 轉 PLY；S12、S14 也會用 |
| `../common/core/step.py`（新增參數） | `run_cmd` 加 `on_line`（逐行回呼，用來顯示訓練進度）與 `env` |

## 執行（伺服器）
```bash
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S10/train.py --scene box_001
```
預設讀 S9 的 `latest.txt`；指定 S9 的 run：`--input-run run_20261203_085708`。
訓練中每 60 秒印一次進度（步數、已用時間、預估剩餘）；完整的 gsplat 輸出在 `logs/gsplat_train.log`。

## 流程
1. **GPU 檢查**：`torch.cuda.is_available()`，記錄 GPU 名稱、記憶體、compute capability。gsplat 的光柵化只有 CUDA 版，**沒有 CPU 備案**，沒有 GPU 時直接報錯（結束碼 1）。
2. **資料**：`data_factor: 1` 時直接用 S9 的 `dataset/`（gsplat 只讀不寫）；`data_factor > 1` 時在本 run 建 `data/`（影像硬連結 + 模型）並以 OpenCV `INTER_AREA` 產生 `images_<f>/*.png`
   （gsplat 要求 `images_<f>/` 已存在，否則報錯）。
3. **訓練**：依 `pipeline.yaml` 的 `trainer.command` 樣板組指令（`default` 策略、30000 步、**`--no-normalize-world-space`**、只在最後一步評估 / 存檔 / 存 PLY、不開 viewer、不輸出影片）。
   測試視角 = 依檔名排序後每 8 張取 1 張（120 張 → 訓練 105、測試 15），不參與訓練。
4. **結果**：gsplat 的 `ply/point_cloud_<步數-1>.ply` 硬連結為 `point_cloud.ply`；沒有 PLY 時由最後的 checkpoint（`splats`）轉出。
   指標讀 `stats/val_step<N>.json`（PSNR / SSIM / LPIPS、高斯數）與 `stats/train_step<N>_rank0.json`（純訓練時間、GPU 記憶體峰值）。
5. **座標檢查**：gsplat 存的 `cfg.yml` 必須是 `normalize_world_space: false`；高斯中心落在 S9 稀疏點範圍內的比例（只警告）。
6. **檢查圖**：測試視角「實拍 | 渲染」對照、高斯中心的俯視 / 側視圖（含板子外框與 S12 裁切範圍）。

## 檢查
| 檢查 | 類型 | 說明 |
|------|------|------|
| 有 GPU | 執行條件 | 沒有 CUDA → 結束碼 1 |
| gsplat 結束碼 = 0 且有 PLY（或可由 checkpoint 轉出） | 門檻 | |
| 座標未正規化 | 門檻 | `cfg.yml` 中 `normalize_world_space: false` |
| 測試視角 PSNR ≥ `psnr_min` | 門檻 | box_001：28 dB（預設 25） |
| 測試視角 SSIM ≥ `ssim_min` | 門檻 | 0.85 |
| 測試視角 LPIPS ≤ `lpips_max` | 門檻 | 0.25（AlexNet，gsplat 預設） |
| 訓練時間 ≤ `max_minutes` | 門檻 | box_001：20 分鐘（gsplat 記錄的純訓練時間） |
| 高斯中心在 S9 稀疏點範圍內的比例 ≥ `coord_check_min_ratio` | 只警告 | 0.8；範圍 = 稀疏點各軸 1–99 百分位、外擴 25% |

## 輸出（`output/10_train/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `point_cloud.ply` | 3DGS PLY | **S12 / S14 的輸入**（公尺、Y 朝上；欄位 x y z、f_dc_0–2、f_rest_0–44、opacity（logit）、scale_0–2（log）、rot_0–3（wxyz）） |
| `gsplat/` | gsplat 原始輸出 | `ckpts/`（只留最後一個）、`ply/`、`stats/`、`renders/val_step*_*.png`（實拍 \| 渲染）、`tb/`、`cfg.yml` |
| `val_compare.jpg` | jpg | 測試視角「實拍 \| 渲染」對照（最多 6 張） |
| `gaussians_check.jpg` | jpg | 高斯中心（不透明度 > 0.5，依顏色著色）的俯視 / 側視圖，綠 = 板子、藍 = S12 裁切範圍 |
| `data/` | — | 只有 `data_factor > 1` 時產生（縮小的影像） |
| `stats.json` 等 | — | 框架共用；stats 含 PSNR / SSIM / LPIPS、高斯數、訓練分鐘、GPU 記憶體峰值、GPU 名稱、gsplat commit、完整指令 |

## 通過條件
上表「門檻」全部通過（結束碼 0，更新 `latest.txt`）。未通過時回報數據與可能原因，不自行放寬門檻。
- 訓練時間超過：可改 `--set pipeline.trainer.data_factor=2`（影像 1024×768，約快 3–4 倍，畫質略降），由使用者決定。
- PSNR 不足：先看 `val_compare.jpg` 是哪一種錯（模糊、漂浮雜點、曝光不一致），再決定是否改 `mcmc` 策略或補拍。

## 程式來源
| 類別 | 內容 |
|------|------|
| GitHub 倉庫（以子行程呼叫，未複製原始碼） | gsplat v1.5.3 `examples/simple_trainer.py`（`github.com/nerfstudio-project/gsplat`，commit 937e29912570c372bed6747a5c9bf85fed877bae，Apache-2.0）：訓練、增密（DefaultStrategy）、評估；PLY 欄位順序依 `gsplat/exporter.py` 的 `splat2ply_bytes`，checkpoint 結構依 `simple_trainer.py` 的 `{"step", "splats"}` |
| 外部套件 | PyTorch（`torch.cuda` GPU 檢查、`torch.load` 讀 checkpoint）、OpenCV（縮圖、檢查圖）、NumPy、PyYAML |
| 參考方法 | 3DGS：Kerbl et al., ACM TOG 2023；gsplat：Ye et al., JMLR 2025；PLY 格式同 Inria 原始 3DGS 實作 |
| 本專題既有模組 | `common/core/step.py`、`common/core/io_utils.py`、`common/core/colmap_txt.py`（`read_model`，座標檢查）、`common/core/charuco.py`（板子外框） |
| 本檔自行撰寫 | GPU 檢查、資料準備、指令組成、進度顯示、結果與指標整理、checkpoint 轉 PLY、座標檢查、檢查圖；`gs_ply.py` 的讀寫 |

## GPU
| 部分 | 裝置 |
|------|------|
| gsplat 訓練、評估（PSNR / SSIM / LPIPS） | **GPU**（RTX PRO 5000 Blackwell，sm_120） |
| 縮圖（`data_factor > 1`）、檢查圖、PLY 讀寫 | CPU（量小） |

## 執行後請回報
1. 終端機的檢查結果（`[OK]` / `[!!]` / `[??]`）與結束碼（`echo $?`）。
2. PSNR / SSIM / LPIPS、高斯數、訓練分鐘、GPU 記憶體峰值。
3. `val_compare.jpg`：渲染（右）與實拍（左）是否一致、盒子邊緣是否清楚。
4. 若中途出錯：終端機最後 30 行與 `logs/gsplat_train.log` 最後 50 行。

## 備註
- 為什麼關掉 gsplat 的正規化：正規化會平移、縮放、旋轉整個場景，存出的 PLY 就不在公尺座標，S11 的尺寸量測與 S12 的裁切範圍都會錯。
  關掉後 gsplat 以相機範圍計算 `scene_scale`（box_001 約 0.5 m），位置學習率與增密 / 剪枝門檻都乘上它，訓練行為與正規化時相同。
- 影像已在 S8 去畸變（PINHOLE），gsplat 不再做去畸變；cam0 / cam1 去畸變後的內參不同，gsplat 依 `camera_id` 分開處理。

## 測試紀錄
**box_001，2026-12-03，run_20261203_090816**（S9 run_20261203_085708，default 策略、30000 步、data_factor 1）→ **未通過（結束碼 2），latest.txt 未更新**
| 項目 | 結果 |
|------|------|
| GPU | RTX PRO 5000 Blackwell，記憶體峰值 4.6 GB；scene_scale 1.123 m |
| 訓練時間 | 15.8 分鐘（總 16.5 分鐘）→ 通過（≤ 20） |
| 座標 | cfg.yml `normalize_world_space: false`；96.5% 高斯在 S9 稀疏點範圍內 → 通過 |
| 測試視角（15 張） | **PSNR 22.63 dB（< 28，未通過）**、SSIM 0.8902（通過）、LPIPS 0.194（通過） |
| 高斯 | 32582 → 2984946 顆，PLY 704 MB；不透明度 > 0.5 的 49%；在 S12 裁切範圍內 49% |

檢查圖（Claude 讀檔查看）：
- **盒子與板子區域渲染良好**（文字、ChArUco 方格清楚）。
- **誤差集中在畫面周邊的背景**：地板、椅子、隔壁桌、遠處雜物只被少數影像看到，產生大片半透明漂浮物
  （測試影像 0000 左側與上方、0008 右側青色團塊、0011 右上）。高斯俯視圖中地板（y ≈ −0.74 m，桌高約 74 cm）與周圍大範圍都有高斯。
- **移動物體**：測試影像 0003 實拍有操作者的鞋子與地上電線，渲染中沒有（拍攝期間移動，不屬於靜態場景）。
- PSNR 以整張影像計算，背景佔大部分面積，所以 PSNR 低；SSIM / LPIPS 對結構較寬容，因此通過。

**使用者決定（2026-12-03）**：P0 只是小規模測試，拍攝時確實有東西（電線）被動到，接受此結果進入 S12；`params.yaml` / 場景的門檻（28 dB）不改。
`output/10_train/box_001/latest.txt` 由 Claude 依使用者決定寫入 `run_20261203_090816`（`checks.json` 仍記錄 PSNR 未通過）。
之後重拍或教室場景要改善時的方向：補拍到 80–120 組、拍攝期間場景不能有物體移動、周邊背景也要多角度拍到；或改 `mcmc` 策略加正則化。
