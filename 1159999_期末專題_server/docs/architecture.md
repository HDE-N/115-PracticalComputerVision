# 架構

## 1. 分層

```
   cli.py                     使用者入口（api/ 保留層級，M4 決定不做 HTTP API）
        │
   diagnostics.py             gs3d doctor（環境檢查）
   webui/                     gs3d serve 的網頁介面（M8a 唯讀、M8b 執行工作、M8c 資料與場景檔、M8d 部署；Flask；
                              與 diagnostics 同層，彼此不 import）
        │
   pipeline/                  runner（依序執行、接續）、record（流程紀錄、鎖檔）、catalog（給前端的總表）（M4）、
                              datasets（伺服器與 Pi 上的 session，M8c）、deploy（部署到 GitHub Pages，M8d）
        │
   steps/                     各步驟：讀上游 → 計算 → 檢查 → 寫輸出；base.py（StepDef）、註冊表；
                              實驗步驟 sfm_sweep、train_sweep（M5：各組以子行程執行 gs3d run）
        │
   adapters/                  外部工具：COLMAP、gsplat、ffmpeg（組指令、-h 檢查參數、解析輸出）；
                              Pi 拍攝機（pi.py：讀 Pi 網頁的清單、rsync 下載，M8c）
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
- 一個步驟有兩種輸入模式時（M6a：ingest、preprocess 的照片 / 錄影），`steps/<步驟>.py` 依上游或 session 的 `mode` 分派，
  錄影模式放在 `steps/<步驟>_video.py`；兩種模式共用的小工具放在 `steps/_import.py` 這類 `_` 開頭的模組（不是步驟）。

### 1.1 影像清單（M6a）

preprocess 之後的步驟依影像清單 `images.csv`（`core/image_table.py`，[data_contracts.md](data_contracts.md) 第 14 節）
辨認影像、相機、組與時間，不從檔名推斷。照片（依組）與錄影（依時間）因此可以共用 sfm 之後的程式；
沒有清單的舊 run 依 `images/cam<i>/<名稱>.jpg` 重建（`steps/_runs.image_table_of`），結果與原版相同。

## 2. 一個步驟的執行流程

1. `gs3d run <步驟> --scene <場景> [--input-run …] [--set …]`：CLI 解析參數。
2. `config.load_config()`：
   - 讀 `configs/` 的 yaml。
   - 合併場景的 `params_override`，再套用 `--set`。
   - 場景檔有 `train_preset`（M7c）而且 `--set` 沒有指定 `pipeline.trainer.preset` 時，以它作為 `pipeline.trainer.preset`。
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
├── pipelines/<scene>/               `gs3d pipeline run` 的流程紀錄（M4）
│   ├── .lock                        執行中的流程
│   └── run_YYYYMMDD_HHMMSS/         pipeline.json、status.json、events.jsonl、pipeline.log
└── imports.json                     匯入紀錄（M4 起另有匯入 run 的採用紀錄）
```

步驟與輸出資料夾名稱沿用原資料夾的編號（`06_ingest` … `14_export`），定義在 `runtime/layout.py`。

## 4. 流程（M4）

`gs3d pipeline run`（`pipeline/runner.py`）：
1. 載入並驗證設定一次；開始前檢查（範圍、`--source`、上游的 latest、外部工具），錯誤一次列完。
2. 取得場景的流程鎖，建立 `workspace/pipelines/<scene>/run_*/`（`pipeline/record.py`）。
3. 依 `PIPELINE_ORDER` 對每一步呼叫 `execute_step`（同 `gs3d run`）：
   - 主要上游在本次流程中有執行時，以 `--input-run` 指定本次產生的 run。
   - `execute_step` 的 `on_start` 回呼在 run 資料夾建立後馬上記錄到流程紀錄，前端可以立刻找到它。
   - 結束碼 2 / 1 / 130 時停止；每一步之後釋放 GPU 快取。
4. `--resume`：略過紀錄中「run 目前是 latest」的步驟，從第一個不是的步驟接著執行。

細節見 [pipeline.md](pipeline.md)。

## 4.1 實驗步驟（M5）

`gs3d run sfm_sweep | train_sweep` 和一般步驟一樣有自己的 run 資料夾（`08_sweep`、`10_sweep`），不在 `gs3d pipeline run` 的流程中。
- 每一組設定以子行程執行 `python -m gs3d_pipeline run sfm | align | train --no-latest --set pipeline.<…>.preset=<名稱>`。
  一組當掉只影響該組，每組結束時 GPU 記憶體由作業系統完全釋放。
- 各組建立的 run 以 manifest.json 的 `pid` 找出（`runtime/commands.py` 的 `CommandResult.pid`）。
- 每組結束寫 `sweep_state.json`（data_contracts 第 12 節），中斷後以 `--resume` 接續。
- train_sweep 的比較在本行程中以 GPU 渲染（`core/render.py`）。

細節見 [steps/sfm_sweep.md](steps/sfm_sweep.md)、[steps/train_sweep.md](steps/train_sweep.md)。

## 5. 前端銜接（M4）

前端不需要解析 log，只讀以下檔案（說明見 [api.md](api.md)）：
- `status.json`：每個 run、每個流程目前的狀態、階段、進度，原子寫入。
- `events.jsonl`：依時間排列的事件，可以從上次讀到的位置往下讀。
- `manifest.json`：run 的來源與版本。
- `gs3d catalog --json`（`pipeline/catalog.py`）：場景、run、主要指標與產出、網頁模型、流程的總表。

格式見 [data_contracts.md](data_contracts.md)。

## 6. 網頁介面（M8a–M8d）

`gs3d serve`（`webui/`）用 Flask 把上面這些檔案以 HTTP 提供給瀏覽器，說明見 [webui.md](webui.md)，介面見 [api.md](api.md) 第 5–8 節。
- 讀取（M8a）：GET 路由，在網頁伺服器的程序內讀檔（`pipeline/catalog.py`、`webui/readers.py`）。
  - 例外：`gs3d doctor` 會 import torch 並初始化 CUDA，所以用子程序執行，不在網頁伺服器內佔用顯示卡記憶體。
- 執行工作（M8b）：網頁不直接呼叫步驟，只組 `gs3d` 指令，以子程序執行，結果與終端機相同。
  - `webui/jobs.py`：欄位檢查、工作紀錄（`workspace/jobs/`，data_contracts 第 17 節）、排隊、停止；
  - `webui/jobrun.py`：包裝程式，以新的 process group 啟動，執行 `gs3d` 並記下結束碼。網頁伺服器關掉不影響執行中的工作；
  - 排隊一次一個，工作區中有執行中的 run 或流程（含終端機啟動的）時等待。
- 資料與場景檔（M8c）：
  - 從 Pi 下載也是一種工作（`gs3d pi fetch`，`adapters/pi.py`），有自己的佇列：一次一個，和 GPU 工作同時進行；
    要下載的 session 正被 GPU 工作使用時等待，反之亦然；
  - `pipeline/datasets.py`：伺服器與 Pi 上的 session、已匯入的 ingest run（`gs3d pi list` 與資料頁共用）；
  - `webui/scenes.py`：場景檔的新建（由範本改行）、驗證（`load_config(scene_text=…)`）、備份與原子寫入。
- `webui/readers.py`、`webui/jobs.py`、`webui/scenes.py` 不依賴 Flask（單元測試直接測）；
  `webui/app.py` 只負責路由、路徑與 POST 的檢查。
- 部署（M8d，[deploy.md](deploy.md)）：
  - `pipeline/deploy.py`：`gs3d deploy` 與部署頁共用；檢查（export run、目標資料夾、GitHub 的大小上限）、
    複製 export run 的 `site/` 到 `deploy.target_dir/<場景>/`、首頁與 `gs3d_deploy.json`（data_contracts 第 19 節）；
    git 由使用者執行；
  - 網頁的部署也是一種工作（kind = deploy），不排隊，同採用直接執行；`GET /api/deploy` 在網頁伺服器內只讀取。
