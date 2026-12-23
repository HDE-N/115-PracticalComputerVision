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
| sfm_sweep | `08_sweep` | preprocess（實驗步驟，M5；內容見第 12 節） |
| align | `09_align` | sfm |
| train | `10_train` | align |
| train_sweep | `10_sweep` | align（實驗步驟，M5；內容見第 12 節） |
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
  "environment": {"python": "3.12.16", "platform": "Linux-…", "hostname": "<主機名稱>"},
  "config": {"hash": "<sha256>", "sources": {"params": {"path": "configs/params.yaml", "sha256": "…"}},
             "overrides": ["params.cleanup.max_scale_m = 0.05"]},   // hash = 驗證後整份設定的雜湊
  "tools": {},                         // 步驟填入外部工具版本，例：{"colmap": "4.2.1"}
  "error": null,                       // status = error 時的錯誤訊息
  "pid": 12345,                        // M4：執行這個 run 的行程（判斷 interrupted 用）
  "adopted": null                      // M4：`gs3d runs adopt` 事後採用時 {"time": "…", "previous_latest": "run_…" 或 null}
}
```

- M6e：流程自動採用未達品質門檻的 run 時，`adopted` 另有 `"by": "pipeline"`、`"failed_checks": ["…"]`
  （使用者以 `gs3d runs adopt` 採用時沒有這兩個鍵，同 M6e 之前）。

- `pid`、`adopted` 是 M4 新增的欄位（第 1 版內新增，不改版本號）；M3 之前的 run 沒有這兩個欄位，照樣能讀。
- preprocess 合併多段錄影（M6d）時 `upstream.ingest` 的 `run` 是逗號連接的各段 run、`path` 是第一個，
  另有 `runs: [{run, path, imported}, …]`；`options.input_run` 也是逗號連接。
- **interrupted**（只在讀取時判斷，不寫回檔案）：`status` 是 running，`environment.hostname` 是目前這台主機，
  但 `pid` 已經不存在 → 行程被強制結束（kill -9、斷電）。`gs3d runs list`、`gs3d catalog` 顯示為 `interrupted`。
  其他主機的 run 無法判斷，照舊顯示 running。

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
- 行程被強制結束時，檔案會停在 `running`；要判斷是否中斷，用 manifest.json（第 2 節的 interrupted）或 `gs3d catalog`。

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
| `check` | `name`、`ok`、`warn_only`、`detail`；必要條件另有 `required: true`（M6e） |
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
- `required`（M6e）：必要條件的檢查另有 `"required": true`（沒過時下一步的輸入是壞的，流程停止；
  清單見 docs/pipeline.md 第 2 節）。其他檢查沒有這個鍵（= 品質門檻），所以 checks.json 與原版相同。
- `stats.json` 由各步驟定義。慣例：`input_run` 是主要上游 run 的名稱。
- M6c 的新功能只在使用時才加鍵（`crop: auto` 的 `crop_auto`、多物體的 `objects`、export 裁減的 `trim`），
  沒有使用時 stats.json、metrics.json、components.csv 與原版相同（parity 比對鍵名）。說明在各步驟的 docs/steps/。
- M7b：場景 `type: room` 的 `crop: auto` 用教室的做法，`crop_auto` 的鍵不同（`method: room`、`xz_percentile`、
  `y_percentile`、`margin_m`、`n_outside_xz`、`reach_m` 等；見 docs/steps/cleanup.md）；物品場景的鍵不變。
- M7c：場景檔有 `train_preset` 時，train 的 stats.json 加 `preset_source`（`scene` 或 `--set`；docs/steps/train.md）。
  config_used.yaml 的 `pipeline.trainer.preset` 是實際用的設定組。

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

M4：以 `gs3d runs adopt` 採用匯入的 run 時，run 本身唯讀，只改 latest.txt，並在本檔加一筆：

```json
{"adoptions": [{"step": "train", "scene": "box_001", "run": "run_20261212_092212",
                "previous_latest": "run_20261213_010351", "time": "2026-12-13T12:00:00"}]}
```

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

## 10. 流程紀錄（M4：`gs3d pipeline run`）

```
workspace/pipelines/<scene>/
├── .lock                          執行中的流程：{"pid", "hostname", "started"}；結束時刪除
└── run_YYYYMMDD_HHMMSS[_n]/       一個流程（接續也寫在同一個資料夾）
    ├── pipeline.json
    ├── status.json
    ├── events.jsonl
    └── pipeline.log               流程層級的 log（各步驟的 log 在各自的 run 資料夾）
```

**pipeline.json**

```json
{
  "schema_version": 1, "scene": "box_001", "run": "run_20261213_120000",
  "created": "2026-12-13T12:00:00", "finished": "2026-12-13T12:45:10",
  "request": {"from": "ingest", "to": "export", "source": "/…/data/box_001/20261202_175718",
              "overrides": ["params.ingest.link_mode=copy"], "verbose": 0},
  "steps": ["ingest", "preprocess", "sfm", "align", "train", "cleanup", "evaluate", "export"],
  "config_hash": "<sha256>",
  "state": "failed",                 // running | passed | passed_with_warnings | failed | error | interrupted
  "exit_code": 2,                    // 0 全部完成、2 停在必要條件未過、1 錯誤、130 中斷；執行中為 null
  "stopped_at": "train",             // 停在哪一步；全部通過時為 null
  "pid": 12345, "hostname": "<主機名稱>",   // 最近一次執行（或接續）的行程
  "results": {                       // 每一步最近一次的結果；還沒執行到的步驟沒有這個鍵
    "ingest": {"run": "run_…", "status": "passed", "exit_code": 0, "attempt": 1,
               "input_run": null, "started": "…", "finished": "…", "seconds": 12.3},
    "train":  {"run": "run_…", "status": "failed", "exit_code": 2, "attempt": 2, "failed_checks": ["測試視角 PSNR", "訓練時間"], …}
  },
  "attempts": [                      // 第一次執行 + 每次接續
    {"n": 1, "started": "…", "finished": "…", "start_step": "ingest", "skipped": [],
     "pid": 12345, "config_hash": "…", "state": "interrupted", "exit_code": 130},
    {"n": 2, "started": "…", "finished": "…", "start_step": "sfm", "skipped": ["ingest", "preprocess"], …}
  ]
}
```

- `results.<步驟>.status`：`running | passed | warned | failed | error | interrupted`。
  - `input_run`：流程以 `--input-run` 指定的主要上游（本次流程產生的 run）；null = 讀 latest。
  - M6e：`warned` = 只有品質門檻未過，流程已自動採用並繼續（`exit_code` 是步驟的 2，`failed_checks` 列出未過的檢查）；
    `failed` = 必要條件未過，流程停止（`failed_checks` 列出全部未過的檢查）。
  - `state: passed_with_warnings`：全部步驟都執行完，至少一步是 `warned`（流程結束碼 0）。
  - 多段錄影的 ingest 有一段 `warned` 時，`failed_checks` 的每一項前面加該段的 run 名稱（`"run_…：檢查名稱"`）。
- 讀取時的 interrupted 判斷同 manifest（第 2 節）：`state` 是 running、同一台主機、`pid` 已不存在。
- **接續**時一步「已完成」的條件：`results.<步驟>.run` 目前是該步驟的 latest。第一個不符合的步驟從頭重跑，之後的步驟照常執行。
- 多段錄影（M6d）：`--source` 給多個時 `request` 另有 `"sources": [第 1 段, 第 2 段, …]`（`source` 是第一個；
  只有一個來源時沒有這個鍵）。`results.ingest.run` 是逗號連接的各段 run（`"run_A,run_B"`），
  preprocess 的 `input_run` 也是；接續時這些 run 都還在、而且最後一個是 latest 才算完成。
- 鎖檔：同一場景同時只能有一個流程。鎖檔中的 pid 在同一台主機已不存在時視為過期，自動移除。
  鎖檔來自其他主機時無法判斷，要由使用者確認後手動刪除。

**status.json**：第 3 節的欄位，`step` 固定為 `"pipeline"`，另加：

| 欄位 | 說明 |
|------|------|
| `steps_total`、`steps_done` | 本流程的步驟數、已完成（含接續時略過）的步驟數；`progress` = `steps_done / steps_total` |
| `current_step`、`current_run`、`current_path` | 目前執行中的步驟、它的 run 名稱、run 資料夾（相對於工作區）；沒有在執行時為 null |

前端看進度：先讀流程的 status.json，再讀 `current_path` 底下的 status.json（gsplat、COLMAP 的進度在那裡）。

**events.jsonl**：共同欄位同第 4 節，類型：

| type | 其他欄位 |
|------|----------|
| `pipeline_start` | `attempt`、`steps`、`from`、`to` |
| `resume` | `attempt`、`start_step`、`skipped`（略過的步驟） |
| `step_start` | `step`、`run`、`path`、`input_run` |
| `step_end` | `step`、`run`、`status`、`exit_code`、`seconds` |
| `warning` | `message` |
| `error` | `message`、`error_type` |
| `pipeline_end` | `state`、`exit_code`、`stopped_at`、`seconds` |

接續時 `seq` 接著上次的號碼往下編。

## 11. catalog（M4：`gs3d catalog --json`）

給前端的總表：場景、各步驟的 run、主要指標與產出、網頁模型、流程。只讀取，不寫任何檔案（`--output` 除外）。

```json
{
  "schema_version": 1, "generated": "2026-12-13T12:00:00",
  "root": "/…/1159999_期末專題_server", "workspace": "/…/workspace",
  "scenes": [{
    "name": "box_001", "has_config": true, "config_error": null,
    "type": "object", "description": "…", "measured": {"object_dims_mm": [210, 140, 105], "objects": null},
    "viewer": {"camera_up": [0, 1, 0], "position": [0.45, 0.35, 0.45], "look_at": [0.0, 0.02, 0.0]},
    "steps": [{
      "step": "train", "title": "3DGS 訓練", "dir": "10_train", "experimental": false, "latest": "run_…",
      "runs": [{
        "run": "run_…", "path": "runs/10_train/box_001/run_…", "status": "failed", "exit_code": 2,
        "created": "…", "imported": false, "is_latest": true, "adopted": true,
        "failed_checks": ["測試視角 PSNR", "訓練時間"], "error": null,
        "metrics": {"psnr": 22.44, "ssim": 0.897, "num_gaussians": 3116088},
        "outputs": [{"path": "runs/10_train/box_001/run_…/point_cloud.ply", "kind": "gaussians", "bytes": 737000000}]
      }]
    }],
    "web_model": {"splat": "web/assets/box_001.splat", "splat_bytes": 46048512, "config": "web/assets/box_001.json",
                  "export_run": "run_…", "created": "…"},
    "pipelines": [{"run": "run_…", "state": "passed", "exit_code": 0, "stopped_at": null,
                   "steps": ["ingest", "…"], "created": "…", "finished": "…", "path": "pipelines/box_001/run_…"}]
  }]
}
```

- 場景：`configs/scenes/`（不含 `_` 開頭的範本），加上工作區有 run 但沒有設定檔的場景（`has_config: false`）。
  設定檔驗證失敗時 `config_error` 是錯誤訊息，其他欄位照樣列出。
- `steps`：`runtime/layout.py` 的全部步驟（含 dense 與實驗工具），沒有任何 run 的步驟不列。
- 路徑：run 與產出相對於**工作區**；`web_model` 相對於**專案根目錄**（同第 8 節）。匯入的 run 用工作區內的符號連結路徑。
- `metrics`：`StepInfo.metrics` 列的 stats.json 鍵（`a.b` 表示巢狀），stats.json 沒有該鍵時省略。
- `outputs`：`StepInfo.outputs` 列的檔案（可用 `*`），只列存在的；資料夾的 `bytes` 為 null。
  `kind`：`image`（檢查圖）、`table`（CSV）、`data`（JSON）、`text`（Markdown）、`gaussians`（3DGS 模型 PLY）、
  `point_cloud`、`mesh`、`model`（COLMAP 模型資料夾）、`folder`、`web`（.splat、網站）。
- `adopted`：manifest.json 的 `adopted`，匯入的 run 看 imports.json 的 `adoptions`。
- `measured`：驗證後的場景設定，M6c 起多 `objects`（多物體 `[{name, dims_mm}]`，沒有時為 null）。
- `web_model`：`<params.export.web_dir>/assets/<scene>.splat` 與 `.json`；不存在時為 null。

## 12. sweep_state.json（M5：實驗步驟 sfm_sweep、train_sweep）

實驗步驟的 run 資料夾內，記錄各設定組的狀態與對應的 run。每組結束就重寫一次，中斷後以 `--resume <sweep run>` 接續。
格式與原資料夾 `tools/sfm_sweep.py`、`tools/train_sweep.py` 相同，原版的 sweep run 可以直接接續。

```json
{
  "order": ["bilagrid", "bilagrid_aa"],
  "presets": {
    "bilagrid": {"status": "done", "s10_run": "run_…", "exit_code": 2, "minutes": 27.0, "source": "this sweep",
                 "pid": 12345}
  }
}
```

- `order`：本次的設定組順序（`--presets` 或 `params.sfm_sweep.presets` / `params.sweep.presets`）。
- `status`：`done`（完成，可以比較）、`failed`（子行程錯誤或沒有產出）、`skipped`（硬碟空間不足，另有 `reason`）。
- sfm_sweep 每組：`s8_run`（sfm run）、`s9_run`（align run）、`s8_exit`、`s9_exit`、`minutes`。
- train_sweep 每組：`s10_run`（train run）、`exit_code`、`minutes`。
- `source`：`this sweep`、`resume <sweep run>`、`reuse`（train_sweep 的 `--reuse`）。sfm_sweep 在 M5 才有這個欄位。
- `pid`（train_sweep）、`s8_pid` / `s9_pid`（sfm_sweep）（M5）：該組子行程的 pid；新建的 run 以 manifest.json 的 `pid`
  與它比對。原版沒有這些欄位。
- 鍵名 `s8_run`、`s9_run`、`s10_run` 沿用原版（原版的步驟編號），以便接續原版的 sweep run。
- 結束碼 `-1` 表示子行程沒有正常啟動或執行時發生例外（同原版）。

## 13. 錄影 session（M6a：ingest 的輸入）

Pi 專案 P3 的格式（`../1159999_期末專題_pi/PLAN.md` 第 8.3 節；Pi 端為準，這裡列出 ingest 用到的部分）：

```
<session>/
  session.json            mode: "video"、scene、session、profile、t0_ns、segment_s、clock（v4l2_buffer / monotonic）、
                          clock_check、stream{width,height,fps}、cameras[{id,name,device,opened_size}]、
                          controls.cam<i>.readback.focus_absolute
  session_summary.json    錄影程式正常結束時才有
  seg_NNNN/
    cam<i>.mjpeg          JPEG 原始 bytes 依序相接（EOI 之後補的 0 保留）
    cam<i>.csv            frame,t_ns,t_read_ns,offset,bytes（t_ns 是採用的時間戳，兩台同一個時鐘）
    segment.json          cameras.cam<i>.frames、ended、throttled_seen_hex、undervoltage_checks…；片段正常結束時才有
    SHA256SUMS            路徑相對於片段資料夾；片段正常結束時才有
```

- 片段編號 = 資料夾名稱 `seg_` 後的數字；編號連續的片段視為相鄰（之間的間隔算掉幀），不連續的視為空檔。
- 停電時最後一段沒有 `segment.json`、`SHA256SUMS`，`.csv` 最後一列可能寫一半，`.mjpeg` 可能比索引短；
  ingest 只用索引在檔案長度內、欄位完整的影格。

## 14. images.csv（M6a：影像清單）

preprocess 輸出（兩種模式都有）。sfm 讀取並存一份為自己 run 的 `input_images.csv`（sfm 的 `images.csv` 是原版的
註冊結果，格式不同）；align 從 sfm run 讀取並同樣存一份為 `input_images.csv`（M6b），train 從 align run 讀取，
判斷是否為錄影（每列都沒有 `group` = 錄影，`core/image_table.is_video`）。
下游依這份清單辨認影像，不從檔名推斷組或時間。

```
file,cam,t_s,group,segment,frame,session
cam0/group_00001.jpg,0,0.000000,group_00001,,,                  ← 照片模式
cam0/000123456.jpg,0,123.456000,,3,1234,20261214_140136          ← 錄影模式
```

| 欄位 | 照片模式 | 錄影模式 |
|------|----------|----------|
| `file` | 相對於 `images/`，也是 COLMAP 的影像名稱 | 同左；檔名 = 合併時間軸上的毫秒（`t_s` × 1000），補零到 9 位 |
| `cam` | 相機編號 | 同左 |
| `t_s` | `t_wall` − 全部影像中最早的 `t_wall`（沒有時空白） | (`t_ns` − `t0_ns`) / 1e9 + 該段的位移（M6d） |
| `group` | 組名 | 空白 |
| `segment`、`frame` | 空白 | 片段編號、片段內序號（各段自己的編號） |
| `session` | 空白 | 錄影 session 名稱（M6d） |

- 一般 CSV 寫法（UTF-8 不含 BOM、`\n` 換行、浮點數 6 位小數），依 `file` 排序；先寫暫存檔再改名。
- 沒有 `images.csv` 的 run（匯入的原版 run、M6a 之前的 run）：依 `images/cam<i>/<名稱>.jpg` 重建，`group` = 檔名主幹，
  `t_s` 空白（`steps/_runs.image_table_of`）；結果與原本依檔名分組相同。
- 多段錄影（M6d，2026-12-15）：preprocess 一次讀幾個 ingest run 時，第 k 段的位移 =
  第 k 段 `session_summary.started` − 第一段的 `started`（秒；第一段為 0，單段時與 M6d 之前相同）。
  各段時間不可重疊。下游依 `session` 欄區分各段：sfm 依時間配對只在同一段內、train 的整段留出每段各自切。
- 沒有 `session` 欄的 `images.csv`（M6d 之前的 run）視為單段，`session` 空白。

## 15. 桌面高度（M6a：board.yaml 的 thickness_mm）

- `configs/board.yaml` 的 `thickness_mm`：板子厚度（mm，預設 0）。
- `params.evaluate.table_y_m`：
  - 有填數值時照用（場景可覆寫）。
  - `null`（預設）時，`align.mode: charuco` 的場景用 −`thickness_mm` / 1000（板面是 y = 0，桌面比板面低一個板厚），
    `align.mode: none` 用 0。
- evaluate、dense 都經由 `steps/_runs.table_y_of` 取得，並在 log 與 evaluate 的 summary.md 寫出來源。

## 16. test_views.txt（M6b：train 的測試清單）

train run 輸出（兩種模式都有，`--dry-run` 也有），每行一個測試視角的 COLMAP 影像名稱（align 模型中的原名，例
`cam0/group_00001.jpg`），依攤平後的檔名排序；UTF-8、`\n` 換行。

- 照片模式：每 `test_every` 張取 1 張（同 gsplat、同原版）。
- 錄影模式：整段留出的測試影格（docs/steps/train.md）。train 的 `dataset/` 中的檔名是重新命名後的
  `<序號 6 位>__<攤平的原名>`，清單仍寫原名。
- cleanup、export、train_sweep、dense 經 `steps/_runs.views_of_train` 讀取；名稱不在 align 模型中時結束碼 1。
  沒有這個檔的 train run（匯入的原版 run、M6b 之前的 run）依 stats.json 的 `test_every` 重算。

## 17. 網頁的工作紀錄（M8b：`workspace/jobs/`）

網頁介面（`gs3d serve`）送出的每個工作一個資料夾 `workspace/jobs/job_YYYYMMDD_HHMMSS[_n]/`，只增不刪（M8b 決定 6）。
狀態分成幾個檔案，各由一方寫入（原子寫入），不會互相覆蓋：

| 檔案 | 寫入者 | 內容 |
|---|---|---|
| `job.json` | 網頁伺服器，建立時 | `schema_version`、`job`、`kind`（`pipeline` / `resume` / `step` / `adopt`）、`scene`、`step`、`dry_run`、`queued`（是否排隊）、`args`（`gs3d` 之後的參數）、`command`（給人看的一行指令）、`cmd`（實際執行的指令：`<python> -m gs3d_pipeline --root … --workspace … <args>`）、`cwd`（專案根目錄）、`created` |
| `started.json` | 網頁伺服器，開始執行時 | `pid`（包裝程式，也是 process group 的編號）、`started`、`hostname` |
| `result.json` | 包裝程式（`webui/jobrun.py`），`gs3d` 結束時 | `exit_code`（被訊號結束時為 128 + 訊號編號）、`finished`、`seconds` |
| `stop.json` | 網頁伺服器，按「停止」時；送 SIGTERM 時再更新一次 | `requested`、`requested_ts`（epoch 秒）、`sigterm`（30 秒後送出 SIGTERM 的時間；沒送為 null） |
| `cancelled.json` | 網頁伺服器，排隊中取消時 | `cancelled` |
| `output.log` | 包裝程式 | `gs3d` 的終端機輸出（stdout + stderr） |

**狀態**（讀取時由檔案推得）：
- `cancelled`：有 `cancelled.json`；
- `finished`：有 `result.json`（結束碼 0 通過、2 未達門檻、1 錯誤、130 中斷、143 被 SIGTERM 結束）；
- `running`：有 `started.json`，程序還在（`/proc/<pid>/cmdline` 含工作資料夾名稱，避免 pid 被重複使用時誤判）；
- `lost`：有 `started.json`，但程序已不存在、沒有 `result.json`（例：伺服器關機）；
- `queued`：其他。

試跑與採用不排隊：網頁伺服器直接執行、等它結束，一樣寫 `started.json`、`result.json`、`output.log`。

M8c：從 Pi 下載的工作 `kind` 為 `fetch`（`step` 為 null），有自己的佇列。

## 18. 從 Pi 下載與場景檔備份（M8c）

**`workspace/incoming/<場景>/`**：
- `<session>/`：從 Pi 下載完成的 session，內容與 Pi 上 `<data_root>/<video|photo>/<場景>/<session>/` 相同（rsync，只增不刪）；
- `.partial_<session>/`：下載中或中斷的 session（完成才改名）。`.` 開頭的資料夾 ingest、網頁、`gs3d pi list` 都不列。
- 新網站用現有的錄影建立另一個場景時（M11b），`incoming/<新場景>/<session>/` 是原本檔案的硬連結；`session.json` 是新的檔案：
  `scene` 改成新名稱，多一個 `copied_from`（`<原場景>/<session>`）。照片的 `SHA256SUMS` 也只換 `session.json` 那一行。
- 新網站的下載紀錄在 `workspace/fetch/job_*/`，格式同第 17 節；錄影的檢查結果在 `workspace/cache/intake/`（可以刪除，會重新檢查）。

**`workspace/cache/quality/<場景>/<export run>.json`**（M11c，`webui/quality_map.py`；可以刪除，重新執行就會產生）：
- `runs`：用了哪些 run；`grid`：`cell_m`、`origin_xz`、`nx`、`nz`、`floor_y`（公尺，S9 座標）。
- `cells[]`：`i`（z 方向）、`j`（x 方向）、`points`、`size_mm`、`density`（每平方公尺）、`board_m`、`photos`、`distance_m`、
  `span_deg`、`error`、`detail`、`samples`；沒有資料時 null。
- `rings[]`：依離標定板的距離；`validation`：等級相關（`links`）與依點的大小分四等份（`quarters`）。
- 檔案裡沒有等級：網頁讀取時才由 `map_view()` 分（界線在 `GRADES`）。同一個資料夾的 `<export run>.log` 是從網站計算時的輸出。

**`gs3d pi list --json`**：
```json
{
  "pi": {"host": "…", "data_root": "/mnt/ssd/3dgs_capture", "ok": true, "error": null},
  "remote": [
    {"kind": "video", "scene": "table_001", "session": "20261214_140136", "created": "…", "profile": "object",
     "groups": 0, "segments": 5, "incomplete": 0, "duration_s": 247.2, "bytes": 3358810112,
     "ended": true, "open": false, "downloadable": true, "reason": null, "local": true, "partial": false}
  ],
  "local": [
    {"scene": "table_001", "session": "20261214_140136", "mode": "video", "scene_in_json": "table_001",
     "profile": "object", "created": "…", "cameras": 2, "duration_s": 247.2, "segments": 5, "groups": 0,
     "bytes": 3358810112, "ended": true, "has_scene_config": true,
     "ingested": [{"run": "run_…", "status": "passed", "is_latest": true}]}
  ]
}
```
- `remote`：Pi 網頁 `/api/files` 的 session（`kind` 為 photo / video / calib），加上：
  - `downloadable`：photo / video、已結束、不是正在錄；不能下載時 `reason` 說明；
  - `local`：伺服器上已有 `incoming/<場景>/<session>/`；`partial`：有 `.partial_<session>/`。
- `local`：伺服器上的 session；`ingested` 是 ingest run 的 stats.json 中 `scene`、`session` 相同的 run。
- 讀不到 Pi（沒設定 `pi.host`、Pi 網頁沒開、逾時）：`pi.ok` 為 false、`pi.error` 說明，`remote` 為空清單。

**場景檔的備份**：網頁修改場景檔前，舊檔複製到 `workspace/config_backups/scenes/<場景>/<YYYYMMDD_HHMMSS>.yaml`
（不進 git；全部保留）。網頁刪除場景檔（PLAN.md 第 5.17 節）時，檔案移到同一個資料夾的
`<YYYYMMDD_HHMMSS>_deleted.yaml`。同一秒已有同名檔時加 `_2`、`_3`…。

## 19. 部署紀錄（M8d：`gs3d deploy`，docs/deploy.md）

**`<target_dir>/gs3d_deploy.json`**（目前狀態；每次部署整個檔原子寫入）：
```json
{"schema_version": 1,
 "scenes": {
   "table_001": {"run": "run_20261215_224916", "deployed": "2026-12-16T12:00:00", "bytes": 44096960,
                 "files": 4, "description": "桌上的物體", "url": "https://…/table_001/"}}}
```
- `bytes`、`files`：`<target_dir>/<場景>/` 的大小與檔案數；`url`：沒有 `base_url` 時為 null。
- 首頁 `index.html`（gs3d 產生的，含 `<meta name="generator" content="gs3d-deploy-index">`）依這個檔列出場景。

**export run 的 `deploys.jsonl`**（部署歷史；每次部署附加一行）：
```json
{"deployed": "2026-12-16T12:00:00", "target_dir": "/home/…/gs3d-pages", "scene": "table_001", "url": "https://…/table_001/", "bytes": 44096960}
```

## 20. 教室的房間量測與可走範圍（M7d：evaluate 的教室模式，docs/steps/evaluate.md）

**metrics.json / stats.json 的 `room`**（只有場景 `type: room` 時；此時 `object` 為 null）：
```json
{"length_m": 8.02, "width_m": 6.01, "height_m": 3.00, "yaw_deg": 10.0, "floor_y_m": -0.0024, "ceiling_y_m": 2.998,
 "center_xz_m": [0.1, -0.2], "corners_xz_m": [[…], […], […], […]], "percentile": [1.0, 99.0],
 "n_gaussians": 1234567, "n_wall": 456789, "measured_m": [8.0, 6.0, 3.0], "err_pct": [0.25, 0.17, 0.0],
 "walkable": {"cell_m": 0.05, "nx": 210, "nz": 170, "n_cells": 12000, "area_m2": 30.0, "n_obstacle": 9000,
              "n_cameras": 1554, "camera_free_ratio": 0.97, "clearance_m": 0.25}}
```
- `yaw_deg`：牆的方向（align 座標 x 軸轉到房間長邊或短邊的角度，−45°～+45°）；`corners_xz_m`：量到的房間方框四角。
- `measured_m`：場景檔的 `measured.room_dims_m`（沒有時 null）；`err_pct`：長、寬、高的誤差（長寬依大小配對；沒有實測值時 null）。
- 計算失敗（不透明高斯不足）時 `room` 為 null。

**`walkable.json`**（evaluate run；M7e 的網頁碰撞用）：
```json
{"schema_version": 1, "scene": "room_001", "cell_m": 0.05, "origin_xz": [-5.1, -4.1], "nx": 210, "nz": 170,
 "floor_y": -0.0024, "clearance_m": 0.25, "evaluate_run": "run_…", "cleanup_run": "run_…",
 "rows": ["000111…", "…"]}
```
- `rows[i][j]`（`1` = 可走）是 z 第 i 列、x 第 j 行的格子，範圍 x ∈ [origin_x + j·cell, origin_x + (j+1)·cell)、
  z ∈ [origin_z + i·cell, origin_z + (i+1)·cell)；align 的公尺座標。共 `nz` 列，每列 `nx` 個字元。

## 21. 教室的網頁設定（M7e：export 的教室場景，docs/steps/export.md）

**網頁設定 `<scene>.json` 的教室鍵**（只有場景 `type: room` 時；物品場景沒有這四個鍵）：
```json
{"type": "room",
 "room": {"length_m": 8.02, "width_m": 6.01, "height_m": 3.0, "yaw_deg": 10.0, "floor_y_m": -0.0024,
          "measured_m": [8.0, 6.0, 3.0]},
 "walk": {"file": "room_001_walkable.json", "floor_y": -0.0024, "eye_height_m": 1.5, "speed_mps": 1.2, "fov_deg": 60.0,
          "evaluate_run": "run_…", "crop_xz": [[-5.0, -4.0], [5.0, 4.0]]},
 "tour": [{"name": "講台", "position": [0.0, -3.5], "look_at": [0.0, 1.2, 0.0]}]}
```
- `room`：evaluate 的 `metrics.json` 的 `room`（取這幾個鍵）；沒有量到房間或沒有 evaluate 時 null。
- `walk.file`：`assets/` 裡的可走範圍（`walkable.json` 的複本，格式同第 20 節）；沒有時 null。
  `walk.floor_y`：`walkable.json` 的 `floor_y`；沒有時用 board.yaml 推得的地板高度。
  `walk.crop_xz`：場景裁切框的 x、z 範圍 `[[x_min, z_min], [x_max, z_max]]`（沒有可走範圍時網頁只限制在這裡面；沒有框時 null）。
  `walk.evaluate_run`：用到的 evaluate run（沒有時 null）。
- `tour`：場景檔 `viewer.tour`（沒有時空清單）；`position` 是地板上的 x、z（高度用眼睛高度）。

**`site/`**：教室場景有可走範圍時多 `assets/<scene>_walkable.json`（部署時一起複製）。

## 22. B0397 照片 session（M9a：ingest 的輸入）

Pi 專案 P5b 的格式（`../1159999_期末專題_pi/PLAN.md` 第 10.13 節；Pi 端為準，這裡列出 ingest、preprocess 用到的部分）：

```
<session>/
  session.json            format_version: 2（沒有這個欄位 = USB 相機）、camera: "B0397"、mode: "scene"、scene、session、profile、
                          quad{size [寬, 高], tile [寬, 高], bit_depth, frame_duration_us, expected_fps, jpeg_quality,
                               tiles{"<RX>": [列, 行]}, display_rotation{"<RX>": 0 | 90 | 180 | 270},
                               colour_space（Pi P6 起，"sYCC" = 亮度 0–255；沒有這個欄位 = P6 之前，亮度 16–235）}、
                          cameras[{id: 0–3, name: "RX<i>", tile: [列, 行], rect: [x, y, 寬, 高]}]、
                          controls{wanted, readback, mismatch}（4 顆共用）
  session_summary.json、SHA256SUMS、notes.txt：同 USB
  group_xxxxx/
    quad.jpg              4 合 1 原始 JPEG（Pi 的編碼器輸出，品質 90、YUV 4:2:0）
    group.json            frames[{cam: "quad", file: "quad.jpg", t_mono, t_wall, t_sensor, bytes, raw_mjpeg}]、
                          controls_wanted、controls_readback{ExposureTime, AnalogueGain, ColourGains, Lux, ColourTemperature}
                          （讀不到時 null）、throttled、temp_c、time、retake、retake_reasons（沒有 skew_ms、focus_readback）
```

- 相機 `cam<i>` = `cameras` 中 `id` 為 i 的那一格（`rect`，x、y 是左上角）；`quad.tile` = `quad.size` 的一半。
- `display_rotation` 是順時針角度，只用於顯示（Pi 的畫面、ingest 的縮圖總覽）；切出的格不轉正。
- 上下兩排約差一幀（Pi PLAN 第 10.8 節）；照片拍攝時 rig 不動，不處理（錄影在 M9c 處理）。
- ingest 的 `manifest.csv` 多一欄 `crop`（`x,y,寬,高`，同 `rect`）；preprocess 依它切格（docs/steps/preprocess.md 第 1 節）。
- M9b：ingest stats 的 `quad.tiles`、preprocess stats 的 `tiles` 記 session 的 4 格位置（`{"<RX>": [列, 行]}`），
  sfm 用它和 rig.yaml 標定時的 `tiles` 比對（第 23 節）。M9b 之前的 run 沒有這個鍵 → 不算已標定，重跑 ingest、preprocess。

## 23. B0397 的 rig.yaml 與場景的 rig_file（M9b）

Pi 專案 P5c 寫入的設定檔（`pi_rig/calib.py` 的 `_quad_profile`；`../1159999_期末專題_pi/PLAN.md` 第 10.14 節）。
USB 的設定檔（沒有 `camera` 鍵）格式不變。

```
profiles.<設定檔>:
  calibrated、source、passed：同 USB
  camera: B0397                       USB 的設定檔沒有這個鍵
  image_size: [2028, 1520]            格的大小
  tiles: {0: [列, 行], …}             標定時 4 格的位置（session.json 的 quad.tiles）
  cameras.<0–3>: model（FULL_OPENCV）、params、image_size、rms_px、n_images、coverage、
                 display_rotation、suggested_display_rotation（只記錄）、
                 cam_from_rig {R, t}：P_cam = R · P_rig + t（公尺）；rig 座標 = cam0；
                 cam1–cam3 各是它和 cam0 那一對的外參（不串接）。沒有 focus_absolute
  stereo_rms_px、baseline_m、baseline_measured_mm、baseline_err_pct：{1: …, 2: …, 3: …}（另一顆為鍵；USB 是數字）
```

- 標定比對（ingest、sfm 共用 `core/rig.py` 的 `select_rig_profile`）：設定檔的 `camera` 和 session 相同
  （沒有 = USB）、B0397 時 `tiles` 相同、有所有相機、解析度相同、`passed`。不符就不固定內參，警告原因。
- align 的相機間距：B0397 cam0 和每一顆各一項檢查（只警告）；stats 的 `baselines` 與 `baseline_err_pct`
  見 docs/steps/align.md。
- **場景的 `rig_file`**（`configs/scenes/<場景>.yaml`，選填）：`configs/` 底下的相對路徑，這個場景改讀那一份 rig.yaml；
  省略或 null = `configs/rig.yaml`。路徑要在 `configs/` 內、檔案要存在，否則設定錯誤（結束碼 1）；
  `--set scene.rig_file` 報錯（rig.yaml 在 --set 之前就讀了）。manifest.json 的 `config.sources.rig` 記實際讀的檔案。
  例：table_001 → `rig_history/rig_20261214.yaml`、box_001 → `rig_history/rig_20261202.yaml`（USB 的標定），
  `configs/rig.yaml` 放最新的 B0397 標定。
  - 2026-12-22 起（PLAN.md 第 5.28 節）：網頁新建的場景一律寫明 `rig_file`；ingest 比對 `session.json` 的 `rig_state`
    （拍攝當時的標定時間）和設定檔的 `calibrated`，不同時停止。手動複製範本時也請寫明，不要留 null。

## 24. B0397 錄影 session（M9c：ingest 的輸入）

Pi 專案 P5d 的格式（`../1159999_期末專題_pi/PLAN.md` 第 10.15 節；Pi 端為準）。`session.json` 的版面欄位同第 22 節：

```
<session>/
  session.json            mode: "video"、format_version: 2、camera: "B0397"、scene、session、profile、segment_s、
                          clock（"sensor" | "monotonic"）、clock_check{frames, ok, reason, lag_ms_median, lag_ms_range}、
                          t0_ns（按下開始的時間）、quad{…, frame_duration_us, expected_fps}、cameras[{id, name, tile, rect}]、
                          controls（4 顆共用）、rig_state、rig_file（Pi P6 起："rig.yaml" 或 null）
  rig.yaml                Pi P6 起：開始錄影時的標定（格式見第 23 節）。只供取用與核對，伺服器仍讀場景的 rig_file
  session_summary.json、notes.txt：同 USB（cameras 的鍵是 "quad"）
  seg_NNNN/
    quad.mjpeg            4 合 1 JPEG 依序相接（Pi 的編碼器輸出，原始 bytes）
    quad.csv              frame,t_ns,t_read_ns,offset,bytes（t_ns = 感光元件時間；第 1 段開頭可能有早於 t0_ns 的影格）
    segment.json          cameras{"quad": {frames, fps, drops, drop_ratio, max_gap_ms, gap_from_prev_ms, queue_dropped,
                          restarts, controls_mismatch, md_missing}}、temp_max_c、throttled_seen_hex、undervoltage_checks、events
    SHA256SUMS
```

- 一個 4 合 1 串流：沒有「兩台」的時間差與重疊；4 格的時間都用該張 4 合 1 的 `t_ns`（PLAN.md 第 5.25 節決定 1）。
- 下排（cam2、cam3）比上排晚約一幀（`quad.frame_duration_us`，Pi PLAN 第 10.8 節）；錄影不用 rig，只影響兩項只警告的檢查。
- ingest 的 `manifest.csv`：每張影格 4 列（cam 0–3，同一個 offset / bytes），多一欄 `crop`；`segments.csv` 的 cam 是 `quad`。
- preprocess：整張 4 合 1 一起挑，`images/cam<i>/<t_ms>.jpg` 4 格同名（docs/steps/preprocess.md 第 2 節「B0397」）。
