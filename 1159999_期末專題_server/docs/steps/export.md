# export：網頁匯出（原 S14）

```bash
gs3d run export --scene box_001 [--input-run <cleanup 的 run>]
cd web && python -m http.server 8080      # 瀏覽器開 http://localhost:8080/?scene=box_001（遠端用 ssh -L 8080:localhost:8080）
```

## 目的

把 cleanup 的 `cleaned.ply` 轉成瀏覽器直接載入的 `.splat`（每顆 32 bytes），檢查大小並讀回驗證，
以 gsplat 在 GPU 上比較 cleaned.ply 與 .splat 的渲染（.splat 只有 0 階顏色），最後放到 `web/assets/` 給 `web/index.html`。

- `.splat` 格式：位置 f32×3、尺度 f32×3（exp）、RGBA u8×4、四元數 u8×4（wxyz × 128 + 128）；依重要度（體積 × 不透明度）由大到小排序。
- 網頁：GaussianSplats3D 0.4.7 + three.js 0.160.0（jsDelivr）。
- 渲染模式依 cleanup 的 `rasterize_mode`（沒有記錄時由 train run 判斷）；網頁設定的 `antialiased` 跟著設定。

## 上游

- cleanup 的 run（預設 latest）：`cleaned.ply`、stats.json 的 `align_run`、`input_run`（train）、`rasterize_mode`。
- 渲染比較用的 align run 與 train run（`ctx.upstream(…, ref=…)`）。
- evaluate 的 latest（有的話）：網頁顯示的物體尺寸。

## 輸出

| 位置 | 內容 |
|------|------|
| `run_*/<scene>.splat`、`run_*/<scene>.json` | 網頁模型與網頁設定 |
| `run_*/render_compare.jpg` | 「實拍 \| cleaned.ply \| .splat」 |
| `web/assets/<scene>.splat`、`<scene>.json` | 只在門檻通過時更新（`params.export.web_dir`，相對於專案根目錄；不上傳 git） |
| `run_*/site/` | 可直接部署的靜態網站（`index.html` 預設場景改成本場景、`.nojekyll`、`assets/`）；`export.site: true` 且門檻通過時產生 |

網頁設定（`<scene>.json`）：`scene, description, splat, n_gaussians, size_mb, export_run, source_run, created,
camera_up, position, look_at, alpha_threshold, antialiased, object_dims_mm, object_measured_mm`。

stats.json 的鍵（同原版）：`input_run, n_gaussians, splat, splat_mb, sorted_by_importance, readback{pos_err_m,rgba_err,rot_err_deg_median,rot_err_deg_max},
render_compare, web_assets, web_config, site, rasterize_mode, gpu_used{render}`。
`web_assets`、`site` 相對於專案根目錄。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| .splat 大小 | ≤ `max_size_mb` | |
| 讀回：檔案長度 | = 顆數 × 32 | |
| 讀回：位置 | 最大差 ≤ `max_pos_err_m` | |
| 讀回：顏色與不透明度 | RGBA 最大差 ≤ `max_color_err`（8 bit 量化） | |
| 渲染比較 | 沒有 GPU 時登記為未執行 | 是 |
| site/ 輸出 | 四個檔案都在、.splat 大小相同、預設場景已改 | |

## 程式來源

- 移植自原資料夾 `S14/export.py`。
- 分工：.splat `core/splat.py`；渲染 `core/render.py`；測試視角 `core/views.py`；檢查圖 `core/plots.py`；流程與 site/ `steps/export.py`。
- 外部：.splat 欄位排列與重要度排序依 antimatter15/splat `convert.py`（MIT）；gsplat v1.5.3 `gsplat.rasterization`。
