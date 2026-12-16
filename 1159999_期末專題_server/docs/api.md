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
- 網頁檢視器：`web/index.html` 讀 `web/assets/<scene>.splat` 與 `<scene>.json`（export 步驟寫入）。

## 4. 送出工作

M4、M8a 都沒有送出工作的 API（M8b 加入）；由使用者在終端機執行：

```bash
gs3d pipeline run --scene <scene> --source <session 資料夾>
gs3d pipeline run --scene <scene> --resume
gs3d runs adopt --scene <scene> --step <步驟> <run>
```

## 5. HTTP 介面（M8a：`gs3d serve`，唯讀）

`gs3d serve` 只聽本機（127.0.0.1），從自己的電腦用 `ssh -L` 連線（[webui.md](webui.md)）。
全部是 GET，回傳 JSON（`/`、`/files/`、`/viewer/` 除外）；不寫入任何檔案。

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
