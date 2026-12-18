# 前端介面（M4：檔案介面）

2026-12-13 使用者決定：M4 不做 HTTP API，前端只讀檔案。等前端需求明確後再決定是否加 API（PLAN.md 第 5.4 節）。
本文件說明前端要讀哪些檔案、怎麼讀。檔案格式見 [data_contracts.md](data_contracts.md)。
M8a（2026-12-16）起 `gs3d serve` 以 HTTP 提供同樣的內容（唯讀），見第 5 節。

## 1. 總表：`gs3d catalog --json`

```bash
gs3d catalog --json                              # 所有場景
gs3d catalog --scene box_001 --json
gs3d catalog --output <檔案>.json                 # 寫成檔案（原子寫入），給靜態網頁讀
```

內容（data_contracts 第 11 節）：
- 場景的設定摘要（類型、說明、實測尺寸、網頁初始視角）。
- 每一步的 latest 與所有 run：狀態、結束碼、未通過的檢查、是否匯入 / 採用、主要指標、主要產出檔。
- 網頁模型（`web/assets/<scene>.splat`、`.json`）。
- 流程紀錄與狀態。

catalog 每次執行時重新掃描工作區，不快取；除了 `--output` 指定的檔案，不寫入任何檔案。

## 2. 進度：status.json 與 events.jsonl

| 要看什麼 | 讀哪個檔案 |
|----------|-----------|
| 流程整體（第幾步、哪一步在跑） | `workspace/pipelines/<scene>/run_*/status.json` |
| 目前步驟的階段與進度（gsplat 步數、COLMAP 影像數） | 流程 status.json 的 `current_path` 底下的 `status.json` |
| 單獨執行的步驟 | `workspace/runs/<NN_步驟>/<scene>/run_*/status.json` |
| 歷史事件（檢查結果、警告、外部指令） | 同一資料夾的 `events.jsonl` |

- status.json 是原子寫入：隨時讀取都是完整的 JSON，輪詢（例：每 1–2 秒）即可。
- events.jsonl 只會在檔尾新增：記住已讀到的位置（位元組或行數），下次從那裡往下讀。
- 行程被強制結束時，status.json 會停在 `running`：以 catalog 的 `status`（`interrupted`）為準。

## 3. 結果檔案

- 每個 run 的 `stats.json`（數值）、`checks.json`（檢查）、`timing.json`（耗時）、`manifest.json`（來源與版本）。
- catalog 的 `outputs` 列出主要產出的路徑（相對於工作區）與類型：檢查圖（jpg）、CSV、點雲 / 網格 / 3DGS PLY、`.splat` 與網站。
- 網頁檢視器：`web/index.html` 讀 `web/assets/<scene>.splat` 與 `<scene>.json`（export 步驟寫入）；
  教室場景另讀 `<scene>_walkable.json`（走動模式擋牆用，M7e，docs/data_contracts.md 第 21 節）。

## 4. 送出工作

M8b 起可以在網頁上送出（第 6 節）；網頁送出的就是下面這些指令。在終端機執行：

```bash
gs3d pipeline run --scene <scene> --source <session 資料夾>
gs3d pipeline run --scene <scene> --resume
gs3d runs adopt --scene <scene> --step <步驟> <run>
```

## 5. HTTP 介面（M8a：`gs3d serve`，唯讀）

`gs3d serve` 只聽本機（127.0.0.1），從自己的電腦用 `ssh -L` 連線（[webui.md](webui.md)）。
本節的路徑全部是 GET，回傳 JSON（`/`、`/files/`、`/viewer/` 除外），不寫入任何檔案。送出工作見第 6 節（M8b）。

| 路徑 | 內容 |
|---|---|
| `/` | 單一頁面（`webui/static/index.html`） |
| `/api/catalog[?scene=S]` | 同 `gs3d catalog --json`（第 1 節） |
| `/api/run/<步驟>/<場景>/<run>` | 見下方「run 的內容」 |
| `/api/run/<步驟>/<場景>/<run>/log?tail=N` | `{"lines": [...], "total": 行數}`：run.log 最後 N 行（預設 300，上限 5000） |
| `/api/run/<步驟>/<場景>/<run>/events?after=K` | `{"events": [...], "next": K'}`：events.jsonl 第 K 行之後的事件（K 從 0 起算；下次用 `next`） |
| `/api/pipeline/<場景>/<run>` | `{"pipeline": pipeline.json（state 換成 interrupted 判斷後的值）, "status": status.json, "log": pipeline.log 最後 300 行}` |
| `/api/system` | `{"gpus": [...] 或 null, "disk": {...}, "time": ...}`：GPU 由 `nvidia-smi` 子程序取得；沒有 nvidia-smi 時為 null |
| `/api/doctor` | `{"exit_code": n, "findings": [...]}`：子程序執行 `gs3d doctor --json`（逾時 60 秒） |
| `/files/<工作區內的相對路徑>` | 檔案本身；只送 jpg、jpeg、png、csv、md、json、txt、log |
| `/viewer/…` | `web/` 資料夾（檢視器與 assets）；`/viewer/?scene=S` = 現有的檢視器 |

**run 的內容**（`/api/run/…`）：
- `step`、`scene`、`run`、`path`（相對於工作區）；
- `status`、`exit_code`、`created`、`imported`、`is_latest`、`adopted`、`adopted_by`：同 catalog，狀態含 interrupted 判斷；
- `manifest`、`checks`、`stats`、`timing`、`run_status`（run 的 status.json）：各檔的內容，不存在或讀不到時為 null；
- `images`：run 資料夾第一層的 jpg / png（相對於工作區，給 `/files/`；不列子資料夾，避免列出數千張訓練影像）；
- `outputs`：同 catalog 的主要產出；
- `summary_md`：run 資料夾中的 `*summary.md` 全文（evaluate、sfm_sweep、train_sweep），沒有時為 null。

**錯誤**：不存在的步驟、場景、run，或路徑不合規定時回傳 404（`{"error": "說明"}`）；`/files/` 不允許的副檔名也是 404。

**路徑規定**：
- `<步驟>` 必須是已註冊的步驟，`<場景>` 必須是 catalog 列得出的場景，`<run>` 必須是該資料夾中已存在的 run。
- `/files/`、`/viewer/` 的路徑不能含 `..`、不能是絕對路徑，必須接在工作區或 `web/` 之下。
- 由原資料夾匯入的 run（`gs3d runs import`）是工作區內指向原資料夾的符號連結，照常可以讀取。

## 6. HTTP 介面：工作（M8b）

網頁只組 `gs3d` 指令，以子程序執行；工作紀錄的格式見 data_contracts 第 17 節。

**讀取**（GET）：

| 路徑 | 內容 |
|---|---|
| `/api/jobs` | `{"jobs": [...], "busy": 說明或 null}`：所有工作（新的在前；每個含 `state`、`exit_code`），`busy` 說明排隊的工作為什麼還沒開始 |
| `/api/jobs/<job>` | 一個工作：上面的欄位 + `log`（output.log 最後 300 行）+ `related`（該場景在工作期間建立的 run 與流程） |
| `/api/incoming/<場景>` | `{"sessions": [...]}`：`workspace/incoming/<場景>/` 底下的資料夾（流程與 ingest 的 `--source` 只能從這裡選） |
| `/api/form/<場景>` | 表單用的選項：`steps`（`name`、`title`、`upstream`、`experimental`、`dry_run` 是否支援試跑）、`pipeline_order`、`runs`（各步驟的 run，新的在前，給 `--input-run`）、`latest`（各步驟的 latest）、`pipelines`（流程 run，給接續）、`sessions` |

**送出**（POST，內容為 JSON，必須帶標頭 `X-Gs3d: 1`；`Host` 必須是 localhost / 127.0.0.1 / [::1]，否則 403）：

| 路徑 | 內容 |
|---|---|
| `/api/jobs` | 送出工作，見下方「工作的欄位」。`preview: true` 時只檢查欄位並回傳 `{"command", "queued", "dry_run"}`，不建立工作；`dry_run: true` 時直接執行並回傳結果（含 `log`）；否則排隊，回傳工作 |
| `/api/jobs/<job>/stop` | 執行中：送 SIGINT 給整個 process group（同 Ctrl+C），30 秒後還沒結束送 SIGTERM；排隊中：取消 |
| `/api/adopt` | `{"scene", "step", "run"}`：執行 `gs3d runs adopt`（不排隊），回傳工作與結果 |
| `/api/config-check` | `{"scene", "sets": [...]}`：`--set` 是否合法（`{"ok": bool, "error": 訊息}`） |

**工作的欄位**（`POST /api/jobs`；不合規定時回 400 與 `{"error": 說明}`）：
- `kind`：`pipeline`（流程）、`resume`（流程接續）、`step`（單一步驟）；`scene`：場景（要有設定檔）；`dry_run`：試跑。
- `pipeline`：
  - `sources`：`incoming/<場景>/` 底下的資料夾名稱（可多個，範圍包含 ingest 時必填）；
  - `from`、`to`：步驟（`PIPELINE_ORDER`）；
  - `sets`：`KEY=VALUE` 的清單。
- `resume`：`run`（流程 run 名稱，省略 = 最新的）。
- `step`：
  - `step`：步驟；
  - `input_runs`：上游步驟的 run 名稱（只有 preprocess 可以多個）；
  - `source`：ingest 的資料夾名稱；
  - `latest`：`default` / `no`（`--no-latest`）/ `force`（`--force-latest`）；
  - `sets`；
  - `presets`：sfm_sweep / train_sweep 的設定組（逗號分隔）。
  - 試跑只有支援的步驟（sfm、train、dense）可以。
- `fetch`（M8c，從 Pi 下載）：`scene`（Pi 上的場景名稱，可以還沒有設定檔）、`session`、`kind_on_pi`（`video` / `photo`）
  → `gs3d pi fetch --scene S --session X --kind K`。下載有自己的佇列（docs/webui.md 第 4 節）。
- `deploy`（M8d，部署到 GitHub Pages）：`scene`、`run`（export 的 run 名稱，省略 = latest）、`dry_run`
  → `gs3d deploy --scene S [--run R] [--dry-run]`。不排隊：網頁伺服器直接執行並等它結束（同採用），回傳工作與結果（含 `log`）。
- `--set` 以 `gs3d config check --set` 同樣的方式驗證（不寫入設定檔）；路徑類的欄位只接受名稱，不接受路徑。
- 回傳的工作：`job`、`kind`、`scene`、`step`、`dry_run`、`queued`、`args`、`command`、`created`、`state`、`exit_code`、
  `exit_text`、`pid`、`started`、`finished`、`seconds`、`stop_requested`（狀態見 data_contracts 第 17 節）。

## 7. HTTP 介面：資料與場景檔（M8c）

**讀取**（GET）：

| 路徑 | 內容 |
|---|---|
| `/api/data` | `{"sessions": [...], "scenes": [...], "templates": [...], "profiles": [...]}`：伺服器上的 session（`workspace/incoming/`，欄位同 data_contracts 第 18 節的 `gs3d pi list --json` 的 `local`）、場景清單、範本、rig.yaml 的設定檔 |
| `/api/pi/sessions` | 同 `gs3d pi list --json`（在網頁伺服器內讀 Pi 網頁，逾時 `pi.timeout_s`）；連不上或設定不全時照樣回 200，`pi.ok: false`、`pi.error` 說明，`remote` 是空清單，`local` 照常列出 |
| `/api/scene-file/<場景>` | `{"scene", "text", "sha256", "editable", "reason", "deletable", "delete_reason"}`：場景檔的文字；`editable: false` 時 `reason` 說明（box_001、有執行中的工作…）；`deletable: false` 時 `delete_reason` 說明（已有 run…，PLAN 第 5.17 節） |

**送出**（POST，同第 6 節的防護）：

| 路徑 | 內容 |
|---|---|
| `/api/scene-check` | `{"scene", "text"}` → `{"ok", "error", "diff"}`：驗證（同 `gs3d config check --scene`）與和目前檔案的差異（unified diff 的行），不寫檔 |
| `/api/scene-file/<場景>` | `{"text", "sha256"}` → 驗證、確認 SHA-256 沒變、備份、原子寫入；回傳 `{"scene", "sha256", "backup"}`；不能存時 400 |
| `/api/scene-new` | `{"template": "tabletop" / "room", "name", "description", "profile", "crop": "auto" 或 {"min", "max"}, "object_dims_mm": [l, w, h] 或 null}` → 建立 `configs/scenes/<name>.yaml`；回傳 `{"scene", "path"}` |
| `/api/scene-delete/<場景>` | `{"confirm": "<場景名稱>"}` → 把場景檔移到 `workspace/config_backups/scenes/<場景>/<時間>_deleted.yaml`；回傳 `{"scene", "backup"}`；不能刪（box_001、範本、已有 run 或流程紀錄、有排隊或執行中的工作、名稱不符）時 400 |

## 8. HTTP 介面：部署（M8d）

`GET /api/deploy`（docs/deploy.md）：
```json
{
  "target": {"target_dir": "/home/…/gs3d-pages", "base_url": "https://…/", "ok": true, "error": null,
             "is_git": true, "site_bytes": 44100000, "git_bytes": 46000000},
  "scenes": [
    {"scene": "table_001",
     "runs": [{"run": "run_20261215_224916", "status": "passed", "is_latest": true, "created": "…",
               "bytes": 44096960, "imported": false}],
     "deployed": {"run": "run_20261215_224916", "deployed": "2026-12-16T12:00:00", "bytes": 44096960,
                  "url": "https://…/table_001/"}}
  ]
}
```
- `target.ok` 為 false 時（未設定、不存在、在其他 git 儲存庫裡面…）`error` 說明，`scenes` 照常列出。
- `runs`：有 `site/` 的 export run（新的在前）；`deployed`：`gs3d_deploy.json` 中這個場景的紀錄，沒有部署過為 null。
- 部署：`POST /api/jobs` 的 `deploy`（第 6 節）。
