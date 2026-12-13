# 計劃書：伺服器端程式獨立為 `1159999_期末專題_server`

> 狀態：**使用者同意（2026-12-12）。M0、M1（核心模組）、M2（前段步驟）、M3（後段步驟）、M4（流程與前端準備）、
> M5（實驗工具）驗收通過**，細節見第 5.1–5.5 節。網頁檢視器已由使用者確認可正常開啟（M3）。
> - M5 驗收（2026-12-13，使用者執行），輸出在 `workspace/m5_*.log`：
>   - `bash scripts/check.sh`：第一次 ruff 3 項（多餘的 `int(round(...))`、可用 `dict.get` 的寫法、測試 `match=` 中未跳脫的 `.`）
>     與 mypy 2 項（sfm_sweep 的變數 `m` 先後存字串與 dict）未過，修正（只改寫法與名稱，數值不變）後全過：
>     ruff、mypy（60 個檔案）通過，370 個單元測試通過。
>   - `pytest -m parity`：20 個通過（新增 2 個：接續原版 sweep run，train_sweep、sfm_sweep 的比較表與原版相同）。
>     `pytest -m gpu`：12 個通過。
>   - `gs3d run sfm_sweep --presets default,feat16k`（sweep run_20261213_060303，3.6 分鐘）：兩組都完成 sfm → align；
>     角點重投影 default 0.517 px、feat16k 0.523 px（+0.006）；既有 latest 0.517 px，雜訊底線 0.001 px；結束碼 0。
>   - `gs3d run train_sweep --presets bilagrid,bilagrid_aa --set pipeline.trainer.max_steps=3000`：
>     - run_20261213_060700：Ctrl+C 按在第 1 組（開始 9 秒），結束碼 130。
>     - `--resume`（run_20261213_060721）：沒有已完成的組，兩組都重跑（各 2.2 分鐘，train 結束碼 2，屬預期）；
>       物體區域（校正）25.79 / 25.86 dB；×0.25 18.81 / 21.21 dB（+2.39，抗鋸齒在縮小檢視較好，同原版趨勢）；結束碼 0。
>     - 使用者決定不再以手動中斷驗收（「不用一直測試中斷狀態」），「沿用第 1 組、重跑第 2 組」由單元測試與 parity 驗證。
>   - sfm、align、train 的 latest 不變；`find ../1159999_期末專題 -newer workspace/m5_start.stamp`：沒有結果。
>   - 已知：子行程被中斷時，主程式立即結束子行程，子行程的 run（例：train run_20261213_060700）狀態停在 running；
>     runs list / catalog 依 pid 顯示為 interrupted。使用者認為中斷少見，不改。
> - M4 驗收（2026-12-13，使用者執行），輸出在 `workspace/m4_*.log`、`workspace/m4_catalog.json`、`workspace/pipelines/box_001/`：
>   - `bash scripts/check.sh`：第一次 ruff 2 項（layout.py import 後多一個空行、test_pipeline 行內註解前的空格）與
>     1 個單元測試（catalog 的 `measured` 是 pydantic 驗證後的 tuple，與 JSON 輸出的 list 不一致）未過。
>     修正（`build_catalog` 回傳前用 `to_builtin` 轉成 JSON 型別；測試不改）後全過：ruff、mypy（56 個檔案）通過，336 個單元測試通過。
>   - `pytest -m parity`：18 個通過（新增 `pipeline run --from cleanup --to export` 與原版位元組相同）。`pytest -m gpu`：12 個通過。
>   - dry-run：列出 8 步，各步輸入為「本次產生的 run」，沒有建立 run。
>   - 完整流程 `pipelines/box_001/run_20261213_041248`（共執行 3 次）：
>     - 第 1 次：ingest → preprocess → sfm（120/120、1 個模型、0.804 px）→ align（88 角點、s = 0.154302、RMS 0.057 mm、
>       相機間距誤差 0.91%）→ train run_20261213_041417：PSNR 22.45 dB、27.2 分鐘，PSNR 與時間未過門檻（同原版，門檻不變），結束碼 2。
>       （Ctrl+C 沒有按到，中斷改在下面另測。）
>     - 第 2 次（`--resume`，沒有 adopt）：略過 ingest 至 align，train 重跑 run_20261213_044159：PSNR 22.52 dB、
>       SSIM 0.897、LPIPS 0.174、3,118,140 顆、27.2 分鐘，同樣未過，結束碼 2。
>     - 使用者看過數據後採用 train run_20261213_044159（`gs3d runs adopt`，記錄在該 run 的 manifest）。
>     - 第 3 次（`--resume`）：略過 ingest 至 train，cleanup（1,432,319 顆；不透明區域 25.04 → 24.94 dB）→
>       evaluate（213.3 × 141.2 × 105.4 mm，誤差 1.55 / 0.89 / 0.37%）→ export（.splat 45.8 MB；.splat vs .ply 31.93 dB），結束碼 0。
>   - 中斷與接續（`--to align` 的新流程 run_20261213_052356；之前的 run_20261213_052157 是一次沒按到 Ctrl+C、直接跑完的嘗試）：
>     sfm 執行中按 Ctrl+C → COLMAP 子程序被結束，sfm run 記為 error「使用者中斷」、結束碼 130，流程狀態 interrupted；
>     `--resume` 略過 ingest、preprocess，sfm 重跑（120/120、0.805 px）→ align（RMS 0.059 mm、0.90%），結束碼 0。
>     因此 ingest 至 align 的 latest 現在是這次的 run；採用的 train 仍接在 align run_20261213_041415（catalog 照實列出）。
>   - `gs3d catalog --scene box_001 --output workspace/m4_catalog.json`：列出全部 run、採用的 train（`adopted: true`）、
>     網頁模型（export run_20261213_052133）與 3 個流程紀錄。
>   - `find ../1159999_期末專題 -newer workspace/m4_start.stamp`：沒有結果（原資料夾沒有被寫入）。
> - M3 驗收（2026-12-13，使用者執行），輸出在 `workspace/m3_*.log`：
>   - `bash scripts/check.sh`：第一次 ruff 2 項（多餘的 `int(len(...))`、沒用到的解包變數）與 mypy 10 項
>     （dense 的變數 `c` 先後存指令清單與 dict、`nn` 缺型別註記）未過，修正（只改名稱與型別註記，數值不變）後全過：
>     ruff、mypy（53 個檔案）通過，308 個單元測試通過。
>   - `pytest -m parity`：17 個通過（新增 6 個：train 指令與原版逐字相同、gsplat `--help` 參數名稱、cleanup、evaluate、
>     export、dense `--reuse-dense` 與原版相同）。`pytest -m gpu`：12 個通過。
>   - 工作區實際執行（接 M2 的 align run_20261212_232612）：
>     - train --dry-run：14 個 gsplat 參數名稱全部存在。
>     - train（bilagrid_aa，`--force-latest`）：PSNR 22.44 dB（原版 22.55）、SSIM 0.897、LPIPS 0.175、3,116,088 顆、27.2 分鐘；
>       PSNR 與時間兩項未過門檻（同原版，門檻不變）。
>     - cleanup：1,439,016 顆；不透明區域 24.96 → 24.82 dB（下降 0.14，≤ 0.3）；kNN 抽樣與暴力法差 0。
>     - evaluate：213.2 × 141.4 × 105.3 mm，最大誤差 1.54%。
>     - export：.splat 46.0 MB，讀回檢查全過，web/assets 與 site/ 已產生。
>     - dense --dry-run：5 個 COLMAP 指令的參數名稱全部存在。
>   - `find ../1159999_期末專題 -newer workspace/m3_start.stamp`：沒有結果（原資料夾沒有被寫入）。
> - M2 驗收（2026-12-12，使用者執行），輸出在 `workspace/m2_*.log`：
>   - `bash scripts/check.sh`：第一次 ruff 3 項（`itertools.pairwise`、`Path.samefile`）與 mypy 12 項
>     （preprocess 的變數 `g` 先後存 dict 與字串、align 的 `det_rows` 型別）未過，修正（只改寫法與型別註記，數值不變）後全過：
>     ruff、mypy（45 個檔案）通過，269 個單元測試通過。
>   - `pytest -m parity`：11 個通過（新增 4 個：ingest / preprocess 的 CSV 位元組相同、sfm 指令與原版 run.log 逐字相同、
>     align 的 stats / alignment.json / 模型檔與原版相同）。
>   - 工作區實際執行：ingest（複製 182 個檔案，全部檢查通過）→ preprocess（60/60 組）→ sfm --dry-run（7 個指令）→
>     sfm（120/120、1 個模型、0.803 px，原版 0.804；SIFT 與配對用 GPU，BA 因 Ceres 沒有 cuDSS 改用 CPU）→
>     align（88 角點、s = 0.154551、RMS 0.056 mm、相機間距誤差 0.89%，全部通過門檻）。
>   - `find ../1159999_期末專題 -newer workspace/m2_start.stamp`：沒有結果（原資料夾沒有被寫入）。
> - M1 驗收（2026-12-12，使用者授權 Claude 執行該次驗收指令），輸出在 `workspace/m1_*.log`：
>   - `bash scripts/check.sh`：ruff、mypy（36 個檔案）通過，214 個單元測試通過。
>     第一次執行時 ruff 4 項（變數名 `S` 被當成常數的 SIM300、多餘的 `int(len(...))`）與 mypy 3 項（`read_ply_any` 同一變數放不同型別的陣列）未過，
>     修正（只改名稱與型別註記，數值不變）後全過。
>   - `pytest -m gpu`：12 個通過（GPU kNN / 最近點 = 暴力法、單顆高斯渲染位置、點投影、渲染 PSNR）。
>   - `pytest -m parity`：7 個通過（cleaned.ply、.splat 位元組相同；物體量測、模型、測試視角、渲染模式、PSNR 與原版相同）。原資料夾的 output 沒有被寫入。
> - 驗收指令由 Claude 執行（使用者 2026-12-12 授權執行 M0 的驗收指令；一般情況仍由使用者執行），輸出在 `workspace/m0_*.log`：
>   - 安裝成功（numpy 維持 1.26.4）；`gs3d doctor` 全部 OK（RTX PRO 5000、CUDA 12.8、gsplat 1.5.3、COLMAP、ffmpeg）。
>   - `bash scripts/check.sh`：ruff、mypy 通過，107 個單元測試通過。
>   - `gs3d config check --all` 通過；`--set params.cleanup.max_scale_m=-1` 報出鍵路徑與來源檔案，結束碼 1。
>   - `gs3d runs import`：原資料夾 box_001 的 71 個 run 以符號連結匯入，各步驟 latest 與原資料夾相同；原資料夾沒有被寫入。
>
> M0 實作時與本計劃的差異（2026-12-12，**使用者同意**）：
> - 分層順序定為 `core → runtime → config → adapters → steps → pipeline → diagnostics → cli`：config 需要 runtime 的例外與檔案讀寫，
>   所以 runtime 在 config 之下；StepContext 收到的設定是 dict，不 import config。
> - 不使用 `ruff format`（只用 ruff lint）：自動格式化會把對齊的行內中文註解改成單一空格，影響可讀性。
> - 沒有 `CheckFailed` 例外：未達門檻不是例外，由 `ctx.check()` 記錄、`ctx.finish()` 回傳結束碼 2（同原資料夾）。
> - 設定錯誤訊息指出**鍵的路徑與來源檔案**（YAML 行號 pydantic 無法取得）。
> - CLI 的參數錯誤結束碼為 1（argparse 預設 2，會和「未達門檻」混淆）。
>
> 第 7 節的決定：
> 1. 套件名稱固定為 `gs3d_pipeline`（CLI `gs3d`）；
> 2–4. 使用者沒有提出異議，採用建議值：工作區 `workspace/`、rig.yaml / board.yaml 複製到 `configs/`、gs3d 環境安裝 pydantic / pytest / ruff / mypy；
> 5. Pi 端錄影模式另開 `1159999_期末專題_pi/`（M6 時做）；
> 6. 原資料夾的文件不改，直接在本資料夾寫新的 README.md、CLAUDE.md。
> 另：2026-12-12 使用者授權 Claude 處理 git。倉庫根目錄 `.gitignore` 改為白名單（只上傳程式碼、文件、設定檔），
> 所有程式產出（含 ply）不再上傳，原本已追蹤的 output 已從 git 移除（本機保留），已 push（d97657b）。
> M0 驗收後（同日）使用者收回 git 授權：「接下來不要再處理git，除非我授權」。最後一次 Claude 的 commit 是 5dd12d9。
> 來由（2026-12-12 使用者）：「將 server 端的程式碼分離出來，放到 ./1159999_期末專題_server；請按正規的開發規範撰寫與維護程式碼，
> 可以參考原資料夾的程式，原資料夾的程式碼與大框架就不改了」。

---

## 0. 背景與範圍

- 原資料夾 `../1159999_期末專題/` 的 REFACTOR_PLAN P1 已完成並驗證（2026-12-12）。在相同輸入下，S12、S11、S14、dense、train_sweep 的數值都和 P1 之前相同。
  - 這份結果是本專案的**驗收基準**，見第 6 節。
- **移過來的部分**（只限伺服器端）：
  - S6–S14 與 S11/dense.py
  - tools/ 的兩個實驗工具
  - common/core/
  - web/ 檢視器
  - config/ 中伺服器用到的設定
- **留在原資料夾的部分**：
  - Pi 端程式：S1–S5、common/pi_common.py、common/pi_calib.py
  - config/pi.yaml
  - 標定流程
- 原 REFACTOR_PLAN 的 **P3（前端準備）與 P2（錄影 / 大資料集）改在本專案實作**。原資料夾不再加新功能。

## 1. 原則

1. **原資料夾不改**。
   - 它的程式碼與框架凍結，只作為參考與對照基準。
   - 本專案不 import 原資料夾的程式（不共用 `sys.path`）。需要的邏輯一律移植到本專案，並標明出處。
   - 原資料夾的輸出（`output/`）只讀取，不寫入。
2. **先移植、驗收相同，再擴充**。
   - 每個步驟先做到「與原版在同一輸入下數值相同」（parity），通過後才加新功能。
   - COLMAP 與 gsplat 訓練每次執行結果會略有不同，驗收方式見第 6 節。
3. **門檻與檢查的定義不變**。要改時先問使用者（沿用原資料夾的規則）。
4. **所有程式由使用者執行**。
   - Claude 只能執行唯讀指令（ls、cd、cat、grep 等）。
   - 安裝套件、執行測試、執行步驟都由使用者進行。Claude 提供指令與預期結果，執行後自己讀輸出檔確認。
5. **文件先行**：每個階段先更新本計劃書與相關 .md，再寫程式。**一次一個階段**，使用者驗證後才做下一個。

## 2. 開發規範（M0 時寫成 `CONTRIBUTING.md`）

| 項目 | 規範 |
|------|------|
| 專案結構 | src layout（`src/<套件>/`）+ `pyproject.toml`（PEP 621），以 `pip install -e .` 安裝。CLI 為 `pyproject` 的 entry point，不再以 `sys.path.insert` 執行腳本 |
| 分層與依賴方向 | `core`（純計算，不碰 run 資料夾、不呼叫子行程）→ `runtime`（run 資料夾、事件、子行程）→ `config`（設定）→ `adapters`（COLMAP / gsplat / ffmpeg 等外部工具）→ `steps`（各步驟）→ `pipeline`（流程）→ `cli` / `api`。下層不能 import 上層，以測試檢查（`tests/unit/test_layering.py`） |
| 型別 | 所有函式都寫型別註記；`core`、`config`、`runtime` 以 mypy 檢查（`disallow_untyped_defs`） |
| 風格 | ruff lint（行長 120，中文字以 2 格計）；不使用 ruff format（保留對齊的行內註解）。識別字用英文；註解、log、使用者訊息用繁體中文（沿用原規則） |
| 錯誤處理 | 自訂例外階層：`ConfigError`、`InputError`、`ExternalToolError`、`RunStateError`。CLI 統一轉成結束碼：0 通過、2 未過門檻、1 執行錯誤（含參數錯誤）、130 使用者中斷。未達門檻不是例外。函式庫內不呼叫 `sys.exit` |
| 日誌 | 函式庫只用 `logging`，不用 `print`。每個 run 有以下三種輸出：<br>• `run.log`：給人看<br>• `events.jsonl`：給前端與程式讀；每行一個事件，記錄階段開始 / 結束、進度、檢查結果<br>• `status.json`：目前狀態，原子寫入 |
| 設定 | 仍用 YAML，但以 pydantic 2 的 schema 驗證。<br>• 未知的鍵、型別錯誤在執行前就報錯，並指出鍵的路徑與來源檔案<br>• `--set` 覆寫也要通過驗證<br>• 每個 run 存 `config_used.yaml` 與設定的雜湊值 |
| 資料契約 | 每個 run 資料夾都有 `manifest.json`，內容包括：<br>• schema 版本、步驟、場景、上游 run<br>• 程式版本與 git commit、外部工具版本<br>• 設定雜湊、開始 / 結束時間<br>另有 `stats.json`、`checks.json`、`timing.json`。欄位寫在 `docs/data_contracts.md`。<br>**第 1 版與原資料夾的欄位相容**，所以原資料夾的 run 可以直接當輸入（見第 4 節「匯入」） |
| 檔案寫入 | JSON / YAML 一律先寫暫存檔再改名（原子寫入），中斷時不會留下寫一半的檔案。外部指令以 list 傳入，不用 `shell=True`。路徑用 `pathlib`，不寫死家目錄 |
| 測試 | 用 pytest：<br>• `tests/unit/`：合成資料、只用 CPU、幾秒內跑完<br>• `@pytest.mark.gpu`：需要 GPU<br>• `@pytest.mark.parity`：需要原資料夾的 box_001 輸出，比對數值<br>• `scripts/check.sh`：一次執行 ruff、mypy、pytest（不含 parity） |
| 程式來源 | 沿用原規則：<br>• 每個模組的 docstring 都有「程式來源」①②③<br>• 引用的段落加 `# [引用]`<br>• 移植自原資料夾的模組另註明原檔名<br>• 第三方套件與方法的總表放在 `NOTICE.md`（名稱、版本、授權、用途） |
| 版本 | 語意化版本 `0.x.y`，修改紀錄寫在 `CHANGELOG.md`（Keep a Changelog 格式）。git 由使用者處理；Claude 只在使用者當次授權時操作（commit 訊息「民國年月日 說明」，不 force push） |
| 依賴 | 執行用：沿用 gs3d 環境既有的 numpy、scipy、opencv、torch、gsplat、PyYAML，另加 **pydantic 2**。<br>開發用：pytest、ruff、mypy。<br>新增任何依賴前先寫進本表並問使用者 |

## 3. 目錄結構（預定）

```
1159999_期末專題_server/
├── PLAN.md                本計劃書（各階段狀態）
├── README.md              安裝、執行、各步驟說明的入口
├── CLAUDE.md              給 Claude 的規則（自原資料夾的規則精簡而來）
├── CONTRIBUTING.md        開發規範（第 2 節）
├── CHANGELOG.md、NOTICE.md
├── pyproject.toml         套件、依賴、ruff / mypy / pytest 設定
├── .gitignore             workspace/、__pycache__、*.egg-info …
├── configs/
│   ├── pipeline.yaml      外部工具路徑與指令樣板、設定組（presets）
│   ├── params.yaml        各步驟參數與門檻（數值同原資料夾）
│   ├── board.yaml、rig.yaml（自原資料夾複製，記錄來源與 SHA-256）
│   └── scenes/            box_001.yaml、_template_tabletop.yaml
├── src/gs3d_pipeline/     （套件名稱 2026-12-12 使用者決定）
│   ├── cli.py             指令：gs3d run <步驟>、gs3d pipeline、gs3d config check、gs3d runs list / import、gs3d catalog
│   ├── diagnostics.py     gs3d doctor（環境檢查）
│   ├── config/            schema.py（pydantic）、loader.py（載入、合併場景覆寫、--set）
│   ├── runtime/           paths、layout（步驟清單）、io（原子寫入）、run（run 資料夾、latest、匯入）、manifest、events、
│   │                      checks、logs、commands（子行程）、errors、context（StepContext）
│   ├── core/              geometry、colmap_model（TXT / BIN 讀寫）、gs_ply、splat、knn、views、measure、pointcloud、charuco、images、plots
│   ├── adapters/          colmap.py（指令、-h 參數檢查、GPU 退回 CPU）、gsplat.py（simple_trainer 指令、輸出解析）、ffmpeg.py（M6）
│   ├── steps/             base.py（StepDef、execute_step）、ingest、preprocess、sfm、align、train、cleanup、evaluate、dense、export
│   │                      （每個步驟一個 StepDef，介面相同：run(ctx, cfg, args) -> stats）
│   │                      M5：實驗步驟 sfm_sweep、train_sweep（原 tools/，2026-12-13 使用者同意改放這裡）
│   ├── pipeline/          registry.py（步驟清單與相依）、runner.py（依序執行、從中間開始、未過門檻即停止）
│   └── api/               （M4，選用）唯讀查詢 + 送出工作的 HTTP 介面
├── web/                   網頁檢視器（index.html，自原資料夾複製）與 assets/
├── tests/                 unit/、gpu/、parity/、conftest.py（合成資料的 fixture）
├── scripts/               check.sh（靜態檢查與測試）
├── docs/                  architecture.md、data_contracts.md、steps/<步驟>.md、migration.md（原檔 → 新模組對照）
└── workspace/             （不上傳）data/raw/<scene>/、runs/<NN_step>/<scene>/run_*/
```

## 4. 與原資料夾的對應

| 原資料夾 | 本專案 | 備註 |
|----------|--------|------|
| `common/core/step.py`、`io_utils.py` | `runtime/`、`config/`、`cli.py` | 拆成 run 管理、設定、日誌 / 事件、CLI 四部分 |
| `common/core/geometry.py`、`colmap_txt.py`、`charuco.py`、`gs_ply.py`、`knn.py`、`views.py`、`measure.py`、`pointcloud.py`、`plots.py` | `core/` | 純計算部分照原樣移植，並補單元測試 |
| `common/core/gs_render.py` | `core/render.py` | 需要 GPU；測試標 `gpu` |
| `common/core/colmap_cli.py` + S8 / dense 中組 COLMAP 指令的部分 | `adapters/colmap.py` | 統一處理 `-h` 檢查與 GPU 失敗時改用 CPU |
| S10 組 gsplat 指令與解析輸出的部分 | `adapters/gsplat.py` | |
| `S6/ingest.py` … `S14/export.py`、`S11/dense.py` | `steps/*.py` | 流程邏輯移植，輸出格式相容 |
| `tools/sfm_sweep.py`、`tools/train_sweep.py` | `steps/sfm_sweep.py`、`steps/train_sweep.py`（M5） | 實驗步驟 `gs3d run sfm_sweep \| train_sweep`；各組以子行程執行 `python -m gs3d_pipeline run …`，不再呼叫腳本路徑 |
| `web/index.html` | `web/index.html` | 原樣複製 |
| （沒有） | `pipeline/`、`api/`、`gs3d catalog`、`status.json` / `events.jsonl` | 原 REFACTOR_PLAN P3 |

**匯入原資料夾的 run**：`gs3d runs import --from ../1159999_期末專題/output --scene box_001 --step train --run run_20261212_092212`
- 做法：在 `workspace/runs/` 建立指向原 run 的**符號連結**，並記錄為「匯入、唯讀」。程式寫入時若遇到匯入的 run 會直接報錯。
- 用途：驗收時讓新的步驟讀原版的上游結果（例：用原版的 S10 模型跑新的 cleanup），逐步比對。

## 5. 階段（一次一個，使用者驗證後才做下一個）

| 階段 | 內容 | 使用者驗收 |
|------|------|-----------|
| **M0 骨架** | • pyproject、CONTRIBUTING、CLAUDE.md、README、CHANGELOG、NOTICE、.gitignore<br>• `runtime/`：run 資料夾、latest、manifest、events / status、checks、例外與結束碼<br>• `config/`：schema 驗證，原資料夾現有的設定要全部通過<br>• `cli.py`：`--help`、`config check`、`runs list / import`<br>• `scripts/check.sh`<br>不含任何步驟邏輯 | • 安裝成功<br>• `scripts/check.sh` 全過<br>• `gs3d config check --scene box_001` 通過<br>• 故意寫錯的設定會報出清楚的錯誤<br>• 能匯入原版的 run |
| **M1 核心模組** | `core/` 全部移植並補單元測試：<br>• Umeyama 還原已知轉換<br>• 四元數往返<br>• COLMAP TXT ↔ BIN 往返<br>• PLY / .splat 往返<br>• GPU kNN = 暴力法<br>• 測試視角取法 = gsplat 規則<br>• 合成盒子的尺寸量測 | `pytest`（含 `-m gpu`）全過 |
| **M2 前段步驟** | ingest、preprocess、sfm、align | • ingest / preprocess：對 box_001 session 的輸出與原版**完全相同**（manifest、frames.csv）<br>• sfm：COLMAP 指令與原版相同（`--dry-run` 比對），執行結果 120/120 且重投影誤差與原版相差 ±0.01 px 內<br>• align：以匯入的原版 S8 run 為輸入，s、RMS、角點數**完全相同** |
| **M3 後段步驟** | train、cleanup、evaluate、export、dense | • train：gsplat 指令與原版相同（`--dry-run`），完整訓練一次，結果落在雜訊範圍內（整張 PSNR ±1 dB）<br>• cleanup / evaluate / export / dense：以匯入的原版上游 run 為輸入，數值**完全相同**（第 6 節的表） |
| **M4 流程與前端準備**（原 P3） | • `gs3d pipeline run --scene … [--from --to]`：依序執行，未過門檻即停止，可接續<br>• status.json / events.jsonl<br>• `gs3d catalog`：輸出場景、run、網頁模型清單的 JSON<br>• HTTP API 選用，是否要做由使用者決定 | 以 box_001 從 ingest 一路跑到 export；中途中斷後能接續 |
| **M5 實驗工具** | tools/sfm_sweep、train_sweep | train_sweep 以 `--resume` 重算原版 sweep 的比較，比較表相同 |
| **M6 錄影 / 大資料集**（原 P2） | • 影片匯入、時間窗挑清晰影格<br>• sequential + 迴路偵測配對<br>• 步數依影像數縮放、依時間段留出測試視角<br>• `crop: auto`、多物體量測<br>• 網頁格式 | 開始前先確認原 REFACTOR_PLAN §6 的待決事項；以第一份錄影資料驗收 |

M0–M3 期間原資料夾照常可用。M3 驗收完之後，box_001 改以本專案為主。

### 5.1 M1 細節（2026-12-12）

**原則**
- 計算的程式照原樣移植，數值運算的寫法不改，結果與原版完全相同。只補型別註記、改模組名稱。
- core 的界線（CONTRIBUTING 第 2 節）：
  - 可以讀寫呼叫端給定路徑的**檔案格式**：PLY、.splat、COLMAP 模型、影像。
  - 不知道 run 資料夾的結構（stats.json、latest、alignment.json），不讀設定檔，不呼叫子行程。
  - 原版中讀 run 資料夾的幾個函式，拆成「core 的純函式」與「步驟中讀檔」兩半。讀檔的一半在 M3 隨步驟移植。

**模組對照**

| 原資料夾 `common/core/` | 本專案 `core/` | 變更 |
|------|------|------|
| `geometry.py` | `geometry.py` | 無 |
| `charuco.py` | `charuco.py` | 無（板子設定仍以 dict 傳入；步驟傳 `cfg.board.model_dump()`） |
| `colmap_txt.py` | `colmap_model.py` | 新增 `read_model_bin`：讀 COLMAP 二進位模型。往返測試要用，之後也能直接讀 COLMAP 的原始輸出 |
| `gs_ply.py` | `gs_ply.py` | 無 |
| `S14/export.py` 的 .splat 部分 | `splat.py` | `SPLAT_DTYPE`、`unit_quats`、`to_splat`、`splat_to_gaussians` 原樣搬出，另加 `read_splat` / `write_splat` |
| `gs_render.py` | `render.py` | `GaussianRenderer`、`psnr` 無變更。`render_mode_of(s10_run)` 改成純函式 `render_mode_from(stats, cfg_yml_text)`，讀檔留給步驟 |
| `knn.py` | `knn.py` | 無（`log` 參數可省略，省略時用模組 logger） |
| `views.py` | `views.py` | `flat_name`、`TestView`、`pick_evenly` 無變更。`test_views(s9_run, n)` 拆出純函式 `select_test_views(model, image_dir, n)` |
| `measure.py` | `measure.py` | `draw_check` 改成回傳影像，由步驟寫檔 |
| `pointcloud.py` | `pointcloud.py` | 不再轉出 `nn_dist_gpu`，直接用 `core.knn` |
| `plots.py` | `plots.py` | `CAM_COLORS`、`board_outline_world` 無變更。`board_outline_of_run`（讀 alignment.json）在 M3 移到步驟 |
| `io_utils.py` 的 `imread` / `imwrite` | `images.py` | 無（支援中文路徑） |
| `colmap_cli.py` | — | M2 移到 `adapters/colmap.py` |

**測試**

| 類別 | 內容 |
|------|------|
| `tests/unit/`（CPU、合成資料） | <ul><li>四元數往返、四元數乘法 = 旋轉矩陣相乘</li><li>Umeyama 還原已知的 s、R、t（含反射修正）</li><li>DLT 三角化與 `transform_pose`：轉換後投影不變</li><li>COLMAP TXT 往返、TXT ↔ BIN 往返</li><li>PLY 往返（位元組相同）、.splat 往返與排序</li><li>測試視角取法 = gsplat 規則（攤平檔名排序、`i % n == 0`）</li><li>合成盒子的長寬高與方向、一般 PLY（ascii / binary）讀寫、網格裁切與取樣</li><li>ChArUco：合成板子影像偵測到全部 88 個角點</li></ul> |
| `tests/gpu/`（`-m gpu`） | <ul><li>GPU kNN、最近點 = 暴力法</li><li>單顆高斯渲染位置正確</li><li>點投影</li></ul> |
| `tests/parity/`（`-m parity`；讀 `../1159999_期末專題/output` 的 box_001 結果） | <ul><li>cleaned.ply 讀寫往返位元組相同</li><li>S12 cleaned.ply → .splat 與 S14 run_20261212_111303 的 box_001.splat **位元組相同**</li><li>S11 的物體量測（213.229 × 141.396 × 105.216 mm、81,338 顆）**數值相同**</li><li>S9 的 TXT 與 BIN 模型一致；測試視角 15 張</li><li>（另加 `gpu`）以 S10 模型渲染測試視角，平均 PSNR = S12 記錄的 22.5532 dB（差 < 0.001 dB）</li></ul> |

**驗收**：`bash scripts/check.sh` 全過，`pytest -m gpu`、`pytest -m parity` 全過。

**實作時的小差異**（不影響數值；2026-12-12 寫完時記錄）
- 型別註記要求下的寫法調整：`int(round(x))` 改成 `round(x)`（值相同）；lambda 改成內部函式；`Point3D.track` 註記為 `list[tuple[int, ...]]`。
- 錯誤處理：
  - `splat.py`：原本的 `assert SPLAT_DTYPE.itemsize == 32` 改成明確檢查（`python -O` 也會執行）。
  - `write_splat` 檢查陣列型別；`read_splat` 檢查檔案長度是 32 的倍數。
  - `pointcloud.write_ply_any` 收到非結構化陣列時丟出 `ValueError`（原本是 `TypeError`）。
- `knn.knn_mean_dist` 的 `log` 可省略，省略時用 logger `gs3d.core.knn`（core 不能 import runtime，直接寫名稱）。
- `views.TestView` 加 `__test__ = False`：名稱以 Test 開頭，避免 pytest 當成測試類別。
- parity 的物體量測容許 1e-9 的相對差：矩陣乘法的累加順序可能隨 BLAS 執行緒數改變最後一位。
  PLY、.splat 要求位元組相同；渲染 PSNR 容許 0.001 dB。

### 5.2 M2 細節（2026-12-12，**使用者同意**）

**原則**
- 同 M1：計算與判斷的程式照原樣移植，數值、檢查名稱、門檻、CSV 欄位與順序都不改。
- 分工：
  - 純計算與檔案格式放 `core/`。
  - COLMAP 指令的組成、`-h` 參數檢查、GPU→CPU 退回、記錄解析放 `adapters/colmap.py`。
  - 讀上游、寫輸出、登記檢查放 `steps/`。
- 輸出檔名、`stats.json` 的鍵沿用原版，M3 的步驟與原版匯入的 run 都能直接讀。

**模組對照**

| 原資料夾 | 本專案 | 內容 |
|------|------|------|
| `S6/ingest.py` 的 `sha256_file`、`check_jpeg_structure`、`analyze_image`、`read_sums`、`list_files` | `core/capture.py` | Pi session 檔案的檢查（SHA-256、JPEG 結構含 EOI 後的 0 填充、解碼、縮圖） |
| `S7/preprocess.py` 的 `measure` | `core/capture.py` | 清晰度（Laplacian 變異數）、平均亮度、過曝比例 |
| `S6` 的 `draw_contact_sheets`、`S7` 的 `draw_sheet`、`S8` 的 `draw_camera_path`、`S9` 的 `draw_check` | `core/plots.py` | 改成回傳影像，由步驟寫檔（同 M1 的 `measure.draw_check`） |
| `S8` 的 `db_names`、`db_keypoints`、`db_inlier_matches`、`db_feature_stats`、`PAIR_ID_FACTOR` | `core/colmap_db.py` | 讀 COLMAP database.db（sqlite3，只讀） |
| `S8` 的 `cam_from_ref`、`rot_angle_deg`、`dir_angle_deg`、`two_view_rig_check`、`model_rig_check`、`sequential_pairs` | `core/rig.py` | 外參一致性檢查與 sequential 配對清單 |
| `S9` 的 `intrinsics`、`triangulate_corner`、`transform_model` | `core/alignment.py` | 角點三角化（逐次剔除最差的觀測）、模型座標轉換 |
| `common/core/colmap_cli.py` + `S8` 的 `cmd()`、`fe_args`、`mapper_args`、`extra_for`、`MAPPER_COMMANDS`、`GPU_LOG_RE` 等 | `adapters/colmap.py` | 見下方 |
| `common/core/io_utils.py` 的 `save_csv`、`load_csv`、`link_or_copy` | `runtime/io.py` | 原樣移植（CSV 為 UTF-8 BOM，與原版位元組相同） |
| `S6/ingest.py`、`S7/preprocess.py`、`S8/sfm.py`、`S9/align.py` 的 `main` | `steps/ingest.py`、`preprocess.py`、`sfm.py`、`align.py` | 流程、檢查、stats；在 `steps/__init__.py` 註冊 |

**`adapters/colmap.py`**
- `Colmap(bin, extra_args)`：`cmd(sub, *args)` 組出 `[bin, sub, *args, *extra_args, "--log_target", "stderr"]`。
  `extra_args.matcher` 套用到所有配對指令，同原版 P1 修正後的行為。
- `check_plan(plan, logs_dir)`：對本次會用到的每個指令執行 `colmap <指令> -h`，比對 `--參數` 名稱，不符時附上相近的名稱。
  `-h` 的輸出寫到 `logs/help_<指令>.log`，同原版 `colmap_cli.py`。
- `SfmPlan`（純函式 `build_sfm_plan(...)`）：依設定組、配對方式、是否標定 / rig，組出 GPU 版與 CPU 版的每個指令。
  步驟只負責依序執行與 GPU 失敗時改跑 CPU 版。這樣指令可以不執行 COLMAP 就拿來測試與比對。
- `mapper_gpu_notes(log_text)`：從 mapper 記錄找 GPU / 退回 CPU 的訊息，決定 `gpu_used.mapper`，同原版。

**`--dry-run`**（sfm 先用；M3 的 train 也會用）
- `gs3d run sfm --scene box_001 --dry-run` 照常建立 run 資料夾。
  - 只做：讀上游、組指令、`colmap -h` 參數檢查。
  - 寫出 `commands.txt`：要執行的指令，一行一個。
  - 不執行特徵擷取等任何處理，**永遠不更新 latest.txt**，結束碼 0。manifest / status 的狀態記為 `dry_run`。
- 需要改 runtime（小改動）：
  - `RunOptions` 加 `dry_run`。
  - `gs3d run` 加共用參數 `--dry-run`；不支援的步驟會報錯，結束碼 1。
  - `StepDef` 加 `supports_dry_run`。
  - `ctx.finish()` 遇到 dry-run 時不更新 latest。

**上游路徑**
- 原版 stats.json 的路徑（例：ingest 的 `raw_dir: data/raw/box_001/...`）是相對於**原資料夾根目錄**。本專案的路徑則相對於**工作區**。
- 讀上游記錄的路徑時一律經由 `runtime` 的 `recorded_path(run_dir, rel)`：
  - 匯入的 run（符號連結）以原資料夾為基準；
  - 本專案的 run 以工作區為基準。
- 寫進 `docs/data_contracts.md`。
- 上游是匯入的 run 時，**不建立指向原資料夾檔案的硬連結**，一律複製，避免動到原資料夾檔案的連結數。
  受影響的是 align 的 `dataset/images/`，以及 preprocess 的 `images/`（上游為匯入的 ingest 時）。

**步驟的 CLI 參數**（沿用原版）
- `ingest --source <session 資料夾>`
- 其他三步沒有專用參數；sfm 加 `--dry-run`。

**測試**

| 類別 | 內容 |
|------|------|
| `tests/unit/`（合成資料） | <ul><li>`core/capture`：JPEG 結構（含 EOI 後 0 填充、截斷）、SHA256SUMS 讀取、清晰度量測。</li><li>`core/colmap_db`：以合成的 sqlite 資料庫讀出特徵點與匹配（含 pair_id 編碼、−0.5 位移）。</li><li>`core/rig`：已知外參的兩視幾何檢查、sequential 配對清單。</li><li>`core/alignment`：三角化剔除離群觀測；轉換後投影不變。</li><li>`adapters/colmap`：解析假的 `-h` 輸出；各種設定組合產生的指令；GPU 記錄解析。</li><li>步驟端到端（合成的 Pi session：小 JPEG + group.json + session.json）：ingest → preprocess 的輸出、檢查與 stats 鍵；sfm `--dry-run` 不執行 COLMAP（以假的 colmap 腳本回應 `-h`）。</li></ul> |
| `tests/parity/`（`-m parity`；只寫入 `tmp_path`） | <ul><li>**ingest**：以原資料夾 `data/box_001/20261202_175718` 為來源，工作區設在 `tmp_path`。manifest.csv、groups.csv 與原版 run_20261203_042337 **位元組相同**，stats 除了 `source` 與 `import` 之外相同。</li><li>**preprocess**：接上面的 ingest。frames.csv、groups.csv 與原版 run_20261203_042856 **位元組相同**，stats 除了 `input_run` 之外相同。</li><li>**sfm 指令**：以 box_001 設定與原版的路徑呼叫 `SfmCommands.planned()`（`adapters/colmap.py`）。每個指令逐字與原版 run_20261203_084228 的 run.log 中的 `$` 行相同（不執行 COLMAP）。</li><li>**align**：把原版 S8 run_20261203_084228 匯入 `tmp_path` 的工作區再執行 align。s、RMS、角點數**完全相同**，corners.csv、alignment.json 的轉換也相同。（實作時再加：stats.json 整份相同；detections.csv、sparse_aligned/、dataset/sparse/0/ 位元組相同。）</li></ul> |

**使用者驗收**（指令在寫完時提供）
1. `bash scripts/check.sh` 全過；`pytest -m parity` 全過，這一項就涵蓋了 ingest / preprocess / sfm 指令 / align 的比對。
2. 在工作區實際跑一次 `ingest → preprocess → sfm --dry-run → sfm → align`：
   - sfm 結果 120/120、1 個模型，重投影誤差與原版 0.8044 px 相差 ±0.01 px 內。
   - align 通過門檻。這裡的 align 以新的 sfm 為輸入，數值會因 COLMAP 的隨機性與原版略有不同，只看門檻。
3. 原資料夾沒有被寫入（`find ../1159999_期末專題 -newer <時間點檔案>` 沒有結果）。

**使用者的決定**（2026-12-12：「同意，請繼續撰寫」，三項都採用建議值）
1. 實際驗收的 ingest 用 `--set params.ingest.link_mode=copy`（32 MB）。
   這樣工作區的原始資料不和原資料夾的 `data/` 共用檔案，可以避免誤改。hardlink 也可以，原版 S6 本身就是硬連結。
2. `--dry-run` 仍建立 run 資料夾，保留指令與 `-h` 記錄；`gs3d runs list` 中顯示為 `dry_run`。
3. 要新增的文件：`docs/steps/{ingest,preprocess,sfm,align}.md`（CONTRIBUTING 第 7 節要求）。

### 5.3 M3 細節（2026-12-12，**使用者同意**）

**原則**（同 M2）
- 計算、判斷、門檻、檢查名稱、CSV 欄位、stats 鍵照原樣移植。
- 分工：
  - 純計算與畫圖放 `core/`（畫圖函式回傳影像）。
  - 外部程式（gsplat 訓練腳本、COLMAP 稠密重建）的指令組成、`-h` 檢查、輸出檔解析放 `adapters/`。
  - 讀上游、寫輸出、登記檢查放 `steps/`。
- 原版「讀 run 資料夾」的函式（M1 時延後的 `board_outline_of_run`、`test_views(s9_run)`、`render_mode_of(s10_run)`）
  在 `steps/_runs.py`（步驟共用的小工具）以 core 的純函式實作。

**模組對照**

| 原資料夾 | 本專案 | 內容 |
|------|------|------|
| `S10/train.py` 的 `gpu_info`、`S12` / `S14` / `dense` 的 `torch.cuda.is_available()` | `core/gpu.py` | `gpu_info()`、`cuda_available()`（延遲 import torch；`gs3d doctor` 也改用它） |
| `S10/train.py` 的 `git_commit`、`prepare_downscaled`、`step_of`、指令樣板替換、設定組換算、tqdm 進度與 `Scene scale` 等記錄解析、checkpoint 轉 PLY | `adapters/gsplat.py` | `TrainPlan`：不執行就能列出完整指令（同 sfm 的 `SfmCommands`）；gsplat 輸出檔的位置與 JSON 欄位 |
| `S11/dense.py` 的 COLMAP 指令（`plan`、`cmd`）與進度行 | `adapters/colmap.py` 加 `DenseCommands` | 沿用 M2 的 `check_plan`（`-h` 檢查） |
| `S10` 的 `draw_val_compare`、`draw_gaussians`；`S12` 的 `draw_views`、`draw_compare`；`S14` 的 `draw_compare`；`dense` 的 `compose_rows`、`to_bgr8` | `core/plots.py` | 畫法不變、改成回傳影像。S12 與 S14 的 `draw_compare` 只差標籤文字，合併成一個函式（標籤當參數） |
| `dense` 的 `dist_summary`、`fmt_dist` | `core/pointcloud.py` | |
| `S11/evaluate.py` 的 `trace_runs`、`step_metrics`、`fmt`、`write_summary`、`adopted_note` | `steps/evaluate.py` | 追溯 run 在步驟；`summary.md` 的文字組成拆成純函式（可單獨測試） |
| `S10/train.py`、`S12/cleanup.py`、`S11/evaluate.py`、`S14/export.py`（含 `build_site`、`check_site`）、`S11/dense.py` 的 `main` | `steps/train.py`、`cleanup.py`、`evaluate.py`、`export.py`、`dense.py` | 在 `steps/__init__.py` 註冊 |
| `web/index.html` | `web/index.html` | 原樣複製（`web/assets/` 是產出，不上傳 git） |

**runtime 的小改動**
- `ctx.upstream(step, ref=…)`：指定某一步的某個 run（cleanup 讀 train 記錄的 align run、export 讀 cleanup 記錄的 align / train run）。
  - 和主要上游一樣記進 manifest.json 的 `upstream`。
  - 找不到時的錯誤訊息提示 `gs3d runs import`。
- `ctx.progress()` 接上 gsplat 的 tqdm 進度與 COLMAP 的「Processing view i / n」。
  - status.json 會有訓練與稠密重建的進度（M4 前端用）。
  - 終端機仍每 `progress_every_s` 秒印一行（同原版；dense 原本用 `print`，改成 log）。

**--dry-run**
- train：組出 gsplat 指令寫到 `commands.txt`，檢查 `simple_trainer.py` 與資料夾存在，不訓練、不需要 GPU。
- dense：組出全部 COLMAP 指令並以 `-h` 檢查參數名稱（同 sfm）。
- cleanup / evaluate / export 不需要（沒有外部指令）。

**stats.json 的路徑**（data_contracts 第 8 節）
- 原版 train 的 `dataset_dir`、dense 的 `dataset` / `workspace` 是相對於原資料夾根目錄，本專案改成相對於工作區（`ws_rel`）。
- export 的 `web_assets` / `site`：`web/` 在專案根目錄，記錄相對於專案根目錄的路徑。
- 下游只讀 `ply`、`input_run`、`align_run`、`test_every`、`psnr`、`rasterize_mode` 等，原版匯入的 run 可以直接當上游。

**測試**

| 類別 | 內容 |
|------|------|
| `tests/unit/`（合成資料、不需要 GPU） | <ul><li>`adapters/gsplat`：各設定組的指令（baseline、mcmc、bilagrid_aa、long 的 `--steps-scaler`）、data_factor、記錄解析、檔名的步數。</li><li>`adapters/colmap` 的 `DenseCommands`：指令與 meshers 選擇。</li><li>train 端到端：假的 `simple_trainer.py`（測試寫的小腳本，照 gsplat 的檔名寫出 PLY、stats JSON、cfg.yml、renders），GPU 檢查以 monkeypatch 通過。驗證 point_cloud.ply、檢查、stats 鍵、checkpoint 只留最後一個、沒有 PLY 時由 checkpoint 轉出。</li><li>cleanup：合成高斯（盒子 + 散落的離群點 + 框外的點），CPU kNN，沒有 GPU 時跳過渲染比較（警告）。</li><li>evaluate：合成的 run 鏈（各步的 stats / checks）+ 合成盒子的 cleaned.ply，驗證尺寸、目標達成表、summary.md、追溯中斷時的警告。</li><li>export：合成 cleaned.ply → .splat 讀回驗證、web/assets 與 site/（`web_dir` 指到 tmp），門檻未過時不更新 web/。</li><li>dense：`--reuse-dense` 用合成的 fused.ply 與網格（不執行 COLMAP），驗證裁切、量測、板子平面；`--dry-run` 用 M2 的假 COLMAP。</li></ul> |
| `tests/parity/`（`-m parity`，只寫 `tmp_path`；需要 GPU 的另加 `gpu`） | <ul><li>**train 指令**：以原版 run_20261212_092212 的路徑組出指令，與它 stats.json 的 `command` 逐字相同；並以實際的 gsplat `--help` 確認參數名稱（不需要 GPU）。</li><li>**cleanup**（gpu）：匯入原版 train 092212 與 align 085708 後執行。cleaned.ply、filter_steps.csv 的顆數與原版 run_20261212_110637 **位元組相同 / 數值相同**；渲染 PSNR 差 < 0.001 dB（同 M1 的容許值）。</li><li>**evaluate**：匯入原版整條 run 鏈（ingest … cleanup，含 latest）後執行。物體尺寸、顆數、目標達成表與原版 run_20261212_111256 相同（浮點容許 1e-9 相對差，同 M1）。</li><li>**export**（gpu）：.splat 與原版 run_20261212_111303 **位元組相同**；讀回誤差、網頁設定（除了時間與 run 名稱）、site/index.html 相同；渲染比較差 < 0.001 dB。</li><li>**dense**：匯入原版 run_20261212_061123（稠密工作區），以 `--reuse-dense` 加上原版 run_20261212_111318 的 `--set params.evaluate.table_y_m=0.0` 執行。fused_crop.ply、兩個網格位元組相同，量測、板子平面相同；3DGS ↔ 稠密點距離（gpu）相同。</li></ul> |

**使用者驗收**（指令在寫完時提供）
1. `bash scripts/check.sh` 全過；`pytest -m parity`、`pytest -m gpu` 全過。
2. 在工作區接著 M2 的 align run 實際跑一次：`train --dry-run → train → cleanup → evaluate → export → dense --dry-run`。
   - train：`bilagrid_aa`，整張 PSNR 與原版 22.55 dB 相差 ±1 dB 內（同設定重跑本來就差約 1 dB）。
     原版這組設定本來就未過 PSNR 28 dB 與 20 分鐘兩項門檻（結束碼 2）；新版應該也是 2，門檻不改。
   - cleanup / evaluate / export：以上面的 train 為輸入，只看門檻與合理性（數值會隨訓練的隨機性改變）。
   - 網頁：`cd web && python -m http.server 8080` 能開啟新的模型。
3. 原資料夾沒有被寫入（`find -newer`）。

**使用者的決定**（2026-12-12：「同意，四項都照建議，請繼續撰寫」）
1. **train 的 gsplat 參數名稱檢查**：原版沒有。建議 dry-run 與正式訓練前都執行 `simple_trainer.py <策略> --help`，
   比對指令中的 `--參數` 名稱，不符就停止（同 COLMAP 的 `-h` 檢查，符合 CLAUDE.md 第 1 節第 8 點）。
   代價是每次多約 5–10 秒（載入 torch）。
2. **驗收訓練未過門檻時怎麼接下去**：建議 `gs3d run train --scene box_001 --force-latest`。
   原版 box_001 的 train latest 也是「未達門檻、使用者採用」；不加的話 cleanup 要用 `--input-run` 指定。
3. **dense 的驗收範圍**：建議只做 `--dry-run` 與 parity（`--reuse-dense`）。
   完整的 COLMAP 稠密重建約 65 分鐘（patch match 58 分鐘），而 dense 不在正式流程中；之後需要時再實際跑一次。
4. **web/assets 的位置**：建議維持 `configs/params.yaml` 目前的設定，放在專案根目錄的 `web/assets/`（已在 .gitignore 排除），
   同原版的使用方式。另一個選項是改放工作區（`workspace/web/`），所有產出都在工作區，但網頁要另外複製 index.html。

### 5.4 M4 細節（2026-12-13，**使用者同意；驗收通過**，結果見開頭狀態列）

**原則**
- **不改任何步驟的計算、檢查與門檻**。M4 只加「把步驟串起來執行」與「給前端讀的總表」，步驟程式只有下面列的小改動。
- 流程中每一步的 run 和手動執行 `gs3d run <步驟>` 的 run 相同：同樣的資料夾、檔案、latest 規則與結束碼。
- 前端只讀檔案（status.json、events.jsonl、catalog JSON），不解析 log。HTTP API 是否要做見下方「需要決定」第 2 項。

**1. `gs3d pipeline run`**

```
gs3d pipeline run --scene box_001 --source <session> [--from STEP] [--to STEP] [--set KEY=VALUE ...] [--dry-run]
gs3d pipeline run --scene box_001 --resume [PIPELINE_RUN]
gs3d pipeline status --scene box_001 [--json]
```

- **步驟**依 `runtime/layout.py` 的 `PIPELINE_ORDER`：ingest → preprocess → sfm → align → train → cleanup → evaluate → export。
  - dense 與實驗工具不在其中，照舊以 `gs3d run dense` 單獨執行。
  - `--from` / `--to` 限定範圍，預設全部。`--from` 之前的步驟讀各自的 latest。
- **執行方式**：同一個 Python 行程內，依序呼叫各步驟的 `execute_step`（同 `gs3d run`）。
  - 設定在開始前載入並驗證一次，錯誤一次列完；之後每一步都用同一份設定（設定雜湊相同）。
  - 每一步結束後呼叫 `torch.cuda.empty_cache()`（若已載入 torch），釋放 cleanup / export 渲染用的 GPU 記憶體。
  - gsplat 訓練與 COLMAP 照舊是子行程。
- **上游的指定**：
  - 主要上游在本次流程中有執行時，以 `--input-run` 指定**本次產生的那個 run**，不讀 latest。
    這樣即使有人在中途手動改了 latest，流程內的 run 鏈仍然一致。
  - 主要上游不在本次範圍內時，讀 latest（同手動執行）。
  - 其他上游（cleanup 讀 train 記錄的 align run 等）照步驟原本的規則。
- **何時停止**：
  - 結束碼 2（未達門檻）：停止，不執行後面的步驟，latest 不更新（同手動執行）。
    畫面列出未通過的檢查，並提示接續的方法（見下方 3.）。
  - 結束碼 1（執行錯誤）或 130（Ctrl+C）：停止。
  - 流程本身的結束碼：全部通過 0；停在未達門檻 2；錯誤 1；中斷 130。
- **開始前檢查**（`--dry-run` 只做這一項，不建立任何 step run，結束碼 0 / 1）：
  - 設定驗證。
  - 範圍包含 ingest 時要有 `--source`，且找得到 session.json。
  - 範圍的第一步不是 ingest 時，它的主要上游要有 latest。
  - 外部工具存在：範圍包含 sfm 時檢查 COLMAP 執行檔；包含 train 時檢查 `simple_trainer.py`、CUDA。
  - 列出會執行的步驟、各步的輸入（「本次產生」或 latest 的 run 名稱）。
  - 各步驟原本的參數名稱檢查（COLMAP `-h`、gsplat `--help`）照舊在該步驟開始時執行。
    流程的 `--dry-run` 不逐步執行步驟的 dry-run：sfm 之後的步驟要等上游產生後才組得出指令。
- **同一場景同時只能有一個流程**：
  - `workspace/pipelines/<scene>/.lock`，內容為 pid、主機名稱、開始時間。
  - 該 pid 已不存在時視為過期，自動移除並記錄警告。
  - 流程執行中手動 `gs3d run` 同一場景時只印警告，不阻擋（手動執行的規則不變）。

**2. 流程紀錄**（給接續與前端用；格式寫進 data_contracts 新的第 10 節）

```
workspace/pipelines/<scene>/run_YYYYMMDD_HHMMSS/
├── pipeline.json    要求（範圍、--source、--set、設定雜湊）、每一步的 run 名稱 / 狀態 / 結束碼 / 開始與結束時間、每次接續的紀錄
├── status.json      目前狀態：running | passed | failed | error | interrupted，目前步驟與它的 run 路徑，已完成幾步 / 共幾步
├── events.jsonl     pipeline_start、step_start、step_end、pipeline_end、resume
└── pipeline.log     流程層級的 log（各步驟的 log 照舊在各自的 run 資料夾）
```

- 前端看進度時先讀流程的 status.json，再讀目前步驟 run 的 status.json（M3 已有 gsplat、COLMAP 的進度）。
- `runtime/events.py` 小改動：事件類型與 status 欄位改成可由呼叫端擴充。step run 的格式不變。

**3. 接續（`--resume`）**
- 讀該場景最新的流程紀錄（或指定的那一個），沿用當時的範圍、`--source`、`--set`。
  設定檔在這之間改過時（設定雜湊不同）印出警告，以目前的設定執行。
- 逐步判斷：紀錄中該步的 run **目前是 latest** → 已完成，略過；**第一個不是的步驟**從頭重跑（新的 run），之後的步驟照常執行。
  - 中斷或錯誤的步驟：重跑。gsplat 訓練不能從中途接續，train 會從頭訓練。
  - 未達門檻的步驟：不採用就重跑。要採用時先執行下一項的 `gs3d runs adopt`，該步就變成 latest，接續時會略過。
- 接續寫在同一個流程資料夾，pipeline.json 的 `attempts` 多一筆，events.jsonl 加一個 `resume` 事件。

**4. `gs3d runs adopt`**（新指令）

```
gs3d runs adopt --scene box_001 --step train run_20261213_010351
```

- 把已結束的 run 設為 latest，用途是「未達門檻，使用者看過數據後決定採用」。手動執行時的 `--force-latest` 是事先決定，adopt 是事後決定。
- 只接受狀態是 passed / failed 的 run；error、running、dry_run 會拒絕。
- 在該 run 的 manifest.json 記錄 `adopted`（時間、先前的 latest）。匯入的 run 唯讀，只改 latest.txt，並記錄在 imports.json。
- evaluate 的目標達成表本來就依 checks.json 與 latest 判斷「未達門檻、使用者採用」，不需要改。

**5. 中斷的 run**（runtime 小改動）
- 行程被強制結束（kill -9、斷電）時，status.json / manifest.json 會一直停在 running。
- manifest.json 加 `pid`、`hostname`（第 1 版的新增欄位，舊的 run 沒有這兩個欄位照樣能讀）。
- `gs3d runs list`、catalog：狀態是 running 但同一台主機上已經沒有這個 pid 時，顯示為 `interrupted`。
  只在讀取時判斷，不回寫檔案。

**6. `gs3d catalog`**

```
gs3d catalog [--scene S] [--json] [--output FILE]
```

- 一份 JSON（`schema_version: 1`）給前端，內容：
  - **場景**：`configs/scenes/` 的名稱、類型、說明、實測尺寸、網頁初始視角；工作區有 run 但沒有設定檔的場景也列出。
  - **步驟**：每一步的 latest、所有 run（名稱、狀態、結束碼、建立時間、是否匯入、是否採用、未通過的檢查名稱）。
  - **主要指標**：從 stats.json 取出幾個鍵，例如 sfm 的註冊比例與重投影誤差、train 的 PSNR / SSIM / LPIPS / 顆數、
    evaluate 的物體尺寸與誤差、export 的 .splat 大小。
    要取哪些鍵寫在 `runtime/layout.py`（`StepInfo.metrics`），stats.json 沒有該鍵時省略。
  - **主要產出**：每一步的主要檔案與類型（影像 / 點雲 / 模型 / 網頁），例如 cleanup 的 cleaned.ply、export 的 site/、evaluate 的 summary.md。
    只列出存在的檔案與大小。同樣定義在 `StepInfo.outputs`。
  - **網頁模型**：`web/assets/<scene>.splat`、`<scene>.json` 是否存在、大小、來自哪個 export run。
  - **流程**：該場景的流程紀錄與目前狀態。
- 不加 `--json` 時印成易讀的表格。
- 只讀取，不寫任何檔案（`--output` 除外）。
- 放在 `pipeline/catalog.py`（第 5 層），不 import steps；evaluate 的 run 追溯不改。
- 格式寫進 data_contracts 新的第 11 節。

**模組與檔案**

| 檔案 | 內容 |
|------|------|
| `pipeline/runner.py` | `PipelineRequest`、`plan_pipeline()`（純函式：範圍、各步的輸入、開始前檢查）、`run_pipeline()`、`resume_pipeline()` |
| `pipeline/record.py` | 流程資料夾、pipeline.json、status / events、鎖檔 |
| `pipeline/catalog.py` | `build_catalog()` |
| `runtime/layout.py` | `StepInfo` 加 `metrics`、`outputs` |
| `runtime/run.py` | `adopt_run()`；`run_status()` 加 `interrupted` 判斷 |
| `runtime/manifest.py` | 加 `pid`、`hostname`；adopt 的紀錄 |
| `runtime/events.py` | 事件類型、status 欄位可擴充 |
| `steps/base.py` | `execute_step()` 加 `on_start(run_dir)` 回呼，流程一建立 run 就記錄，前端可以馬上找到 |
| `core/gpu.py` | `release_cuda_cache()`（torch 沒有載入時不做事） |
| `cli.py` | `pipeline run / status`、`runs adopt`、`catalog`；`gs3d run` 遇到流程鎖時印警告 |

**測試**

| 類別 | 內容 |
|------|------|
| `tests/unit/` | <ul><li>runner 用假的步驟（測試注入，不執行真的步驟）：順序、`--from` / `--to`、主要上游以本次產生的 run 指定、遇到結束碼 2 / 1 停止、Ctrl+C → 130 與紀錄 interrupted。</li><li>接續：略過已是 latest 的步驟、adopt 後略過、手動改了 latest 時從該步重跑、設定雜湊不同時警告。</li><li>開始前檢查：缺 `--source`、上游沒有 latest、`--from` 在 `--to` 之後，都在建立任何 run 前報錯。</li><li>鎖檔：同時兩個流程會被拒絕；pid 不存在時視為過期。</li><li>`runs adopt`：狀態限制、manifest 紀錄、匯入的 run。</li><li>`run_status` 的 interrupted 判斷；catalog 以合成的工作區（各種狀態、匯入、網頁模型）檢查 JSON 欄位。</li><li>端到端（CPU、合成資料）：用 M2 測試的合成 session 執行 `pipeline run --to preprocess`，再 `--resume`。</li></ul> |
| `tests/parity/`（gpu） | 匯入原版整條 run 鏈後執行 `pipeline run --from cleanup --to export`：cleaned.ply、.splat 與原版位元組相同（確認流程傳遞的上游 run 正確；計算本身 M3 已驗證）。 |

**文件**：`docs/pipeline.md`（新）；data_contracts 第 2 節（manifest 的 pid、adopted）、第 10 節（流程紀錄）、第 11 節（catalog）；
architecture 第 4 節；README 的使用方式；migration（原版沒有 run_pipeline，對應原 REFACTOR_PLAN P3-1 至 P3-5）；CHANGELOG。

**使用者驗收**（指令在寫完時提供）
1. `bash scripts/check.sh` 全過；`pytest -m parity`、`pytest -m gpu` 全過。
2. `gs3d pipeline run --scene box_001 --dry-run --source …`：列出 8 步與各步的輸入，沒有建立 step run。
3. 在工作區實際執行一次完整流程，測試中斷與接續：
   - (a) `gs3d pipeline run --scene box_001 --source ../1159999_期末專題/data/box_001/20261202_175718 --set params.ingest.link_mode=copy`，
     在 sfm 執行中按 Ctrl+C → 結束碼 130，流程狀態 interrupted。
   - (b) `gs3d pipeline run --scene box_001 --resume`：ingest、preprocess 略過，sfm 從頭重跑 → align → train。
     train 預期和原版、M3 一樣未過 PSNR 與時間門檻（門檻不變）→ 停在 train，結束碼 2。
   - (c) 看過 train 的數據後 `gs3d runs adopt --scene box_001 --step train <run>`，再 `--resume`：cleanup → evaluate → export，結束碼 0。
   - 數值只看門檻與合理性（COLMAP、訓練有隨機性），與原版的差距同 M2、M3 的標準：sfm 0.804 px ±0.01、train 整張 PSNR ±1 dB。
   - 約 45 分鐘（train 約 27 分鐘）。
4. `gs3d catalog --scene box_001 --json` 列出上面的 run、採用的 train run、網頁模型；執行中另開終端機看 `gs3d pipeline status` 會更新進度。
5. 原資料夾沒有被寫入（`find -newer`）。

**需要使用者決定**（建議值寫在前面）
1. **未達門檻時怎麼繼續**：
   - 建議：停下 → 使用者看數據 → `gs3d runs adopt` → `--resume`。符合「未達門檻時由使用者決定」，不用重跑 27 分鐘的訓練。
   - 另一個選項：再加 `pipeline run --accept train`，事先決定某一步未達門檻也採用（等於該步加 `--force-latest`），適合無人看管的長時間執行。
     可以之後需要時再加。
2. **HTTP API**：
   - 建議 M4 **不做**，只做檔案介面（catalog、status.json、events.jsonl），另寫 `docs/api.md` 說明前端怎麼讀。等前端需求明確再做。
   - (b) 用 Python 標準函式庫做唯讀的 `gs3d serve`：提供 catalog、status、events 與 `web/` 靜態檔。不用新套件，不能送出工作。
   - (c) FastAPI，可送出 / 取消工作：要新增 fastapi、uvicorn 兩個套件（依規範要先問），還要處理工作佇列。工作量約為 M4 其他部分的一半。
3. **驗收時的完整執行**：建議照上面第 3 項實際跑一次（約 45 分鐘）。
   若不想重跑訓練，可以改成 (a)–(b) 只跑到 align（`--to align`），train 之後用 M3 的 run 以 `--from cleanup` 測試；這樣就沒有驗到「從 ingest 一路跑到 export」。

**使用者的決定**（2026-12-13：「同意，三項都照建議，請繼續撰寫」）
1. 未達門檻時：停下 → 使用者看數據 → `gs3d runs adopt` → `--resume`。不做 `--accept`。
2. HTTP API：M4 不做，只做檔案介面，另寫 `docs/api.md`。
3. 驗收時實際從 ingest 跑到 export（含 Ctrl+C 中斷、接續、adopt）。

**實作時的細節**（寫程式時決定，不影響上面的行為）
- 流程的 log 用獨立的 logger（`gs3d-pipeline`），寫到終端機與 `pipeline.log`；各步驟的 log 照舊寫到自己的 run.log。
- `gs3d pipeline run --resume` 不接受 `--from`、`--to`、`--source`、`--set`：接續一律沿用原本的要求，避免同一個流程紀錄混用兩種設定。
- 流程紀錄的狀態也有 `interrupted` 判斷（狀態是 running，但同一台主機上已經沒有該 pid）。
- 「開始前檢查」的外部工具檢查（COLMAP、gsplat、CUDA）在單元測試中關掉（`check_tools=False`），測試用假的步驟。

### 5.5 M5 細節（2026-12-13，**使用者同意；驗收通過**，結果見開頭狀態列）

**原則**
- 移植原資料夾的 `tools/sfm_sweep.py`、`tools/train_sweep.py`。
  - 比較方法、指標、遮罩、比較表欄位、`sweep_state.json` 格式都不變。
  - 原版的 sweep run（已匯入 `workspace/runs/08_sweep/`、`10_sweep/`）可以直接 `--resume`。
- 實驗不是門檻：
  - 各組照常記錄 sfm / align / train 的檢查結果。
  - 各組都以 `--no-latest` 執行，這三步的 latest.txt 不變。
  - 選哪一組由使用者決定。
- 不改任何步驟的計算、檢查與門檻。設定沿用現有的鍵：
  - `params.sfm_sweep`、`params.sweep`
  - `pipeline.colmap.presets`、`pipeline.trainer.presets`

**做法**
- **位置**：做成兩個實驗步驟 `steps/sfm_sweep.py`、`steps/train_sweep.py`，用 `gs3d run sfm_sweep | train_sweep --scene …` 執行。
  - layout 已經有這兩步：`08_sweep`、`10_sweep`，標記為 experimental。
  - 好處：沿用 StepContext 的 run 資料夾、manifest、status / events、檢查與結束碼；`runs list`、catalog 直接列出。
  - 不放進 `gs3d pipeline run` 的流程。
  - 第 3 節的目錄圖原本寫成放在根目錄的 `tools/`，同意後一併改成這個位置。
- **每一組用子行程執行**：
  - 指令：`python -m gs3d_pipeline run <sfm|align|train> --scene … --no-latest [--input-run …] [使用者的 --set …] --set pipeline.<colmap|trainer>.preset=<名稱>`。
    使用者的 `--set` 放前面，設定組放最後，同原版。
  - 同原版：一組當掉只影響該組；每組結束時，GPU 記憶體由作業系統完全釋放。
  - 不再用腳本路徑呼叫（第 4 節「改用套件的 API」）。
  - **找出這一組建立的 run**：
    - 原版比對執行前後資料夾的差異；同時有其他執行時會抓錯。
    - 改為比對 run 的 manifest `pid`（M4 加入）是否等於子行程的 pid。
    - `runtime/commands.py` 的 `CommandResult` 加 `pid` 欄位。
  - 子行程的完整輸出寫到 `logs/<sfm|align|train>_<名稱>.log`。終端機只顯示進度與檢查結果，篩選規則同原版。
- **防崩潰**（同原版）：
  - 每組開始前檢查硬碟剩餘空間（`min_free_gb`）。
  - 每組結束就寫 `sweep_state.json`。
  - 比較階段某一組出錯，只略過那一組。
- **Ctrl+C**：子行程一起結束，sweep run 記為中斷（結束碼 130）；之後用 `--resume <sweep run>` 接續。
- **純計算移到 core**，並補單元測試：
  - `core/compare.py`：顏色仿射校正 `color_fit`、`mask_bbox`、`nanmean`、`crop_gaussians`，以及多尺度相機的 K 縮放。
  - 對照圖 `draw_compare` 移到 `core/plots.py`。
- **train_sweep 的比較階段**：
  - 用 `core/render.GaussianRenderer`（GPU）。
  - 用 `steps/_runs.test_views` / `render_mode_of`，和 cleanup、export 相同。
  - 每組比較完釋放 GPU 快取。

**sfm_sweep**（原 `tools/sfm_sweep.py`）
- 參數：`--presets a,b`、`--input-run <preprocess run>`、`--set`。
  - **新增** `--resume <sweep run>`：沿用已完成的組。原版沒有這個參數；加上後和 train_sweep 一致。
- 每一組：
  - 先跑 sfm；結束碼 0 或 2 都繼續。
  - 有 `sparse_txt/images.txt` 才跑 align（`--input-run` 指定該組的 sfm run）。
- 比較表 `sfm_sweep_summary.md` / `.csv` 同原版：欄位、主要指標（ChArUco 角點重投影 px）、「既有 latest」列、雜訊底線。

**train_sweep**（原 `tools/train_sweep.py`）
- 參數：`--presets`、`--input-run <align run>`、`--resume <sweep run>`、`--reuse 名稱=<train run>`，同原版。
- 比較內容同原版：
  - gsplat 的整張指標。
  - 物體區域 PSNR：各組以 crop 裁切後、alpha > `opaque_alpha` 的像素取交集；`mask_mode: ref` 只供對照。
  - 顏色校正、覆蓋率、多尺度（`eval_scales`）；每組用自己訓練時的渲染模式。
- 產出：`sweep_summary.md` / `.csv`、`compare_<名稱>.jpg`。
- 用語：原版 md 的「盒子區域」改成「物體區域」，和原 REFACTOR_PLAN P1、M3 一致。CSV 的欄名（`roi_*`）不變。
- 結束時提示正式執行的指令：`gs3d run train --scene … --set pipeline.trainer.preset=<名稱>`。

**模組**

| 檔案 | 內容 |
|------|------|
| `steps/sfm_sweep.py`、`steps/train_sweep.py` | 新增：兩個實驗步驟（StepDef，`add_arguments` 加入 `--presets`、`--resume`、`--reuse`） |
| `steps/_sweep.py` | 新增，兩者共用：驗證設定組、組子行程指令、以 pid 找 run、讀寫與接續 `sweep_state.json`、檢查硬碟空間 |
| `core/compare.py` | 新增：`color_fit`、`mask_bbox`、`nanmean`、`crop_gaussians`、`scale_K` |
| `core/plots.py` | 加入 `draw_compare` |
| `runtime/commands.py` | `CommandResult` 加 `pid` |
| `runtime/layout.py` | 兩個實驗步驟的 catalog 指標與產出 |
| `steps/__init__.py` | 註冊兩個步驟 |

**測試**
- `tests/unit/test_core_compare.py`：
  - `color_fit` 能還原已知的仿射轉換；遮罩太小時不校正。
  - `mask_bbox` 的外擴，以及空遮罩。
  - `nanmean` 忽略 None；全部是 None 時回傳 None。
  - crop 的邊界、K 縮放。
- `tests/unit/test_sweeps.py`：用假的子行程（注入的啟動函式會建立假的 run、stats、checks）測試：
  - 執行順序；`--set` 的順序。
  - 以 pid 找 run：同時有其他新的 run 也不會抓錯。
  - 一組失敗後繼續；全部失敗時結束碼 2。
  - 硬碟不足時，該組與之後各組記為 skipped。
  - `--resume`、`--reuse`。
  - latest 不變；`sweep_state.json` 的格式。
  - 未知或重複的設定組會報錯。
  - Ctrl+C 中斷後接續。
  - 比較表：用固定輸入時，欄位與原版相同。
  - 沒有 CUDA 時只列 gsplat 指標（警告，不算失敗）。
- parity：
  - train_sweep（cuda）：`--resume run_20261212_111742 --presets bilagrid,bilagrid_aa --set params.sweep.ref_preset=bilagrid`，
    也就是原版當時的參數。`sweep_summary.csv` 全部欄位、md 表格的資料列都要和原版相同。
    - GPU 渲染的欄位（物體區域 PSNR、Δ、覆蓋率）容許絕對差 0.001（同 cleanup）；md 中這些格容許末位差 1（四捨五入邊界）。
  - sfm_sweep：`--resume run_20261212_075957 --presets default,feat16k,affine_dsp,guided,hq`。
    這 5 組與「既有 latest」列在 CSV、md 表格中要和原版相同。
    - 不列 global：原版這組失敗，接續時會重跑。
    - 「既有 latest」：測試用 tmp 工作區，匯入原版當時的 sfm / align latest（run_20261203_084228、run_20261203_085708）。
  - 兩者都不啟動子行程（所有組都沿用），只讀原資料夾，輸出寫到 tmp。

**文件**
- 新增 `docs/steps/sfm_sweep.md`、`docs/steps/train_sweep.md`。
- data_contracts 新增一節：`sweep_state.json` 的格式。
- 同步更新：README 的使用方式、migration、CHANGELOG、architecture、本計劃第 3、4 節。

**使用者驗收**（指令寫完後提供）
1. `bash scripts/check.sh` 全過；`pytest -m parity`、`pytest -m gpu` 全過。
2. 實際執行短版本：
   - `gs3d run sfm_sweep --scene box_001 --presets default,feat16k`（約 4 分鐘）：
     - 兩組都完成 sfm → align。
     - 比較表有「既有 latest」列與雜訊底線。
     - sfm、align 的 latest 不變。
   - `gs3d run train_sweep --scene box_001 --presets bilagrid,bilagrid_aa --set pipeline.trainer.max_steps=3000`（每組約 3 分鐘）：
     - 訓練步數縮短只是為了測流程，結果會未達 train 的門檻，這是預期的。
     - train 的 latest 不變。
     - 原本還要在第 2 組按 Ctrl+C 再 `--resume`。使用者決定不再以手動中斷驗收（2026-12-13：「不用一直測試中斷狀態」）；
       接續功能保留（跳電、程式錯誤時用），由單元測試（假的子行程）與 parity（接續原版 sweep run）驗證。
3. 原資料夾沒有被寫入（`find -newer`）。

**需要使用者決定**（建議值寫在前面）
1. **放在哪裡**：
   - 建議：做成實驗步驟，用 `gs3d run sfm_sweep | train_sweep` 執行。
   - 另一個選項：照第 3 節原本的寫法，放在根目錄 `tools/` 當腳本；要另外處理 import 和指令入口。
2. **每組怎麼執行**：
   - 建議：子行程，同原版。
   - 另一個選項：同一個行程內執行。GPU 記憶體不會完全釋放，一組崩潰會中止整個實驗。
3. **sfm_sweep 加 `--resume`**：建議加。
4. **驗收的實際執行**：
   - 建議：上面的短版本，約 15 分鐘。
   - 完整重跑原版 8 組訓練要約 4 小時，不建議。

**使用者的決定**（2026-12-13：「同意，四項都照建議，請繼續撰寫」）
1. 做成實驗步驟：`gs3d run sfm_sweep | train_sweep`。
2. 每組以子行程執行。
3. sfm_sweep 加 `--resume`。
4. 驗收用短版本的實際執行。

**實作時的細節**（寫程式時決定，不影響上面的行為）
- 子行程指令帶 `--root`、`--workspace`，與目前的執行相同；環境變數加 `PYTHONUNBUFFERED=1`（同原版）。
- 主要上游（sfm_sweep 的 preprocess run、train_sweep 的 align run）在第一組要執行時解析一次，
  之後各組都以 `--input-run` 指定同一個 run。原版每組讀當時的 latest，執行中 latest 改變時各組會用到不同的資料。
- 兩個步驟共用 `--presets`、`--resume`；`--reuse` 只有 train_sweep 支援（sfm_sweep 指定時報錯）。
- md 比較表的標題與欄名改用本專案的步驟名稱（S8 → sfm、S9 → align、S10 → train），資料列不變。
- `sweep_state.json` 每組多記 `pid`（子行程），與 run 的 manifest 對照；原版的 sweep run 沒有這個欄位，接續時照樣可讀。

## 6. 驗收基準（box_001，原資料夾 2026-12-12 的結果）

| 步驟 | 原版 run | 數值 |
|------|----------|------|
| S8 | run_20261203_084228 | 120/120、0.804 px、1 個模型 |
| S9 | run_20261203_085708 | 88/88 角點、s = 0.154189、角點殘差 RMS 0.058 mm、相機間距誤差 0.88% |
| S10 | run_20261212_092212（bilagrid_aa） | PSNR 22.55、SSIM 0.8964、LPIPS 0.1731、3,128,563 顆 |
| S12 | run_20261212_110637 | 1,429,768 顆；渲染一致性 22.55 = 22.55 dB；不透明區域 24.95 → 24.85 dB |
| S11 | run_20261212_111256 | 213.2 × 141.4 × 105.2 mm；誤差 1.54 / 1.00 / 0.21% |
| S14 | run_20261212_111303 | 45.8 MB；SH 損失 −0.48 dB；.splat vs .ply 不透明區域 31.91 dB |
| dense | run_20261212_111318（`table_y_m=0`） | 218.6 × 145.4 × 103.3 mm；板面 +0.54 mm；物體周圍 −2.37 mm、板子外圍 −2.35 mm |
| train_sweep | run_20261212_111742 | 物體區域（校正）26.34 / 26.30；×0.25 19.58 / 22.38；覆蓋率 48.1 / 44.4% |

## 7. 需要使用者決定（建議值寫在前面）

1. **套件名稱**：建議 `gs3d_pipeline`（CLI 指令為 `gs3d`）。
2. **工作區位置**（資料與 run）：建議 `1159999_期末專題_server/workspace/`，不上傳 git。原始資料以硬連結從 `../1159999_期末專題/data/` 匯入，原檔不動。
3. **rig.yaml / board.yaml**：建議複製到 `configs/`，記錄來源與 SHA-256。之後 Pi 重新標定時，由使用者把新的 rig.yaml 複製過來，`config check` 會顯示來源。
4. **新增套件**：在 gs3d 環境安裝 `pydantic>=2`、`pytest`、`ruff`、`mypy`。這四個都不影響 numpy 1.26.4 的固定版本。M0 開始時會提供安裝指令。
5. **Pi 端的錄影模式**（M6 需要）：要改 `S5/capture_rig.py`，和「原資料夾不改」衝突。選項如下，可以到 M6 再決定：
   - (a) 例外允許在原資料夾修改 Pi 端
   - (b) 另開 `1159999_期末專題_pi/`
   - (c) 放在本專案的 `pi/`
6. **原資料夾的文件**：建議只在原資料夾的 README.md、CLAUDE.md、REFACTOR_PLAN.md 各加一行，指向本專案，並註明 P2 / P3 改在本專案實作。只改文件，不改程式。
