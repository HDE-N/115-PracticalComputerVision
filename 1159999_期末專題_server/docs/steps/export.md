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
- **超過大小上限時裁減**（M6c，2026-12-13；`trim_to_max_size: true`）：.splat 會超過 `max_size_mb` 時，
  依重要度只保留前 ⌊`max_size_mb` × 10⁶ / 32⌋ 顆，並以只警告的檢查記錄捨棄比例。
  - 需要 `sort_by_importance: true`；否則不裁減（大小檢查照常不通過）。
  - 讀回驗證和保留的部分比較；渲染比較仍用未裁減的 cleaned.ply，差異包含裁減的損失。
  - 網頁設定的 `n_gaussians` 是裁減後的顆數。

```bash
# 試裁減（輸出到另一個資料夾，不動 web/assets/）
gs3d run export --scene box_001 --no-latest --set params.export.max_size_mb=20 \
  --set params.export.web_dir=workspace/m6c_web --set params.export.site=false
```

## 上游

- cleanup 的 run（預設 latest）：`cleaned.ply`、stats.json 的 `align_run`、`input_run`（train）、`rasterize_mode`。
- 渲染比較用的 align run 與 train run（`ctx.upstream(…, ref=…)`）。
  測試視角依 train run 的 `test_views.txt`（M6b）；沒有這個檔時依 train 的 `test_every` 重算，結果相同。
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
有裁減時另有 `trim{n_before, n_after, dropped, dropped_ratio, max_size_mb}`（M6c；沒有裁減時不加這個鍵）。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 裁減到大小上限（M6c，只在裁減時出現） | 捨棄的顆數與比例 | 是 |
| .splat 大小 | ≤ `max_size_mb` | |
| 讀回：檔案長度 | = 顆數 × 32（裁減時為保留的顆數） | |
| 讀回：位置 | 最大差 ≤ `max_pos_err_m` | |
| 讀回：顏色與不透明度 | RGBA 最大差 ≤ `max_color_err`（8 bit 量化） | |
| 渲染比較 | 沒有 GPU 時登記為未執行 | 是 |
| site/ 輸出 | 四個檔案都在、.splat 大小相同、預設場景已改 | |

必要條件（M6e，checks.json 的 `"required": true`；`gs3d pipeline run` 只在這些未過時停止，docs/pipeline.md 第 2 節）：
三項讀回。「.splat 大小」「site/ 輸出」是品質門檻：流程中未過只警告並採用，但 export 照舊不更新 `web/assets/` 與 `site/`
（「.splat 大小」未過時）。

## 程式來源

- 移植自原資料夾 `S14/export.py`。
- 分工：.splat `core/splat.py`；渲染 `core/render.py`；測試視角 `core/views.py`；檢查圖 `core/plots.py`；流程與 site/ `steps/export.py`。
- 外部：.splat 欄位排列與重要度排序依 antimatter15/splat `convert.py`（MIT）；gsplat v1.5.3 `gsplat.rasterization`。
