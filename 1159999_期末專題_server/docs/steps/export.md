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
# 試裁減（--no-latest：不動 web/assets/，M7e 起）
gs3d run export --scene box_001 --no-latest --set params.export.max_size_mb=20 --set params.export.site=false
```

- **`--no-latest`**（M7e，2026-12-16 起）：不更新 `web/assets/`，只產生 run 內的 `<scene>.splat`、`<scene>.json` 與 `site/`。
  試跑不會蓋掉網頁介面（`gs3d serve` 的 `/viewer/`）與本機檢視器看到的正式模型。M7e 之前 `--no-latest` 仍會更新 `web/assets/`。

## 教室場景（M7e：網頁走動模式，PLAN.md 第 5.22 節）

場景 `type: room` 時，export 另外把 evaluate 的可走範圍與房間尺寸放進網頁；物品場景的輸出與網頁設定的鍵都不變。

- evaluate run：latest；`params.export.evaluate_run` 可指定別的 run（例：沒有設成 latest 的試跑）。
- `walkable.json` 複製成 `run_*/<scene>_walkable.json`；門檻通過時再放到 `web/assets/` 與 `site/assets/`。
- 網頁設定多 `type`、`room`、`walk`、`tour` 四個鍵（下面「輸出」）。
- 網頁（`web/index.html`）看到 `type: "room"` 時用走動模式（預設）與環繞模式：

  | 操作 | 電腦 | 手機 |
  |---|---|---|
  | 前後、左右 | W / S / ↑ / ↓、A / D | 左下角搖桿 |
  | 轉身、抬頭低頭 | ← / →、滑鼠左鍵拖曳（上下 ±80°） | 單指拖曳 |
  | 加速 | Shift（2 倍） | — |
  | 移到某處 | 點小地圖、點導覽點 | 同左 |

  - 眼睛高度 = 地板 + `viewer.eye_height_m`（1.5 m）；只能站在 `walkable.json` 的可走格子（點碰撞；
    離障礙 0.25 m 已在 evaluate 留了），走不過去時沿著牆滑動。
  - 沒有 `walkable.json` 時：只限制在場景的裁切框內（不擋牆），網頁提示。
  - 環繞模式：繞房間中心看整間教室，不碰撞；切回走動時回到切換前的位置。
  - 資訊框顯示目前座標（x、z）與面向；「複製這個位置」把目前位置複製成場景檔 `viewer.tour` 的一行（剪貼簿只在 https 或 localhost 可用，
    不能用時顯示文字讓使用者自己複製）。
- 場景檔 `viewer` 的教室鍵（都可省略；物品場景寫了也不會用到）：
  `eye_height_m`（1.5）、`walk_speed_mps`（1.2）、`fov_deg`（60）、`tour: [{name, position: [x, z], look_at: [x, y, z]}]`。
  走動模式的起點：第一個導覽點；沒有時用 `viewer.position`（高度換成眼睛高度），不能走時移到最近的可走格子。

```bash
# 教室模式的冒煙測試（桌子場景，只看功能）：不動 web/assets/，看 run 內的 site/
gs3d run export --scene table_001 --no-latest --set scene.type=room --set params.export.evaluate_run=<evaluate run> \
  --set scene.viewer.eye_height_m=0.3 --set scene.viewer.walk_speed_mps=0.3
cd workspace/runs/14_export/table_001/<export run>/site && python -m http.server 8080
```

## 上游

- cleanup 的 run（預設 latest）：`cleaned.ply`、stats.json 的 `align_run`、`input_run`（train）、`rasterize_mode`。
- 渲染比較用的 align run 與 train run（`ctx.upstream(…, ref=…)`）。
  測試視角依 train run 的 `test_views.txt`（M6b）；沒有這個檔時依 train 的 `test_every` 重算，結果相同。
- evaluate 的 latest（有的話；`params.export.evaluate_run` 可指定）：網頁顯示的物體尺寸；
  教室場景另讀 `metrics.json` 的 `room` 與 `walkable.json`（M7e）。

## 輸出

| 位置 | 內容 |
|------|------|
| `run_*/<scene>.splat`、`run_*/<scene>.json` | 網頁模型與網頁設定 |
| `run_*/render_compare.jpg` | 「實拍 \| cleaned.ply \| .splat」 |
| `run_*/<scene>_walkable.json` | 教室場景、evaluate 有 `walkable.json` 時（M7e） |
| `web/assets/<scene>.splat`、`<scene>.json`（教室另有 `<scene>_walkable.json`） | 只在門檻通過、沒有 `--no-latest` 時更新（`params.export.web_dir`，相對於專案根目錄；不上傳 git） |
| `run_*/site/` | 可直接部署的靜態網站（`index.html` 預設場景改成本場景、`.nojekyll`、`assets/`）；`export.site: true` 且門檻通過時產生 |

網頁設定（`<scene>.json`）：`scene, description, splat, n_gaussians, size_mb, export_run, source_run, created,
camera_up, position, look_at, alpha_threshold, antialiased, object_dims_mm, object_measured_mm`。
教室場景另有（M7e；格式見 docs/data_contracts.md 第 21 節）：`type`（`"room"`）、`room`、`walk`、`tour`。

stats.json 的鍵（同原版）：`input_run, n_gaussians, splat, splat_mb, sorted_by_importance, readback{pos_err_m,rgba_err,rot_err_deg_median,rot_err_deg_max},
render_compare, web_assets, web_config, site, rasterize_mode, gpu_used{render}`。
`web_assets`、`site` 相對於專案根目錄。
有裁減時另有 `trim{n_before, n_after, dropped, dropped_ratio, max_size_mb}`（M6c；沒有裁減時不加這個鍵）。
`web_assets` 在門檻未過或 `--no-latest` 時為 null（M7e）。
教室場景另有 `room_web{evaluate_run, walkable, walkable_cleanup_run, n_walkable, tour_not_walkable}`（M7e；物品場景不加這個鍵）。

## 檢查

| 檢查 | 門檻 | 只警告 |
|------|------|--------|
| 裁減到大小上限（M6c，只在裁減時出現） | 捨棄的顆數與比例 | 是 |
| .splat 大小 | ≤ `max_size_mb` | |
| 讀回：檔案長度 | = 顆數 × 32（裁減時為保留的顆數） | |
| 讀回：位置 | 最大差 ≤ `max_pos_err_m` | |
| 讀回：顏色與不透明度 | RGBA 最大差 ≤ `max_color_err`（8 bit 量化） | |
| 渲染比較 | 沒有 GPU 時登記為未執行 | 是 |
| site/ 輸出 | 四個檔案都在（教室有可走範圍時五個）、.splat 大小相同、預設場景已改 | |
| 可走範圍（M7e，教室） | 有 `walkable.json` 且至少 1 格可走；沒有時網頁只限制在裁切框內 | 是 |
| 可走範圍與模型一致（M7e，教室，有可走範圍時） | `walkable.json` 的 `cleanup_run` = 本次的 cleanup run；不同時照樣使用 | 是 |
| 導覽點在可走範圍內（M7e，教室，有導覽點與可走範圍時） | 每個導覽點的格子可走；不行時網頁移到最近的可走格子 | 是 |

必要條件（M6e，checks.json 的 `"required": true`；`gs3d pipeline run` 只在這些未過時停止，docs/pipeline.md 第 2 節）：
三項讀回。「.splat 大小」「site/ 輸出」是品質門檻：流程中未過只警告並採用，但 export 照舊不更新 `web/assets/` 與 `site/`
（「.splat 大小」未過時）。

## 程式來源

- 移植自原資料夾 `S14/export.py`。
- 分工：.splat `core/splat.py`；渲染 `core/render.py`；測試視角 `core/views.py`；檢查圖 `core/plots.py`；流程與 site/ `steps/export.py`。
- 外部：.splat 欄位排列與重要度排序依 antimatter15/splat `convert.py`（MIT）；gsplat v1.5.3 `gsplat.rasterization`。
