# 原資料夾 → 本專案的對照

原資料夾：`../1159999_期末專題/`（凍結，只讀）。各模組移植完成時，在「狀態」欄註明階段與驗收結果。

## 1. 程式

| 原資料夾 | 本專案 | 狀態 |
|----------|--------|------|
| `common/core/step.py` | `runtime/context.py`（StepContext）、`runtime/commands.py`（外部指令）、`runtime/checks.py`、`steps/base.py`、`cli.py` | M0 |
| `common/core/io_utils.py` | `runtime/io.py`、`runtime/run.py`、`runtime/layout.py`、`runtime/paths.py`、`runtime/logs.py`、`config/loader.py` | M0（影像讀寫在 M1 移到 `core/images.py`） |
| （沒有） | `runtime/manifest.py`、`runtime/events.py`（manifest / status / events）、`config/schema.py`、`diagnostics.py`（gs3d doctor） | M0 |
| `common/core/geometry.py`、`charuco.py`、`gs_ply.py`、`knn.py`、`measure.py`、`pointcloud.py`、`plots.py`、`views.py` | `core/` 同名模組 | M1（變更見 PLAN.md 第 5.1 節） |
| `common/core/colmap_txt.py` | `core/colmap_model.py`（另加 BIN 讀取） | M1 |
| `common/core/gs_render.py` | `core/render.py` | M1 |
| `S14/export.py` 的 .splat 編碼 / 解碼 | `core/splat.py` | M1 |
| `common/core/io_utils.py` 的 `imread` / `imwrite` | `core/images.py` | M1 |
| `common/core/colmap_cli.py`、`S8/sfm.py` 的指令組合 | `adapters/colmap.py`（`SfmCommands`：不執行就能列出全部指令） | M2（指令與原版 run.log 逐字相同） |
| `S6/ingest.py`、`S7/preprocess.py`、`S8/sfm.py`、`S9/align.py` | `steps/ingest.py`、`preprocess.py`、`sfm.py`、`align.py` | M2（parity 相同；工作區 sfm 0.803 px、align 通過門檻） |
| `S6`、`S7` 的檔案檢查與清晰度量測 | `core/capture.py` | M2 |
| `S8` 的資料庫讀取、外參檢查、sequential 配對清單 | `core/colmap_db.py`、`core/rig.py` | M2 |
| `S9` 的角點三角化、模型轉換 | `core/alignment.py` | M2 |
| `S6`–`S9` 的圖（縮圖總覽、剔除影像、相機軌跡、對齊檢查） | `core/plots.py` | M2 |
| `S10/train.py` | `steps/train.py` + `adapters/gsplat.py`（`TrainPlan`：不執行就能列出訓練指令） | M3（指令與原版逐字相同；工作區 PSNR 22.44 dB，原版 22.55） |
| `S12/cleanup.py`、`S11/evaluate.py`、`S14/export.py`、`S11/dense.py` | `steps/cleanup.py`、`evaluate.py`、`export.py`、`dense.py` | M3（parity 相同；工作區 cleanup → export 通過門檻） |
| `S11/dense.py` 的 COLMAP 指令 | `adapters/colmap.py`（`DenseCommands`） | M3 |
| `S10` 的 `gpu_info`；各步驟的 `torch.cuda.is_available()` | `core/gpu.py` | M3 |
| `S10`、`S12`、`S14`、`dense` 的圖 | `core/plots.py`（S12 與 S14 的比較圖合併，標籤當參數） | M3 |
| `common/core/plots.py` 的 `board_outline_of_run`、`views.py` 的 `test_views(s9_run)`、`gs_render.py` 的 `render_mode_of` | `steps/_runs.py` | M3 |
| `tools/sfm_sweep.py`、`tools/train_sweep.py` | 實驗步驟 `steps/sfm_sweep.py`、`steps/train_sweep.py`；共用部分 `steps/_sweep.py`；顏色校正、遮罩外框、裁切、K 縮放 `core/compare.py`；對照圖 `core/plots.py` | M5 |
| `web/index.html` | `web/index.html` | M3 |
| （沒有；原 REFACTOR_PLAN P3-1、P3-2 的 `registry.py`、`run_pipeline.py`） | `runtime/layout.py`（步驟清單，M4 加主要指標與產出）、`pipeline/runner.py`、`pipeline/record.py`、`gs3d pipeline run / status` | M4 |
| （沒有；原 REFACTOR_PLAN P3-4 的 `catalog.py`） | `pipeline/catalog.py`、`gs3d catalog` | M4 |
| （沒有） | `gs3d runs adopt`（事後採用未達門檻的 run） | M4 |

## 2. 執行方式

| 原資料夾 | 本專案 |
|----------|--------|
| `python S12/cleanup.py --scene box_001` | `gs3d run cleanup --scene box_001` |
| `--root <專題資料夾>` | `--root <專案>`、`--workspace <工作區>`（或環境變數 `GS3D_ROOT`、`GS3D_WORKSPACE`） |
| `--input-run`、`--force-latest`、`--no-latest`、`--set` | 相同（`--set` 的值在套用後一樣要通過 schema 驗證） |
| 參數錯誤時結束碼 2（argparse 預設） | 1（2 只代表未達門檻） |
| 設定檔中拼錯的鍵：被忽略 | 執行前報錯，列出鍵的路徑與來源檔案 |
| `output/<NN_步驟>/<scene>/` | `workspace/runs/<NN_步驟>/<scene>/` |
| `data/raw/` | `workspace/data/raw/` |
| `python S10/train.py`（沒有 dry-run） | `gs3d run train --dry-run`：只組指令並以 `simple_trainer.py <策略> --help` 檢查參數名稱，不訓練、不需要 GPU |
| `python S11/dense.py --reuse-dense <run>` | `gs3d run dense --reuse-dense <run>`；另有 `--dry-run`（以 `-h` 檢查 COLMAP 參數名稱） |
| 原資料夾的 run 當上游 | 先 `gs3d runs import`（符號連結）；cleanup / export 讀上游記錄的 align / train run，找不到時提示匯入 |
| 逐一執行 `python S6/ingest.py` … `python S14/export.py` | `gs3d pipeline run --scene … --source …`（品質門檻未過只警告並採用、必要條件未過才停止（M6e），`--resume` 接續；docs/pipeline.md） |
| 未達門檻要採用：重跑並加 `--force-latest` | 另可事後 `gs3d runs adopt --step <步驟> <run>`（不必重跑） |
| `python tools/sfm_sweep.py --scene box_001 [--presets …]` | `gs3d run sfm_sweep --scene box_001 [--presets …] [--resume <sweep run>]`（`--resume` 為 M5 新增） |
| `python tools/train_sweep.py --scene box_001 [--presets …] [--resume …] [--reuse …]` | `gs3d run train_sweep --scene box_001`（參數相同） |

## 2.2 M5 實驗步驟的行為差異（比較方法、比較表的資料列、sweep_state.json 格式不變）

| 項目 | 原資料夾 | 本專案 |
|------|----------|--------|
| 各組的執行 | 子行程執行腳本路徑（`S8/sfm.py`、`S9/align.py`、`S10/train.py`） | 子行程 `python -m gs3d_pipeline run sfm \| align \| train` |
| 找出各組建立的 run | 執行前後的資料夾差異（同時有其他執行時會抓錯） | manifest.json 的 `pid` 等於子行程的 pid |
| 主要上游 | 每組讀當時的 latest | 第一組執行前解析一次，各組以 `--input-run` 指定同一個 run |
| sfm_sweep 的接續 | 沒有 | `--resume <sweep run>` |
| 用語 | 「盒子區域」 | 「物體區域」（md、log、檢查名稱；CSV 欄名不變） |
| md 標題與欄名 | S8、S9、S10 | sfm、align、train |

## 2.1 M3 步驟的行為差異（數值、檢查、stats 鍵不變）

| 項目 | 原資料夾 | 本專案 |
|------|----------|--------|
| gsplat 參數名稱 | 不檢查 | 訓練與 dry-run 前都以 `--help` 檢查，不符就停止（2026-12-12 使用者決定） |
| 執行 gsplat 的 Python | PATH 上的 `python` | 執行 gs3d 的同一個 Python（`pipeline.python: null`） |
| stats.json 的 `dataset_dir`（train）、`dataset` / `workspace`（dense） | 相對於原資料夾根目錄（`output/…`） | 相對於工作區 |
| 訓練與稠密重建的進度 | 只印在終端機（dense 用 `print`） | 寫進 run.log 與 status.json（`ctx.progress`） |

## 3. 設定檔的差異

數值與原資料夾相同（2026-12-12），只有下列結構差異：

| 原資料夾 | 本專案 | 原因 |
|----------|--------|------|
| `config/` | `configs/` | — |
| `pipeline.yaml` 的 `python: python` | `python: null`（null = 執行 gs3d 的同一個 Python） | 不依賴 PATH 上是哪個 python |
| `pipeline.yaml` 的 `calib_toolkit` | 刪除 | 標定在 Pi 端（原資料夾） |
| `pipeline.yaml` 的 `export.web_dir` | 刪除（只留 `params.yaml` 的 `export.web_dir`） | 原本就只用 params 的值 |
| `params.yaml` 的 `calib` | 刪除 | Pi 端標定的門檻，伺服器不使用 |
| `params.yaml` 的 `ingest.raw_root: data/raw` | 相同，但相對於**工作區** | 資料放在工作區 |
| `config/pi.yaml` | 不複製 | 伺服器不使用 |
| `rig.yaml`、`board.yaml` | 原樣複製（`config check` 會顯示 SHA-256） | Pi 重新標定後由使用者複製更新；2026-12-14 rig.yaml 換成 Pi 專案的新標定，原版存為 `configs/rig_history/rig_20261202.yaml`（parity 測試使用） |
