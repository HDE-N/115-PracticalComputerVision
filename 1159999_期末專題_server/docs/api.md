# 前端介面（M4：檔案介面）

2026-12-13 使用者決定：M4 不做 HTTP API，前端只讀檔案。等前端需求明確後再決定是否加 API（PLAN.md 第 5.4 節）。
本文件說明前端要讀哪些檔案、怎麼讀。檔案格式見 [data_contracts.md](data_contracts.md)。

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

M4 沒有 API；由使用者在終端機執行：

```bash
gs3d pipeline run --scene <scene> --source <session 資料夾>
gs3d pipeline run --scene <scene> --resume
gs3d runs adopt --scene <scene> --step <步驟> <run>
```
