# 資料契約（run 資料夾的檔案格式）

版本：`schema_version: 1`（2026-12-12，M0）。
- 原資料夾的 run 沒有 `manifest.json`、`status.json`、`events.jsonl`，視為版本 0，可以讀取。
- 原資料夾的 `stats.json`、`checks.json`、`timing.json`、`latest.txt` 格式與第 1 版相同。

## 1. run 資料夾

```
workspace/runs/<NN_步驟>/<scene>/
├── latest.txt                 通過門檻（或 --force-latest）的 run 名稱，一行文字
└── run_YYYYMMDD_HHMMSS[_n]/   同一秒內重複建立時加 _2、_3…
    ├── manifest.json          來源、版本、上游、最終狀態
    ├── status.json            目前狀態（執行中會一直更新）
    ├── events.jsonl           事件紀錄（一行一個 JSON）
    ├── config_used.yaml       本次實際使用的設定（合併場景覆寫與 --set 之後）
    ├── run.log                給人看的 log
    ├── logs/<名稱>.log         外部指令的完整輸出
    ├── stats.json             步驟的結果數值（各步驟欄位見 docs/steps/<步驟>.md）
    ├── checks.json            品質檢查
    └── timing.json            耗時
```

步驟名稱與資料夾編號（`runtime/layout.py`）：

| 步驟 | 資料夾 | 上游 |
|------|--------|------|
| ingest | `06_ingest` | —（原始資料） |
| preprocess | `07_preprocess` | ingest |
| sfm | `08_sfm` | preprocess |
| sfm_sweep | `08_sweep` | preprocess（實驗工具） |
| align | `09_align` | sfm |
| train | `10_train` | align |
| train_sweep | `10_sweep` | align（實驗工具） |
| dense | `11_dense` | align |
| evaluate | `11_eval` | cleanup |
| cleanup | `12_cleanup` | train |
| export | `14_export` | cleanup |

## 2. manifest.json

```json
{
  "schema_version": 1,
  "step": "cleanup", "scene": "box_001", "run": "run_20261212_110637",
  "status": "passed",                  // running | passed | failed | error（failed = 未達門檻）
  "exit_code": 0,                      // 結束後才有：0 通過（或 --force-latest 採用）、2 未過門檻、1 錯誤、130 使用者中斷
  "latest_updated": true,
  "created": "2026-12-12T11:06:37", "finished": "2026-12-12T11:07:40",
  "upstream": {"train": {"run": "run_20261212_092212", "path": "/…/10_train/box_001/run_20261212_092212", "imported": true}},
  "options": {"input_run": null, "force_latest": false, "no_latest": false, "overrides": []},
  "code": {"package": "gs3d_pipeline", "version": "0.1.0.dev0", "git_commit": "d97657b…", "git_dirty": false},
  "environment": {"python": "3.12.16", "platform": "Linux-…", "hostname": "immichaipc"},
  "config": {"hash": "<sha256>", "sources": {"params": {"path": "configs/params.yaml", "sha256": "…"}},
             "overrides": ["params.cleanup.max_scale_m = 0.05"]},   // hash = 驗證後整份設定的雜湊
  "tools": {},                         // 步驟填入外部工具版本，例：{"colmap": "4.2.1"}
  "error": null                        // status = error 時的錯誤訊息
}
```

## 3. status.json

```json
{"schema_version": 1, "step": "train", "scene": "box_001", "run": "run_…",
 "state": "running", "stage": "gsplat 訓練", "progress": 0.42, "message": "step 12600 / 30000",
 "exit_code": null, "updated": "2026-12-12T11:20:05"}
```

- `state`：`running | passed | failed | error | dry_run`；`stage` 在結束後為 null。
  - `dry_run`（M2 起）：`gs3d run <步驟> --dry-run` 只組指令、檢查參數名稱，沒有執行處理；結束碼 0，永遠不更新 latest.txt。
    manifest.json 的 `status` 也是 `dry_run`。
- `progress`：0–1，不知道時為 null。
- 寫入方式是原子寫入，所以讀取時一定是完整的 JSON。

## 4. events.jsonl

每行一個 JSON，共同欄位：`ts`（ISO 8601，毫秒）、`seq`（從 1 起的流水號）、`type`。

| type | 其他欄位 |
|------|----------|
| `run_start` | `step`、`scene`、`run` |
| `upstream` | `step`、`run`、`path`、`imported` |
| `stage_start` | `name` |
| `stage_end` | `name`、`seconds` |
| `progress` | `fraction`（0–1 或 null）、`message`、`stage` |
| `command_start` | `log_name`、`cmd`（字串陣列） |
| `command_end` | `log_name`、`code`、`seconds`（找不到指令而沒有啟動時兩者為 null） |
| `check` | `name`、`ok`、`warn_only`、`detail` |
| `warning` | `message` |
| `error` | `message`、`error_type` |
| `run_end` | `status`、`exit_code`、`seconds`、`latest_updated` |

前端可以記住讀到的位置，從那裡往下讀新增的行。

## 5. checks.json、timing.json、stats.json（與原資料夾相同）

```json
// checks.json
{"passed": true, "checks": [{"name": "清理後高斯數", "ok": true, "detail": "1429768 顆", "warn_only": false}]}
// 執行錯誤時另有 "error": "訊息"

// timing.json
{"total_s": 63.2, "stages_s": {"讀取 PLY": 1.2, "GPU kNN": 35.0}}
```

- `passed`：所有「非 warn_only」的檢查都通過。
- `stats.json` 由各步驟定義。慣例：`input_run` 是主要上游 run 的名稱。

## 6. config_used.yaml

```yaml
step: cleanup
scene: box_001
options: {input_run: null, force_latest: false, no_latest: false}
overrides: ["params.cleanup.max_scale_m=0.05"]     # --set（原樣）
config: {pipeline: {...}, params: {...}, scene: {...}, board: {...}, rig: {...}}   # 合併與驗證後
```

- `config` 是驗證後的設定：schema 補上了可省略選項的預設值（例：每個 SfM 設定組都有 `feature_gpu`），數字依 schema 的型別寫出（例：`max_skew_ms: 20.0`）。

## 7. workspace/imports.json

```json
{"imports": [{"step": "train", "scene": "box_001", "run": "run_20261212_092212",
              "source": "/home/…/1159999_期末專題/output/10_train/box_001/run_20261212_092212",
              "imported": "2026-12-12T12:00:00"}]}
```

匯入的 run 是指向原資料夾的符號連結，程式不會寫入。

## 8. stats.json 中的路徑（M2 起）

- 步驟在 stats.json 記錄的相對路徑（例：ingest 的 `raw_dir: data/raw/box_001/20261202_175718`、sfm 的 `images_dir`）：
  - 本專案的 run：相對於**工作區**。
  - 匯入的 run（原資料夾）：相對於**原資料夾根目錄**（原版的慣例）。
- 讀取時一律經由 `runtime.run.recorded_path(paths, run_dir, rel)`，它依 run 是否為匯入的決定基準。
  原資料夾根目錄 = 匯入 run 的實際位置 `<根目錄>/output/<NN_步驟>/<scene>/<run>` 往上三層。
- 上游是匯入的 run 時，步驟**不建立指向原資料夾檔案的硬連結**，一律複製，例：align 的 `dataset/images/`。
  這樣原資料夾的檔案連結數不會被改動。
- M3 的步驟：
  - train 的 `dataset_dir`、dense 的 `dataset` / `workspace`：相對於工作區（原版相對於原資料夾根目錄；下游不讀這些鍵）。
  - export 的 `web_assets`、`site`：`web/` 在專案根目錄，記錄相對於專案根目錄的路徑。
- 指定其他步驟的某個 run（例：cleanup 讀 train 記錄的 align run）用 `ctx.upstream(step, ref=<run 名稱>)`，
  和主要上游一樣記在 manifest.json 的 `upstream`。上游是匯入的 run 時，它記錄的 run 也要已匯入。

## 9. CSV

- 編碼 UTF-8 含 BOM（Excel 直接開啟不會亂碼），換行 `\r\n`（Python csv 預設），同原資料夾的 `save_csv`。
- 值的寫法：`None` 與 NaN 為空字串，布林為 `True` / `False`，浮點數為 Python 的 `repr`（例：`0.9166534770539368`）。
- 欄位與順序在各步驟的 `docs/steps/<步驟>.md`。
