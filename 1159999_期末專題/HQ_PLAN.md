# 高精度重建計畫（現有資料集下盡量提高重建品質）

> 註（2026-12-12，REFACTOR_PLAN P1）：本檔提到的 `S8/sweep.py`、`S10/sweep.py` 已移到 `tools/sfm_sweep.py`、`tools/train_sweep.py`（內容相同，輸出資料夾不變）。
> 狀態：**A 階段使用者同意（2026-12-11）；單一因素 8 組已執行完（sweep run_20261211_093700，2.7 小時，全部完成）**，結果見下方「A 階段結果」與 `S10/README.md`「第 2 版正式執行」。
> 共同遮罩重算後（run_20261211_140237）：盒子區域畫質各組相同；**bilagrid 讓裁切後的桌面變成完整不透明的表面（覆蓋率 32.6% → 48.1%），是目前對成品最好的設定**；mcmc 整張最好但裁切後最差。
> 第 2 輪（run_20261211_141040）：同設定重跑整張 PSNR 差 1.00 dB、覆蓋率差 0.7 個百分點 → 整張指標不能選設定，bilagrid 的覆蓋率改善是真的；mcmc_bilagrid 18.6%（mcmc 本身的問題）。
> **使用者決定（2026-12-11）：box_001 採用 bilagrid**（沿用 S10 run_20261211_101931、S12 run_20261211_140822，不重訓；預設 `trainer.preset` 改為 bilagrid；S12 `max_scale_m` 維持 0.05 m）。S11 → S14 已執行（皆 run_20261211_222033）：盒子 212.7 × 141.0 × 103.2 mm（與第 1 版差 ≤ 0.2 mm）；.splat 42.3 MB，捨棄高階 SH 的損失 −1.42 → −0.51 dB（D 階段的效益因此變小）。A 階段完成；使用者看網頁「感覺差不多」。
> **2026-12-12 使用者決定：依序做 E → B → C / D**。E 階段（`S11/dense.py`）已執行（run_20261212_061123，64 分鐘，通過），結果見「E4. 結果」。**B 階段（使用者同意 2026-12-12）**：`colmap.presets` 6 組 + `S8/sweep.py`（每組 S8 → S9，主要指標 S9 角點重投影誤差）已執行（sweep run_20261212_075957）：位姿精度已飽和，沒有值得採用的設定（見 B5）；**使用者確認（2026-12-12）：B 結束、維持 default；box_001 桌面高度改 −0.0024 m；開始 C / D**（一次一個：先 C，驗證後再 D）。C 已執行（見 C5）：抗鋸齒在原尺寸相同、縮小 ¼ 時 +2.80 dB（雜訊 0.02），裁切後覆蓋率 −3.7 個百分點；**使用者決定（2026-12-12）：採用 bilagrid_aa**（預設 `trainer.preset` 改為 bilagrid_aa，S10 latest → run_20261212_092212，S12 → S11 → S14 已重跑：S12 run_20261212_102102（渲染一致性 22.55 = 22.55 dB、不透明區域 −0.10 dB，檢查通過）、S11 run_20261212_102202（213.2 × 141.4 × 105.2 mm，最大誤差 1.54%）、S14 run_20261212_102203（.splat 45.8 MB，SH 損失 −0.48 dB，網頁 antialiased），使用者看網頁「感覺差不多」→ **C 完成**。
> **2026-12-12 使用者決定：box_001（小資料集）到此結束，取消其餘針對本資料集的優化（D、F 不做）**；之後改為維護程式並支援錄影的大型資料集，計畫見 [REFACTOR_PLAN.md](REFACTOR_PLAN.md)。bilagrid 接 S12（run_20261211_140822）檢查全過，清理前的漂浮物、清理後的桌面污痕都比第 1 版少很多。環境：tensorly 0.10.0、fused_ssim / torchmetrics 可用。B–F 階段待使用者決定。
> 使用者需求（2026-12-11）：在 box_001 現有的 120 張影像下盡可能重建得更好、精度更高；伺服器可以跑很久，但不能崩潰；
> 同時當作未來（錄影拍攝、教室、古蹟）的演算法基礎，之後拍完就能直接套用。

## 原則
1. **不改任何門檻與檢查定義**。需要改的項目（例如用全部影像訓練）列在「待使用者決定」，由使用者決定。
2. **一次只改一個因素**，和同一個基準比較，最後才組合。所有實驗用同一份 S9 資料、同一組測試影像（每 8 張取 1 張）。
3. **實驗不動 `latest.txt`**。選定設定後，再由使用者正式執行一次，產生要採用的 run。
4. **防崩潰**：
   - 每個實驗是獨立的行程，一個失敗不影響下一個，失敗原因會記錄下來；
   - 中斷後重跑會跳過已完成的實驗；
   - 建議在 `tmux` 裡執行，SSH 斷線也不會中斷；
   - 記憶體與硬碟夠用：基準 run 的 GPU 峰值只有 4.6 GB（共 48 GB），每個實驗約 1.5 GB 硬碟（可用約 829 GB）。
5. **盡可能用 GPU**：訓練、渲染、評估都在 GPU 上。只有 B 階段的 SIFT 精細選項是 COLMAP 本身只支援 CPU（見 B 階段）。
6. 所有選項都**寫在 `config/`**，換場景時直接沿用（例如之後的錄影資料直接用選出來的設定）。

## 基準（box_001 目前的結果）
| 項目 | 值 |
|------|----|
| S8 | 120/120、0.804 px、32,582 點 |
| S10（run_20261203_090816，gsplat default、30k 步） | PSNR 22.63 / SSIM 0.890 / LPIPS 0.194，2.98M 顆，15.8 分鐘 |
| S12 | 不透明區域 PSNR 25.03 dB |
| S14 | `.splat` 捨棄高階 SH：不透明區域 25.03 → 23.61 dB |

**整張 PSNR 的限制**：整張 PSNR 主要被背景的漂浮物拉低，但背景在 S12 會被裁掉。只看整張 PSNR，可能選到「背景比較好、盒子沒有變好」的設定。
因此 A 階段另外加一個**盒子周邊的固定區域指標**（A3）。

---

## A 階段：S10 訓練設定實驗（優先，預期效益最大）

### A1. 候選選項（已讀 gsplat v1.5.3 原始碼確認行為）
| 代號 | gsplat 參數 | 解決什麼 | 注意 | 引用 |
|------|------------|---------|------|------|
| `baseline` | 目前的設定 | 對照組 | 沿用 run_20261203_090816，或重跑一次確認可重現 | Kerbl 2023 |
| `mcmc` | 策略 `mcmc` + `--strategy.cap-max 3000000` | 漂浮物；用「重新安置」取代複製 / 分裂，高斯分布較合理 | 預設上限 100 萬，設成 300 萬和基準的顆數相當才公平；gsplat 的 mcmc 預設另外帶不透明度 / 尺度正則化 0.01 | Kheradmand et al., NeurIPS 2024 |
| `bilagrid` | `--use-bilateral-grid` | 每張影像的亮度 / 白平衡差異（相機自動調整、過曝） | 只在訓練時套用，**PLY 不受影響**；評估時另外輸出顏色校正後的 `cc_psnr`；需要 `tensorly` 套件 | Wang et al., SIGGRAPH 2024 |
| `rbkgd` | `--random-bkgd` | 訓練時背景隨機變色，迫使看得到的表面不透明，**針對 S12 發現的「多層半透明桌面 / 板子」** | 評估仍用黑背景 | gsplat [2] |
| `absgrad` | `--strategy.absgrad --strategy.grow-grad2d 0.0008` | 細節處增密不足（梯度互相抵銷），紋理更清楚 | 高斯數可能變多；門檻 0.0008 依 gsplat 文件對 absgrad 的建議 | AbsGS（Ye et al., ACM MM 2024） |
| `depth` | `--depth-loss` | 用 SfM 稀疏點的深度約束幾何，減少漂浮物 | 只用稀疏點（每張約數百點），權重 0.01（gsplat 預設） | gsplat [2] |
| `poseopt` | `--pose-opt` | 訓練時微調相機位姿 | gsplat **只微調訓練影像**，測試影像用原位姿，分數可能反而下降；PLY 本身不受影響 | gsplat [2] |
| `long` | `--steps-scaler 2`（60k 步，增密排程等比例延長） | 訓練步數不足 | 時間約 2 倍；影像只有 105 張，也可能過擬合 | — |

**不採用的選項**（讀原始碼後判斷）：
| 選項 | 不採用的原因 |
|------|-------------|
| `--app-opt` | 存 PLY 時把外觀「烤」成固定顏色，**而且丟掉高階 SH**（`simple_trainer.py` 存 PLY 的段落），對我們的輸出有害 |
| `--with-ut --with-eval3d`（3DGUT） | 主要用於捲簾快門、未去畸變的相機；我們的影像已在 S8 去畸變。之後錄影資料再評估 |
| `--antialiased` | 會改變渲染方式，S12 / S14 的渲染器與網頁都要一起改，另列 C 階段 |
| `--compression png`、`--visible-adam`、`--packed` | 壓縮或加速用，不提升品質 |

### A2. 執行順序
1. **單一因素**：上表 8 組各跑一次（每組 15–35 分鐘，合計約 3–4 小時）。
2. **組合**：把有改善的選項組合起來，跑 1–3 組（例：`mcmc + bilagrid + rbkgd`，再加 `long`）。
3. **選定**：使用者看比較表與檢查圖決定，再正式執行一次 S10 → S12 → S11 → S14。

### A3. 比較指標（每個實驗都算）
| 指標 | 說明 | 來源 |
|------|------|------|
| 整張 PSNR / SSIM / LPIPS | gsplat 在 15 張測試影像上的評估，同 S10 門檻 | gsplat `val_step*.json` |
| `cc_psnr` | 每張影像先做顏色校正再算 PSNR（只有 `bilagrid` 時 gsplat 會輸出） | gsplat |
| **盒子區域 PSNR（共同遮罩）** | 每個模型先用場景 `crop` 裁切，再從測試視角渲染（GPU），只算**共同遮罩**內的像素。遮罩 = 所有模型裁切後 alpha > 0.99 的交集，所有實驗共用 | 自行撰寫，做法同 S12 的不透明區域 |
| 不透明覆蓋率 | 每個模型自己裁切後 alpha > 0.99 的像素佔畫面比例；低 = 有破洞 | 自行撰寫 |
| 盒子區域 PSNR（顏色校正後） | 同上，但每張影像先以最小平方法擬合一個 3×4 的顏色仿射轉換，排除整體亮度 / 白平衡差異 | 自行撰寫 |

原本的遮罩只用基準模型的不透明區域，基準模型自己的破洞被排除、其他模型的破洞卻算進去，基準模型必勝（2026-12-11 正式執行時發現），已改成交集。
| 高斯數、PLY 大小、訓練時間、GPU 記憶體峰值 | 成本 | gsplat |

輸出 `sweep_summary.csv`、`sweep_summary.md`（比較表），以及每組的「實拍 | 基準 | 本組」對照圖。

### A4. 要改的檔案
| 檔案 | 改動 |
|------|------|
| `config/pipeline.yaml` | `trainer.presets`：每組的策略與額外參數（上表）；`trainer.preset: baseline`（預設不變） |
| `S10/train.py` | 讀 `trainer.preset`，把參數加進指令；處理 `--steps-scaler`（實際步數 = 步數 × 倍率，讀對應的 val / ply 檔名）；`stats.json` 記錄 preset 與 `cc_psnr` |
| `common/core/step.py` | 新增共用參數 `--no-latest`：通過門檻也不更新 `latest.txt`（實驗用）；不加時行為不變 |
| `S10/sweep.py`（新） | 依序以子行程執行 `train.py --no-latest --set pipeline.trainer.preset=<名稱>`；失敗就記錄並繼續下一組；重跑時跳過已完成的組；最後計算 A3 的指標並輸出比較表 |
| `S10/README.md`、`README.md`、`CLAUDE.md` | 計畫、執行方式、結果 |

執行方式（預定）：
```bash
tmux new -s sweep
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S10/sweep.py --scene box_001 --presets baseline,mcmc,bilagrid,rbkgd,absgrad,depth,poseopt,long
```

### A 階段結果（2026-12-11，sweep run_20261211_093700，單一因素 8 組）
完整表格在 `S10/README.md`「第 2 版正式執行」。整張指標（gsplat 在 15 張測試影像上評估）：
| 設定組 | 整張 PSNR Δ | LPIPS | 訓練分鐘 | 初步判斷 |
|------|------|------|------|------|
| mcmc | **+0.82** | **0.1605**（基準 0.1855） | 25.9 | 三項指標都最好，組合的主體候選 |
| depth | +0.10 | 0.1816 | 16.8 | 差距小，可能是隨機差異 |
| long | −0.05 | 0.1862 | 29.4 | 沒有改善 |
| rbkgd | −0.19 | 0.1888 | 15.9 | 沒有改善 |
| absgrad | −0.48 | 0.1932 | 10.4 | 增密不足（1.26M 顆） |
| bilagrid | −0.77 | 0.1770 | 27.0 | 未校正的分數本來就吃虧，要看盒子區域「校正後」 |
| poseopt | −3.10 | 0.2000 | 17.2 | 測試位姿未微調、模型偏離 S9 座標，不採用 |

盒子區域 PSNR 的第 1 版遮罩有偏差（見 A3），已改成共同遮罩重算（sweep run_20261211_140237）：
| 設定組 | 盒子區域（校正後）Δ | 不透明覆蓋率 | 判斷 |
|------|------|------|------|
| baseline | — | 32.6% | 桌面、板子有暗色污痕（多層半透明） |
| bilagrid | −0.09 | **48.1%** | **桌面完整、板子暗斑消失；對成品最好** |
| mcmc | +0.04 | 20.8% | 整張的改善在背景（會被裁掉），裁切後桌面污痕更多 |
| 其他（rbkgd、absgrad、depth、long） | −0.15 ~ +0.02 | 30–32% | 沒有差別 |
| poseopt | −6.48 | 32.2% | 不採用 |

結論：盒子、板子的畫質已經飽和（受資料限制）；設定的差別在「裁切後表面是否不透明」，bilagrid 最好（推測：曝光無法控制，每張亮度不同，沒有雙邊網格時模型用半透明多層去解釋）。
詳細分析在 `S10/README.md`「共同遮罩重算」。下一步（第 2 輪，約 1 小時，由使用者執行）：
1. `baseline_rep`（與 baseline 相同）：量同設定重跑的隨機差異，確認 bilagrid 的覆蓋率差異不是隨機的。
2. `mcmc_bilagrid`：雙邊網格能不能補上 mcmc 的覆蓋率；可以的話，之後沒有裁切的教室 / 古蹟場景就同時有 mcmc 的背景優勢。
3. bilagrid 的 S10 run 接 S12（`--no-latest`，不動 S12 latest），看成品。
4. bilagrid 訓練 27.0 分鐘、mcmc 25.9 分鐘，都超過 box_001 的 20 分鐘門檻；門檻不變，採用時這一項會未通過，由使用者決定。

第 2 輪結果（sweep run_20261211_141040，詳見 `S10/README.md`「第 2 輪結果」）：
| 指標 | 同設定重跑差異 | 意義 |
|------|------|------|
| 整張 PSNR | 1.00 dB | 背景漂浮物是隨機的，整張指標不能用來選設定（mcmc +0.82 在雜訊內） |
| 盒子區域（校正後） | 0.12 dB | 各組差距都在雜訊內，盒子畫質已飽和 |
| 不透明覆蓋率 | 0.7 個百分點 | bilagrid +15.5 是真的；mcmc_bilagrid 18.6%，雙邊網格補不回 mcmc 的透明表面 |

A 階段結論：**box_001 採用 `bilagrid`（2026-12-11 使用者決定）**。對未來場景的意義：
- 這批相機曝光無法控制，**之後的場景（含錄影）都建議開雙邊網格**；
- 比較設定時要先量同設定重跑的雜訊，並看裁切後的覆蓋率與檢查圖，不能只看整張 PSNR；
- 教室 / 古蹟沒有裁切、背景就是內容，屆時 mcmc 要用整張指標加重跑雜訊重新評估（box_001 的背景只被少數影像看到，無法判斷）。

---

## B 階段：S8 SfM 精度（預期效益小；2026-12-12 使用者同意開始）
目前 0.804 px 已經不錯，位姿誤差不是主要問題；A 階段的 `poseopt` 也會間接反映位姿是否還有改善空間。

### B1. 設定組（`config/pipeline.yaml` 的 `colmap.presets`，一次只改一個因素）
| 代號 | 改動 | 作用 | 裝置 / 注意 |
|------|------|------|------|
| `default` | 無（第 1 版設定） | 對照組；同時量「同設定重跑」的差異（和既有的 S8 / S9 latest 比） | GPU SIFT、GPU 配對 |
| `feat16k` | `--SiftExtraction.max_num_features 16384`（預設 8192） | 更多特徵點、更長的軌跡 | GPU |
| `affine_dsp` | `--SiftExtraction.estimate_affine_shape 1`、`--SiftExtraction.domain_size_pooling 1` | 特徵點形狀與描述子更精確（COLMAP 文件 FAQ 建議的高精度設定；DSP：Dong & Soatto, CVPR 2015） | **COLMAP 的 GPU SIFT 不支援這兩項，特徵擷取必須用 CPU**（設定組寫明 `feature_gpu: false`，stats.json 如實記錄）；配對仍用 GPU |
| `guided` | `--FeatureMatching.guided_matching 1` | 以估計出的兩視幾何再找一次匹配，找回更多正確匹配 | GPU |
| `global` | `colmap.mapper: global`（`global_mapper`，GLOMAP） | 全域式 SfM，第 1 版沒驗證過 | BA 依賴 Ceres，預期同 incremental 用 CPU |
| `hq` | `feat16k` + `affine_dsp` + `guided` | 組合 | 特徵擷取 CPU |

參數名稱是依 COLMAP 文件與原始碼的推測（例：COLMAP 4 把配對的共同選項移到 `FeatureMatching.*`），**S8 執行前會自動跑 `colmap <指令> -h` 比對**（和 `dense.py` 同一個共用函式），名稱不符就停止並列出相近的名稱，不會帶著錯的參數執行。

### B2. 比較指標（`S8/sweep.py`：每組依序跑 S8 → S9，都加 `--no-latest`）
| 指標 | 來源 | 意義 |
|------|------|------|
| **ChArUco 角點重投影誤差（px）** | S9 `corner_reproj_mean_px` | **主要指標**：ChArUco 角點是另外偵測的（和 SIFT 無關），用 SfM 位姿三角化後再投影回各影像；位姿越準越小。目前 0.520 px |
| 角點對齊殘差 RMS（mm）、板面起伏（mm） | S9 `resid_rms_mm`、`board_flatness_mm` | 三角化的角點是否符合板子的真實形狀（目前 0.058 / 0.033 mm） |
| 相機間距尺度誤差（%） | S9 `baseline_err_pct` | 獨立的尺度 / 位姿檢查（目前 0.88%；捲尺實測本身約 ±0.3%） |
| SfM 平均重投影誤差、3D 點數、平均軌跡長度、每張特徵點數 | S8 | 參考用：**不同特徵設定的 SIFT 重投影誤差不能直接比**（affine 特徵的定位方式不同） |
| 註冊數、模型數、耗時、GPU 使用 | S8 | 成本與穩定性 |

雜訊底線：`default` 重跑一次，和既有的 S8 run_20261203_084228 / S9 run_20261203_085708 比（COLMAP 多執行緒 + RANSAC 有隨機性）。差異小於雜訊的設定不採用。

### B3. 之後
- 若某組的角點重投影誤差明顯低於雜訊底線，再用該組的 S9 訓練 S10（bilagrid）→ S12 → S11 看成品；這一步由使用者決定（S10 約 27 分鐘）。
- 不改任何門檻；預設 `colmap.preset: default`，S8 行為與第 1 版相同。

### B5. 結果（2026-12-12，sweep run_20261212_075957，22.5 分鐘，使用者執行）
詳細表格與分析在 `S8/README.md`「執行紀錄」。
| 設定組 | 角點重投影 px（Δ） | 其他 | 判斷 |
|------|------|------|------|
| default（重跑） | 0.515 | 既有 latest 0.520 → **雜訊約 0.005 px** | 對照 |
| feat16k | 0.523（+0.008） | 點 +25% | 沒有改善 |
| affine_dsp | 0.510（−0.005） | 點 +41%、軌跡 +11%、角點殘差 −0.006 mm；特徵擷取 CPU +50 秒 | 改善在雜訊附近 |
| guided | 0.541（+0.026） | SfM 1.19 px，**S8 門檻未過** | 變差 |
| global | 失敗 | 重新三角化 0 點（推測和 max_extra_param 類似，命令列無法關） | — |
| hq | 0.597（+0.082） | SfM 1.27 px，10.7 分鐘 | 最差（guided 造成） |

結論：**box_001 的位姿精度已飽和**，B 階段沒有值得採用的設定，建議維持 `default`、不重訓 S10。之後的錄影 / 教室場景可再比較 affine_dsp。

### B4. 要改的檔案
| 檔案 | 改動 |
|------|------|
| `common/core/colmap_cli.py`（新） | `colmap <指令> -h` 參數名稱比對（自 `S11/dense.py` 移出，S8 / dense 共用） |
| `S8/sfm.py` | 讀 `colmap.preset`：特徵 / 配對 / mapper 參數、`feature_gpu`、`mapper_kind`；執行前參數名稱檢查；stats.json 記錄設定組 |
| `S8/sweep.py`（新） | 依序執行 `sfm.py --no-latest --set pipeline.colmap.preset=<名稱>` → `S9/align.py --no-latest --input-run <S8 run>`；失敗只略過該組；比較表 `sfm_sweep_summary.md / .csv` |
| `config/pipeline.yaml`、`config/params.yaml` | `colmap.preset`、`colmap.presets`；`sfm_sweep`（設定組清單、基準組） |
| `common/core/io_utils.py` | `STEP_DIRS` 加 `sfm_sweep: 08_sweep` |

執行（預計 6 組 × 2–5 分鐘 ≈ 20–30 分鐘）：
```bash
tmux new -s sfmsweep
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S8/sweep.py --scene box_001
```

## C 階段：抗鋸齒全流程（2026-12-12 使用者同意開始）
### C1. 原理與已確認的事實
- gsplat `--antialiased`（`simple_trainer.py` Config 第 125 行 `antialiased: bool`，註解「Might slightly hurt quantitative metrics」）：光柵化改用 `rasterize_mode="antialiased"`，
  即 Mip-Splatting 的 2D Mip 濾波（Yu et al., CVPR 2024）：每顆高斯投影後加 0.3 px 的模糊時，**不透明度同時乘上補償係數**，避免縮小檢視時細小的高斯被撐大、變亮（鋸齒、閃爍）。
- 因此**訓練時用 antialiased，之後每一次渲染都必須用 antialiased**，否則細小高斯會太不透明：S12 / S14 的 GPU 渲染（`gs_render.py`）、網頁檢視器都要跟著改。
- 網頁：GaussianSplats3D README（2026-12-12 查 main 分支）的 Viewer 參數 `antialiased`：「When true, will perform additional steps during rendering to address artifacts caused by the rendering of gaussians at substantially different resolutions than that at which they were rendered during training」，並註明「This will only work correctly for models that were trained using a process that utilizes this compensation calculation」——正好對應 gsplat 的 antialiased 訓練。`.splat` 格式不用改。
- gsplat 只有 2D 濾波（沒有 Mip-Splatting 的 3D 濾波），主要改善**縮小**（拉遠）時的鋸齒；放大時的問題不在這次範圍。

### C2. 實驗與指標
| 項目 | 內容 |
|------|------|
| 設定組 | `bilagrid_aa` = bilagrid（box_001 採用的設定）+ `--antialiased`，和 bilagrid（沿用 S10 run_20261211_101931）比，單一因素 |
| 新指標：多尺度盒子區域 PSNR | `S10/sweep.py` 加 `sweep.eval_scales`（預設 [1.0, 0.5, 0.25]）：測試視角以 1/2、1/4 解析度渲染（K 等比例縮放），和以 `cv2.INTER_AREA` 縮小的實拍比較（Mip-Splatting 論文「全解析度訓練、低解析度測試」的做法）；遮罩與顏色校正同原本，每個尺度各自取交集 |
| 雜訊底線 | 同一支 sweep 只比較既有的 baseline / baseline_rep（沿用，不訓練，約 1 分鐘）：同設定重跑在各尺度的差異 |
| 渲染模式 | 每組依自己的 S10 run 決定（`stats.json` 的 `rasterize_mode`，舊 run 從 `gsplat/cfg.yml` 讀 `antialiased`），不會用錯模式 |

### C3. 要改的檔案
| 檔案 | 改動 |
|------|------|
| `common/core/gs_render.py` | `GaussianRenderer(g, mode=...)`（`rasterize_mode` 傳給 gsplat）；`render_mode_of(S10 run)` |
| `S10/train.py` | `stats.json` 記錄 `rasterize_mode`（讀 gsplat 的 `cfg.yml`） |
| `S10/sweep.py` | 每組用自己的渲染模式；多尺度盒子區域 PSNR（比較表多「½」「¼」欄） |
| `S12/cleanup.py` | 渲染模式跟著輸入的 S10 run（「渲染一致性」檢查可確認用對模式）；`stats.json` 記錄 |
| `S14/export.py`、`web/index.html` | 渲染比較用同樣的模式；`assets/<scene>.json` 加 `antialiased`，網頁把它傳給 GaussianSplats3D 的 Viewer |
| `config/pipeline.yaml`、`config/params.yaml` | `trainer.presets.bilagrid_aa`；`sweep.eval_scales` |
預設行為不變：既有的 S10 run 都是 classic，S12 / S14 / 網頁的結果和現在相同。

### C4. 執行（使用者）
```bash
# 1. 雜訊底線（沿用，不訓練，約 1 分鐘）
python S10/sweep.py --scene box_001 --presets baseline,baseline_rep --reuse baseline=run_20261211_093700 --reuse baseline_rep=run_20261211_141040
# 2. bilagrid vs bilagrid_aa（訓練 1 組，約 30 分鐘）
python S10/sweep.py --scene box_001 --presets bilagrid,bilagrid_aa --reuse bilagrid=run_20261211_101931 --set params.sweep.ref_preset=bilagrid
```
採用與否由使用者看比較表與對照圖決定；採用時再以 `bilagrid_aa` 的 S10 run 正式執行 S12 → S11 → S14，並在網頁上比較拉遠時的效果。

### C5. 結果（2026-12-12，使用者執行）
盒子區域 = 顏色校正後的 PSNR（dB）；×s = 測試視角縮小為 s 倍。

| sweep run | 設定組 | 模式 | 原尺寸 | ×0.5 | ×0.25 | 覆蓋率 | 整張 PSNR / LPIPS |
|------|------|------|------|------|------|------|------|
| run_20261212_085759（雜訊底線，沿用） | baseline | classic | 25.84 | 22.78 | 18.09 | 32.6% | 23.30 / 0.1855 |
| | baseline_rep | classic | 25.67（−0.17） | 22.68（−0.10） | 18.07（−0.02） | 31.9% | 22.31 / 0.2041 |
| run_20261212_092212（訓練 27.7 分鐘） | bilagrid | classic | 26.34 | 23.89 | 19.58 | 48.1% | 22.53 / 0.1770 |
| | **bilagrid_aa**（S10 run_20261212_092212） | antialiased | 26.30（−0.05） | 24.47（**+0.58**） | 22.38（**+2.80**） | 44.4%（**−3.7**） | 22.55 / 0.1731 |

- **classic 模型縮小檢視時畫質大幅下降**（原尺寸 → ×0.25：baseline −7.8、bilagrid −6.8 dB）：小於 1 像素的高斯被畫得太粗太亮（Mip-Splatting 論文指出的問題）。
- **抗鋸齒在 ×0.25 改善 +2.80 dB，同設定重跑的差異只有 0.02 dB**；×0.5 +0.58 dB（雜訊 0.10）；原尺寸 −0.05（雜訊 0.17，相同）。改善是真的。
- 代價：裁切後不透明覆蓋率 48.1% → 44.4%（雜訊 0.7 個百分點，是真的差異）；推測抗鋸齒的不透明度補償讓細小高斯較透明，部分像素 alpha 達不到 0.99。對照圖（Claude 讀檔查看）的破洞位置與大小兩組相近，看不出明顯變差。
- 訓練時間、高斯數、整張指標相同。
- 對網頁的意義：瀏覽器中拉遠或小視窗觀看，就相當於縮小檢視；抗鋸齒模型 + GaussianSplats3D 的 `antialiased` 選項應該較不會閃爍、變粗。

## D 階段：網頁保留高階 SH（可選，需改既定設計）
- S14 實測 `.splat` 捨棄高階 SH 造成 −1.42 dB。改用支援 SH 的格式與檢視器（Spark、PlayCanvas 等）可以拿回來。
- CLAUDE.md 已固定使用 GaussianSplats3D 0.4.7，要改需使用者同意；實作前要查各檢視器最新的官方文件。

## E 階段：稠密重建（幾何精度、未來古蹟 / 教室的基礎）
**使用者同意（2026-12-12）**：「請你做 E → B → C / D」。CLAUDE.md 原本把網格列為下一階段，使用者同意後在本階段做；一次只做一個階段，E 驗證後才做 B。

### E1. 實作：`S11/dense.py`（框架步驟名 `dense`，輸出 `output/11_dense/<scene>/run_*/`）
放在 S11：Task.md 把「COLMAP MVS 稠密點雲作為幾何參考」列在 S11（評估），網格的碰撞用途（S13）仍是下一階段。不是 S11 的門檻，不影響 S12 / S14。
| 步驟 | 做法 | 裝置 |
|------|------|------|
| 0. 參數檢查 | 每個 COLMAP 指令先執行 `colmap <指令> -h`，確認要用的參數名稱都存在（COLMAP 4.2.1；換版本時自動發現名稱不符），不符就停止並列出 | — |
| 1. 工作區 | `image_undistorter`：S9 的 `dataset/`（已是 PINHOLE、公尺、Y 朝上）→ `dense/`（images、sparse、stereo 設定檔） | CPU |
| 2. 深度圖 | `patch_match_stereo`（幾何一致性 `geom_consistency`）：每張影像的深度圖與法向量圖 | **GPU** |
| 3. 融合 | `stereo_fusion`（geometric）→ `dense/fused.ply`（公尺、Y 朝上，含法向量與顏色） | CPU（COLMAP 只有 CPU 版） |
| 4. 網格 | `poisson_mesher`（輸入：場景 crop 內的稠密點）、`delaunay_mesher`（輸入：整個工作區；需要 CGAL，失敗只警告） | CPU（COLMAP 只有 CPU 版） |
| 5. 裁切 | 稠密點與網格都以場景 `crop` 裁切 → `fused_crop.ply`、`mesh_<種類>_crop.ply` | CPU |
| 6. 盒子量測 | 稠密點用 S11 同一套方法（高於桌面 → 俯視格點 → 最大一團 → 外接矩形 → 百分位），和 S11（3DGS）的尺寸比較；量測程式從 `S11/evaluate.py` 移到共用模組 `common/core/measure.py`，S11 行為不變 | CPU |
| 7. 平面檢查 | 板子範圍內的稠密點 y 中位數與離散（S9 對齊後板子平面應在 y = 0）：**獨立於 S9 的對齊驗證**；盒子周圍桌面的 y 中位數（S11 的 3DGS 是 −3.7 mm） | CPU |
| 8. 3DGS 與稠密點的距離 | S12 `cleaned.ply` 不透明高斯（alpha ≥ 0.5）中心 → 最近的稠密點，與反方向；中位數、90 百分位（mm），全部與盒子周邊分開列 | **GPU**（Morton 排序 + 外擴候選的精確最近鄰，同 S12 kNN 的做法） |
| 9. 檢查圖 | `dense_measure.jpg`（同 S11 的俯視 / 側視量測圖）、`dense_compare.jpg`（測試視角：實拍 \| 稠密點雲投影 \| 網格明暗圖） | **GPU**（點投影 z-buffer） |

### E2. 檢查（門檻寫在 `config/params.yaml` 的 `dense`，Claude 提出、使用者可改）
| 檢查 | 類型 | 值 |
|------|------|----|
| patch_match_stereo、stereo_fusion 成功 | 執行條件 | 失敗 = 結束碼 1 |
| crop 內稠密點數 ≥ `min_points_in_crop` | 門檻 | 100,000 |
| 找到物體（最大一團 ≥ 100 點） | 門檻 | 同 S11 |
| 至少一種網格成功，crop 內面數 > 0 | 門檻 | — |
| 盒子尺寸 vs S11（3DGS）差 ≤ `max_dim_diff_pct` | 只警告 | 3% |
| 板子平面 y 中位數 ≤ `board_plane_max_offset_mm` | 只警告 | 2 mm |
| 3DGS ↔ 稠密點距離、桌面高度 | 只列出 | 沒有真值，不設門檻 |

### E3. 預計
- 時間：patch_match 120 張 2048×1536 約 30–60 分鐘（GPU），融合數分鐘，Poisson 數分鐘，Delaunay 10–30 分鐘（CPU），合計約 1–1.5 小時。
- 硬碟：深度圖 + 法向量圖約 6 GB（`keep_depth_maps: true` 保留，給之後重新融合用）。
- `--reuse-dense <run>`：沿用之前 run 的 `dense/`，只重做 5–9（分析程式修改後不用重跑 1 小時）。

### E4. 結果（2026-12-12，run_20261212_061123，使用者執行）
詳細數據與檢查圖觀察在 `S11/README.md`「第 2 版執行紀錄」。
| 項目 | 結果 | 意義 |
|------|------|------|
| 耗時 | 64 分鐘（patch match 58 分鐘 GPU；其餘數分鐘） | 符合預估；工作區 12.1 GB |
| 稠密點 | crop 內 1,822,147 點 | 板子、桌面、文件夾完整；**白色盒面幾乎沒有點**（MVS 需要紋理） |
| 網格 | Poisson crop 內 8.0M 面、Delaunay 153k 面 | 盒面是破洞，盒子只剩邊框；不能當封閉的盒子網格 |
| 板子平面 | y 中位數 +0.54 mm、離散 0.21 mm、傾斜 0.046° | **S9 對齊獨立確認在 0.5 mm 內** |
| 盒子周圍桌面 | −2.37 mm（3DGS −3.7 mm） | **板子外圍桌面 −2.35 mm**（`--reuse-dense` run_20261212_074348）= 盒子周圍 → 桌面是平的，**板面比桌面高約 2.4–2.9 mm（板子有厚度）**；以板子平面為桌面時，盒子高度少算約 2.4 mm |
| 盒子尺寸 | 218.6 × 145.4 × 103.3 mm（3DGS 212.7 × 141.0 × 103.2） | 實測約 210 × 140 × 105（使用者 2026-12-12，大概值）：**3DGS 長寬較準**（最大 1.7%），稠密點長寬偏大 4%；兩者高度都少約 1.7 mm |
| 3DGS ↔ 稠密點（盒子） | 稠密點 → 3DGS 中位數 1.27 mm、90% 3.17 mm | 有稠密點的地方兩者幾何一致 |

對未來場景的意義：
- MVS 稠密點適合**有紋理**的表面（古蹟、教室的牆面海報 / 磚紋），可作為獨立的幾何與對齊檢查；白牆、白色物體會是破洞。
- 板子平面檢查可以直接沿用到之後的場景，作為 S9 對齊的獨立驗證。
- 要封閉的網格需要 2DGS / PGSR（下一階段），或拍攝時讓白色表面有紋理。

原本的說明：
- COLMAP 稠密重建：`patch_match_stereo`（**GPU**）→ `stereo_fusion` → 稠密點雲 → `poisson_mesher` / `delaunay_mesher` 網格。
  直接用 S9 的 `dataset/`（已對齊公尺座標），輸出就是公尺、Y 朝上。
- 用途：
  1. 幾何參考：檢查 3DGS 的盒子形狀；S11 多一個獨立的尺寸量測來源。
  2. 網格：古蹟紀錄、教室碰撞網格、可量測。
  3. 之後可作為稠密深度監督（gsplat 範例只支援稀疏點深度，要另寫訓練程式，列為更後面）。
- 引用：Schönberger et al., "Pixelwise View Selection for Unstructured Multi-View Stereo," ECCV 2016；Kazhdan & Hoppe, "Screened Poisson Surface Reconstruction," ACM TOG 2013。
- 進一步（需要安裝外部倉庫）：2DGS / PGSR 以高斯直接抽取較準的表面。

## F 階段：最終模型用全部 120 張訓練（需使用者決定，會改變檢查定義）
- 選定設定後，用全部影像訓練，多 15 張（+14%）視角，對拍攝角度不足的地方有幫助。
- 問題：沒有保留的測試影像，S10 的 PSNR / SSIM / LPIPS 門檻就無法照原定義檢查。
- 可能做法（由使用者選）：
  1. 不做：維持每 8 張取 1 張測試；
  2. 做，但 S10 的分數門檻改為「沿用同設定、保留測試影像那次 run 的分數」，並在 stats 註明；
  3. 做，S10 分數門檻改為只警告。

---

## 預計時間（box_001，全部由使用者執行）
| 項目 | GPU 時間 |
|------|---------|
| A 階段單一因素 8 組 | 約 3–4 小時 |
| A 階段組合 1–3 組 | 約 1–2 小時 |
| B 階段 | S8 約 5 分鐘 + S10 一次 |
| E 階段 | patch_match_stereo 120 張 2048×1536，估計 30–90 分鐘 |

## 待使用者決定
1. 是否同意 A 階段（S10 預設組 + `sweep.py` + `step.py` 新增 `--no-latest`）？
2. B、C、D、E 階段要不要做、先做哪個？（建議順序：A → E → B → C / D）
3. F 階段等 A 階段結果出來再決定。

## 實作前請使用者先執行（確認環境）
```bash
conda activate gs3d
python -c "import tensorly; print('tensorly', tensorly.__version__)"     # bilagrid 需要；沒有就 pip install tensorly
python -c "import fused_ssim, torchmetrics; print('ok')"                  # gsplat 訓練本來就需要，確認一下
```
