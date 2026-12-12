# S14：網頁匯出與檢視（.splat + GaussianSplats3D）

> 狀態：**通過（2026-12-03，run_20261203_111127）**：使用者回報網頁可正常顯示、操作。第 2 版加入 `site/` 靜態網站輸出（使用者要求分享）。
> **第 2 次通過（2026-12-11，run_20261211_222033，latest）**：輸入改為 bilagrid 的 S12（HQ_PLAN.md A 階段），.splat 42.3 MB，`site/` 輸出檢查通過；.splat 捨棄高階 SH 的損失從 −1.42 降到 −0.51 dB。

## 目標
- 把 S12 的 `cleaned.ply` 轉成瀏覽器可直接載入的 `.splat`，大小 < 100 MB（場景門檻）。
- 提供 `web/index.html?scene=box_001`，可自由旋轉、縮放觀看盒子（完成定義第 3 項）。

## 依賴的前期結果
- S12：`output/12_cleanup/<scene>/<latest>/cleaned.ply`（box_001 為 run_20261203_105257，127 萬顆，預估 40.7 MB）。
- 渲染比較用：S12 `stats.json` 的 `align_run`（S9 的相機與實拍影像）、S10 的 `test_every`。
- 網頁顯示用：場景檔 `viewer`（camera_up、position、look_at）；S11 latest 的盒子尺寸（有的話）。
- `config/params.yaml` 的 `export`。

## 檔案
| 檔案 | 用途 |
|------|------|
| `S14/export.py` | `cleaned.ply` → `.splat`（排序、量化）→ 讀回驗證 → GPU 渲染比較 → 複製到 `web/assets/` 並寫網頁設定 |
| `web/index.html` | 網頁檢視器：讀 `assets/<scene>.json`（初始視角、資訊）與 `assets/<scene>.splat`，以 GaussianSplats3D 顯示 |

## 執行（伺服器）
```bash
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S14/export.py --scene box_001

# 看成果：在伺服器上開一個簡單的網頁伺服器（不需要 sudo）
cd web && python -m http.server 8080
```
在筆電的瀏覽器開網頁，二選一：
- **SSH 轉送**（推薦，不用開防火牆）：先在筆電執行 `ssh -L 8080:localhost:8080 <帳號>@<伺服器>`，再開 `http://localhost:8080/?scene=box_001`。
- 同一個網段直接連：`http://<伺服器 IP>:8080/?scene=box_001`（伺服器的防火牆要允許 8080 埠）。

看網頁的電腦要能上網：three.js 與 GaussianSplats3D 從 jsDelivr CDN 載入，不把外部原始碼複製進本倉庫。

## 流程
1. **讀取** `cleaned.ply`（`common/core/gs_ply.read_ply`）。
2. **轉成 .splat**（每顆 32 bytes，little-endian），格式同 antimatter15/splat 的 `convert.py`，GaussianSplats3D 的「standard .splat」：
   | 欄位 | 型別 | 內容 |
   |------|------|------|
   | 位置 | float32 × 3 | x y z（公尺，Y 朝上，原樣） |
   | 尺度 | float32 × 3 | exp(scale_0..2)（PLY 存 log） |
   | 顏色 | uint8 × 4 | R G B = clip(0.5 + SH_C0 · f_dc, 0, 1) × 255；A = sigmoid(opacity) × 255 |
   | 旋轉 | uint8 × 4 | 正規化四元數 (w x y z) × 128 + 128，裁到 0–255 |

   高階 SH（視角相關的顏色）在 .splat 中捨棄，只留 0 階顏色，這是 .splat 格式本身的限制。
   `sort_by_importance: true` 時，依 exp(三軸 log 尺度和) × 不透明度由大到小排序，漸進載入時先出現主體。
3. **讀回驗證**（門檻）：
   - 檔案大小 = 顆數 × 32 bytes；
   - 位置與原值完全相同（float32 原樣寫入）；
   - RGBA 量化誤差 ≤ 0.5；
   - 另外列出四元數量化造成的旋轉誤差（中位數 / 最大，度）。
4. **GPU 渲染比較**（只列出，不是門檻）：以 gsplat 從 S10 的測試視角，分別渲染 `cleaned.ply`（SH 3 階）與讀回的 `.splat`（只有 0 階、量化後）。
   - 列出兩者的不透明區域 PSNR（定義同 S12：alpha > 0.99），看 .splat 格式損失多少畫質；
   - 產生 `render_compare.jpg`（實拍 | cleaned.ply | .splat）。
5. **輸出到網頁**：把 `.splat` 以硬連結放到 `web/assets/<scene>.splat`（失敗時複製），並寫 `web/assets/<scene>.json`：
   - 場景檔的 viewer 初始視角；
   - 顆數、檔案大小、匯出 run；
   - S11 的盒子尺寸（有的話）。
6. **靜態網站 `site/`**（`export.site: true`；第 2 版，2026-12-03 使用者要求）：在 run 資料夾產生可直接部署的網站：
   ```
   output/14_export/<scene>/run_*/site/
   ├── index.html            web/index.html 的副本，預設場景改成本場景（<meta name="default-scene">），網址不用加 ?scene=
   ├── .nojekyll             讓 GitHub Pages 原樣提供檔案（不經過 Jekyll）
   └── assets/
       ├── <scene>.json      網頁設定（同 web/assets）
       └── <scene>.splat     硬連結到本 run 的 .splat（不佔額外空間）
   ```
   - 檢查（門檻）：檔案都存在、`.splat` 大小相同、index.html 的預設場景確實改成本場景。
   - 只在前面的門檻都通過時產生；log 印出複製到家目錄的指令。

## 網頁（`web/index.html`）
- three.js **0.160.0**（GaussianSplats3D 0.4.7 的 peerDependency 為 `three >= 0.160.0`）與 GaussianSplats3D **0.4.7**，以 import map 從 jsDelivr 載入（`build/gaussian-splats-3d.module.js`）。
- `Viewer` 參數：
  - `cameraUp`、`initialCameraPosition`、`initialCameraLookAt`：來自 `<scene>.json`。
  - `sharedMemoryForWorkers: false`：`python -m http.server` 不送 COOP/COEP 標頭，無法用 SharedArrayBuffer。
  - `gpuAcceleratedSort: false`：README 建議與上一項一起關。
- `addSplatScene`：
  - `format: Splat`；
  - `splatAlphaRemovalThreshold`：來自設定，5；
  - `progressiveLoad: true`、`showLoadingUI: true`。
- 左上角資訊框：場景名、顆數、檔案大小、盒子尺寸、操作說明（左鍵旋轉、右鍵平移、滾輪縮放）。載入失敗時顯示原因，例如 CDN 連不上或找不到 `<scene>.splat`。

## 檢查
| 檢查 | 類型 | 說明 |
|------|------|------|
| `.splat` 大小 ≤ `max_size_mb`（100 MB） | 門檻 | 場景門檻 |
| 讀回：檔案大小 = 顆數 × 32 | 門檻 | 寫檔不完整 |
| 讀回：位置最大差 ≤ `max_pos_err_m` | 門檻 | 欄位順序或型別錯了 |
| 讀回：RGBA 最大差 ≤ `max_color_err`（0.5） | 門檻 | 顏色 / 不透明度換算錯了 |
| 渲染：cleaned.ply vs .splat 的不透明區域 PSNR | 只列出 | .splat 捨棄高階 SH 與量化的畫質損失，請一起看 `render_compare.jpg` |
| `site/` 輸出完整 | 門檻（`site: true` 時） | index.html、.nojekyll、assets/<scene>.json、.splat 都存在、大小正確，預設場景已改 |

## 輸出
| 路徑 | 內容 |
|------|------|
| `output/14_export/<scene>/run_*/<scene>.splat` | 網頁模型 |
| `output/14_export/<scene>/run_*/render_compare.jpg` | 實拍 \| cleaned.ply \| .splat |
| `output/14_export/<scene>/run_*/stats.json` 等 | 框架共用：顆數、大小、驗證結果、PSNR |
| `web/assets/<scene>.splat`、`web/assets/<scene>.json` | 網頁使用（硬連結 / 設定；不上傳 GitHub） |
| `output/14_export/<scene>/run_*/site/` | 可直接部署的靜態網站（見流程 6、下方「分享」） |

## 分享（靜態網站，例：GitHub Pages）
網站只需要 `site/` 裡的檔案。three.js 與 GaussianSplats3D 從 CDN 載入，主機不需要特別的標頭，任何靜態主機都可以。
**另開一個 repo，不要放進課程 repo**：CLAUDE.md 規定 `.splat` 不上傳課程 repo。以下由使用者執行：
```bash
cp -r output/14_export/box_001/<run>/site ~/box001-site     # export.py 的 log 會印出完整路徑
cd ~/box001-site
git init && git add . && git commit -m "box_001 3DGS viewer"
git branch -M main
git remote add origin git@github.com:<帳號>/box001-3dgs.git  # 先在 GitHub 建立空的 public repo
git push -u origin main
```
接著到 GitHub → Settings → Pages → Deploy from a branch → `main` / `(root)`。約 1–2 分鐘後網址為 `https://<帳號>.github.io/box001-3dgs/`。
- 42.3 MB（第 2 次；第 1 次 40.7 MB）低於 GitHub 單檔上限 100 MB，也低於 50 MB 的提醒線。
- Cloudflare Pages 單檔上限 25 MiB，目前的檔案放不上去。
- 公開前請確認模型中沒有個資，例如文件夾上的表格內容。public repo 的模型任何人都能下載。

## P1 維護（2026-12-12，REFACTOR_PLAN.md，結果不變）
- 渲染比較的測試視角改用 `common/core/views.py`（取法相同）。
- 用語：log 與網頁資訊框的「盒子」改為「物體」（`<scene>.json` 的欄位名稱 `object_dims_mm`、`object_measured_mm` 不變）。
- 驗證：重跑後應與 run_20261212_102203 相同（.splat 45.8 MB、讀回通過、捨棄高階 SH 的損失 −0.48 dB）。

## 測試紀錄
### 第 1 次：run_20261203_111127（box_001，輸入 S12 run_20261203_105257，**通過**）
| 項目 | 結果 |
|------|------|
| .splat | 1,273,256 顆、**40.74 MB**（≤ 100 MB），依重要度排序 |
| 讀回 | 位置最大差 0；RGBA 最大差 0.49999（≤ 0.5）；四元數量化旋轉誤差中位數 0.43°、最大 0.87° |
| 渲染比較（15 張測試視角，GPU） | 不透明區域 PSNR vs 實拍：cleaned.ply 25.03 → .splat 23.61 dB（−1.42 dB）；.splat vs cleaned.ply：不透明區域 27.61 dB、整張 31.40 dB |
| `render_compare.jpg` | .splat 與 cleaned.ply 幾乎看不出差別；下降來自捨棄高階 SH，視角相關的反光與亮度變化消失 |
| 網頁 | 使用者回報成功：可顯示、旋轉、縮放 |

### 第 2 次：run_20261211_222033（box_001，輸入 S12 run_20261211_140822 = bilagrid 的 S10，**通過**，5 秒）
| 項目 | 結果 |
|------|------|
| .splat | 1,321,934 顆、**42.3 MB**（≤ 100 MB），依重要度排序 |
| 讀回 | 位置最大差 0；RGBA 最大差 0.5（≤ 0.5）；四元數量化旋轉誤差中位數 0.43°、最大 0.87° |
| 渲染比較（15 張測試視角，GPU） | 不透明區域 PSNR vs 實拍：cleaned.ply 24.85 → .splat 24.33 dB（**−0.51 dB**，第 1 次 −1.42）；.splat vs cleaned.ply：不透明區域 31.65 dB（第 1 次 27.61）、整張 34.46 dB |
| `site/` | 4 個檔案（index.html、.nojekyll、assets/box_001.json、assets/box_001.splat），預設場景 box_001，檢查通過（第 2 版 site 輸出第一次實際執行） |
| `render_compare.jpg`（Claude 讀檔查看） | .splat 與 cleaned.ply 幾乎相同；桌面完整、板子乾淨，只剩少數暗斑（S12 尺度過濾造成，見 S10/README.md） |

- **SH 損失變小的原因（推測）**：沒有雙邊網格時，模型用高階 SH（視角相關的顏色）去吸收每張影像的亮度差，捨棄 SH 就損失這部分；
  雙邊網格把亮度差移到每張影像的顏色校正，模型的顏色較少依賴視角，所以 .splat 只留 0 階顏色時損失較小（HQ_PLAN.md D 階段的效益也因此變小）。
- 不同模型的「不透明區域」各自計算，24.85 / 24.33 dB 不能直接和第 1 次的 25.03 / 23.61 dB 比；同一次內 cleaned.ply 與 .splat 的差可以比。
- 網頁（2026-12-12 使用者回報）：正常顯示；和第 1 次比「感覺差不多」。

## 通過條件
大小與 3 項讀回驗證都通過（結束碼 0，更新 `latest.txt`）。之後由使用者在瀏覽器確認：可以旋轉、縮放，盒子方向正確（Y 朝上，桌面水平）。

## 程式來源
| 類別 | 內容 |
|------|------|
| GitHub 倉庫（網頁從 CDN 載入，未複製原始碼） | GaussianSplats3D 0.4.7（github.com/mkkellogg/GaussianSplats3D，MIT）：`Viewer`、`addSplatScene`、`SceneFormat`；three.js 0.160.0（MIT） |
| 參考格式 | `.splat` 欄位排列與排序方式依 antimatter15/splat 的 `convert.py`（github.com/antimatter15/splat，MIT），本檔以 NumPy 重寫 |
| 外部套件 | NumPy；gsplat v1.5.3 `rasterization`（經 `common/core/gs_render.py`，GPU 渲染比較）；OpenCV（檢查圖） |
| 本專題既有模組 | `common/core/gs_ply.py`、`common/core/gs_render.py`、`common/core/colmap_txt.py`、`common/core/step.py`、`common/core/io_utils.py` |
| 本檔自行撰寫 | .splat 寫出與讀回驗證、.splat → Gaussians 轉換、渲染比較、網頁設定 json、`site/` 靜態網站打包與檢查、`web/index.html` 的載入流程、預設場景（`<meta name="default-scene">`）與資訊框 |

## GPU
| 部分 | 裝置 |
|------|------|
| cleaned.ply / .splat 渲染比較（測試視角 × 2） | **GPU**（gsplat） |
| .splat 轉換與驗證 | CPU（NumPy 向量運算，127 萬顆約 1 秒） |
| 網頁顯示 | 看網頁那台電腦的 GPU（WebGL2） |

## 執行後請回報
1. `export.py` 的終端機輸出與結束碼（`echo $?`）。
2. 瀏覽器：網頁能否開啟並顯示盒子、旋轉 / 縮放是否順暢、盒子方向是否正確。若有錯誤，按 F12 把 Console 的紅字貼回。
3. `render_compare.jpg` 我會自己讀。
