# 架構

## 1. 分層

```
   cli.py ─ api/（M4）        使用者 / 前端入口
        │
   diagnostics.py             gs3d doctor（環境檢查）
        │
   pipeline/                  依序執行多個步驟、接續（M4）
        │
   steps/                     各步驟：讀上游 → 計算 → 檢查 → 寫輸出；base.py（StepDef）、註冊表
        │
   adapters/                  外部工具：COLMAP、gsplat、ffmpeg（組指令、-h 檢查參數、解析輸出）
        │
   config/                    設定 schema（pydantic）與載入（合併場景覆寫、--set）
        │
   runtime/                   run 資料夾、latest、manifest、事件 / 狀態、檢查、日誌、子行程、例外、StepContext
        │
   core/                      純計算（可單獨測試）
```

上層可以 import 下層（可以跨層），反過來不行；同一個子套件內不限制（`tests/unit/test_layering.py` 檢查）。
- runtime 在 config 之下：config 用 runtime 的例外與檔案讀寫；StepContext 收到的設定是 dict（`LoadedConfig.data`），不 import config。
- 步驟需要有型別的設定時，用 `run(ctx, cfg, args)` 的 `cfg`（`Gs3dConfig`）。

## 2. 一個步驟的執行流程

1. `gs3d run <步驟> --scene <場景> [--input-run …] [--set …]`：CLI 解析參數。
2. `config.load_config()`：
   - 讀 `configs/` 的 yaml。
   - 合併場景的 `params_override`，再套用 `--set`。
   - 以 schema 驗證。失敗時結束碼 1，訊息會指出鍵的路徑。
3. `StepContext.create()`：
   - 建立 `workspace/runs/<NN_步驟>/<場景>/run_YYYYMMDD_HHMMSS/`。
   - 寫入 `config_used.yaml`、`manifest.json`（狀態 running）、`status.json`。
   - 在 `events.jsonl` 記錄 `run_start`，並開啟 `run.log`。
4. 步驟的 `run(ctx, cfg, args)`（`steps/base.py` 的 `execute_step` 呼叫）：
   - `ctx.upstream()`：取得主要上游 run（`runtime/layout.py` 定義；預設 latest，`--input-run` 只套用在主要上游），並記錄到 manifest。
     其他上游用 `ctx.upstream("align", primary=False)`，一律讀 latest。
   - `with ctx.stage("名稱")`：計時，寫入 `stage_start` / `stage_end` 事件。
   - `ctx.run_command([...], "log 名稱")`：執行外部工具，輸出寫入 `logs/<log 名稱>.log`。
   - `ctx.progress(0.42, "訊息")`：進度事件，前端用。
   - `ctx.check(名稱, ok, 說明, warn_only=…)`：品質檢查。
   - 回傳 `stats`（dict）。
5. `ctx.finish(stats)`：
   - 寫入 `stats.json`、`checks.json`、`timing.json`，並更新 manifest、status、事件。
   - 決定是否更新 `latest.txt`，回傳結束碼（規則同原資料夾）：
     - 通過門檻 → 0，更新 latest；未通過 → 2，不更新。
     - `--force-latest`：未通過也更新 latest，結束碼 0（使用者確認採用）。
     - `--no-latest`：結束碼照常 0 / 2，latest 不更新；與 `--force-latest` 同時指定時以 `--no-latest` 為準。
6. 發生例外時，`StepContext` 會把錯誤寫入 checks / manifest / status / 事件，再交給 CLI 轉成結束碼 1（Ctrl+C 為 130）。
   步驟沒有呼叫 `ctx.finish()` 就結束也算錯誤。

## 3. 工作區

```
workspace/                          （位置：--workspace、環境變數 GS3D_WORKSPACE，或預設 <專案>/workspace）
├── data/raw/<scene>/<session>/      S6 匯入的原始資料（硬連結，只增不刪）
├── runs/<NN_步驟>/<scene>/
│   ├── latest.txt                   通過門檻的 run 名稱
│   ├── run_YYYYMMDD_HHMMSS/         一次執行
│   └── run_…  -> ../../…/output/…   以 `gs3d runs import` 匯入的原資料夾 run（符號連結，唯讀）
└── imports.json                     匯入紀錄
```

步驟與輸出資料夾名稱沿用原資料夾的編號（`06_ingest` … `14_export`），定義在 `runtime/layout.py`。

## 4. 前端銜接（M4）

前端不需要解析 log，只讀以下檔案：
- `status.json`：每個 run 目前的狀態、階段、進度，原子寫入。
- `events.jsonl`：依時間排列的事件，可以從上次讀到的位置往下讀。
- `manifest.json`：run 的來源與版本。
- `gs3d catalog --json`：場景、run、網頁模型的總表。

格式見 [data_contracts.md](data_contracts.md)。
