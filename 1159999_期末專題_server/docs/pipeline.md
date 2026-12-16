# 流程執行：`gs3d pipeline`（M4）

依序執行正式流程的步驟，未達門檻就停止，中斷後可以接續。
每一步的 run 和手動執行 `gs3d run <步驟>` 時完全相同：同樣的資料夾、檔案、latest 規則與結束碼。
計劃與決定見 [PLAN.md](../PLAN.md) 第 5.4 節；檔案格式見 [data_contracts.md](data_contracts.md) 第 10 節。

## 1. 指令

```bash
# 從頭執行（ingest → … → export）
gs3d pipeline run --scene box_001 --source ../1159999_期末專題/data/box_001/20261202_175718

# 同一場景的多段錄影（M6d）：--source 給多次，每段各執行一次 ingest，preprocess 合併
gs3d pipeline run --scene table_001 --source workspace/incoming/table_001/20261214_140136 \
                                    --source workspace/incoming/table_001/20261214_140957

# 只執行一段：--from / --to（前面的步驟讀各自的 latest）
gs3d pipeline run --scene box_001 --from cleanup --to export

# 只做開始前檢查並列出計劃，不建立任何 run
gs3d pipeline run --scene box_001 --source … --dry-run

# 接續該場景最新的流程（或指定流程的 run 名稱）
gs3d pipeline run --scene box_001 --resume
gs3d pipeline run --scene box_001 --resume run_20261213_120000

# 目前狀態（執行中也可以另開終端機看）
gs3d pipeline status --scene box_001 [--run RUN] [--json]

# 未達門檻的 run 在看過數據後採用（設為 latest）
gs3d runs adopt --scene box_001 --step train run_20261213_010351
```

- 步驟順序：ingest → preprocess → sfm → align → train → cleanup → evaluate → export（`runtime/layout.py` 的 `PIPELINE_ORDER`）。
  dense 與實驗工具不在流程中，照舊單獨執行。
- `--set KEY=VALUE` 套用到每一步，同 `gs3d run`。
- 結束碼：0 全部通過；2 停在未達門檻的步驟；1 錯誤（含開始前檢查失敗）；130 Ctrl+C。

## 2. 執行方式

- 同一個 Python 行程內依序執行各步驟（`steps/base.py` 的 `execute_step`）。gsplat 訓練與 COLMAP 照舊是子行程。
- 設定在開始前載入並驗證一次；每一步都用同一份設定。
- 每一步結束後釋放 PyTorch 的 GPU 快取（`core/gpu.py` 的 `release_cuda_cache`）。
- **上游**：主要上游在本次流程中有執行時，以 `--input-run` 指定本次產生的 run（不讀 latest）；
  不在本次範圍內時讀 latest。其他上游（例：cleanup 讀 train 記錄的 align run）照各步驟原本的規則。
- **停止**：
  - 結束碼 2（未達門檻）：停止。畫面列出未通過的檢查與接續的方法。
  - 結束碼 1、130：停止。
- **多段錄影**（M6d，2026-12-15）：`--source` 給多次時，ingest 依給的順序對每段各執行一次（各自一個 run），
  任一段未通過就停止；preprocess 以逗號連接的 `--input-run <run1>,<run2>,…` 讀全部
  （docs/steps/preprocess.md 第 2 節「多段錄影」）。
  - 流程紀錄 `pipeline.json` 的 `request.sources` 列出全部來源（`request.source` 照舊是第一個；
    只有一個來源時沒有 `sources`，同 M6d 之前）；`results.ingest.run` 是以逗號分隔的全部 run。
  - 接續時 ingest 視為已完成的條件：這些 run 都還在，而且最後一個是 latest；
    否則（例：第 2 段 ingest 未通過）所有來源都重新 ingest。
  - 開始前檢查：同一個來源給兩次、範圍不含 ingest 卻給多個 `--source`，都列為錯誤。
  - 範圍不含 ingest 時（`--from preprocess`），preprocess 只讀 ingest 的 latest（單段）；
    要合併已匯入的幾段，手動執行 `gs3d run preprocess --input-run … --input-run …`，再 `--from sfm`。
- 同一場景同時只能有一個流程（`workspace/pipelines/<scene>/.lock`）。
  流程執行中手動 `gs3d run` 同一場景時只印警告，不阻擋。

## 3. 開始前檢查（`--dry-run` 只做這一項）

錯誤一次列完，有任何一項失敗就不開始（結束碼 1）：
- 設定驗證（`gs3d config check` 的同一套）。
- `--from` 不能在 `--to` 之後。
- 範圍包含 ingest：要有 `--source`，且找得到 `session.json`（給多次時每一個都檢查，不能重複）。
- 範圍內每一步的主要上游不在範圍內時，該上游要有 latest。
- 外部工具：範圍包含 sfm → COLMAP 執行檔；包含 train → `simple_trainer.py`、CUDA GPU。

各步驟原本的參數名稱檢查（COLMAP `-h`、gsplat `--help`）照舊在該步驟開始時執行。
流程的 `--dry-run` 不逐步執行步驟的 dry-run：sfm 之後的步驟要等上游產生後才組得出指令。

## 4. 接續（`--resume`）

- 沿用原本的範圍、`--source`、`--set`（`--resume` 不能和這些參數一起用）。設定檔在這之間改過時印出警告，以目前的設定執行。
- 逐步判斷：紀錄中該步的 run **目前是 latest** → 已完成，略過；**第一個不是的步驟**從頭重跑，之後的步驟照常執行。
  - 中斷或錯誤的步驟：重跑。gsplat 訓練不能從中途接續，train 會從頭訓練。
  - 未達門檻的步驟：不採用就重跑；要採用時先 `gs3d runs adopt`。
  - 在這之間手動改了某一步的 latest：從那一步重跑（上游變了，下游要重算）。
- 全部完成時不做任何事，結束碼 0。

## 5. 採用（`gs3d runs adopt`）

- 把已結束的 run 設為 latest。手動執行時的 `--force-latest` 是事先決定，adopt 是看過數據後的決定。
- 只接受狀態 passed / failed 的 run；error、interrupted、running、dry_run 會拒絕。
- 記錄：該 run 的 manifest.json 的 `adopted`（時間、先前的 latest）；匯入的 run 唯讀，記在 `workspace/imports.json` 的 `adoptions`。
- evaluate 的目標達成表依 checks.json 與 latest 判斷「未達門檻、使用者採用」，不需要另外處理。

## 6. 典型流程（box_001）

```bash
gs3d pipeline run --scene box_001 --source ../1159999_期末專題/data/box_001/20261202_175718 \
    --set params.ingest.link_mode=copy
# … train 未達門檻（PSNR 28 dB、20 分鐘）→ 結束碼 2，畫面提示 adopt 與 --resume
gs3d runs adopt --scene box_001 --step train <train 的 run>
gs3d pipeline run --scene box_001 --resume       # cleanup → evaluate → export
gs3d catalog --scene box_001                     # 確認各步的 latest 與網頁模型
```
