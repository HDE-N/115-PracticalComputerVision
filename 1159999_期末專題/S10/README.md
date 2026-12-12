# S10：3DGS 訓練（gsplat）

> 狀態：**使用者接受（2026-12-03）**：run_20261203_090816 的 PSNR 22.63 dB 未達 28 dB，其餘門檻通過；
> 使用者決定小規模測試接受此結果（拍攝時電線等物體被動到），**門檻不變**，以手動寫入 `latest.txt` 的方式採用（等同 `--force-latest`）。原因分析見文末「測試紀錄」。
> **第 2 版（2026-12-11，HQ_PLAN.md A 階段，使用者同意）**：加入訓練設定組（`trainer.presets`）與設定實驗 `S10/sweep.py`，見下方「第 2 版：訓練設定實驗」。
> 8 組正式執行完成（sweep run_20261211_093700），共同遮罩重算（run_20261211_140237）：盒子區域的畫質各組相同（±0.15 dB，poseopt 除外）；
> **差別在裁切後的桌面**：bilagrid 不透明覆蓋率 48.1%（基準 32.6%），桌面變成完整不透明的表面，S12 的「多層半透明桌面」問題大幅改善；mcmc 整張最好但裁切後覆蓋率只有 20.8%。
> 第 2 輪（sweep run_20261211_141040）：同設定重跑整張 PSNR 就差 1.00 dB（整張指標不能用來選設定），覆蓋率只差 0.7 個百分點；bilagrid 的 +15.5 是真的；mcmc_bilagrid 覆蓋率 18.6%（雙邊網格救不了 mcmc）。
> **使用者決定（2026-12-11）：box_001 採用 bilagrid**，沿用已訓練的 run_20261211_101931（不重訓），`latest.txt` 由 Claude 依使用者決定寫入（PSNR 22.53 < 28、訓練 27.0 > 20 分鐘兩項未過，checks.json 照實記錄，門檻不變）；
> `pipeline.yaml` 的預設 `trainer.preset` 改為 `bilagrid`（之後的場景直接沿用）。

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
| `../common/core/step.py`（新增參數） | `run_cmd` 加 `on_line`（逐行回呼，用來顯示訓練進度）與 `env`；第 2 版加共用參數 `--no-latest` |
| `../tools/train_sweep.py`（第 2 版；原 `S10/sweep.py`，2026-12-12 REFACTOR_PLAN P1 移到 `tools/`，輸出資料夾 `output/10_sweep/` 不變；以下紀錄中的 `sweep.py` 都是這支） | 訓練設定實驗：依序以不同設定組執行 `train.py`（不動 latest），再以各組共同的盒子區域遮罩比較 |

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

## 第 2 版：訓練設定實驗（HQ_PLAN.md A 階段）
目標：在 box_001 現有的 120 張影像下，找出畫質最好的 gsplat 設定。**門檻不變**；實驗不更新 `latest.txt`，選定後再正式執行一次。

### 設定組（`config/pipeline.yaml` 的 `trainer.presets`，`trainer.preset` 選用哪一組；預設 2026-12-11 起為 `bilagrid`，原本是 `baseline`）
| 名稱 | 與 baseline 的差別 | 目的 |
|------|-------------------|------|
| `baseline` | 無（= 第 1 版的設定） | 對照組 |
| `mcmc` | 策略 `mcmc`、`--strategy.cap-max 3000000` | 漂浮物較少；上限與 baseline 的顆數相當 |
| `bilagrid` | `--use-bilateral-grid` | 每張影像的亮度 / 白平衡差異；PLY 不受影響；gsplat 另外輸出 `cc_psnr` |
| `rbkgd` | `--random-bkgd` | 訓練時背景隨機，迫使表面不透明（針對 S12 發現的多層半透明桌面） |
| `absgrad` | `--strategy.absgrad --strategy.grow-grad2d 0.0008` | 細節增密（AbsGS；0.0008 依 gsplat DefaultStrategy 文件建議） |
| `depth` | `--depth-loss` | 以 SfM 稀疏點深度約束幾何 |
| `poseopt` | `--pose-opt` | 微調訓練影像的位姿（測試影像不微調，分數可能下降） |
| `long` | `--steps-scaler 2`（60k 步，增密排程等比例延長） | 步數不足；**訓練時間會超過 20 分鐘門檻（結束碼 2），屬預期** |
| `baseline_rep`（第 2 輪） | 無（與 baseline 完全相同） | 同設定重跑的隨機差異（雜訊底線），判斷其他組的差距有沒有意義 |
| `mcmc_bilagrid`（第 2 輪） | 策略 `mcmc`、`--strategy.cap-max 3000000`、`--use-bilateral-grid` | 雙邊網格能不能補上 mcmc 裁切後的覆蓋率，同時保留 mcmc 在背景的優勢（之後教室 / 古蹟場景沒有裁切，背景就是內容） |

第 1 輪各組只改一個因素；`--set pipeline.trainer.preset=<名稱>` 也可單獨用在 `train.py`。

### `sweep.py` 流程
1. 依序以子行程執行 `train.py --no-latest --set pipeline.trainer.preset=<名稱>`；每組的完整輸出在 sweep run 的 `logs/train_<名稱>.log`。
2. **防崩潰**：每組是獨立行程，失敗（結束碼 1 或沒有 PLY）就記錄並繼續下一組；每組開始前確認硬碟剩餘 ≥ `min_free_gb`；狀態每組寫入 `sweep_state.json`。
   中斷後以 `--resume <上次的 sweep run>` 重跑，已完成的組直接沿用；`--reuse 名稱=<S10 run>` 可沿用已訓練好的 run（例：第 1 版的 baseline）。
3. **比較（GPU）**：所有組訓練完後，
   - 讀各組 S10 的 gsplat 指標（整張 PSNR / SSIM / LPIPS，`bilagrid` 另有 `cc_psnr`）；
   - **盒子區域 PSNR（共同遮罩）**：每組的 PLY 先以場景 `crop` 裁切，再從同一組測試視角渲染。先渲染一次取得每組自己的不透明區域（alpha > 0.99），
     遮罩 = **所有參與比較的組都不透明的像素（交集）**，所有組共用（`sweep.mask_mode: intersect`）。只比較「大家都有東西」的地方的畫質；
   - **不透明覆蓋率**：每組自己的不透明區域佔畫面的比例（裁切後），另外列出，用來看破洞（覆蓋率低 = 裁切後有地方是空的）；
   - 盒子區域 PSNR（顏色校正後）：每張影像在遮罩內以最小平方法擬合 3×4 顏色仿射轉換後再算，排除整體亮度 / 白平衡差異。
   - 第 1 版的遮罩（`mask_mode: ref`，只用基準組的不透明區域）有偏差，保留只供對照，原因見下方「第 2 版正式執行」。
4. 輸出 `sweep_summary.csv`、`sweep_summary.md`（比較表，含與基準組的差）、`compare_<名稱>.jpg`（實拍 | 基準 | 本組）。

### 執行
```bash
tmux new -s sweep                       # SSH 斷線也不會中斷；離開按 Ctrl+B 再按 D，回來用 tmux attach -t sweep
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python tools/train_sweep.py --scene box_001     # 預設 8 組（params.yaml 的 sweep.presets），box_001 實測 2.7 小時（2026-12-12 以前為 S10/sweep.py）
# 只跑部分：--presets baseline,mcmc；中斷後接續：--resume run_xxx（output/10_sweep/box_001/ 下的資料夾）
# 只重算比較（全部組都已完成時不會重新訓練，約 2 分鐘）：--resume run_20261211_093700
```

### 輸出（`output/10_sweep/<scene>/run_*/`）
| 路徑 | 內容 |
|------|------|
| `sweep_summary.md`、`sweep_summary.csv` | 各組指標比較 |
| `compare_<名稱>.jpg` | 測試視角「實拍 \| 基準 \| 本組」（裁切後的盒子周邊） |
| `sweep_state.json` | 各組狀態、對應的 S10 run、結束碼 |
| `logs/train_<名稱>.log` | 各組 `train.py` 的完整輸出 |
| 各組的 S10 run | `output/10_train/<scene>/run_*/`（同第 1 版的輸出；`latest.txt` 不變） |

### 第 2 版短測試（2026-12-11，sweep run_20261211_090239，`--set pipeline.trainer.max_steps=300`）
- 目的：確認流程能跑通，分數本身沒有意義。8 組全部完成（每組約 20 秒），結束碼 0；各組 gsplat 參數都被接受，bilagrid（tensorly）、depth（稀疏點）都可用；盒子區域比較與對照圖正常。
- 300 步還沒開始增密（gsplat 從第 500 步開始），所以各組都是 32,582 顆，absgrad 與 baseline 結果相同；增密相關的程式（absgrad、mcmc 的重新安置）要在正式執行中才會用到。
- mcmc 在 300 步時 10.02 dB：gsplat 的 mcmc 預設把初始高斯縮成 0.1 倍（`init_scale 0.1`）、靠第 500 步後的新增與重新安置長出來，300 步時畫面還是稀疏的小點（`compare_mcmc.jpg`），屬預期，要看正式結果。
- 修正：`train.py` 結束碼 2（未過門檻）原本被 `run_cmd` 當成錯誤，印出「指令失敗」與重複的輸出；`run_cmd` 加 `ok_codes`，sweep 視 0、2 為正常。

### 第 2 版正式執行（2026-12-11，sweep run_20261211_093700，S9 run_20261203_085708，30k 步）
8 組全部完成，沒有失敗，共 2.7 小時（9719 秒）；每組結束碼 2（PSNR 未達 28 dB，屬預期），`latest.txt` 未改動。

| 設定組 | 整張 PSNR | Δ | SSIM | LPIPS | 高斯數 | 訓練分鐘 | S10 run |
|------|------|------|------|------|------|------|------|
| baseline | 23.30 | — | 0.8948 | 0.1855 | 3,028,982 | 15.9 | run_20261211_093700 |
| mcmc | **24.12** | **+0.82** | **0.9040** | **0.1605** | 3,000,000 | 25.9 | run_20261211_095315 |
| bilagrid | 22.53 | −0.77 | 0.8966 | 0.1770 | 3,051,816 | 27.0 | run_20261211_101931 |
| rbkgd | 23.11 | −0.19 | 0.8928 | 0.1888 | 3,038,663 | 15.9 | run_20261211_104700 |
| absgrad | 22.83 | −0.48 | 0.8904 | 0.1932 | 1,255,335 | 10.4 | run_20261211_110314 |
| depth | 23.40 | +0.10 | 0.8953 | 0.1816 | 3,041,946 | 16.8 | run_20261211_111400 |
| poseopt | 20.20 | −3.10 | 0.8407 | 0.2000 | 3,127,040 | 17.2 | run_20261211_113108 |
| long | 23.25 | −0.05 | 0.8923 | 0.1862 | 2,681,632 | 29.4 | run_20261211_114844 |

整張指標（gsplat 在同一組 15 張測試影像上評估，各組公平）：
- **mcmc 三項指標都最好**：PSNR +0.82 dB、SSIM +0.009、LPIPS −13%。代價：訓練 25.9 分鐘，超過 box_001 的 20 分鐘門檻（門檻不變，採用與否由使用者決定）。
- depth +0.10 dB、long −0.05 dB：差距很小，可能只是每次訓練的隨機差異（還沒量過同設定重跑的差異）。long 沒有改善，30k 步對 105 張影像已經足夠。
- rbkgd −0.19 dB：真實場景的背景本來就填滿畫面，隨機背景沒有幫助。
- absgrad −0.48 dB、高斯只有 1.26M：門檻 0.0008 對這個場景太高，增密不足（但訓練快、檔案小）。
- bilagrid −0.77 dB：PLY 的顏色是「中性」的，沒有每張影像的曝光校正，直接比較會吃虧；gsplat 的 cc_psnr 24.12 dB 是顏色校正後的值，不能和其他組未校正的分數比。要看盒子區域的「校正後」欄位。
- poseopt −3.10 dB：gsplat 只微調訓練影像的位姿，測試影像用原位姿，模型和測試位姿對不上；而且微調後模型會偏離 S9 的公尺座標。**不採用**。

盒子區域 PSNR（第 1 版遮罩）**有偏差，不能用**：
- 結果：每一組都比基準組低 2.0–3.3 dB（mcmc −7.67、poseopt −7.04），連整張只差 +0.10 dB 的 depth 也是 −2.77 dB；但 `compare_*.jpg` 看不出各組盒子周邊比基準組差（mcmc 的板子方格反而更清楚）。
- 原因：遮罩 = 基準組自己 alpha > 0.99 的像素。基準組自己的破洞（裁切後 alpha 低、顯示黑背景）都被排除在遮罩外；其他組的破洞位置不同，落在遮罩內就顯示黑色，誤差很大。
  基準組在 25.35 dB 時 MSE 約 0.003，遮罩內只要 1% 的像素是黑的（誤差約 0.5），MSE 就加 0.005、PSNR 掉約 2.5 dB。所以基準組一定贏，量到的是「破洞位置和基準組不同」而不是畫質。
- 第 1 版短測試（300 步）沒有發現：當時還沒增密，各組幾乎相同。
- 修正（`sweep.mask_mode: intersect`）：遮罩改為所有組都不透明的像素（交集），破洞另外以「不透明覆蓋率」列出。這是 Claude 自己設計的比較指標的錯誤，不是 S10 的門檻；已訓練的 8 組不用重跑，以 `--resume` 重算比較即可。

### 共同遮罩重算（2026-12-11，sweep run_20261211_140237，`--resume run_20261211_093700`，35 秒）
遮罩 = 8 組不透明區域的交集，平均佔畫面 19.2%（受 mcmc 的 20.8% 限制，主要是盒子、板子與部分桌面）。

| 設定組 | 盒子區域 PSNR | Δ | 校正後 | Δ | 不透明覆蓋率 |
|------|------|------|------|------|------|
| baseline | 26.74 | — | 27.29 | — | 32.6% |
| mcmc | 26.82 | +0.08 | 27.32 | +0.04 | **20.8%** |
| bilagrid | 25.70 | −1.04 | 27.20 | −0.09 | **48.1%** |
| rbkgd | 26.64 | −0.10 | 27.31 | +0.02 | 31.6% |
| absgrad | 26.62 | −0.11 | 27.13 | −0.15 | 30.4% |
| depth | 26.74 | −0.00 | 27.28 | −0.00 | 31.8% |
| poseopt | 20.30 | −6.43 | 20.80 | −6.48 | 32.2% |
| long | 26.64 | −0.10 | 27.23 | −0.05 | 30.3% |

- **盒子、板子這些各組都有東西的地方，畫質已經飽和**：除了 poseopt，各組校正後都在 ±0.15 dB 內。受限的是資料（影像數、角度），不是訓練設定。
- **差別在裁切後的桌面（覆蓋率）**，對照圖（Claude 讀檔查看）：
  - baseline：桌面與板子上有大片暗色污痕，就是 S12 發現的「多層半透明桌面」。裁掉背景後，原本由下方 / 後方補色的地方變暗。
  - **bilagrid：桌面幾乎是完整、乾淨的木紋，板子上的暗斑也消失**；覆蓋率 48.1%（+15.5 個百分點）。
    推測原因：相機的曝光控制無效、每張亮度不同（CLAUDE.md 第 2 節），沒有雙邊網格時，模型用半透明的多層高斯去「解釋」每張影像的亮度差；
    雙邊網格把每張的亮度 / 白平衡差異吸收掉，幾何就變成單一不透明的表面。PSNR 未校正 −1.04 dB 是因為 PLY 的顏色是中性的平均色，校正後只差 −0.09 dB。
  - mcmc：桌面的暗色污痕比 baseline 更多，覆蓋率只有 20.8%。gsplat 的 mcmc 預設帶不透明度正則化（0.01），表面傾向較透明。
    整張 +0.82 dB 的改善在背景，但背景在 S12 會被裁掉，所以**對 box_001 的成品（裁切後）反而較差**。
- 對最終成品（S12 裁切後的模型、S14 網頁）來說，**bilagrid 是目前最好的設定**。代價：訓練 27.0 分鐘，超過 box_001 的 20 分鐘門檻（門檻不變，由使用者決定）。
- 注意：S12 的「不透明區域 PSNR」也是用各模型自己的 alpha 當遮罩，不同模型之間不能直接比（覆蓋率大的模型包含比較難的像素）；比較不同設定接 S12 的結果時看檢查圖與高斯數。

### 第 2 輪
1. `baseline_rep`：量同設定重跑的隨機差異（PSNR 與覆蓋率），確認 bilagrid 的 +15.5 個百分點不是隨機的。
2. `mcmc_bilagrid`：看雙邊網格能不能補上 mcmc 的覆蓋率；若可以，就同時有 mcmc 的背景優勢，適合之後沒有裁切的教室 / 古蹟場景。
3. bilagrid 的 S10 run 接 S12（`--no-latest`），看裁切、清理後的成品。

```bash
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
# 3. 先做（約 1 分鐘）：bilagrid 接 S12，不動 S12 的 latest.txt
python S12/cleanup.py --scene box_001 --input-run run_20261211_101931 --no-latest
# 1 + 2. 第 2 輪（約 1 小時；已訓練的 3 組沿用，只訓練 baseline_rep、mcmc_bilagrid）
tmux new -s sweep2
python S10/sweep.py --scene box_001 --presets baseline,bilagrid,mcmc,baseline_rep,mcmc_bilagrid \
  --reuse baseline=run_20261211_093700 --reuse bilagrid=run_20261211_101931 --reuse mcmc=run_20261211_095315
```

### 第 2 輪結果（2026-12-11，sweep run_20261211_141040，55 分鐘）
共同遮罩 = 5 組的交集，平均佔畫面 16.4%（遮罩不同，盒子區域的數值與第 1 輪不能直接比，只比同一輪內的差）。

| 設定組 | 整張 PSNR | Δ | LPIPS | 盒子區域（校正後） | Δ | 覆蓋率 | 訓練分鐘 | S10 run |
|------|------|------|------|------|------|------|------|------|
| baseline | 23.30 | — | 0.1855 | 27.87 | — | 32.6% | 15.9 | run_20261211_093700 |
| **baseline_rep** | 22.31 | **−1.00** | 0.2041 | 27.75 | −0.12 | 31.9% | 15.9 | run_20261211_141040 |
| bilagrid | 22.53 | −0.77 | 0.1770 | 27.77 | −0.10 | **48.1%** | 27.0 | run_20261211_101931 |
| mcmc | 24.12 | +0.82 | 0.1605 | 27.94 | +0.07 | 20.8% | 25.9 | run_20261211_095315 |
| mcmc_bilagrid | 22.93 | −0.38 | 0.1518 | 27.82 | −0.05 | 18.6% | 37.8 | run_20261211_142652 |

**同設定重跑的隨機差異（雜訊底線）**，baseline 與 baseline_rep 設定完全相同：
| 指標 | 重跑差異 | 判斷 |
|------|------|------|
| 整張 PSNR | **1.00 dB**（第 1 版 run_20261203_090816 也是同設定：22.63；三次 22.31–23.30） | 整張 PSNR 主要由隨機長出的背景漂浮物決定，**不能用來選設定**；mcmc 的 +0.82 在雜訊內 |
| 整張 LPIPS | 0.019 | mcmc / mcmc_bilagrid 的改善（0.025 / 0.034）只略大於雜訊 |
| 盒子區域（校正後） | 0.12 dB | 所有組的差距都在雜訊內：盒子、板子的畫質已飽和 |
| 不透明覆蓋率 | 0.7 個百分點 | **bilagrid +15.5、mcmc −11.8、mcmc_bilagrid −14.0 都遠大於雜訊，是真的差異** |

對照圖（Claude 讀檔查看）：
- baseline_rep 和 baseline 一樣，桌面、板子有暗色污痕，只是位置不同（隨機）。
- mcmc_bilagrid 的桌面布滿暗色條紋，比 mcmc 還透明：**覆蓋率低是 mcmc 策略本身造成的**（預設的不透明度正則化、重新安置），不是曝光差異，雙邊網格補不回來。

**結論**：對 box_001 的成品（裁切後），**只有 bilagrid 有可靠的改善**：裁切後的表面完整不透明，盒子區域畫質與 baseline 相同。
建議採用 `bilagrid`；訓練 27.0 分鐘超過 box_001 的 20 分鐘門檻（門檻不變，由使用者決定）。mcmc 系列不採用。

### bilagrid 接 S12（2026-12-11，S12 run_20261211_140822，`--no-latest`，55 秒）
- **S12 檢查全部通過**：渲染一致性 22.53 = S10 22.53 dB；不透明區域 25.06 → 24.85 dB（−0.21 ≤ 0.3）；裁切框邊界各面 ≤ 0.81%；1,321,934 顆、cleaned.ply 312.0 MB、預估 .splat 42.3 MB；範圍與第 1 版相同（x −0.241–0.382、y −0.013–0.101、z −0.391–0.240 m）。
- 不透明區域佔畫面 45.4%（第 1 版 S12 run_20261203_105257 的物體區域 41.5%）。S12 的 PSNR 用各模型自己的遮罩，兩版的數值不能直接比。
- `render_compare.jpg` 與第 1 版並排比較（Claude 讀檔查看）：
  - **清理前**：第 1 版鏡頭前有大片漂浮物（紅筆被拉成長條、玻璃狀條紋），bilagrid 幾乎沒有，畫面接近實拍；
  - **清理後**：第 1 版桌面大片暗色污痕、板子中央黑斑；bilagrid 桌面大致完整、板子乾淨。剩下少數暗斑（測試影像 00001 左上、00041 右下、00053 左側）。
- 尺度過濾（box_001 `max_scale_m` 0.05 m）只刪 205 顆，但物體區域 −0.96 dB、不透明區域 −0.09 dB：bilagrid 的桌面有一部分是大於 5 cm 的大片平面高斯，刪掉後出現暗斑。
  是否放寬這個值由使用者決定，目前不改。
- **使用者決定（2026-12-11）**：採用此 S12 run（`latest.txt` 由 Claude 依使用者決定寫入；本 run 門檻全過，只因 `--no-latest` 沒有自動更新），`max_scale_m` 維持 0.05 m。

## 第 3 版：抗鋸齒（HQ_PLAN.md C 階段，2026-12-12 使用者同意）
- 設定組 `bilagrid_aa` = `--use-bilateral-grid --antialiased`（gsplat v1.5.3 `rasterize_mode="antialiased"`：投影後 2D Mip 濾波 + 不透明度補償，Mip-Splatting / Yu et al., CVPR 2024），和 bilagrid 只差一個因素。
- `train.py` 的 `stats.json` 記錄 `rasterize_mode`（讀 gsplat `cfg.yml` 的 `antialiased`）；S12 / S14 / sweep / 網頁都依此用同一模式渲染（`common/core/gs_render.render_mode_of`；舊 run 沒有這個欄位時讀 `cfg.yml`，都是 classic）。
- `sweep.py` 第 3 版：
  - 每組用自己的渲染模式；
  - 多尺度（`sweep.eval_scales: [1.0, 0.5, 0.25]`）：K 等比例縮放、實拍以 `INTER_AREA` 縮小，各尺度另取共同遮罩，比較表多「×0.5」「×0.25」（校正後）欄。抗鋸齒的差別主要在縮小 / 拉遠時。
- 執行（使用者）：
  ```bash
  conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
  # 1. 雜訊底線（沿用，不訓練）：同設定重跑在各尺度的差異
  python S10/sweep.py --scene box_001 --presets baseline,baseline_rep --reuse baseline=run_20261211_093700 --reuse baseline_rep=run_20261211_141040
  # 2. bilagrid vs bilagrid_aa（訓練 1 組，約 30 分鐘）
  python S10/sweep.py --scene box_001 --presets bilagrid,bilagrid_aa --reuse bilagrid=run_20261211_101931 --set params.sweep.ref_preset=bilagrid
  ```
- **結果（2026-12-12）**：雜訊底線 sweep run_20261212_085759、比較 sweep run_20261212_092212（bilagrid_aa 的 S10 run_20261212_092212，27.7 分鐘，結束碼 2 屬預期）。

  | 設定組 | 模式 | 盒子區域（校正）原尺寸 | ×0.5 | ×0.25 | 覆蓋率 |
  |------|------|------|------|------|------|
  | baseline / baseline_rep（同設定重跑） | classic | 25.84 / 25.67 | 22.78 / 22.68 | 18.09 / 18.07 | 32.6% / 31.9% |
  | bilagrid | classic | 26.34 | 23.89 | 19.58 | 48.1% |
  | bilagrid_aa | antialiased | 26.30（−0.05） | 24.47（+0.58） | 22.38（**+2.80**） | 44.4%（−3.7） |

  原尺寸相同；縮小檢視時抗鋸齒明顯較好（×0.25 的雜訊只有 0.02 dB）；代價是裁切後覆蓋率少 3.7 個百分點。詳見 HQ_PLAN.md C5。
- **使用者決定（2026-12-12）：box_001 採用 bilagrid_aa**：預設 `trainer.preset` 改為 `bilagrid_aa`；S10 `latest.txt` 由 Claude 依使用者決定寫入 run_20261212_092212
  （PSNR 22.55 < 28、訓練 27.2 > 20 分鐘兩項未過，checks.json 照實記錄，門檻不變）；之後 S12 → S11 → S14 以此 run 重跑。

## P1 維護（2026-12-12，REFACTOR_PLAN.md，結果不變）
- `sweep.py` 移到 `tools/train_sweep.py`（檔案由使用者搬移；`--resume` 讀的 `output/10_sweep/` 不變）。測試視角改用 `common/core/views.py`（取法相同）。
- `train.py` 檢查圖的板子外框改用 `common/core/plots.py` 的 `board_outline_of_run`（算法相同）。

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
