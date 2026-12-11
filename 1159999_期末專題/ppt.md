# PPT 草稿：基於多視角影像與 3D 高斯潑濺之快速三維重建框架（伺服器端演算法）

> 內容整理自 [ALGORITHMS.md](ALGORITHMS.md)，數字為 box_001 的實際執行結果（2026-12-03）。
> 格式：每頁以 `---` 分隔；「圖」是建議放的圖片（路徑相對於本資料夾，`<run>` 為該步驟採用的 run）；「備註」是講者備註，不放在投影片上。
> 引用編號 [n] 對應最後幾頁的參考文獻（同 ALGORITHMS.md 的編號）。

---

## 第 1 頁　封面

# 基於多視角影像與 3D 高斯潑濺之快速三維重建框架
### 伺服器端演算法：從影像與相機參數到 3DGS 模型

- 課程：實用電腦視覺（期末專題）
- 場景：桌上的一個盒子（box_001）
- 姓名 / 學號：＿＿＿＿

---

## 第 2 頁　專題目標

- 用 **Raspberry Pi 5 + 2 台 USB 相機** 拍攝，在 **GPU 伺服器** 上重建，成果在瀏覽器中自由觀看
- 當前階段（P0）：重建桌上的一個盒子，並把方法整理成**可重複使用的框架**
  - 換場景只要新增一個設定檔，程式不用改
  - 每一步都有輸出與品質門檻，未通過就停止
- 驗收門檻
  - SfM 註冊率 ≥ 95%、平均重投影誤差 < 1 px
  - ChArUco 尺度誤差 < 1%
  - 測試視角 PSNR ≥ 28 dB
  - 盒子長寬高誤差 < 3%

備註：這份簡報只講伺服器端（S6–S12）的演算法，拍攝與標定（S1–S5）只交代它們產生了什麼輸入。

---

## 第 3 頁　系統架構

```
拍攝端（Pi 5，手持、電池供電）           運算端（Ubuntu + RTX PRO 5000 48 GB）
 cam0 ─┐                                S6 匯入 → S7 前處理 → S8 SfM（COLMAP）
 cam1 ─┴─ 同步拍攝 → SSD ── rsync ──▶   → S9 尺度對齊（ChArUco）→ S10 3DGS 訓練（gsplat）
 S3 標定 → config/rig.yaml               → S12 清理 → cleaned.ply → （S11 評估、S14 網頁）
```

- 兩台相機左右並排，間距 341 mm，同一組影像的時間差最大 2.05 ms
- 伺服器端每一步各自一支程式，透過 `latest.txt` 串接（只有通過門檻才更新）

圖：系統架構圖（可依上方文字重畫）

---

## 第 4 頁　伺服器端流程總覽

| 步驟 | 做什麼 | 核心方法 | 輸出 |
|------|-------|---------|------|
| S6 | 匯入與完整性檢查 | JPEG 結構、SHA-256、標定條件比對 | `data/raw/`、`manifest.csv` |
| S7 | 影像前處理 | Laplacian 變異數、灰階差 | `images/cam{i}/` |
| S8 | 相機位姿估計 | SIFT、RANSAC、增量式 SfM、BA | 去畸變影像 + 稀疏模型 |
| S9 | 尺度與座標對齊 | ChArUco、DLT 三角化、Umeyama | 公尺座標的訓練資料 |
| S10 | 3DGS 訓練 | 3D Gaussian Splatting（gsplat） | `point_cloud.ply` |
| S12 | 模型清理 | 裁切、SOR、GPU 精確 kNN | `cleaned.ply` |

- 總時間約 19 分鐘，其中 S10 訓練佔 87%

---

## 第 5 頁　起始輸入（Pi 端產生）

| 輸入 | 內容 | box_001 |
|------|------|---------|
| 影像 | 每組 cam0 / cam1 各一張，相機輸出的原始 MJPEG（不重新壓縮） | 60 組 / 120 張、2048×1536 |
| `group.json` | 時間戳、時間差、檔案大小、對焦讀回、電壓旗標 | 時間差最大 2.05 ms |
| 內參（`rig.yaml`） | 每台相機 fx, fy, cx, cy + 畸變係數（COLMAP `FULL_OPENCV`） | RMS 0.195 / 0.202 px |
| 外參（`rig.yaml`） | cam1 相對 cam0 的 R、t（公尺） | 基線 340.2 mm（實測 341 mm） |
| `board.yaml` | ChArUco 板：12×9 方格、30 mm、DICT_5X5_100 | 88 個內角點 |

- 內參、外參都在 S3 用 ChArUco 標定：Zhang 平面標定法 [11] + `stereoCalibrate`
- box_001 拍攝時發現 cam1 被轉動過（實際約 1°，標定值 11.5°）→ **只固定內參、不用外參約束**；外參只拿來檢查

---

## 第 6 頁　相機模型：針孔 + Brown–Conrady 畸變

相機座標 (X, Y, Z) → 正規化 → 加上畸變 → 像素：

$$
x = X/Z,\quad y = Y/Z,\quad r^2 = x^2 + y^2
$$

$$
x_d = x\,\frac{1 + k_1 r^2 + k_2 r^4 + k_3 r^6}{1 + k_4 r^2 + k_5 r^4 + k_6 r^6} + 2p_1 xy + p_2(r^2 + 2x^2)
$$

$$
y_d = y\,\frac{1 + k_1 r^2 + k_2 r^4 + k_3 r^6}{1 + k_4 r^2 + k_5 r^4 + k_6 r^6} + p_1(r^2 + 2y^2) + 2p_2 xy
$$

$$
u = f_x x_d + c_x,\qquad v = f_y y_d + c_y
$$

- k：徑向畸變；p：切向畸變（鏡頭與感光元件不平行）
- S3 只估 5 個係數（k4–k6 = 0）；k2 ≈ −1.0、k3 ≈ 1.5，彼此抵銷，屬合理值

引用：Brown 1966 [13]；Zhang 2000 [11]

---

## 第 7 頁　S6 資料匯入與完整性檢查

**目的**：確認傳到伺服器的影像完整、可用，且拍攝條件和標定時相同

| 檢查 | 怎麼算 |
|------|-------|
| JPEG 結構 | 開頭必須是 SOI `FF D8`；必須有 EOI `FF D9`，之後只允許 0 填充（UVC 4 KB 對齊） |
| 大小 | 檔案大小 = Pi 寫在 `group.json` 的位元組數 → 抓出傳輸中斷 |
| 可解碼 | OpenCV `imdecode` 完整解碼，尺寸 = 2048×1536 |
| SHA-256 | 每張算雜湊記錄下來；有 Pi 端 `SHA256SUMS` 時做端到端比對 |
| 標定條件 | 解析度、對焦值必須和 `rig.yaml` 相同，否則內參無效 |

- 匯入用**硬連結**：兩個路徑指向同一份檔案，不佔空間；原始資料只增不刪
- box_001：120 張全部完整，12 項檢查全過，< 1 秒

引用：JPEG ITU-T T.81 [28]；SHA-256 FIPS 180-4 [27]

---

## 第 8 頁　S7 模糊偵測：Laplacian 變異數

**想法**：清楚的影像有很多邊緣（高頻）；模糊會把高頻抹掉

1. 影像縮到寬 640、轉灰階
2. 用 Laplacian（二階導數）濾波：

$$
\nabla^2 I = \frac{\partial^2 I}{\partial x^2} + \frac{\partial^2 I}{\partial y^2}
\quad\approx\quad
\begin{bmatrix} 0 & 1 & 0 \\ 1 & -4 & 1 \\ 0 & 1 & 0 \end{bmatrix} * I
$$

3. 清晰度 = 濾波結果的變異數：

$$
\text{sharpness} = \frac{1}{N}\sum_p \big(\nabla^2 I(p) - \overline{\nabla^2 I}\big)^2
$$

4. 判定：< 15（絕對下限），或 < **該相機中位數 × 0.35**（相對門檻）→ 模糊

- 為什麼用相對門檻：清晰度的絕對值取決於場景紋理多寡，不同場景不能用同一個數字

引用：Pech-Pacheco et al., ICPR 2000 [15]

---

## 第 9 頁　S7 重複組與曝光檢查

- **以「組」為單位**：同一組兩台相機要一起留或一起刪
- **重複組**（不小心連按兩次）：與上一個保留組的平均灰階絕對差

$$
\Delta = \frac{1}{N}\sum_p \big| I_t(p) - I_{t-1}(p) \big| < 1.5 \;\Rightarrow\; \text{重複}
$$

- **曝光**（只標記，不剔除）
  - 過曝：灰階 ≥ 250 的像素比例 > 5%
  - 過暗：平均亮度 < 25
- box_001：保留 60/60 組；最模糊的影像也有中位數的 0.46 倍；相鄰組灰階差最小 31.8（遠大於 1.5）

---

## 第 10 頁　S8 Structure-from-Motion：流程

```
影像 ──▶ ① SIFT 特徵（GPU）──▶ ② 兩兩配對（GPU）──▶ ③ RANSAC 幾何驗證
     ──▶ ④ 增量式重建 + Bundle Adjustment（固定內參）──▶ ⑤ 去畸變 ──▶ 位姿 + 稀疏點雲
```

- 工具：COLMAP 4.2.1（conda-forge CUDA 版）
- 每台相機分開擷取特徵，同一台相機的影像共用 S3 的內參
- 輸出的座標**沒有物理意義**（尺度、方向、原點任意）→ 交給 S9 對齊

引用：Schönberger & Frahm, CVPR 2016 [3]；Snavely et al., IJCV 2008 [32]

---

## 第 11 頁　S8 ① SIFT 特徵擷取

1. **尺度空間**：用不同 σ 的高斯模糊影像，相鄰兩層相減得到高斯差分（DoG）

$$
D(x, y, \sigma) = \big(G(x, y, k\sigma) - G(x, y, \sigma)\big) * I(x, y)
$$

2. **關鍵點**：DoG 在空間與尺度上的局部極值（和周圍 26 個點比），去掉低對比與邊緣上的點
3. **主方向**：關鍵點周圍的梯度方向直方圖取峰值 → 旋轉不變
4. **描述子**：周圍區域分成 4×4 格，每格 8 個方向的梯度直方圖 → **128 維**向量

- 對尺度、旋轉不變，對光照與小幅視角變化穩健
- GPU 版（SiftGPU）：60 張 2048×1536 約 1.6 秒，每張約 1 萬個特徵

引用：Lowe, IJCV 2004 [4]；Wu, SiftGPU 2007 [5]

---

## 第 12 頁　S8 ② 特徵配對

- **Exhaustive**：120 張全部兩兩配對（7,140 對），不會漏掉繞一圈回到起點的迴路
- 描述子比對：
  - **最近鄰**：128 維描述子的歐氏距離
  - **Lowe 比值檢定**：最近距離 / 次近距離 < 門檻才接受，排除「長得都很像」的重複紋理

$$
\frac{\| \mathbf{d} - \mathbf{d}_{1st} \|}{\| \mathbf{d} - \mathbf{d}_{2nd} \|} < \tau
$$

  - **交叉檢查**：A 的最近鄰是 B，B 的最近鄰也必須是 A
- GPU 配對 120 張約 19 秒

引用：Lowe 2004 [4]

---

## 第 13 頁　S8 ③ 幾何驗證：RANSAC + 本質矩陣

- 配對結果仍有錯誤匹配 → 用兩視幾何篩選
- **本質矩陣**（已知內參時）：同一個 3D 點在兩張影像的正規化座標滿足

$$
\mathbf{x}_1^{\top} E\, \mathbf{x}_0 = 0,\qquad E = [\mathbf{t}]_{\times} R
$$

- **五點法**：最少 5 對點就能解出 E
- **RANSAC**：重複「隨機抽最少樣本 → 解模型 → 數內點」，取內點最多的模型；需要的次數

$$
N = \frac{\log(1 - p)}{\log\big(1 - w^{s}\big)}
$$

  p：成功機率、w：內點比例、s：最少樣本數（五點法 s = 5）
- COLMAP 同時估計基本矩陣、本質矩陣、單應矩陣，判斷兩視關係（一般 / 平面 / 純旋轉）

引用：Fischler & Bolles 1981 [6]；Nistér 2004 [7]；Hartley & Zisserman [8]

---

## 第 14 頁　S8 ④ 增量式 SfM

1. **初始對**：選匹配多、基線夠大的兩張影像 → 分解 E 得相對位姿 → 三角化第一批點
2. **註冊下一張**：挑看到最多已重建點的影像，用 2D–3D 對應以 **PnP + RANSAC** 求位姿
3. **三角化**：新影像與既有影像的匹配 → 新的 3D 點；過濾重投影誤差大、三角化角度小的點
4. **Bundle Adjustment**：定期同時優化所有位姿與點
5. 重複 2–4 直到所有影像都嘗試過

- 每加一張影像都用 BA 修正，誤差不會一路累積
- 有多個模型時取最大的；門檻要求只有 1 個模型（斷成多段代表拍攝不連續）

引用：Schönberger & Frahm 2016 [3]

---

## 第 15 頁　S8 ④ Bundle Adjustment

最小化所有觀測的重投影誤差：

$$
\min_{\{R_i,\mathbf{t}_i\},\{\mathbf{X}_j\}} \sum_{(i,j)} \rho\Big( \big\| \pi(K_i,\; R_i \mathbf{X}_j + \mathbf{t}_i) - \mathbf{x}_{ij} \big\|^2 \Big)
$$

- π：第 6 頁的投影模型（含畸變）；ρ：穩健損失，降低錯誤匹配的影響
- 求解：Ceres Solver，Levenberg–Marquardt（非線性最小平方）
- **本專題的設定**
  - 固定 S3 內參：`ba_refine_focal_length / principal_point / extra_params = 0` → 只優化位姿與點，減少自由度
  - `max_extra_param = 1e9`：COLMAP 預設把 |畸變係數| > 1 的相機當成失敗；我們的 k2、k3 是合理值，所以關掉
  - BA 的 GPU 參數有開，但 conda-forge 的 Ceres 沒有 cuDSS → 實際用 CPU

引用：Triggs et al. 2000 [9]；Ceres Solver [10]

---

## 第 16 頁　S8 ⑤ 去畸變 + 外參一致性檢查

**去畸變**（COLMAP `image_undistorter`）
- 為每台相機算一個新的理想針孔內參（只有 fx, fy, cx, cy）
- 每個新像素反算原影像中的位置（套用畸變模型）並內插取值
- 原因：3DGS 光柵化假設理想針孔投影

**外參一致性檢查**（自行撰寫）
- 每組 cam0 / cam1 的匹配 → `findEssentialMat` + `recoverPose` → 這一組的相對旋轉
- 60 組取中位數，與 rig.yaml 比較：中位數 1.36° vs 標定 11.53° → 相機被轉動過
- 這就是 box_001 不用外參約束的根據

引用：Hartley & Zisserman [8]；Nistér 2004 [7]

---

## 第 17 頁　S8 結果

| 項目 | 結果 | 門檻 |
|------|------|------|
| 註冊影像 | 120 / 120 | ≥ 95% |
| 平均重投影誤差 | 0.804 px | < 1 px |
| 3D 點 | 32,582 | — |
| 平均軌跡長度 | 10.06（每點平均被 10 張影像看到） | — |
| 模型數 | 1 | 1 |
| 耗時 | 88 秒（特徵 3、配對 19、重建 64） | — |

圖：`output/08_sfm/box_001/<run>/camera_path.jpg`（相機軌跡俯視圖，繞盒子約 3/4 圈）

---

## 第 18 頁　S9 尺度與座標對齊：為什麼需要

- SfM 的結果只差一個**相似轉換**（尺度 s、旋轉 R、平移 t）就是真實世界
- 對齊後的座標：**公尺、Y 軸朝上（垂直桌面）、原點在 ChArUco 板中心**
- 在訓練**之前**對齊，之後每一步都能直接用公尺：
  - S12 裁切範圍：x、z ∈ [−0.40, 0.40] m
  - S11 量盒子的長寬高
  - 網頁的初始視角
- 方法：桌上平放已知尺寸的 ChArUco 板
  1. 偵測角點 → 2. 三角化成 3D → 3. 和板子的真實座標求相似轉換

---

## 第 19 頁　S9 ① ChArUco 角點偵測

- **ChArUco = 棋盤格 + ArUco 標記**
  - ArUco：黑白二值編碼方塊，每個有唯一 id，可以容錯解碼
  - 棋盤格角點：位置精度高（次像素）
- 偵測流程（OpenCV `CharucoDetector`）
  1. 偵測 ArUco 標記並解碼 id
  2. 由標記位置推算出棋盤格內角點
  3. 次像素精修
- 每個角點有唯一 id → 不同影像中的同一角點**直接對應**，不需要特徵配對；板子被局部遮住也能用
- 在 S8 去畸變後的影像上偵測；OpenCV 和 COLMAP 的像素中心差 0.5，先換算

引用：Garrido-Jurado et al., Pattern Recognition 2014 [12]

圖：`output/09_align/box_001/<run>/detect_sample.jpg`

---

## 第 20 頁　S9 ② 多視角 DLT 三角化

- 相機矩陣 $P_i = K_i [R_i \mid \mathbf{t}_i]$（來自 S8），角點在第 i 張影像的觀測 $(u_i, v_i)$
- 由 $\mathbf{x}_i \times P_i \mathbf{X} = \mathbf{0}$，每個觀測得到兩條線性方程式：

$$
\begin{bmatrix} u_i\,\mathbf{p}_i^{3\top} - \mathbf{p}_i^{1\top} \\ v_i\,\mathbf{p}_i^{3\top} - \mathbf{p}_i^{2\top} \end{bmatrix} \mathbf{X} = \mathbf{0}
\qquad(\mathbf{p}_i^{k\top}：P_i \text{ 的第 } k \text{ 列})
$$

- 所有觀測疊成 $A\mathbf{X} = \mathbf{0}$ → **SVD**，取最小奇異值對應的右奇異向量
- 穩健化：重投影誤差 > 2 px 的觀測**每次刪最大的一個**後重算；剩下 ≥ 3 張才採用
- box_001：7,976 個觀測 → 88 / 88 個角點都成功三角化

引用：Hartley & Zisserman, Multiple View Geometry [8]

---

## 第 21 頁　S9 ③ Umeyama 相似轉換

求 s、R、t，讓三角化角點 $\mathbf{x}_k$ 對到板子座標 $\mathbf{y}_k$：

$$
\min_{s,R,\mathbf{t}} \sum_k \big\| \mathbf{y}_k - (sR\,\mathbf{x}_k + \mathbf{t}) \big\|^2
$$

**封閉解**（不用迭代）：

1. 兩組點各自減去中心 $\bar{\mathbf{x}}, \bar{\mathbf{y}}$
2. 共變異矩陣做 SVD：$\Sigma_{xy} = \frac{1}{n}\sum_k (\mathbf{y}_k - \bar{\mathbf{y}})(\mathbf{x}_k - \bar{\mathbf{x}})^{\top} = U D V^{\top}$
3. 結果：

$$
R = U S V^{\top},\qquad s = \frac{\operatorname{tr}(D S)}{\sigma_x^2},\qquad \mathbf{t} = \bar{\mathbf{y}} - sR\,\bar{\mathbf{x}}
$$

- $S = \operatorname{diag}(1, 1, \pm 1)$：確保 det R = +1，不會得到鏡像
- box_001：s = 0.154189（SfM 單位 → 公尺）

引用：Umeyama, TPAMI 1991 [14]

---

## 第 22 頁　S9 ④ 座標慣例與套用

- 目標座標 = 板子座標（mm → m，原點移到板子中心）× 轉換矩陣

$$
\texttt{BOARD\_TO\_YUP} = \begin{bmatrix} 1 & 0 & 0 \\ 0 & 0 & -1 \\ 0 & 1 & 0 \end{bmatrix}
$$

  板子 x → 世界 x、板子 y → 世界 z、板子背面 → 世界 −y ⇒ 桌面 = y 0，Y 朝上
- 套用到整個模型
  - 3D 點：$\mathbf{X}' = sR\mathbf{X} + \mathbf{t}$
  - 相機（world-to-camera）：$R_c' = R_c R^{\top}$，$\mathbf{t}_c' = s\,\mathbf{t}_c - R_c' \mathbf{t}$；內參不變
- 輸出 COLMAP **二進位**模型給 gsplat（gsplat 用的 pycolmap 在 Python 3 讀不了文字格式）

---

## 第 23 頁　S9 結果與獨立尺度驗證

| 檢查 | 結果 | 門檻 |
|------|------|------|
| 三角化角點 | 88 / 88 | ≥ 8 |
| 方格邊長（形狀一致性） | 30.000 mm（0.00%） | < 1% |
| 角點對齊殘差 RMS | 0.058 mm（最大 0.113 mm） | < 1.5 mm |
| 相機高度中位數 | 0.60 m | > 0 |
| **相機間距（獨立尺度檢查）** | 模型 344.0 mm vs 實測 341 mm，**誤差 0.88%** | ≤ 2% |

- 方格邊長的尺度本來就來自同一塊板子，接近 0 是預期的
- 真正的獨立驗證是**相機間距**：完全沒用到板子的資訊，仍與游標卡尺實測相差 < 1%

圖：`output/09_align/box_001/<run>/align_check.jpg`（俯視 + 側視）

---

## 第 24 頁　S10 3D Gaussian Splatting：場景表示

- 場景 = 數百萬顆 3D 高斯，每顆有：

| 參數 | 意義 | 儲存方式 |
|------|------|---------|
| 中心 μ | 位置（公尺） | 原值 |
| 尺度 s | 三軸標準差 | log(s)，保證為正 |
| 旋轉 q | 單位四元數 | w x y z |
| 不透明度 o | 0–1 | logit(o)，用時取 sigmoid |
| 顏色 | 球諧函數係數（0–3 階，16 × RGB） | 隨觀看方向變化 |

- 共變異矩陣：

$$
\Sigma = R S S^{\top} R^{\top},\qquad S = \operatorname{diag}(\mathbf{s})
$$

  直接優化 Σ 可能不再半正定；拆成 R、S 分開優化就不會有這個問題

引用：Kerbl et al., ACM TOG 2023 [1]

---

## 第 25 頁　S10 投影：3D 高斯 → 2D 高斯

- 透視投影不是線性的 → 在高斯中心做一階近似（EWA splatting）

$$
\Sigma' = J\, W\, \Sigma\, W^{\top} J^{\top}
$$

  W：世界 → 相機的旋轉；J：透視投影在中心點的 Jacobian

$$
J = \begin{bmatrix} f_x / z & 0 & -f_x x / z^2 \\ 0 & f_y / z & -f_y y / z^2 \end{bmatrix}
$$

- 結果是畫面上的 2D 橢圓高斯（取 Σ' 的 2×2 部分）
- 3D 高斯投影後仍是高斯 → 可以用解析式計算每個像素的貢獻

引用：Zwicker et al., EWA Volume Splatting 2001 [16]；Kerbl et al. 2023 [1]

---

## 第 26 頁　S10 光柵化：分塊排序 + α 合成

1. 畫面切成 **16×16 像素的 tile**
2. 每顆高斯依 2D 範圍（約 3σ）分配到它覆蓋的 tile
3. 依「tile id + 深度」做 GPU radix sort
4. 每個像素**由前往後**累積顏色：

$$
C = \sum_{i=1}^{N} \mathbf{c}_i\, \alpha_i \prod_{j=1}^{i-1} (1 - \alpha_j)
$$

$$
\alpha_i = o_i \exp\!\Big( -\tfrac{1}{2} (\mathbf{p} - \boldsymbol{\mu}_i')^{\top} \Sigma_i'^{-1} (\mathbf{p} - \boldsymbol{\mu}_i') \Big)
$$

- 累積透明度接近 0 時提早停止
- 整個流程**可微分**：影像誤差的梯度可以傳回每顆高斯的所有參數
- 實作：gsplat（CUDA），記憶體約原始實作的 1/4

引用：Kerbl et al. 2023 [1]；Ye et al., gsplat, JMLR 2025 [2]

---

## 第 27 頁　S10 顏色：球諧函數（SH）

- 同一個點從不同方向看顏色不同（反光、亮度變化）
- 顏色表示為觀看方向 **d** 的函數：

$$
\mathbf{c}(\mathbf{d}) = \sum_{l=0}^{3} \sum_{m=-l}^{l} \mathbf{k}_{l}^{m}\, Y_{l}^{m}(\mathbf{d})
$$

  $Y_l^m$：球諧基底；$\mathbf{k}_l^m$：要學的係數（RGB 各 16 個）
- 0 階是與方向無關的基本顏色：$\mathbf{c} = 0.5 + 0.28209\, \mathbf{k}_0^0$
- 訓練時**逐步提高階數**：每 1,000 步加 1 階，最多 3 階 → 先學基本顏色，再學方向相關效果

引用：Fridovich-Keil et al., Plenoxels, CVPR 2022 [17]；Kerbl et al. 2023 [1]

---

## 第 28 頁　S10 初始化與訓練資料

- **初始化**（`init_type: sfm`）：用 S9 的 32,582 個稀疏點
  - 中心 = 點的位置；顏色 = 點的 RGB（轉成 0 階 SH）
  - 尺度 = 到最近 3 個鄰居的平均距離（三軸相同）
  - 不透明度 0.1；旋轉隨機
- **訓練 / 測試切分**：依檔名排序，每 8 張取 1 張當測試（120 → 訓練 105、測試 15），測試影像不參與訓練
- **座標不正規化**（`--no-normalize-world-space`）
  - gsplat 預設會把場景重新平移、縮放、旋轉
  - 關掉後高斯保持在公尺座標，S12 的裁切與 S11 的量測才正確
  - 學習率與增密門檻改乘 `scene_scale`（相機分布範圍，box_001 為 1.123 m）

---

## 第 29 頁　S10 損失函數與優化

**損失**（λ = 0.2）：

$$
\mathcal{L} = (1 - \lambda)\, \big\| \hat{I} - I \big\|_1 + \lambda \big( 1 - \text{SSIM}(\hat{I}, I) \big)
$$

- L1：逐像素顏色誤差；D-SSIM：結構相似度，保留邊緣與紋理

**優化**：Adam，每步 1 張影像，共 30,000 步

| 參數 | 學習率 |
|------|-------|
| 位置 | 1.6e-4 × scene_scale（指數衰減到 1%） |
| 尺度 | 5e-3 |
| 旋轉 | 1e-3 |
| 不透明度 | 5e-2 |
| SH 0 階 / 高階 | 2.5e-3 / 1.25e-4 |

引用：Kerbl et al. 2023 [1]；Kingma & Ba, Adam, ICLR 2015 [18]

---

## 第 30 頁　S10 自適應密度控制

第 500–15,000 步之間，每 100 步檢查一次：

| 操作 | 條件 | 目的 |
|------|------|------|
| 複製（clone） | 2D 位置梯度 > 0.0002 且尺度 ≤ 0.01 × scene_scale | 重建不足處：小高斯複製一份，補細節 |
| 分裂（split） | 梯度大且尺度 > 0.01 × scene_scale | 過度覆蓋處：大高斯拆成兩顆小的 |
| 剪枝（prune） | 不透明度 < 0.005；或太大（> 0.1 × scene_scale） | 刪掉看不見或過大的高斯 |
| 不透明度重設 | 每 3,000 步把不透明度壓低 | 讓多餘的高斯有機會被剪掉，抑制漂浮物 |

- 「位置梯度大」= 這顆高斯一直被拉來拉去 → 這裡的高斯不夠
- box_001：32,582 → **2,984,946** 顆

引用：Kerbl et al. 2023 [1]；gsplat `DefaultStrategy` [2]

---

## 第 31 頁　S10 評估指標

**PSNR**（像素值 0–1）：

$$
\text{PSNR} = 10 \log_{10} \frac{1}{\text{MSE}},\qquad \text{MSE} = \frac{1}{N}\sum_p \big( \hat{I}(p) - I(p) \big)^2
$$

**SSIM**（局部亮度 × 對比 × 結構）：

$$
\text{SSIM}(x, y) = \frac{(2\mu_x \mu_y + C_1)(2\sigma_{xy} + C_2)}{(\mu_x^2 + \mu_y^2 + C_1)(\sigma_x^2 + \sigma_y^2 + C_2)}
$$

**LPIPS**（深度特徵的感知距離，AlexNet）：

$$
d(x, y) = \sum_l \frac{1}{H_l W_l} \sum_{h,w} \big\| \mathbf{w}_l \odot (\hat{\mathbf{f}}^l_{hw}(x) - \hat{\mathbf{f}}^l_{hw}(y)) \big\|_2^2
$$

- PSNR、SSIM 越高越好；LPIPS 越低越好

引用：Wang et al., TIP 2004 [19]；Zhang et al., CVPR 2018 [20]；Krizhevsky et al. 2012 [21]

---

## 第 32 頁　S10 結果

| 項目 | 結果 | 門檻 |
|------|------|------|
| 訓練時間 | 15.8 分鐘 | ≤ 20 分鐘 |
| GPU 記憶體峰值 | 4.6 GB | — |
| 高斯數 / PLY | 2,984,946 顆 / 704 MB | — |
| 座標未正規化 | ✓ | 必須 |
| PSNR | **22.63 dB** | ≥ 28 dB（未達） |
| SSIM | 0.890 | ≥ 0.85 |
| LPIPS | 0.194 | ≤ 0.25 |

- PSNR 未達的原因：周邊背景（地板、椅子）只被少數影像看到 → 漂浮物；拍攝時電線被移動
- 盒子與板子本身渲染良好；PSNR 以整張計算，背景佔大部分面積
- 使用者決定小規模測試接受，門檻不變

圖：`output/10_train/box_001/<run>/val_compare.jpg`（實拍 | 渲染）

---

## 第 33 頁　S12 模型清理：流程

S10 的模型含整個房間，只有 49% 在盒子周圍 → 依序過濾：

| 順序 | 過濾 | 規則 | 剩下 |
|------|------|------|------|
| 0 | 輸入 | — | 2,984,946 |
| 1 | 裁切 | 中心在 x、z ∈ [−0.40, 0.40]、y ∈ [−0.03, 0.40] m 內 | 1,491,081 |
| 2 | 不透明度 | sigmoid(opacity) < 0.005 → 刪 | — |
| 3 | 尺度 | 最大軸長 > 0.05 m → 刪（霧狀雜點） | — |
| 4 | 統計式離群點 | SOR + 尺寸保護 | **1,273,256** |

- 因為 S9 已對齊到公尺，裁切範圍可以直接用公尺寫在場景設定檔

---

## 第 34 頁　S12 統計式離群點濾除（SOR）

1. 每顆高斯中心 $\mathbf{p}_i$，找最近的 k = 20 個鄰居，算平均距離

$$
d_i = \frac{1}{k} \sum_{j \in \mathcal{N}_k(i)} \| \mathbf{p}_i - \mathbf{p}_j \|
$$

2. 全體的平均 $\mu_d$ 與標準差 $\sigma_d$
3. $d_i > \mu_d + 2\sigma_d$ → 離群候選（box_001 門檻約 4.3 mm）

- 想法：表面上的點彼此很近；漂浮雜點離其他點很遠

引用：Rusu et al., RAS 2008 [22]（PCL StatisticalOutlierRemoval）

---

## 第 35 頁　S12 SOR 尺寸保護（本專題新增）

- **問題**：SOR 是點雲方法，只看中心
  - 白色盒面、桌面沒有紋理 → 3DGS 用少數**又大又扁**的高斯覆蓋，中心彼此距離遠
  - 被誤判為離群點刪掉 → 盒面出現黑斑，物體區域 PSNR 掉 2.41 dB
- **規則**：候選中，鄰居平均距離 ≤ 3 × 自身最大軸長的**不刪**

$$
\text{保留} \iff d_i \le 3 \max(\mathbf{s}_i)
$$

  3σ 是高斯渲染時的可見範圍：自身就碰得到鄰居 → 是表面的一部分
- **結果**

| | 數量 | 最大軸長中位數 | 不透明度中位數 |
|---|---|---|---|
| 被保護 | 22,625 | 7.84 mm | 0.50 |
| 被刪除 | 3,837 | 1.46 mm | 0.07 |

  刪掉的確實是又小又淡的雜點；盒面黑斑消失

---

## 第 36 頁　S12 GPU 精確 kNN：Morton 排序

- 125 萬點 × 20 個最近鄰：第 1 版 GPU 暴力法（每批和全部點比）花 **38 分鐘**
- 改寫後 **約 40 秒**，結果仍精確

**Morton（Z-order）碼**：每軸量化成 10 bit，位元交錯成 30 bit

```
x = x9 x8 … x0,  y = y9 … y0,  z = z9 … z0
morton = x9 y9 z9  x8 y8 z8  …  x0 y0 z0
```

- 依 Morton 碼排序後，**空間上相近的點在陣列中也相近**
- 每批取排序後連續 1,024 個查詢點 → 這批點在空間中集中在一小塊

引用：Morton, IBM 1966 [23]

---

## 第 37 頁　S12 GPU 精確 kNN：為什麼精確

1. 每批查詢點算外框（AABB），**向外擴 r = 1 cm**
2. 候選集 = 擴大後外框內的所有點
3. `torch.cdist` 算查詢點到候選的距離，`torch.topk` 取最近 21 個（含自己）
4. **正確性**：若第 k 個鄰居距離 ≤ r，則半徑 r 內的所有點都在候選集中 → 結果必定精確
5. 不滿足的點改用 4r、16r 重算，最後才和全部點比

| 範圍 | 確定的點數 |
|------|-----------|
| 1 cm | 1,242,594 |
| 4 cm | 5,884 |
| 16 cm | 359 |
| 全部點 | 13 |

- 距離用精確模式（不用 ‖a‖² + ‖b‖² − 2a·b 展開）：float32 公尺座標下，展開式對 mm 級距離有相消誤差
- 驗證：隨機 2,000 點與暴力法比對，最大差 0.000 µm

引用：PyTorch [24]

---

## 第 38 頁　S12 怎麼確認沒有刪到物體：渲染比較

- 用 gsplat 從 15 張測試視角渲染清理前、後的模型
- **渲染一致性**：清理前的整張 PSNR = S10 的結果（22.63 = 22.63 dB）→ 相機與渲染設定正確
- 比較哪一塊區域？

| 區域 | 定義 | 問題 |
|------|------|------|
| 整張 | 全部像素 | 背景被裁掉，必然大降，沒有意義 |
| 物體區域 | 清理後 alpha > 0.5 | 半透明像素的顏色有一部分來自被裁掉的背景，裁切後必然變暗 |
| **不透明區域（採用）** | 清理後 alpha > 0.99 | 只看物體實心的部分 |

- 檢查：不透明區域 PSNR 下降 ≤ 0.3 dB
- 逐步診斷：每一步過濾後都渲染一次，找出是哪一步造成下降（就是這樣找到 SOR 的問題）

引用：gsplat `rasterization` [2]

---

## 第 39 頁　S12 結果

| 項目 | 結果 |
|------|------|
| 高斯數 | 2,984,946 → **1,273,256**（42.7%） |
| `cleaned.ply` | 300.5 MB |
| 範圍（1–99 百分位） | x −0.238–0.382、y −0.013–0.101、z −0.391–0.241 m |
| 不透明區域 PSNR | 24.13 → **25.03 dB（+0.90）** |
| 耗時 | 55 秒（kNN 40 秒，GPU） |

- 清理後反而變好：物體前方的漂浮物被刪掉了

圖：`output/12_cleanup/box_001/<run>/render_compare.jpg`（實拍 | 清理前 | 清理後）、`cleanup_check.jpg`

---

## 第 40 頁　S12 除錯過程（演算法如何改進）

| 次數 | 改動 | 物體區域 PSNR 變化 | 發現 |
|------|------|-------------------|------|
| 1 | 原始 SOR | −2.27 dB | 盒面黑斑；kNN 花 38 分鐘 |
| 2 | GPU kNN 改寫 + 逐步診斷 | −2.27 dB | 下降全部來自 SOR（−2.41 dB）；總時間 49 秒 |
| 3 | SOR 尺寸保護 | −3.54 dB | SOR 只剩 −0.06 dB；剩下的下降來自裁切 |
| 4 | 裁切底面 −0.01 → −0.03 m | −4.54 dB | 保留越多，物體區域越大、下降越多 |
| 5 | 改用不透明區域檢查 | 不透明區域 +0.90 dB | 通過 |

- 結論：3DGS 的平面常是多層半透明高斯，「物體區域」量到的是背景被裁掉，不是物體受損

---

## 第 41 頁　輸出格式：3DGS PLY

每顆高斯 **59 個 float32 = 236 bytes**（同 Inria 原始實作與 gsplat）：

| 欄位 | 數量 | 內容 |
|------|------|------|
| x y z | 3 | 位置（公尺） |
| f_dc_0–2 | 3 | 0 階 SH |
| f_rest_0–44 | 45 | 1–3 階 SH（15 × RGB） |
| opacity | 1 | logit(o) |
| scale_0–2 | 3 | log(σ) |
| rot_0–3 | 4 | 四元數 w x y z |

- 驗算：2,984,946 × 236 B = 704 MB（S10）；1,273,256 × 236 B = 300.5 MB（S12）
- 座標：公尺、Y 朝上、原點 = 板子中心

---

## 第 42 頁　座標系的變化

| 階段 | 座標系 | 單位 |
|------|--------|------|
| S3 標定 | 相機座標（x 右、y 下、z 前），cam0 為 rig 原點 | 像素 / 公尺 |
| S8 輸出 | SfM 任意座標（尺度、方向、原點由初始對決定） | 無意義 |
| S9 之後 | 世界座標：桌面 = y 0、Y 朝上、原點 = 板子中心 | **公尺** |

- COLMAP 的位姿是 world-to-camera：$\mathbf{X}_{cam} = R\mathbf{X}_{world} + \mathbf{t}$，相機中心 $= -R^{\top}\mathbf{t}$
- gsplat 設定不正規化 → S10、S12 一直保持 S9 的座標

---

## 第 43 頁　總結：各步耗時與結果

| 步驟 | 耗時 | 關鍵結果 |
|------|------|---------|
| S6 匯入 | < 1 秒 | 120 張全部完整 |
| S7 前處理 | < 1 秒 | 保留 60 / 60 組 |
| S8 SfM | 88 秒 | 120/120 註冊、0.804 px |
| S9 對齊 | 3 秒 | RMS 0.058 mm、相機間距誤差 0.88% |
| S10 訓練 | 16.5 分鐘 | SSIM 0.890、LPIPS 0.194、PSNR 22.63 dB |
| S12 清理 | 55 秒 | 1.27M 顆、不透明區域 +0.90 dB |

- 合計約 19 分鐘，S10 佔 87%
- 之後：S11 量到盒子 212.5 × 140.9 × 103.2 mm；S14 轉成 40.7 MB 的 `.splat`，瀏覽器可直接觀看

---

## 第 44 頁　本專題的改進與貢獻

- **框架化**：每一步有門檻、獨立 run 資料夾、`latest.txt` 串接；換場景只改設定檔
- **訓練前就對齊到公尺**：ChArUco + Umeyama，並用相機間距做獨立驗證（0.88%）
- **SOR 尺寸保護**：解決點雲濾波誤刪 3DGS 平面高斯的問題
- **GPU 精確 kNN**：Morton 排序 + 外擴候選，38 分鐘 → 40 秒，結果與暴力法相同
- **不透明區域 PSNR**：正確衡量清理有沒有傷到物體

---

## 第 45 頁　限制與未來工作

- PSNR 未達 28 dB：背景拍攝角度不足、拍攝中有物體移動
  - 補拍到 80–120 組，周邊背景也多角度拍到；改用 MCMC 策略
- rig 外參失效：重新標定 S3 外參後，教室場景再開 rig 約束
- BA 只能用 CPU：換用有 cuDSS 的 Ceres / COLMAP
- 下一階段：教室 / 建築場景
  - 地面 RANSAC + 曼哈頓對齊、sequential 配對 + 迴路偵測、GLOMAP [33]
  - 大場景分塊訓練與 LOD、模型壓縮

---

## 第 46 頁　參考文獻（1 / 3）

**3DGS 與渲染**
- [1] B. Kerbl, G. Kopanas, T. Leimkühler, G. Drettakis, "3D Gaussian Splatting for Real-Time Radiance Field Rendering," *ACM TOG*, 42(4), 2023.
- [2] V. Ye et al., "gsplat: An Open-Source Library for Gaussian Splatting," *JMLR*, 26(34), 2025.
- [16] M. Zwicker, H. Pfister, J. van Baar, M. Gross, "EWA Volume Splatting," *IEEE Visualization*, 2001.
- [17] S. Fridovich-Keil et al., "Plenoxels: Radiance Fields without Neural Networks," *CVPR*, 2022.

**Structure-from-Motion 與多視角幾何**
- [3] J. L. Schönberger, J.-M. Frahm, "Structure-from-Motion Revisited," *CVPR*, 2016.
- [4] D. G. Lowe, "Distinctive Image Features from Scale-Invariant Keypoints," *IJCV*, 60(2), 2004.
- [5] C. Wu, "SiftGPU: A GPU Implementation of Scale Invariant Feature Transform (SIFT)," 2007.
- [6] M. A. Fischler, R. C. Bolles, "Random Sample Consensus," *Communications of the ACM*, 24(6), 1981.
- [7] D. Nistér, "An Efficient Solution to the Five-Point Relative Pose Problem," *IEEE TPAMI*, 26(6), 2004.
- [8] R. Hartley, A. Zisserman, *Multiple View Geometry in Computer Vision*, 2nd ed., Cambridge University Press, 2004.
- [9] B. Triggs et al., "Bundle Adjustment — A Modern Synthesis," *Vision Algorithms: Theory and Practice*, 2000.
- [10] S. Agarwal, K. Mierle, and The Ceres Solver Team, "Ceres Solver."
- [32] N. Snavely, S. M. Seitz, R. Szeliski, "Modeling the World from Internet Photo Collections," *IJCV*, 80(2), 2008.
- [33] L. Pan et al., "Global Structure-from-Motion Revisited," *ECCV*, 2024.

---

## 第 47 頁　參考文獻（2 / 3）

**相機標定與對齊**
- [11] Z. Zhang, "A Flexible New Technique for Camera Calibration," *IEEE TPAMI*, 22(11), 2000.
- [12] S. Garrido-Jurado et al., "Automatic Generation and Detection of Highly Reliable Fiducial Markers under Occlusion," *Pattern Recognition*, 47(6), 2014.
- [13] D. C. Brown, "Decentering Distortion of Lenses," *Photogrammetric Engineering*, 32(3), 1966.
- [14] S. Umeyama, "Least-Squares Estimation of Transformation Parameters Between Two Point Patterns," *IEEE TPAMI*, 13(4), 1991.

**影像品質與評估指標**
- [15] J. L. Pech-Pacheco et al., "Diatom Autofocusing in Brightfield Microscopy: A Comparative Study," *ICPR*, 2000.
- [19] Z. Wang et al., "Image Quality Assessment: From Error Visibility to Structural Similarity," *IEEE TIP*, 13(4), 2004.
- [20] R. Zhang et al., "The Unreasonable Effectiveness of Deep Features as a Perceptual Metric," *CVPR*, 2018.
- [21] A. Krizhevsky, I. Sutskever, G. E. Hinton, "ImageNet Classification with Deep Convolutional Neural Networks," *NeurIPS*, 2012.

---

## 第 48 頁　參考文獻（3 / 3）

**點雲處理與空間索引**
- [22] R. B. Rusu et al., "Towards 3D Point Cloud Based Object Maps for Household Environments," *Robotics and Autonomous Systems*, 56(11), 2008.
- [23] G. M. Morton, "A Computer Oriented Geodetic Data Base and a New Technique in File Sequencing," IBM Technical Report, 1966.
- [31] J. L. Bentley, "Multidimensional Binary Search Trees Used for Associative Searching," *Communications of the ACM*, 18(9), 1975.

**優化與軟體**
- [18] D. P. Kingma, J. Ba, "Adam: A Method for Stochastic Optimization," *ICLR*, 2015.
- [24] A. Paszke et al., "PyTorch: An Imperative Style, High-Performance Deep Learning Library," *NeurIPS*, 2019.
- [25] G. Bradski, "The OpenCV Library," *Dr. Dobb's Journal*, 2000.
- [26] C. R. Harris et al., "Array Programming with NumPy," *Nature*, 585, 2020.

**標準**
- [27] NIST, "Secure Hash Standard (SHS)," FIPS PUB 180-4, 2015.
- [28] ITU-T, Recommendation T.81（JPEG）, 1992.

---

## 第 49 頁　Q & A

# 謝謝聆聽

- 成果網頁：＿＿＿＿（S14 部署後填入）
