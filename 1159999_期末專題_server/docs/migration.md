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
| `S10/train.py` | `steps/train.py` + `adapters/gsplat.py` | M3 |
| `S12/cleanup.py`、`S11/evaluate.py`、`S14/export.py`、`S11/dense.py` | `steps/cleanup.py`、`evaluate.py`、`export.py`、`dense.py` | M3 |
| `tools/sfm_sweep.py`、`tools/train_sweep.py` | `tools/` | M5 |
| `web/index.html` | `web/index.html` | M3 |
| （沒有）`run_pipeline.py` | `pipeline/`、`gs3d pipeline run` | M4 |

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
| `rig.yaml`、`board.yaml` | 原樣複製（`config check` 會顯示 SHA-256） | Pi 重新標定後由使用者複製更新 |
