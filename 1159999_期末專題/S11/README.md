# S11：評估（彙整指標 + 量測物品尺寸）

> 狀態：**通過（2026-12-03，run_20261203_110205）**：盒子量測 212.5 × 140.9 × 103.2 mm；尺寸門檻因沒有實測值而跳過（警告）。拿到實測尺寸後再執行一次。
> **第 2 次（2026-12-11，run_20261211_222033，latest）**：輸入改為 bilagrid 的 S12 run_20261211_140822（HQ_PLAN.md A 階段）。追溯 S12 → S6 全部找到，S10 標為「未達門檻，使用者採用」；
> 盒子 71,976 顆，**212.7 × 141.0 × 103.2 mm**，與第 1 次（212.5 × 140.9 × 103.2）差 ≤ 0.2 mm：換訓練設定、重新訓練，量測結果不變。PSNR 22.53 未達（使用者接受）、尺寸未量測，其餘目標達成；S6–S12 合計 29.9 分鐘。

> **第 2 版（2026-12-12，HQ_PLAN.md E 階段，使用者同意）**：新增 `dense.py`（COLMAP 稠密重建 → 幾何參考與網格），見文末「第 2 版：稠密重建」；量測程式移到共用模組 `common/core/measure.py`（`evaluate.py` 行為不變）。
> **第 2 版執行（2026-12-12，使用者執行）**：`dense.py` run_20261212_061123（latest）通過，64 分鐘；`evaluate.py` run_20261212_072052（latest）重跑結果與搬移前完全相同（212.7 × 141.0 × 103.2 mm）。結果見文末「第 2 版執行紀錄」。

## 目標
1. **彙整整條流程的指標**：S6–S12 的數量、誤差、畫質、耗時，以及第 1 節「完成的定義」中各項目標是否達成，輸出 `metrics.json` 與 `summary.md`，給報告與 README 用。
2. **量測物品（盒子）的長、寬、高**：從 S12 的 `cleaned.ply`（公尺、Y 朝上）找出桌上的盒子，求俯視最小外接矩形與高度。
   有實測尺寸時，檢查誤差 < 3%（場景門檻）。

## 依賴的前期結果
- S12：`output/12_cleanup/<scene>/<latest>/cleaned.ply`（box_001 為 run_20261203_105257）
- 從 S12 的 `stats.json` 的 `input_run` 一路往回追：S10 → S9 → S8 → S7 → S6。這樣彙整的數據一定來自同一批資料，不是各步各自的 latest。
- 場景檔：`measured.object_dims_mm`（box_001 目前為 null：盒子不在現場）
- `config/params.yaml` 的 `evaluate`

## 檔案
| 檔案 | 用途 |
|------|------|
| `evaluate.py` | 追溯各步 run → 彙整指標 → 量測盒子 → `metrics.json`、`summary.md`、檢查圖 |
| `dense.py`（第 2 版） | COLMAP 稠密重建（patch match + 融合 + 網格）→ 裁切 → 盒子量測、平面檢查、與 3DGS 的距離、檢查圖（見文末） |
| `../common/core/measure.py`（第 2 版） | 物體分割與尺寸量測、量測檢查圖（自 `evaluate.py` 移出，`evaluate.py` 與 `dense.py` 共用） |
| `../common/core/pointcloud.py`（第 2 版） | 一般 PLY 讀寫（點雲 / 網格）、GPU 精確最近鄰、點投影（z-buffer）、網格法向量與表面取樣 |

## 執行（伺服器）
```bash
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S11/evaluate.py --scene box_001
```
預設讀 S12 的 `latest.txt`；指定：`--input-run run_20261203_105257`。拿到盒子實際尺寸後填入場景檔，再執行一次即可（不用重跑 S6–S12）。

## 流程
1. **追溯各步 run**：讀 S12 → S10 → S9 → S8 → S7 → S6 的 `stats.json`、`checks.json`、`timing.json`。
   - 每步記錄是否通過門檻。checks.json 未通過、但被手動採用的（S10），標成「未達門檻，使用者採用」。
2. **量測盒子**（全部在對齊後的公尺座標）：
   1. 取不透明度 ≥ 0.5、高度 y > 桌面 + 1 cm 的高斯。桌面、平放的板子和紙張都低於 1 cm，會被排除。
   2. 投到俯視（x–z）平面的 5 mm 格子上。每格至少 3 顆才算有東西，再做一次形態學閉運算（補小洞）。
   3. 以 8 連通找出一團一團的物體，**選高斯最多的一團**。前 5 大的位置、大小、高度列在 log 與 `components.csv`，用來確認選到的是盒子。
   4. 以該團格子的 `cv2.minAreaRect` 求俯視方向（盒子可能是斜放的）。把點轉到盒子座標，長、寬取 0.5–99.5 百分位範圍。
   5. 高度 = y 的 99.5 百分位 − 桌面高度（`table_y_m` = 0，S9 的板子平面）。
      另外列出盒子周圍一圈桌面高斯的 y 中位數（只列出，不使用）。S12 發現桌面有一部分被重建在 y = −1~−2 cm，所以不拿它當基準。
   6. 有實測值時，量測值與實測值各自由大到小排序，逐一比較誤差。
3. **檢查圖**：
   - 俯視：所有物體的格子；選到的那團加上綠色外接矩形，標出長、寬。
   - 側視：沿盒子長邊方向看，標出桌面線與頂面線，以及高度。

## 檢查
| 檢查 | 類型 | 說明 |
|------|------|------|
| 找到物體（高斯數 ≥ 100） | 門檻 | 0 代表高度 / 不透明度條件或 crop 錯了 |
| 盒子尺寸誤差 ≤ `max_dim_err_pct`（3%） | 門檻（有實測值時）/ 只警告（`object_dims_mm: null` 時跳過） | 長、寬、高各自比較，最大的誤差要 ≤ 3% |
| 上游各步都通過門檻 | 只警告 | 列出未通過但被採用的步驟（box_001：S10 PSNR） |

## 輸出（`output/11_eval/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `metrics.json` | json | 各步 run 名稱、通過與否、主要指標、耗時；盒子尺寸與誤差；目標達成表 |
| `summary.md` | md | 給人看的總表（可直接貼進報告 / README） |
| `measure_check.jpg` | jpg | 俯視（物體格子 + 綠色外接矩形）/ 側視（桌面線、頂面線） |
| `components.csv` | csv | 前幾大物體：高斯數、俯視中心、外接矩形、高度 |
| `stats.json` 等 | — | 框架共用 |

## 通過條件
找到物體；有實測尺寸時誤差 ≤ 3%。目前 box_001 沒有實測尺寸，尺寸項目會顯示 `[??]` 警告，結束碼仍為 0。

## 程式來源
| 類別 | 內容 |
|------|------|
| 外部套件 | OpenCV：`cv2.morphologyEx`（閉運算）、`cv2.connectedComponentsWithStats`（連通區域）、`cv2.minAreaRect` / `cv2.boxPoints`（最小外接矩形）、繪圖函式；NumPy |
| 本專題既有模組 | `common/core/gs_ply.py`（read_ply）、`common/core/measure.py`（第 2 版自本檔移出的量測程式）、`common/core/step.py`、`common/core/io_utils.py` |
| 本檔自行撰寫 | run 追溯與指標彙整、目標達成表、物體分割（高度 + 俯視格點 + 連通區域）、百分位尺寸量測、誤差比較、summary.md、檢查圖 |
| `dense.py`：GitHub 倉庫（以子行程呼叫） | COLMAP 4.2.1（github.com/colmap/colmap，BSD）：`image_undistorter`、`patch_match_stereo`、`stereo_fusion`、`poisson_mesher`、`delaunay_mesher` |
| `dense.py`：方法 | PatchMatch 多視角立體：Schönberger et al., "Pixelwise View Selection for Unstructured Multi-View Stereo," ECCV 2016；Poisson 表面重建：Kazhdan & Hoppe, "Screened Poisson Surface Reconstruction," ACM TOG 2013；Delaunay 網格：Delaunay 四面體化 + 圖割的表面抽取（Labatut et al., "Robust and Efficient Surface Reconstruction From Range Data," CGF 2009；COLMAP 實作實際引用的論文**尚未確認**，寫報告前以 COLMAP 原始碼 `src/colmap/mvs/meshing.h` 的註解為準） |
| `dense.py`：外部套件 | PyTorch（GPU 最近鄰、點投影）、NumPy、OpenCV（檢查圖） |
| `dense.py`：本檔自行撰寫 | COLMAP 參數名稱自動比對、流程與 GPU 進度顯示、裁切、平面檢查、3DGS ↔ 稠密點距離、檢查圖；`pointcloud.py` 全部（Morton 碼位元交錯為 F. Giesen 2009 的常見寫法，同 S12） |

## GPU
S11 沒有適合 GPU 的工作：量測是對約 7 萬顆高斯做 NumPy / OpenCV 運算（不到 1 秒），彙整只是讀 json。所有 GPU 工作（訓練、渲染、kNN）都在 S10 / S12，S11 不重算。

## 執行後請回報
1. 終端機全部輸出與結束碼（`echo $?`）。
2. log 中前 5 大物體的列表，以及量到的盒子長、寬、高（mm）。`measure_check.jpg` 我會自己讀檔確認選到的是盒子。
3. 如果之後量到盒子實際尺寸，填入 `config/scenes/box_001.yaml` 的 `measured.object_dims_mm`（例：`[210, 140, 100]`，順序不限），再執行一次。

## P1 維護（2026-12-12，REFACTOR_PLAN.md）
- `evaluate.py`：
  - 目標達成表的備註原本寫死「使用者接受（小規模測試）」，改由該步 run 的 `checks.json` 與 `latest.txt` 判斷（例：「S10 未達門檻，latest 由使用者採用」）。
  - 桌面高度（`table_y_m`）在 log、`summary.md`、`measure_check.jpg` 改顯示到 0.1 mm（−0.0024 原本顯示成 −2 mm）。
  - 用語「盒子」改為「物體」（檢查名稱「物體尺寸」；`metrics.json` 的欄位名稱不變）。
- `dense.py`：
  - **修正**：測試視角的 `test_every` 原本讀 `pipeline.yaml`，改以 S10 latest run 實際用的值為準（該 run 的 S9 必須是同一個，否則才退回 `pipeline.yaml`，並在 log 註明來源）。
  - 測試視角改用 `common/core/views.py`；`nn_dist_gpu` 改從 `common/core/knn.py` 匯入。用語同上。
- 驗證：S11 重跑應與 run_20261212_102202 相同（213.2 × 141.4 × 105.2 mm）；`dense.py --reuse-dense run_20261212_074348` 的數值應與 run_20261212_074348 相同。

## 測試紀錄
### 第 1 次：run_20261203_110205（box_001，輸入 S12 run_20261203_105257）
| 項目 | 結果 |
|------|------|
| 結束碼 | 0（`latest.txt` 已更新），不到 1 秒 |
| 追溯 | S12 105257 → S10 090816 → S9 085708 → S8 084228 → S7 042856 → S6 042337，全部找到；**S10 標為「未達門檻，使用者採用」**（警告） |
| 量測用的高斯 | 不透明度 ≥ 0.5、高於桌面 1 cm：110,976 顆 |
| 物體列表 | #1 盒子 70,332 顆，中心 (x +0.307, z +0.010) m；#2 文件夾 39,038 顆，224 × 149 × 高 21 mm（被裁切框切到，見 S12）；#3–#5 是幾百顆的雜物 / 雜點，其中 #4 高 341 mm 只有 399 顆，是漂浮雜點 |
| **盒子尺寸（量測）** | **長 212.5、寬 140.9、高 103.2 mm**；俯視方向 90.0°（長邊沿 z 軸）；頂面 y = 103.2 mm |
| 盒子尺寸門檻 | `[??]` 沒有實測值，跳過 |
| 目標達成 | 註冊率 100%、重投影 0.804 px、方格邊長 0.001%、相機間距尺度誤差 0.88%、SSIM 0.890、LPIPS 0.194、網頁模型預估 40.7 MB → 達成；**PSNR 22.63 dB 未達（使用者接受）**；尺寸誤差未量測 |
| 流程耗時 | S6–S12 合計 19.0 分鐘（S10 訓練 995 s 佔大部分） |

`measure_check.jpg` 觀察：
- 俯視圖的綠框緊貼盒子外緣，選到的確實是盒子。
- 側視圖中，盒子四邊垂直，底部在桌面線（y = 0），頂面線貼齊頂面；桌面線下方只有少量灰色的桌面高斯。

## 第 2 版：稠密重建（`dense.py`，HQ_PLAN.md E 階段）
**目的**：3DGS 適合看，幾何不一定準（S11 的 3DGS 桌面在 −3.7 mm、S12 發現多層半透明）。以 COLMAP 的多視角立體（MVS）產生**獨立的幾何參考**：
1. 第二個盒子尺寸量測來源（和 3DGS 的量測互相驗證）；
2. 獨立驗證 S9 對齊（板子範圍的稠密點應在 y = 0）；
3. 網格（古蹟紀錄、之後的碰撞網格的基礎）。
不是 S11 的門檻，也不影響 S12 / S14；框架步驟名 `dense`，輸出在 `output/11_dense/<scene>/run_*/`。

### 輸入
- S9 的 `dataset/`（去畸變 PINHOLE 影像 + 公尺、Y 朝上的二進位模型；預設 latest，可用 `--input-run` 指定）與 `sparse_aligned/`（測試視角的相機）
- （比較用，沒有也能執行）S11 latest 的 `metrics.json`（3DGS 量到的尺寸）、S12 latest 的 `cleaned.ply`
- `config/pipeline.yaml` 的 `dense`（COLMAP 參數）、`config/params.yaml` 的 `dense`（檢查）與 `evaluate`（量測參數與 S11 相同）、場景 `crop`

### 執行
```bash
tmux new -s dense
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S11/dense.py --scene box_001                                  # 約 1–1.5 小時
python S11/dense.py --scene box_001 --reuse-dense run_20261212_xxxxxx   # 沿用之前的 dense/，只重做裁切與分析（數分鐘）
```

### 流程
1. **參數檢查**：每個 COLMAP 指令先跑 `colmap <指令> -h`，確認 `pipeline.yaml` 中要用的參數名稱都存在，不符就停止並列出（CLAUDE.md：參數名稱要以 `-h` 確認）。
2. `image_undistorter`：`dataset/` → `dense/`（影像已無畸變，只建立 COLMAP 稠密重建的工作區格式）。
3. `patch_match_stereo`（**GPU**，幾何一致性）：每張影像的深度圖、法向量圖；每 10 張印一次進度。
4. `stereo_fusion`（geometric）→ `dense/fused.ply`。
5. 裁切：只留中心在場景 `crop` 內的稠密點 → `fused_crop.ply`。
6. 網格：`poisson_mesher`（輸入 `fused_crop.ply`）、`delaunay_mesher`（輸入整個工作區，需要 CGAL，失敗只警告）→ 各自以 crop 裁切（三個頂點都在框內的面）→ `mesh_<種類>_crop.ply`。
7. 盒子量測：稠密點中高於桌面 1 cm 的點，用 `common/core/measure.py`（與 `evaluate.py` 同一套）量長寬高，和 S11 latest 的 3DGS 量測比較。
8. 平面檢查：板子範圍（向內縮 1 cm）內、|y| < 2 cm 的稠密點 y 中位數與離散；盒子周圍 1–3 cm 的桌面 y 中位數（同 S11 的定義）。
9. 3DGS ↔ 稠密點距離（**GPU** 精確最近鄰）：S12 `cleaned.ply` 中 alpha ≥ 0.5 的高斯中心到最近稠密點，以及反方向；全部與盒子周邊各列中位數、90 百分位。
10. 檢查圖（**GPU** 點投影）：`dense_measure.jpg`、`dense_compare.jpg`。

### 檢查
| 檢查 | 類型 | 說明 |
|------|------|------|
| COLMAP 參數名稱存在 | 執行條件 | 不符 = 結束碼 1，列出不存在的參數 |
| patch_match_stereo、stereo_fusion 成功 | 執行條件 | 失敗 = 結束碼 1（patch match 沒有 CPU 版） |
| crop 內稠密點數 ≥ `min_points_in_crop` | 門檻 | 100,000 |
| 找到物體（最大一團 ≥ 100 點） | 門檻 | 同 `evaluate.py` |
| 網格：至少一種成功、crop 內面數 > 0 | 門檻 | |
| 盒子尺寸 vs S11（3DGS）最大差 ≤ `max_dim_diff_pct` | 只警告 | 3%；兩者都不是真值 |
| 板子平面 \|y 中位數\| ≤ `board_plane_max_offset_mm` | 只警告 | 2 mm；S9 對齊殘差 RMS 0.058 mm，MVS 雜訊約 mm 級 |
| 3DGS ↔ 稠密點距離、桌面高度 | 只列出 | 沒有真值 |

### 輸出（`output/11_dense/<scene>/run_*/`）
| 路徑 | 內容 |
|------|------|
| `dense/` | COLMAP 工作區：`images/`、`sparse/`、`stereo/`（深度圖、法向量圖，約 6 GB；`keep_depth_maps: false` 時融合後刪除）、`fused.ply`、`meshed-*.ply` |
| `fused_crop.ply` | 裁切後的稠密點雲（公尺、Y 朝上，含法向量與顏色） |
| `mesh_poisson_crop.ply`、`mesh_delaunay_crop.ply` | 裁切後的網格（可用 MeshLab / CloudCompare / Blender 開啟） |
| `dense_measure.jpg` | 稠密點的俯視 / 側視量測圖（同 `measure_check.jpg`） |
| `dense_compare.jpg` | 測試視角：實拍 \| 稠密點雲投影 \| 網格明暗圖 |
| `components.csv`、`stats.json` 等 | 量測的各團物體；框架共用 |

### GPU
| 部分 | 裝置 |
|------|------|
| patch_match_stereo | **GPU**（COLMAP CUDA；沒有 CPU 版） |
| 3DGS ↔ 稠密點最近鄰、點投影檢查圖 | **GPU**（PyTorch） |
| image_undistorter、stereo_fusion、poisson_mesher、delaunay_mesher | CPU（COLMAP 只有 CPU 版，多執行緒） |
| 裁切、量測、平面統計 | CPU（NumPy，數百萬點約數秒） |

### 第 2 版執行紀錄：run_20261212_061123（box_001，S9 run_20261203_085708，2026-12-12）
| 項目 | 結果 |
|------|------|
| 結束碼 | 0（`latest.txt` 已更新），合計 3840 s（64 分鐘） |
| 參數檢查 | 5 個 COLMAP 指令的參數名稱全部存在 |
| 耗時 | image_undistorter < 1 s、**patch_match_stereo 58.2 分鐘（GPU）**、stereo_fusion 38 s、poisson_mesher 2.5 分鐘、delaunay_mesher 37 s、3DGS ↔ 稠密點距離 117 s（GPU）、檢查圖 2 s（GPU） |
| 稠密點 | fused.ply 2,544,738 點，crop 內 1,822,147 點（≥ 100,000） |
| 網格 | Poisson 8,037,228 面 → crop 內 8,034,531 面（182.3 MB）；Delaunay 321,309 面 → crop 內 153,245 面（2.9 MB）；兩種都成功（Delaunay 可用，COLMAP 有 CGAL） |
| 工作區 | `dense/` 12.1 GB（含深度圖、法向量圖，`keep_depth_maps: true`） |
| 物體列表 | #1 盒子 201,359 點，中心 (x +0.306, z +0.011) m；#2 文件夾 149,249 點，225.7 × 150.1 × 高 22.3 mm；#3–#5 各 7–16 點的雜點（3DGS 的 #3–#5 是數百顆的漂浮物，稠密點沒有） |
| **盒子尺寸（稠密點）** | **218.6 × 145.4 × 103.3 mm**；3DGS（S11）212.7 × 141.0 × 103.2 mm，差 +5.9 / +4.4 / +0.1 mm，最大 3.11%（> 3%，只警告） |
| **板子平面（S9 對齊驗證）** | 板子範圍 340 × 250 mm 內 382,128 點：**y 中位數 +0.54 mm**（≤ 2 mm）、離散 0.21 mm、平面傾斜 0.046° → S9 的對齊在 0.5 mm 內獨立得到確認 |
| 盒子周圍桌面（只列出） | 稠密點 y 中位數 **−2.37 mm**（67,828 點）；3DGS 為 −3.7 mm（161 顆） |
| 3DGS ↔ 稠密點距離（只列出） | 3DGS → 稠密點：全部中位數 2.71 mm、90% 7.24 mm；盒子 2.13 / 6.38 mm。稠密點 → 3DGS：全部 1.88 / 6.86 mm；**盒子 1.27 / 3.17 mm** |

檢查圖觀察：
- `dense_measure.jpg`：選到的是盒子。稠密點只在**盒子的邊緣與印刷圖文**上，白色無紋理的盒面幾乎沒有點；俯視圖的盒子是「外框 + 印刷圖案」，側視圖是四條邊加上印刷文字。
- `dense_compare.jpg`：板子、木紋桌面、文件夾的稠密點完整；木紋較暗的條紋處缺點。Poisson 網格（trim 後）同樣在白色盒面上是破洞，盒子只剩邊框。網格本身有細小的顆粒狀起伏。

分析：
1. **PatchMatch MVS 需要紋理**：白色紙盒的大面積盒面沒有紋理，深度圖無法通過一致性檢查，因此稠密點與網格在那裡都是破洞。3DGS 用顏色擬合，所以盒面完整；這是兩種方法互補之處。要得到封閉、準確的網格，需要以高斯直接抽取表面（2DGS / PGSR，下一階段），或對白色物體貼紋理 / 投影圖案拍攝。
2. **板子 +0.54 mm、盒子周圍桌面 −2.37 mm**：兩者差約 2.9 mm。可能是板子有厚度（`params.yaml` 原本假設板子是紙、厚度可忽略），也可能是桌面本身不平（盒子在板子旁約 30 cm 處）。
   無論哪一種，盒子底部都比 y = 0 低約 2.4 mm，S11 與 dense.py 都以板子平面為桌面，**盒子高度少算約 2–3 mm**；實測高度約 105 mm，兩者量到 103.2–103.3 mm，方向一致（但實測只有 0.5 cm 級精度）。
   3DGS 的 −3.7 mm 大部分也是真的，另外約 1.3 mm 可能是 3DGS 桌面多層半透明造成的。
   為了分辨，`dense.py` 加了「板子外圍 1–3 cm 的桌面高度」（只列出）：用 `--reuse-dense run_20261212_061123` 重跑分析即可，不用重跑 COLMAP。
3. **長、寬差 4–6 mm**：兩者都不是真值。可能原因：3DGS 的邊緣由較大的高斯覆蓋，中心比真實邊緣往內縮；MVS 在白色盒子與深色背景的邊界有「前景膨脹」（匹配視窗跨過邊界）；另外稠密點集中在盒子邊緣，百分位裁掉的範圍和 3DGS 不同。只有實測尺寸能判斷哪一邊較準。
4. **3DGS 與稠密點在盒子上相距中位數 1–2 mm**：有稠密點的地方，3DGS 的幾何和 MVS 一致；3DGS → 稠密點的 90 百分位較大（6.4 mm），主要是盒面上 3DGS 有、稠密點沒有的區域。

使用者回覆（2026-12-12）：盒子實際尺寸約 **21 × 14 × 10.5 cm（大概）**，已填入場景檔 `measured.object_dims_mm: [210, 140, 105]`。以此比較（實測精度約 0.5 cm 級）：
| 來源 | 長 | 寬 | 高 | 最大誤差 |
|------|----|----|----|----|
| 實測（大概） | 210 | 140 | 105 | — |
| 3DGS（S11） | 212.7（+1.3%） | 141.0（+0.7%） | 103.2（−1.7%） | 1.7%（< 3%，通過） |
| 稠密點（dense.py） | 218.6（+4.1%） | 145.4（+3.9%） | 103.3（−1.6%） | 4.1% |
長、寬是 3DGS 較接近實測；稠密點的長寬偏大，較可能是 MVS 在白色盒子邊緣的前景膨脹。兩者的高度都比實測少約 1.7 mm，和上面「盒子底部比板面低約 2.4 mm」一致。

**重跑（2026-12-12）**：
- `evaluate.py` run_20261212_074335（latest）：**盒子尺寸門檻通過**，誤差 1.29% / 0.70% / 1.72%（≤ 3%）。CLAUDE.md 第 1 節的量化目標中，盒子尺寸這一項達成。
- `dense.py --reuse-dense run_20261212_061123` → run_20261212_074348（latest，121 秒）：**板子外圍 1–3 cm 的桌面 y 中位數 −2.35 mm**（160,803 點），和盒子周圍的 −2.37 mm 相同 → 桌面是平的，**板面比桌面高約 2.4–2.9 mm，板子有厚度**（`params.yaml` 的「板子是紙，厚度可忽略」不成立）。盒子放在桌面上，因此兩種量測的高度都少算約 2.4 mm：3DGS 103.2 + 2.4 ≈ 105.6 mm，和實測約 105 mm 一致。

待使用者決定（未改任何門檻與定義）：box_001 的桌面高度 `evaluate.table_y_m` 要不要從 0（板面）改成 −0.0024 m（稠密點量到的桌面）。這會改 S11 的量測定義（`dense.py` 也用同一個值）。
