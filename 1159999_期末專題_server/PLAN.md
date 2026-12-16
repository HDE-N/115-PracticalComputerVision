# 計劃書：伺服器端程式獨立為 `1159999_期末專題_server`

> 狀態：**使用者同意（2026-12-12）。M0、M1（核心模組）、M2（前段步驟）、M3（後段步驟）、M4（流程與前端準備）、
> M5（實驗工具）驗收通過**，細節見第 5.1–5.5 節。網頁檢視器已由使用者確認可正常開啟（M3）。
> **M6（錄影 / 大資料集）：計劃書使用者同意（2026-12-13：「同意，七項都照建議，先做 M6c」）**，見第 5.6 節。
> 子階段順序改成 M6c → M6a → M6b（Pi 暫時不能用，M6c 不需要錄影）。
> **M6c 細節（第 5.7 節）使用者同意（2026-12-13：「同意，四項都照建議，開始寫 M6c」）；驗收通過（2026-12-13：「同意，標成驗收通過」）**。
> **M6a 細節（第 5.8 節）：使用者同意（2026-12-13：「同意，六項都照建議，開始寫 M6a」）；程式驗收通過（2026-12-13，第 1、2、4 項），
> 實際錄影待驗（第 3 項，等 Pi 能用時隨 M6b 一起驗收，決定 4）**。2026-12-13 專案檢查後加入第 0 項「共通整理」
> （影像清單 `images.csv`、板子厚度、單元測試合成場景、拆開 `run()`、環境檔、小項；使用者：「同意，六項都照建議，先寫進 M6a 計劃書」）。
> **M6b 細節（第 5.9 節）：使用者同意（2026-12-13：「照建議」）；程式驗收通過（2026-12-14，第 1、2、4 項），
> 實際錄影待驗（第 3 項，等 Pi 能用時與 M6a 一起驗收）**。
> **M6d（多段錄影合併，第 5.10 節）：使用者同意（2026-12-15，決定 1–3 照建議）；程式與文件寫完（2026-12-15）；驗收通過（2026-12-16：「請你修改成驗收通過，並commit」）**。
> - M6d 驗收執行（2026-12-15，使用者執行；輸出在 `workspace/m6d_*.log`）：
>   - `bash scripts/check.sh`：第一、二次 ruff（行寬）與 mypy（變數重複使用、型別註記）未過，修正（只改寫法）後全過（486 個單元測試）；
>     `pytest -m parity` 20 passed、`pytest -m gpu` 15 passed。
>   - 單段不變：preprocess（`max_per_cam=1500`，run_20261215_073722）的 `images/`、`timeline.jpg`、`checks.json` 與
>     run_20261214_071811 相同，csv 只多 `session` 欄、stats 只多 `sessions`；train dry-run 的 holdout、測試清單、指令相同。
>   - 兩段合併（流程 run_20261215_075757 起）：ingest 140957 通過；preprocess run_20261215_075522 保留 1,558 張
>     （cam0 711、cam1 847；位移 501.698 秒）；sfm run_20261215_075757 一個模型、1554/1558，重投影 1.026 px 未過 1.0 → 使用者採用；
>     align 通過（方格 29.998 mm、相機間距誤差 0.15%）；train run_20261215_141252 各段各自 8 段留出，PSNR 19.82 / SSIM 0.855 /
>     LPIPS 0.257，PSNR、LPIPS 未過 → 使用者採用；cleanup（137.8 萬顆）、evaluate（最大一團 298.1 × 255.1 × 38.2 mm）、
>     export（44.1 MB）通過，網頁換成兩段合併的模型。
> - M6a 驗收（2026-12-13，使用者執行；輸出在 `workspace/m6a_*.log`）：
>   - `bash scripts/check.sh`：第一次 ruff 5 項（`os.replace` 改 `Path.replace`、時間軸圖內部函式綁定迴圈變數、多餘的 `int()`、
>     兩個測試的 import 排序）與 mypy 2 項（`torchvision` 沒有型別資訊，加進 pyproject 的忽略清單）未過，
>     修正（只改寫法與設定，數值不變）後全過（447 個單元測試）。
>   - `pytest -m parity`：20 passed；`pytest -m gpu`：15 passed（含 `test_jpeg_gpu.py` 3 項）。
>   - `gs3d run preprocess --scene box_001 --no-latest`（run_20261213_224722）：多出 `images.csv`（120 列，`t_s` 有值）；
>     `images/`、`frames.csv`、`groups.csv`、`checks.json`、`stats.json`、`rejected_p01.jpg` 與 latest（run_20261213_052356）逐位元組相同；
>     `manifest.json`、`config_used.yaml` 只差 run 名稱、時間、旗標、git commit 與新增的設定項。
>   - 網頁：不加 `?scene=` 顯示提示，`?scene=box_001` 正常顯示（使用者確認）。
>   - `find ../1159999_期末專題 -newermt "2026-12-13 14:00"`：沒有結果。
> - M6c 驗收（2026-12-13，使用者執行；都加 `--no-latest`，latest 不變）：
>   - `bash scripts/check.sh`：全部通過（395 個單元測試）；`pytest -m parity`、`pytest -m gpu`：沒有失敗。
>   - `crop: auto`：
>     - align run_20261213_134724 通過；自動裁切框 x −0.237～+0.685、y −0.030～+0.217、z −0.525～+0.232 m
>       （桌面點 14,921），`align_check.jpg` 畫出框。
>     - cleanup run_20261213_134727 通過（用 train 的 align run_20261213_041415 算框，與上面相差 < 1 cm）：
>       保留 1,940,321 顆（62.2%；手填框 45.9%），不透明區域 PSNR 下降 0.29 dB（手填框 0.10 dB），預估 .splat 62.1 MB；
>       「裁切框邊界」只警告（x_max 1.12%；手填框也只警告，z_min 1.13%）。
>     - evaluate run_20261213_135344：物體尺寸未過（觀察紀錄，不修改）。
>       自動框包住整張桌面，桌上的雜物連成最大的一團（718.7 × 504.3 × 204.5 mm），單一物體模式量的是最大的一團；
>       盒子是第 2 團，213.3 × 141.3 × 105.4 mm，與手填框相同。
>       使用者說明：box_001 只用於小規模測試，不為這份資料集做優化。
>   - 多物體（evaluate run_20261213_134845，`objects=[box]`）：「物體尺寸：box」配到 #1，誤差 1.55% / 0.89% / 0.37%，與 latest 相同；
>     沒配到的 2 個區域只列出。
>   - export 裁減（run_20261213_134846，`max_size_mb=20`，輸出到 `workspace/m6c_web`）：
>     1,432,319 → 625,000 顆，20,000,000 bytes；「裁減到大小上限」警告出現；讀回通過；
>     不透明區域 PSNR（vs 實拍）cleaned.ply 24.94 dB → .splat 21.32 dB。
>   - `find ../1159999_期末專題 -newermt "2026-12-13 13:35"`：沒有結果。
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

### 5.6 M6 計劃書（2026-12-13，**使用者同意**；M6c 先做，細節見第 5.7 節）

**目標**：拍攝方式改成錄影，拍桌上所有物體。伺服器從錄影挑出清晰的影格，完成 ingest → export 的完整流程。
時間不限，只求成果最好。現有的 Pi「組」資料（box_001）照舊可用，結果不能改變（既有 parity 全部要通過）。

**現況**（2026-12-13 檢查）
- 伺服器上還沒有任何錄影資料。
- Pi 端錄影在 Pi 專案 P3 完成：2026-12-13 伺服器檢查通過（commit 12a26ba），待 Pi 實機驗收（`../1159999_期末專題_pi/PLAN.md` 第 8 節）。
- 已有、可以沿用：
  - sfm 的「自產配對清單 + `matches_importer`」與 `vocab_tree_matcher`（迴路偵測）；
  - 訓練設定組的 `steps_scaler`（gsplat `--steps-scaler`）；
  - `doctor` 已檢查 ffmpeg；gs3d 環境有 imageio-ffmpeg、scipy。
- gsplat 的測試視角固定是「影像名稱排序後，索引 % test_every == 0」（`examples/datasets/colmap.py`），沒有參數可指定清單。

**分成三個子階段**（各自驗收，通過後才做下一個）

| 子階段 | 內容 | 驗收資料 |
|--------|------|----------|
| M6a 錄影與匯入 | ingest 錄影模式（多個片段）、preprocess 挑影格 | Pi 專案 P3 錄的測試錄影 |
| M6b 位姿與訓練 | sfm 依時間配對 + 迴路偵測、align 相機間距檢查、train 步數縮放與整段留出測試 | 第一份正式錄影（繞桌 3 圈以上） |
| M6c 清理、量測、匯出 | cleanup `crop: auto`、evaluate 多物體量測、export 超過大小上限時裁減 | 先用 box_001（第 5.7 節）；多物體的實際驗收等第一份正式錄影 |

- 2026-12-13 使用者決定：Pi 暫時不能用，**先做 M6c**，順序改成 M6c → M6a → M6b。

#### M6a 錄影與匯入

**1. 錄影來源**（2026-12-13 使用者決定）：Pi 端程式單獨放在 `../1159999_期末專題_pi/`，以一個網頁整合拍照、標定、錄影、串流、檔案管理。
- 一個片段最多 1 分鐘，自動切換；一次錄影是一個 session，含多個片段。
- 格式以 Pi 專案 PLAN.md 第 2.2、8.3 節為準（P3 已實作）：
  ```
  <session>/
  ├── session.json             mode: video、scene、profile、segment_s、t0_ns、clock（v4l2_buffer 或 monotonic）與檢查結果、
  │                            相機（by-path、解析度、fps）與控制項讀回、開始時的標定狀態
  ├── seg_0001/
  │   ├── cam0.mjpeg、cam1.mjpeg   原始 JPEG 依序相接（EOI 之後補的 0 保留）
  │   ├── cam0.csv、cam1.csv       frame,t_ns,t_read_ns,offset,bytes（t_ns 是採用的時間戳，兩台同一個時鐘）
  │   ├── segment.json             各台影格數、fps、掉幀、最大間隔、和上一段的間隔、佇列滿丟掉的張數、重新連線；
  │   │                            最高溫度、電壓旗標；結束原因（segment_end / stopped / disk_low / write_error）
  │   └── SHA256SUMS               本片段各檔（路徑相對於片段資料夾）
  ├── seg_0002/ …
  ├── notes.txt
  └── session_summary.json         片段數、總長、各台統計、停止原因
  ```
- 片段沒有 `segment.json` 表示沒有正常結束（例：斷電）；以 CSV 中 offset + bytes 不超過檔案長度的列為準。
- 使用者可以在 Pi 上刪除單一片段，所以片段編號可能不連續。
- Pi 端的掉幀算法：相鄰間隔 > 1.5 T 時，掉幀數 = round(間隔 / T) − 1；比例 = 掉幀數 / (影格數 + 掉幀數)。
- 資料量估計：2048×1536、30 fps、兩台，約 16 MB/s，10 分鐘約 10 GB、36,000 個影格。

**2. ingest 錄影模式**（`session.json` 的 `mode: video` 時）
- 匯入方式同現在：硬連結到 `data/raw/`（`.mjpeg`、`.csv` 與 json，不拆檔）。
  - 依各片段的 `SHA256SUMS` 驗證傳輸；依索引逐張檢查影格（大小、JPEG 結構、解碼）。
- 片段：依時間戳串起所有片段；片段之間有空檔（使用者刪除片段，或停止後再錄）時照常匯入，記錄空檔長度。
  沒有 `segment.json` 的片段照常匯入（只用完整的列），列為警告。
- 新增的檢查：
  - 時間戳遞增；
  - 實際 fps；
  - 掉幀比例（算法同 Pi 端）；
  - 兩台錄影時間重疊的比例；
  - 解析度、對焦與標定相同（同現在）。
- 輸出：`manifest.csv` 多兩欄 `segment`、`t_s`（相對於錄影開始的秒數），沒有 `groups.csv`；縮圖總覽改成每 N 秒一張。

**3. preprocess 挑影格**（錄影模式取代「整組剔除」與「與上一組比較」）
1. 每台相機依時間切成小窗（預設 0.25 秒），每窗挑最清晰的一張（縮圖上的 Laplacian 變異數）。
2. 和同一台上一張保留的影格比，畫面差異太小的不要（相機停著不動時，只留最清晰的一張）。
3. 清晰度低於「前後 10 秒的中位數 × 比例」的不要：用局部中位數，光線或畫面內容改變時也不會誤判。
4. 保留張數超過上限（預設每台 1500 張）時，自動加大小窗。
- 輸出：`images/cam{i}/<時間 ms>.jpg`（依索引從 `.mjpeg` 切出的原始 bytes，不重新壓縮）與 `frames.csv`
  （每張的片段、時間、清晰度、選 / 不選與原因）。
- 新增檢查：
  - 每台保留張數 ≥ 下限；
  - 時間覆蓋：連續 N 秒以上沒有保留影格時只警告，代表那段太模糊。

#### M6b 位姿與訓練

**4. sfm**
- 配對：影像數 ≤ `exhaustive_max_images`（預設 400）時照舊用 exhaustive，box_001 不變；超過時改用依時間配對。
  - 依時間配對用自產清單 + `matches_importer`：同一台前後 N 張；兩台之間時間差 ≤ 視窗的影格。
  - 再加 `vocab_tree_matcher` 做迴路偵測，接上繞圈回到起點的部分。
- COLMAP 4.2.1 的詞彙樹格式與官方下載位置，實作前先查官方文件，並請使用者執行 `colmap vocab_tree_matcher -h` 確認。
- 固定內參、不使用 rig（兩台沒有硬體同步）；mapper 維持 incremental，影像多時較慢，但時間不限。

**5. align**
- 相機間距檢查只比「兩台時間差 ≤ `baseline_pair_max_dt_ms`（預設 5 ms）」的影格對：錄影時兩台不同步，而且相機在移動。
- 其他不變；偵測 ChArUco 的影像上限 `max_images` 改成依時間平均取樣。

**6. train**
- 步數：`max(max_steps, steps_per_image × 訓練影像數)`，換算成 `--steps-scaler`，增密排程跟著縮放；上限 `max_steps_scaler`。
  - 預設 `steps_per_image` 讓 box_001 不變（105 張時仍是 30000 步）。
  - 估計：2000 張、每張 200 步，約 40 萬步，訓練約 6 小時（以 box_001 每 30000 步 27 分鐘推估）。
- 測試視角（決定 4）：錄影模式改成整段留出，例如每 30 秒取 1 秒；前後各 0.5 秒的影格也不拿來訓練，避免和測試影格幾乎相同。
  - gsplat 不能指定測試清單：train 另建一份訓練資料夾（影像硬連結），依新的檔名順序，讓測試影格剛好落在 `% test_every == 0` 的位置。
  - 新的檔名寫回模型的 images.bin。gsplat 不需修改，它算出的指標就是整段留出的指標。
  - 測試清單寫進 train run（`test_views.txt`）。cleanup、export、train_sweep、dense 都從 train run 讀這份清單，取代「每 N 張取 1 張」。
  - 照片模式（box_001）不變。

#### M6c 清理、量測、匯出

**7. cleanup `crop: auto`**
- 用 align 後的稀疏點，找 y ≈ 0 的點（桌面與板子），取 xz 的範圍（百分位）外擴，作為裁切方框。
- 高度上限取桌面以上稀疏點的高百分位再外擴。
- 結果畫在檢查圖上，給使用者確認；手填方框照舊可用，場景檔寫 `crop: auto` 才啟用。

**8. evaluate 多物體量測**
- 量所有高於桌面的連通區域，依大小列出，而不是只量最大的一團。每個區域用 minAreaRect 與百分位求長、寬、高。
- 場景檔新增 `measured.objects: [{name, dims_mm}]`。用最佳配對（scipy `linear_sum_assignment`）對上量到的物體，逐一檢查誤差（門檻同現在 3%）。
- 檢查圖上標每個物體的編號與名稱。
- 舊的 `measured.object_dims_mm`（只量最大的一個）照舊可用，box_001 結果不變。
- dense 這次不改：仍然只量最大的物體。

**9. export 超過大小上限時**
- 依重要度（現有排序）只保留到上限內的高斯數。記錄捨棄比例，並用現有的「.splat vs .ply」渲染比較記錄損失。
- 門檻不變（< 100 MB）；裁減時另加一項只警告的檢查。
- 保留 SH 的壓縮格式不在 M6 做（決定 6）。

**共通**
- 新的參數與檢查全部寫在 `params.yaml` 與 schema。錄影模式才用到的鍵，照片模式不讀。
- 場景範本 `_template_tabletop.yaml` 更新：錄影用的覆寫、`measured.objects`、`crop` 的兩種寫法。
- 文件：各步驟的 docs、data_contracts（錄影 session 格式、`frames.csv`、`test_views.txt`）、README、migration、CHANGELOG。
- 測試：
  - 單元測試用合成資料：小張 JPEG 相接成 `.mjpeg` + 索引 CSV（多個片段、片段空檔、未正常結束的片段）、配對清單、
    資料夾重新命名、crop auto、多物體配對、裁減。
  - 既有 parity 全部要通過，證明 box_001 不變。
  - 錄影的實際驗收由使用者執行，不再安排手動中斷測試。

**使用者驗收**（每個子階段）
- `bash scripts/check.sh`、`pytest -m parity`、`pytest -m gpu` 全過。
- M6a：Pi 專案 P3 的測試錄影（多個片段）傳到伺服器後，執行 `gs3d run ingest`、`gs3d run preprocess`：
  檢查全過；看縮圖總覽與挑出的影格是否清晰。
- M6b：第一份正式錄影執行 `gs3d pipeline run --to train`：
  - sfm 註冊率與重投影誤差達門檻；
  - align 尺度誤差達門檻；
  - 記錄訓練時間與整段留出的測試指標。
- M6c：`gs3d pipeline run --from cleanup`：逐一列出各物體的尺寸誤差；網頁可以正常開啟。

**需要使用者決定**（建議值寫在前面）
1. **分成 M6a / M6b / M6c 三個子階段**：建議分開，每個都先驗收。也可以一次做完再驗收，但錄影資料的問題會到最後才發現。
2. **錄影格式**：已由使用者決定（Pi 專案 PLAN.md 第 4 節決定 1：每台每個片段一個 `.mjpeg` + 索引 CSV；欄位見第 8.3 節）。
3. **新的門檻**（不是改既有門檻，而是錄影模式新增的；建議值）：
   - ingest：每台實際 fps ≥ 24（同 S1 門檻）；掉幀比例 ≤ 1%（同 Pi 專案 P3 驗收，2026-12-13 使用者決定）；兩台錄影時間重疊 ≥ 95%。
   - preprocess：每台保留 ≥ 200 張；超過 5 秒沒有保留影格只警告。
   - export 裁減：只警告。
4. **測試視角**：
   - 建議：錄影模式整段留出（每 30 秒取 1 秒，前後 0.5 秒不訓練）。分數會比每 N 張取 1 張低，但比較誠實。
   - 另一個選項：維持每 N 張取 1 張，與 box_001 可比，但相鄰影格幾乎相同，分數會偏高。
5. **train 的門檻與步數**（錄影場景用範本的覆寫，`params.yaml` 預設值不改）：
   - 訓練時間：建議錄影場景改成只警告（時間不限）。
   - PSNR：建議先維持 25 dB，看到第一份錄影的結果後再由你決定。
   - 步數：建議 `steps_per_image` 200、`max_steps_scaler` 20（最多 60 萬步，約 9 小時）。
6. **網頁格式**：建議 M6 只做「依重要度裁到上限內」；保留 SH 的壓縮格式（要換格式或檢視器）之後再說。
7. **多物體量測的判定**：
   - 建議：場景檔列出的物體都要配對到且誤差 < 3% 才算通過；多量到的區域（雜物、碎片）只列出。
   - 另一個選項：只列出、全部只警告。

**使用者的決定**（2026-12-13：「同意，七項都照建議，先做 M6c」）
1. 分成 M6a / M6b / M6c 三個子階段，各自驗收；順序改成 **M6c → M6a → M6b**。
2. 錄影格式依 Pi 專案（已決定）。
3. 錄影模式新增的門檻照建議值：fps ≥ 24、掉幀 ≤ 1%、重疊 ≥ 95%、每台保留 ≥ 200 張、5 秒沒有保留影格只警告、export 裁減只警告。
4. 錄影模式的測試視角整段留出（每 30 秒取 1 秒，前後 0.5 秒不訓練）。
5. 錄影場景：訓練時間只警告、PSNR 先維持 25 dB、`steps_per_image` 200、`max_steps_scaler` 20。
6. 網頁格式只做「依重要度裁到上限內」。
7. 多物體：列出的物體都要配對到且誤差 < 3%；多量到的區域只列出。

### 5.7 M6c 細節（2026-12-13，**使用者同意；驗收通過**，結果見開頭狀態列）

**目標**：做第 5.6 節第 7–9 項。三項都先用 box_001 驗收；多物體的實際驗收等第一份正式錄影（M6b 之後補做）。
box_001 的場景檔不改（手填 crop、`object_dims_mm`），所有 parity 結果不變。

**1. `crop: auto`**
- 場景檔的 `crop` 可以寫方框（現在的寫法）或 `auto`。`auto` 只能搭配 `align.mode: charuco`（schema 檢查）。
- 計算（`core/crop.py` 的 `auto_crop`，純函式，沒有隨機）：輸入是 align 後的稀疏點（公尺、Y 朝上、板面 y = 0）。
  1. 桌面點：|y| ≤ `table_band_m` 的點（桌面與板子）。少於 `min_table_points` 時報錯，請改用手填方框。
  2. x、z 範圍：桌面點的 `xz_percentile` 百分位，外擴 `xz_margin_m`。
  3. 高度上限：x、z 在範圍內、y 在 (`table_band_m`, `max_height_m`] 之間的點，取 `height_percentile` 百分位，
     再加 `height_margin_m`。沒有這種點時用 `max_height_m`。高於 `max_height_m` 的點不用（天花板、燈）。
  4. y 下限固定 `y_min_m`（−0.03，同 box_001 與範本：3DGS 常把桌面重建在 y = −1~−2 cm）。
- **誰來算**：用到 crop 的步驟都從同一個 align run 的稀疏點算，結果相同。
  - align、train、train_sweep、cleanup、dense 共用 `steps/_runs.py` 的 `crop_of`；evaluate 用 cleanup stats.json 記錄的 crop。
  - 好處：舊的 align run 不用重跑，也能用 `crop: auto`。
- **記錄與確認**：
  - align：log 印出自動裁切框與點數；stats.json 記 `crop` 與 `crop_auto`（各步驟的點數、百分位結果）；
    `align_check.jpg` 畫出這個框（現在已經畫場景的 crop）。
  - train、train_sweep、cleanup、dense 的 stats.json 記錄實際使用的 crop 與來源（`scene` / `auto`）。`cleanup_check.jpg` 已經畫 crop。
- 不新增檢查。物體被切到時，由 cleanup 既有的「裁切框邊界」（只警告）發現。
  桌面沒有紋理時，桌面點只剩板子附近，框會太小；此時改用手填方框（寫進範本的說明）。
- 新參數（`params.yaml` 新區段 `crop_auto:`，不是門檻；建議值）：
  `table_band_m` 0.01、`min_table_points` 200、`xz_percentile` [1, 99]、`xz_margin_m` 0.05、
  `max_height_m` 1.0、`height_percentile` 99、`height_margin_m` 0.05、`y_min_m` −0.03。

**2. evaluate 多物體量測**
- 場景檔新增 `measured.objects: [{name, dims_mm}]`。名稱不可重複；和 `object_dims_mm` 只能擇一（schema 檢查）。
  - 只寫 `object_dims_mm`，或兩者都沒寫：同現在，box_001 結果不變。
- `objects` 模式：
  - 候選 = 所有 ≥ 100 顆高斯的連通區域（不受 `list_components` 限制），全部列在 log 與 `components.csv`。
  - 配對成本 = 兩邊各自由大到小排序後，三邊誤差的最大值（%）。
    用 scipy `linear_sum_assignment` 求總成本最小的配對（`core/measure.py` 的 `match_objects`）。
  - 每個物體一項檢查「物體尺寸：<名稱>」：配對到且最大誤差 ≤ `max_dim_err_pct`（3%）才通過。
    候選比物體少時，沒配到的物體不通過。多出來的區域只列出（決定 7）。
  - 輸出：
    - `components.csv` 加 `name`、`err_pct_max` 欄；`metrics.json` 加 `objects`；`summary.md` 加「各物體」表；
    - 目標達成表的「物體尺寸誤差」改成所有物體的最大誤差與配對數。
  - `measure_check.jpg`：配對到的區域畫綠框與編號 #n。
    OpenCV 的 `putText` 不能畫中文，所以圖上只畫編號；編號與名稱的對照寫在 `summary.md`、`components.csv`
    （第 5.6 節原寫「標名稱」，改成這樣）。
  - 側視圖、物體周圍的桌面高度仍以最大的一團為準。
    `metrics.json` 的 `object` 不變，網頁仍只顯示它（網頁顯示多物體不在 M6 範圍）。
- 物體之間要隔開約 2 cm 以上（俯視格點 5 mm + 閉運算），否則會連成一團、配對失敗；寫進範本的 `capture_plan`。

**3. export 超過大小上限時裁減**
- 新參數 `export.trim_to_max_size: true`。
- .splat 會超過 `max_size_mb` 時，依重要度排序保留前 ⌊`max_size_mb` × 10⁶ / 32⌋ 顆。
  `sort_by_importance: false` 時不裁減（同現在：大小檢查不通過），log 說明原因。
- 新增只警告的檢查「裁減到大小上限」：捨棄的顆數與比例（決定 3）。
- 讀回驗證改成和保留的部分比較。渲染比較照舊用 `cleaned.ply`（未裁減）vs `.splat`，差異包含裁減的損失，記在 stats.json 的 `render_compare`。
- stats.json 加 `trim`（裁減前後顆數、捨棄比例）；網頁設定 json 的 `n_gaussians` 是裁減後的顆數。
- box_001 的 .splat 45.8 MB，不會觸發，結果不變。

**模組**
- 新增 `core/crop.py`（`auto_crop`）。
- `core/measure.py`：加 `match_objects`；`draw_check` 加參數 `matched`（配對到的區域編號，預設 None = 同現在）。
- `core/splat.py`：加 `trim_count(n, max_mb)`（保留顆數）。
- `config/schema.py`：`crop` 接受 `"auto"`、`MeasuredObject`、`CropAutoParams`、`ExportParams.trim_to_max_size`。
- `steps/_runs.py`：`crop_of`。
- 步驟：align、train、train_sweep、cleanup、dense、evaluate、export（只改讀 crop 的地方與上面的功能）。
- 設定：`params.yaml`（`crop_auto`、`export.trim_to_max_size`）、`_template_tabletop.yaml`（`crop` 的兩種寫法、`measured.objects`、物體間距）。
- 文件：`docs/steps/` 的 align、train、cleanup、dense、evaluate、export，`data_contracts.md`、README、CHANGELOG。

**測試**
- 單元測試（合成資料）：
  - `auto_crop`：桌面 + 盒子 + 牆 + 天花板的點，框要包住盒子、不含牆與天花板；桌面點不足時報錯。
  - schema：`crop: auto`；`auto` + `align.mode: none` 報錯；`objects` 與 `object_dims_mm` 同時寫報錯；名稱重複報錯。
  - `match_objects`：兩個物體順序對調、候選不足、多出雜物。
  - evaluate：合成兩個盒子的 PLY，`objects` 模式兩項檢查都通過；尺寸寫錯時不通過。
  - export：合成高斯、很小的 `max_size_mb`，裁減後大小 ≤ 上限、讀回通過、警告有出現；`sort_by_importance: false` 時不裁減。
- 既有 parity 全部要通過（box_001 不變）。

**使用者驗收（box_001）**
1. `bash scripts/check.sh`、`pytest -m parity`、`pytest -m gpu` 全過。
2. `crop: auto`（都加 `--no-latest`，latest 不變）：
   - `gs3d run align --scene box_001 --set scene.crop=auto --no-latest`：看 `align_check.jpg` 的自動裁切框是否包住桌上的盒子與板子。
   - `gs3d run cleanup --scene box_001 --set scene.crop=auto --no-latest`：「裁切框邊界」通過；看 `cleanup_check.jpg`。
   - `gs3d run evaluate --scene box_001 --input-run <上一步的 cleanup run> --set scene.crop=auto --no-latest`：
     物體尺寸通過，與目前 latest 的量測相近。
3. 多物體（單一物體寫成清單）：
   `gs3d run evaluate --scene box_001 --no-latest --set scene.measured.object_dims_mm=null --set 'scene.measured.objects=[{name: box, dims_mm: [210, 140, 105]}]'`：
   「物體尺寸：box」通過，誤差與目前 latest 相同。
4. export 裁減（輸出到另一個資料夾，不動 `web/assets/`）：
   `gs3d run export --scene box_001 --no-latest --set params.export.max_size_mb=20 --set params.export.web_dir=workspace/m6c_web --set params.export.site=false`：
   .splat ≤ 20 MB、出現「裁減到大小上限」警告、讀回通過、log 列出渲染比較。
5. 原資料夾沒有被寫入（`find -newer`）。

**需要使用者決定**（建議值寫在前面）
1. **自動裁切框由誰算**：
   - 建議：各步驟從 align run 的稀疏點各自算（純函式，結果相同），舊的 align run 也能用。
   - 另一個選項：只在 align 算一次、寫進 `alignment.json`，其他步驟讀它；之前的 align run 要重跑才能用 `auto`。
2. **`crop_auto` 的參數**：照上面的建議值。
3. **檢查圖只畫編號**（OpenCV 不能畫中文），名稱對照寫在 `summary.md`。
4. **驗收**：照上面的 5 步，都用 box_001、`--no-latest`，約 10 分鐘（align、cleanup 用 GPU 渲染比較）。

**使用者的決定**（2026-12-13：「同意，四項都照建議，開始寫 M6c」）
1. 自動裁切框由各步驟從 align run 的稀疏點各自算。
2. `crop_auto` 用上面的建議值。
3. 檢查圖只畫編號，名稱對照寫在 `summary.md`、`components.csv`。
4. 驗收照上面的 5 步。

**撰寫時補充的細節**（不影響上面的行為）
- 新功能只在使用時才加鍵或欄位（`crop_auto`、`objects`、`trim`、`components.csv` 的 `name, err_pct_max`），
  手填方框、`object_dims_mm`、沒有裁減時，所有輸出與原版相同（parity 比對鍵名）。
- align 以 `crop: auto` 執行但桌面點不足時只警告（align 本身的結果沒有問題），之後用到 crop 的步驟才停止。
- train 在訓練前先算裁切框，算不出來時不開始訓練（不浪費訓練時間）。
- `max_size_mb` 小到連一顆都放不下（< 32 bytes）時不裁減。
- 既有單元測試 `test_export_fails_size_keeps_web` 測的是「大小檢查不通過」，改成加 `trim_to_max_size=false`。

### 5.8 M6a 細節（2026-12-13，**使用者同意；程式驗收通過，實際錄影待驗**）

**目標**：
- 先做第 0 項「共通整理」：2026-12-13 專案檢查發現的 6 個問題（使用者：「同意，六項都照建議，先寫進 M6a 計劃書」）。
- 再做第 5.6 節第 1–3 項：ingest 讀 Pi 錄影 session，preprocess 從錄影挑出清晰的影格，輸出給 sfm。
- 照片模式（`session.json` 的 `mode: scene`，box_001）的輸出不變，既有 parity 全部要通過；
  例外只有第 0.6 項的網頁一行（決定 6）。

**現況**（2026-12-13 檢查）
- Pi 端錄影格式以 Pi 專案 PLAN.md 第 8.3 節與 `pi_rig/recorder.py` 為準：
  - `session.json`：`mode: "video"`、`t0_ns`、`segment_s`、`clock`、`cameras[].id / device / opened_size`、
    `controls.cam<i>.readback`（含 `focus_absolute`）、`stream`（width、height、fps）、`profile`；
  - `seg_NNNN/cam<i>.csv`：`frame,t_ns,t_read_ns,offset,bytes`；
  - `segment.json` 的 `cameras.cam<i>`：frames、fps、drops、drop_ratio、max_gap_ms、gap_from_prev_ms、non_increasing；
  - `SHA256SUMS` 每個片段一份（路徑相對於片段資料夾），和 `segment.json` 一起在片段結束時寫入。
- 伺服器還沒有錄影資料；Pi 暫時不能用。
- gs3d 環境的 torchvision 0.26（cu128）內含 nvJPEG：`torchvision.io.decode_jpeg(list, device="cuda")` 可以在 GPU 上批次解碼。
- 錄影不需要 ffmpeg：Pi 保存原始 JPEG 與索引，直接依索引切出 bytes。第 3 節預定的 `adapters/ffmpeg.py` 不做。
- 專案檢查（2026-12-13）的結果：
  - 程式碼沒有寫死 box_001。
  - 下游靠「組」與檔名辨認影像：sfm 用檔名主幹（`group_00001`）把兩台配成組；align 依組比相機間距；
    train 依檔名排序每 8 張取 1 張當測試視角。錄影時兩台的檔名不會相同，這些都接不上。
  - 新場景範本帶著 box_001 量到的桌面高度；單元測試用真的 `configs/scenes/box_001.yaml`；
    ingest 約 300 行、preprocess 約 150 行的 `run()` 難以單獨測試；沒有環境檔；網頁沒有指定場景時載入 box_001。

**0. 共通整理**（先做；照片模式的輸出不變）

0.1 **不分模式的影像清單 `images.csv`**
- preprocess 在兩種模式都輸出 `images.csv`（run 資料夾根目錄），每張保留的影像一列，依 `file` 排序：
  | 欄位 | 照片模式 | 錄影模式 |
  |------|----------|----------|
  | `file` | `cam0/group_00001.jpg`（相對於 `images/`，也是 COLMAP 的影像名稱） | `cam0/000123456.jpg` |
  | `cam` | 相機編號 | 相機編號 |
  | `t_s` | `manifest.csv` 的 `t_wall` − 全部影像中最早的 `t_wall`（秒）；沒有 `t_wall` 時空白 | 相對於 `session.json` 的 `t0_ns` 的秒數 |
  | `group` | 組名 | 空白 |
  | `segment`、`frame` | 空白 | 片段編號、片段內序號 |
- 新增 `core/image_table.py`：
  - `ImageRow`（dataclass）、`save_table`；
  - `load_table(run_dir)`：讀 `images.csv`。沒有這個檔時（從原資料夾匯入的 run、M6a 之前的 run），依 `images/cam<i>/<名稱>.jpg` 重建：
    `group` = 檔名主幹，`t_s` 空白；結果和現在依檔名判斷相同。
  - `groups(rows)` → `{組名: {相機: file}}`；`by_cam(rows)`。
- 下游改讀這份清單，不再從檔名推斷：
  - M6a：sfm 的「組」（rig 檢查、sequential 配對清單、log 與 stats 的組數）改用 `groups(load_table(...))`。
    sfm 把清單存一份到自己的 run，給 align、train 沿上游讀。照片模式結果不變。
    - 檔名用 `input_images.csv`（實作時發現 sfm 原本就輸出 `images.csv`，是每張影像的註冊結果，格式不同，沿用原版不改名）。
  - M6b：align（相機間距：照片依組，錄影依 `t_s` 時間差）、train（錄影的整段留出）、`core/views.py` 改讀這份清單。
    錄影模式不再需要另一套「依檔名」的程式。
- 照片模式只多一個 `images.csv` 檔，既有檔案與 stats 鍵不變（parity 比對的是既有檔案與鍵）。

0.2 **板子厚度放在 `board.yaml`**（範本不再帶 box_001 量到的桌面高度）
- `board.yaml` 新增 `thickness_mm`（板子厚度，選填，預設 0）；本專案的板子填 2.4
  （CLAUDE.md 第 3 節：box_001 的 dense 量到桌面比板面低約 2.4 mm，即板子厚度）。
- `params.evaluate.table_y_m` 改成可以是 `null`（新預設）：
  - `null`：`align.mode: charuco` 時桌面高度 = −`thickness_mm` / 1000（板子平放在桌上）；`mode: none` 時 = 0。
  - 寫數值時照舊用該數值。
- evaluate 與 dense 用同一個函式取得桌面高度（`steps/_runs.py` 的 `table_y_of`），log 註明來源（場景檔 / 板子厚度）。
- box_001 場景檔保留自己的 `table_y_m: -0.0024`，結果不變。
- 範本移除 `evaluate.table_y_m` 的覆寫，改成說明「桌面高度由 board.yaml 的板子厚度決定」。
- 只改說明文字、數值不變：`crop_auto.y_min_m` 與範本 crop 註解中「同 box_001」的字樣，改成一般理由（3DGS 常把桌面重建在桌面下 1–2 cm）。

0.3 **單元測試改用合成場景**
- `tests/conftest.py` 的 `project`：`configs/scenes/` 不再複製真的場景檔，改寫一個合成場景 `unit_scene.yaml`
  （數值寫在 conftest，配合合成資料，和 `configs/scenes/` 無關）。
- 單元測試中約 86 處 `box_001` 改用 conftest 的常數 `SCENE`。
- `params.yaml`、`pipeline.yaml` 照舊複製真的檔案：單元測試要驗證程式的預設設定。
- parity 測試照舊用 box_001（它就是和原資料夾的 box_001 比較）。

0.4 **拆開過長的 `run()`**
- M6a：ingest、preprocess 的照片模式拆成小函式（讀來源、檢查、匯入、逐組整理、門檻、stats），行為不變，由 parity 驗證。
  錄影模式一開始就寫成小函式。
- 其他步驟（sfm、align、train、dense…）等到要修改時再拆（M6b 會改到 sfm、align、train）。

0.5 **環境檔**
- 新增 `envs/gs3d.yml`（conda：Python 3.12；pip 套件與版本）與 `envs/colmap.yml`（COLMAP 4.2.1，conda-forge）。
  - 版本以目前環境實際安裝的為準：Claude 讀 site-packages 的 dist-info（唯讀）。
  - gsplat 不在套件庫：文件寫明從 `~/gsplat` 的 commit 937e299 安裝。
- 新增單元測試 `test_environment.py`：已安裝的版本與 `envs/gs3d.yml` 不同時不通過，並列出差異（換機器或升級套件時會提醒更新環境檔）。
- README 的安裝說明改成用這兩個檔建立環境。

0.6 **小項**
- `pyproject.toml`：ruff 的 `src` 移除不存在的 `tools`。
- `.gitignore` 加 `*.egg-info/`（`pip install -e` 產生）。
- 網頁 `web/index.html`：`<meta name="default-scene">` 改成空白；沒有 `?scene=` 也沒有預設場景時，顯示「請在網址加 ?scene=<名稱>」，
  不再載入 box_001。
  - export 產生 `site/` 時照舊把 meta 改成該場景，部署的網站行為不變。
  - 但 `site/index.html` 的 JS 會和原版不同：預設場景這一行，加上「沒有場景時顯示提示」的一行（site/ 的 meta 一定有場景，這行不會執行）。
    parity「`site/index.html` 逐位元組相同」要改成「把這兩行換回原版後逐位元組相同」（決定 6）。

**1. ingest 錄影模式**（`session.json` 的 `mode: video`；`mode: scene` 走現在的程式，不變）
- 匯入：沿用現在的「只增不刪」規劃與硬連結（`.mjpeg`、`.csv`、json、`SHA256SUMS` 原樣連結，不拆檔），
  衝突整批停止、session 層級 json 的舊版移到 `_history/`，規則同照片模式。
- 片段：`seg_*` 資料夾依編號排序。編號可以不連續（使用者在 Pi 上刪了片段）。
- 逐片段、逐台檢查：
  1. `SHA256SUMS`：片段有 `segment.json` 就要有 `SHA256SUMS`，而且全部相符。
     沒有 `segment.json` 的片段（沒有正常結束）沒有 `SHA256SUMS`，照常匯入，列為警告。
  2. 索引：CSV 每列 offset + bytes ≤ `.mjpeg` 長度；超過的列（斷電時最後幾張）不用，記錄張數。
     相鄰兩列要首尾相接（下一張的 offset = 上一張的 offset + bytes），中間不能有空洞或重疊。
  3. 影格數和 `segment.json` 記錄的相同（有 `segment.json` 時）。
  4. 每張影格：
     - JPEG 結構：開頭 SOI、有 EOI、EOI 之後只有 0（同照片模式的 `analyze_image` 規則）；
     - 解碼：**GPU 批次解碼**（nvJPEG），尺寸 = session 的解析度。
       GPU 解碼失敗的批次逐張重試，找出壞的那張；GPU 不能用時改用 CPU（OpenCV），記錄在 stats.json。
- 時間（用 CSV 的 `t_ns`，兩台同一個時鐘）：
  - 每台的時間戳遞增；
  - 每台每個片段的實際 fps =（影格數 − 1）/（最後一張 − 第一張）；
  - 掉幀：算法同 Pi 端（相鄰間隔 > 1.5 T 時，掉幀數 = round(間隔 / T) − 1；比例 = 掉幀數 /（影格數 + 掉幀數）；T = 1 / `stream.fps`）。
    相鄰編號的片段之間照樣算；編號不連續的地方記為「空檔」，不算掉幀。
  - 兩台時間重疊比例 = 兩台都在錄的時間 / 任一台在錄的時間（空檔不算在錄）。
- 對焦、解析度與標定的比對同照片模式；對焦讀回改讀 `session.json` 的 `controls.cam<i>.readback.focus_absolute`。
- 檢查（門檻是第 5.6 節決定 3 已同意的值）：
  - 影像檔案完整（索引、JPEG 結構、解碼、解析度）：不通過就停止；
  - 與 Pi 端 `SHA256SUMS` 比對、匯入後驗證：同照片模式；
  - 時間戳遞增；
  - 每台每個片段 fps ≥ 24；
  - 每台掉幀比例 ≤ 1%；
  - 兩台時間重疊 ≥ 95%；
  - 只警告：沒有正常結束的片段、索引超過檔案長度而不用的影格、片段之間的空檔、`clock` 不是 `v4l2_buffer`、
    電壓 / 降頻旗標（`segment.json` 的 `throttled_seen`）、`session_summary.json` 不存在；
  - 解析度、對焦、設定檔與標定相同：同照片模式（`require_calib_match`）。
- 輸出：
  - `manifest.csv`：每張影格一列，錄影專用欄位
    `segment, cam, frame, t_ns, t_s, offset, bytes, pad_bytes, status, reason, width, height`
    （`t_s` = 相對於 `session.json` 的 `t0_ns` 的秒數）。第 5.6 節原寫「多兩欄」，照片模式的欄位（組、重拍、時間差）在錄影沒有意義，改成這樣。
  - `segments.csv`：每片段每台一列（影格數、fps、掉幀、最大間隔、和上一段的間隔、是否正常結束、不用的影格數）。
    取代照片模式的 `groups.csv`。
  - 縮圖總覽：每 `contact_every_s`（10 秒）一列，兩台並排，標時間（沿用 `core/plots.py` 的 `draw_contact_sheets`）。
  - stats.json：`mode: "video"`、片段數、總長、每台影格數 / fps / 掉幀、重疊比例、空檔、時鐘、解碼裝置。
- 時間估計（10 分鐘、兩台、約 10 GB、36,000 張）：SHA-256 約 10–20 秒（8 個執行緒）；GPU 解碼約 1 分鐘（以讀檔速度為準）。

**2. preprocess 挑影格**（ingest stats 的 `mode: video` 時；照片模式不變）
1. **量測**每台每張有效影格（GPU 批次解碼）：
   - 轉灰階、縮到 `thumb_width`（640，同照片模式）算 Laplacian 變異數（清晰度）、平均亮度、過曝比例；
   - 另存一張寬 `diff_width`（160）的灰階小圖，給第 4 步比較畫面差異。
   - GPU 不能用時改用 CPU，記錄在 stats.json。
2. **小窗**：每台依 `t_s` 切成 `window_s`（0.25 秒）的小窗，每窗取最清晰的一張當候選。
3. **局部清晰度**：候選的清晰度 < `blur_abs_min`（15，同照片模式），或 < 同一台前後 `local_window_s`（10 秒）內所有影格的清晰度中位數 × `local_ratio`（0.5），就不要。
   用局部中位數：光線或畫面內容改變時不會誤判；整段都模糊時由第 6 步的「時間覆蓋」警告發現。
4. **去重複**：和同一台上一張保留的影格比，小圖的平均灰階絕對差 < `dedupe_min_diff`（1.5，同照片模式）時視為畫面沒變（相機停著）：
   兩張只留較清晰的那張（決定 2）。
5. **上限**：任一台保留張數 > `max_per_cam`（1500）時，小窗乘 1.25 倍，從第 2 步重算，直到不超過；記錄最後的小窗長度。
6. **曝光**：過曝、過暗只標記，不剔除（同照片模式）。
- 輸出：
  - `images/cam<i>/<t_ms>.jpg`：`t_ms` 補零到 9 位（依檔名排序 = 依時間排序）。內容是從 `.mjpeg` 依索引切出的原始 bytes（含 EOI 後的 0），不重新壓縮。
    錄影是新寫入的檔案，不是硬連結（`.mjpeg` 是整段一個檔）。
  - `frames.csv`：每張有效影格一列（含沒保留的）：`cam, segment, frame, t_s, window, lap_var, lap_rel_local, mean, sat_ratio, flags, keep, reason, file`。
  - `images.csv`：保留的影像（第 0.1 項），M6b 的依時間配對、相機間距檢查、整段留出都讀這份。
  - `timeline.jpg`：每台一列，橫軸時間；畫清晰度、局部中位數 × 比例、保留的影格、沒有保留影格的區段（`core/plots.py` 新增 `draw_timeline`）。
  - stats.json：`mode: "video"`、每台的有效影格數 / 保留張數、最後的小窗長度、各原因的剔除數、最長無保留區段、量測裝置。
- 檢查（第 5.6 節決定 3 已同意的值）：
  - 每台保留 ≥ 200 張；
  - 時間覆蓋：每台最長「沒有保留影格」的區段 > 5 秒只警告，列出時間位置；
  - 過曝、過暗：只警告（同照片模式）。
  - 照片模式的「保留比例」不適用（錄影本來就只留一小部分）。
- 時間估計：GPU 解碼與量測約 1–2 分鐘；寫出 3000 張約 3 GB。

**3. 下游的保護**（M6b 之前）
- sfm 讀到 `mode: video` 的 preprocess run 時停止，訊息「錄影模式的 sfm 在 M6b 實作」。
  錄影沒有「組」，sfm 的配對方式（依時間）在 M6b 才做。
- `runs list` / `catalog` 的摘要欄位補上錄影模式的鍵（片段數、總長、保留張數），沒有的鍵照舊顯示空白。

**模組**
- 第 0 項：
  - 新增 `core/image_table.py`；`steps/preprocess.py` 輸出 `images.csv`；`steps/sfm.py` 改用清單（`steps/_runs.image_table_of`）並存一份為自己 run 的 `input_images.csv`。
  - `config/schema.py`：`BoardConfig.thickness_mm`、`EvaluateParams.table_y_m: float | None`；`steps/_runs.py` 加 `table_y_of`；
    evaluate、dense 改用它。`configs/board.yaml`、`params.yaml`、範本、`crop_auto` 註解。
  - `tests/conftest.py` 與各單元測試（場景名稱）。
  - `steps/ingest.py`、`steps/preprocess.py` 拆成小函式。
  - 新增 `envs/gs3d.yml`、`envs/colmap.yml`、`tests/unit/test_environment.py`。
  - `pyproject.toml`、`.gitignore`、`web/index.html`、`tests/parity/test_parity_back.py`（決定 6）。
- 新增 `core/video.py`（純函式，沒有隨機）：
  - `read_index(csv, mjpeg_size)`：讀索引，分出可用與超過檔案長度的列，檢查首尾相接；
  - `count_drops(t_ns, period_ns)`：同 Pi 端算法；
  - `overlap_ratio(spans_by_cam)`：兩台重疊比例；
  - `select_frames(t_s, lap, small, ...)`：第 2–5 步（輸入是量測結果，不讀檔）；
  - `longest_gap(t_kept, t_start, t_end)`：時間覆蓋。
- 新增 `core/jpeg_gpu.py`：`measure_jpegs(byte_list, thumb_w, diff_w, device)`、`check_decode(byte_list, size, device)`；
  GPU 用 torchvision `decode_jpeg`，CPU 用 OpenCV `imdecode`；兩者回傳相同欄位。
- `steps/ingest.py`、`steps/preprocess.py`：依 `mode` 分到新函式 `run_video`（新檔 `steps/ingest_video.py`、`steps/preprocess_video.py`），
  照片模式只拆成小函式（第 0.4 項），行為不變。
- `steps/sfm.py`：第 3 項的保護。
- `core/plots.py`：`draw_timeline`。
- 設定：`params.yaml` 新增 `ingest.video:`、`preprocess.video:`（只有錄影模式讀）；schema 對應的類別。
  - `ingest.video`：`min_fps` 24、`max_drop_ratio` 0.01、`min_overlap_ratio` 0.95、`contact_every_s` 10、`decode_batch` 64。
  - `preprocess.video`：`window_s` 0.25、`diff_width` 160、`local_window_s` 10、`local_ratio` 0.5、`max_per_cam` 1500、
    `min_kept_per_cam` 200、`max_gap_warn_s` 5、`decode_batch` 64。
  - 照片模式的鍵沿用（`thumb_width`、`blur_abs_min`、`dedupe_min_diff`、`saturated_max_ratio`、`dark_mean_min`、`workers`、`link_mode`）。
- 文件：`docs/steps/ingest.md`、`preprocess.md`、`sfm.md`、`evaluate.md`、`dense.md`、
  `data_contracts.md`（錄影 session 格式、錄影的 `manifest.csv`、`segments.csv`、`frames.csv`、`images.csv`、`board.yaml` 的 `thickness_mm`）、
  `architecture.md`（影像清單）、CONTRIBUTING（單元測試用合成場景、環境檔）、README、CHANGELOG。

**測試**
- 第 0 項的單元測試：
  - `image_table`：讀寫往返；沒有 `images.csv` 時依檔名重建，結果和現在 sfm 的分組相同；照片模式的 `t_s` 取自 `t_wall`。
  - preprocess（照片模式）輸出的 `images.csv` 正確；sfm 用 `images.csv` 分組、存一份為 `input_images.csv`。
  - `table_y_of`：`null` + charuco → −厚度；`null` + none → 0；寫數值 → 該數值。`thickness_mm` 不可為負（schema）。
  - `test_environment.py`。
- 錄影的單元測試（合成資料，CPU）：
  - 測試工具：用 OpenCV 產生小張 JPEG（64×48，部分加模糊），EOI 後補 0，相接成 `.mjpeg` + 索引 CSV + `segment.json` + `SHA256SUMS`，組成錄影 session。
  - `read_index`：正常；最後幾列超過檔案長度；中間有空洞。
  - `count_drops`：和 Pi 端的單元測試用同樣的例子，結果相同。
  - `overlap_ratio`、`longest_gap`。
  - `select_frames`：每窗取最清晰；局部中位數剔除模糊段；相機停著時只留最清晰的一張；超過上限時小窗加大。
  - ingest：正常 session 通過；片段編號不連續（空檔、不算掉幀）；沒有正常結束的片段（警告、只用完整的列）；
    `SHA256SUMS` 不符時不通過；掉幀超過 1%、fps 不足、時間戳不遞增時不通過；JPEG 壞掉時不通過。
  - preprocess：輸出的影像 bytes 與 `.mjpeg` 切出的完全相同；檔名依時間排序；檢查與 stats 正確。
  - sfm 讀到錄影的 preprocess run 時停止。
- GPU 測試（`pytest -m gpu`）：同一批 JPEG 用 GPU 與 CPU 量測，尺寸相同、清晰度相對差 < 5%（解碼器不同，數值不會完全一樣）。
- 既有 parity 全部要通過（照片模式不變；`site/index.html` 依決定 6）。
  拆開 ingest、preprocess 的 `run()` 之後，由 parity 確認 box_001 的 ingest、preprocess 輸出與原版相同。

**使用者驗收**
1. `bash scripts/check.sh`、`pytest -m parity`、`pytest -m gpu` 全過（含新的 `test_environment.py`：環境與 `envs/gs3d.yml` 相同）。
2. 第 0 項：
   - `gs3d run preprocess --scene box_001 --no-latest`：多出 `images.csv`（120 列，`t_s` 有值），其他輸出同 latest；
   - 網頁：`cd web && python -m http.server 8080`，開 `http://localhost:8080/`（不加 `?scene=`）顯示提示；加 `?scene=box_001` 正常顯示。
3. 實際錄影（決定 4）：等 Pi 能用、P3 實機驗收的錄影傳到伺服器後：
   - `gs3d run ingest --scene <scene> --source <session 資料夾>`：檢查全過；看縮圖總覽；
   - `gs3d run preprocess --scene <scene>`：每台保留 ≥ 200 張；看 `timeline.jpg` 與 `images/cam0/` 挑出的影格是否清晰。
4. 原資料夾沒有被寫入。

**需要使用者決定**（建議值寫在前面）
1. **新參數的值**（不是門檻）：照上面的建議值（小窗 0.25 秒、局部 10 秒 × 0.5、去重複 1.5、每台上限 1500、縮圖總覽每 10 秒）。
2. **相機停著時**：
   - 建議：畫面幾乎相同的兩張只留較清晰的一張（新的比較清晰就換掉舊的）。
   - 另一個選項：只留先出現的那張（較簡單，但可能留下較模糊的）。
3. **解碼與量測用 GPU**（nvJPEG）：建議 ingest 每一張都用 GPU 解碼檢查，preprocess 也用 GPU 量測；GPU 不能用時才改 CPU 並記錄。
   另一個選項：ingest 只抽樣解碼（例：每秒 1 張），其餘只檢查 JPEG 結構。
4. **驗收**：Pi 暫時不能用。
   - 建議：先以單元測試（合成錄影）與 parity 驗收程式，標成「程式驗收通過，實際錄影待驗」；之後依序做 M6b 的程式，
     等 Pi 能用時再用實際錄影一起驗收 M6a、M6b（同 M6c 多物體的做法）。
   - 另一個選項：M6a 等實際錄影驗收後才開始 M6b。
5. **`table_y_m` 的新預設**：
   - 建議：預設 `null` = 由 `board.yaml` 的板子厚度推得（charuco 時 −厚度），`thickness_mm` 填 2.4。
   - 另一個選項：預設維持 0，每個場景自己寫 `table_y_m`（範本只移除 box_001 的值、改成說明）。
6. **網頁預設場景與 parity**：
   - 建議：拿掉 box_001 的預設；parity 的 `site/index.html` 比對改成「把預設場景那一行換回原版後逐位元組相同」（只放寬這一行）。
   - 另一個選項：`web/index.html` 不改（只有沒加 `?scene=` 時才會載入 box_001），parity 不變。

**使用者的決定**
- 2026-12-13：「同意，六項都照建議，先寫進 M6a 計劃書」：第 0 項的 6 個問題都照建議處理（影像清單、板子厚度、單元測試合成場景、拆開 `run()`、環境檔、小項）。
- 2026-12-13：「同意，六項都照建議，開始寫 M6a」：
  1. 新參數照建議值。
  2. 相機停著時只留較清晰的一張。
  3. ingest 每張都用 GPU 解碼檢查，preprocess 用 GPU 量測；GPU 不能用時改 CPU 並記錄。
  4. 先以合成錄影的單元測試與 parity 驗收程式（標「實際錄影待驗」），實際錄影等 Pi 能用時與 M6b 一起驗收。
  5. `table_y_m` 預設 `null`，由 `board.yaml` 的 `thickness_mm`（2.4）推得。
  6. 網頁拿掉 box_001 預設；parity 的 `site/index.html` 比對只放寬預設場景那一行。

### 5.9 M6b 細節（2026-12-13，**使用者同意：「照建議」；程式驗收通過（2026-12-14），實際錄影待驗**）

**目標**：做第 5.6 節第 4–6 項，錄影的 preprocess run 可以一路跑到 train（之後的 cleanup → export 已在 M6c 完成）。
照片模式（box_001）結果不變：既有 parity 全部要通過。

**現況**（2026-12-13 檢查程式）
- sfm 已有「自產配對清單 + `matches_importer`」與 `vocab_tree_matcher` 的指令（`colmap.matcher: sequential`），
  但配對清單只會依「組」產生；錄影模式目前在 sfm 停止（M6a）。
- 錄影的檔名是 `cam<i>/<毫秒>.jpg`，兩台的檔名不同，沒有「組」。所以下面三處依同名配對的程式在錄影時會配不到任何一對：
  - sfm 的外參一致性檢查（`two_view_rig_check`、`model_rig_check`）；
  - align 的相機間距檢查。
- gsplat 的測試視角固定是「依影像名稱排序，索引 % test_every == 0」（`examples/datasets/colmap.py` 的 `Dataset`），沒有參數可指定清單。
  - gsplat 讀 COLMAP 模型時，每個 3D 點的軌跡（track）所指的影像都要在模型中，否則讀取失敗。
- 下游的測試視角目前都由 align 模型「每 test_every 張取 1 張」重算：cleanup、export、train_sweep、dense。
- COLMAP 4.x 的官方教學（colmap.github.io/tutorial.html，2026-12-13 查）說明：
  - 迴路偵測需要預先訓練的詞彙樹，「預設的樹會自動下載並快取」。
  - 但 4.2.1 的確切參數名稱、預設值與樹的格式，網頁上查不到。
  - 所以實作前先請使用者執行 `-h`（下面第 0 項）。

**0. 實作前確認 COLMAP 參數**（使用者執行，輸出存檔後由 Claude 讀）
```bash
conda activate colmap
colmap vocab_tree_matcher -h > workspace/m6b_help_vocab_tree_matcher.log 2>&1
colmap matches_importer -h > workspace/m6b_help_matches_importer.log 2>&1
colmap sequential_matcher -h > workspace/m6b_help_sequential_matcher.log 2>&1
```
- 依輸出決定兩件事：`vocab_tree_path` 的寫法（自動下載或指定檔案，見決定 1），以及迴路偵測要調的參數名稱。
- 程式執行時照舊會以 `-h` 自動比對參數名稱，不符就停止。
- **結果**（2026-12-13，使用者執行；Claude 讀 `workspace/m6b_help_*.log` 與 colmap 環境的標頭檔）：
  - `matches_importer`：`--match_list_path`、`--match_type`（預設 pairs），和現在的指令相同。
  - `vocab_tree_matcher`：
    - 參數：`--VocabTreeMatching.vocab_tree_path`（`-h` 沒有列預設值）、`num_images`（100）、
      `num_nearest_neighbors`（5）、`num_checks`（64）、`num_images_after_verification`（0）、`max_num_features`（−1）、
      `match_list_path`。
  - 樹的格式：
    - `include/colmap/retrieval/resources.h`：編入下載功能（`COLMAP_DOWNLOAD_ENABLED`）時，SIFT 的預設樹是 FAISS 格式：
      `https://github.com/colmap/colmap/releases/download/3.11.1/vocab_tree_faiss_flickr100K_words256K.bin;`
      `vocab_tree_faiss_flickr100K_words256K.bin;96ca8ec8ea60b1f73465aaf2c401fd3b3ca75cdba2d3c50d6a2f6f760f275ddc`。
    - `-h` 的 LightGlue 模型預設值是網址，表示這個版本有編入下載功能。
  - 下載方式（`util/file.h`）：URI 格式「網址;檔名;sha256」，第一次下載到 `~/.cache/colmap/<sha256>-<檔名>`，之後用快取，並檢查 sha256。
  - 決定 1 的做法：`pipeline.yaml` 的 `colmap.vocab_tree_path` 直接寫上面的 URI（明確、可重現），不依賴 `-h` 沒有顯示的預設值。
    - 本機路徑照舊可用；`null` = 不做迴路偵測。
    - 網址不轉成專案內的路徑，原樣交給 COLMAP。

**1. 跨相機的影像對**（`core/image_table.py` 新增 `view_pairs(rows, max_dt_s)`，sfm 與 align 共用）
- 照片模式：同一組的兩台，結果與現在依檔名配對完全相同。
- 錄影模式：兩台時間差 ≤ `params.align.baseline_pair_max_dt_ms`（預設 5 ms，第 5.6 節）的影格配成一對。
  - 一張影格最多配一對，時間差小的優先。
  - 錄影時兩台沒有硬體同步、相機也在移動，時間差太大的影格對不能代表固定的相機間距。
- 誤差估計：相機移動 0.2 m/s 時，5 ms 約差 1 mm。log 列出配對數與時間差中位數。

**2. sfm**
- 讀錄影模式的 preprocess run，不再停止。影像與時間由 `input_images.csv` 取得（M6a）。
- 配對方式（`colmap.matcher: auto`）：
  - object 場景、影像數 ≤ `colmap.exhaustive_max_images`（新增，預設 400）時：exhaustive，同現在。box_001 是 120 張，不變。
  - 超過時，或 room 場景：sequential，自產清單 + `matches_importer`。
    - 照片模式：清單依組產生，同現在。
    - 錄影模式：清單依時間產生（`core/rig.py` 新增 `time_pairs`）：
      - 同一台相機依時間前後各 `colmap.time_overlap` 張（新增，預設 10；preprocess 每 0.25 秒約 1 張，約前後 2.5 秒）；
      - 兩台之間時間差 ≤ `colmap.time_cross_window_s`（新增，預設 1.0 秒）的影格。
    - 片段之間的空檔不會斷開：依時間排序後，空檔前後的影格照樣相鄰配對。
  - 迴路偵測（繞桌回到起點）：sequential 時再執行 `vocab_tree_matcher`。詞彙樹依第 0 項的結果設定（決定 1）。
    已配過的影像對 COLMAP 會略過。
- rig：錄影模式一律不使用 rig 約束（兩台沒有硬體同步，第 5.6 節）。log 說明原因，不列為警告。
- 外參一致性檢查：改用第 1 項的影像對。照片模式結果不變。
  - 錄影模式的檢查和現在 `use_rig: false` 時一樣只警告。
- 其他（固定內參、incremental mapper、門檻、輸出檔）不變。
  - 影像多時 mapper 的 BA 只能用 CPU（CLAUDE.md 第 2 節），會比較慢，但時間不限。

**3. align**
- 相機間距檢查：改用第 1 項的影像對（照片依組；錄影依時間差 ≤ 5 ms）。照片模式結果不變。
  - stats 新增 `baseline_pairs`（配對數）、`baseline_pair_dt_ms_median`。
- 影像清單：讀 sfm run 的 `input_images.csv`，同名存一份到自己的 run，給 train 讀（train 的上游是 align）。
- 偵測 ChArUco 的影像上限 `max_images`：不用改。
  - 目前的平均取樣依檔名排序；錄影的檔名在每台內就是依時間排序，平均取樣已等於依時間平均。
  - 第 5.6 節原本寫要改，檢查程式後發現不需要。

**4. train**
- **步數**（第 5.6 節決定 5）：
  - 總步數 = `max(max_steps × 設定組倍率, steps_per_image × 訓練影像數)`，換算成 gsplat 的 `--steps-scaler`，增密排程跟著縮放；
    上限 `max_steps_scaler`。
  - `params.train` 新增 `steps_per_image`（預設 0 = 不縮放）、`max_steps_scaler`（預設 20）。
    錄影場景在範本寫 200（決定 5）。
  - box_001 不受影響（預設 0；就算填 200，105 張 × 200 = 21,000 < 30,000）。
  - 例：2,700 張 × 200 = 54 萬步，倍率 18，約 8 小時（以 box_001 每 30,000 步 27 分鐘推估）。
- **訓練時間的檢查**：
  - `params.train` 新增 `max_minutes_warn_only`（預設 false = 同現在）。
  - 錄影範本寫 true，即只警告（決定 5，時間不限）。錄影範本的 `psnr_min` 寫 25。
- **整段留出測試**（只用於錄影模式；第 5.6 節決定 4）：
  - 測試時段：從錄影第 15 秒起每 30 秒取 1 秒，即 [15, 16)、[45, 46)…（`params.train.video_holdout`：`every_s` 30、
    `length_s` 1、`offset_s` 15、`guard_s` 0.5）。
    - 兩台的影格都依 `t_s` 判斷。
    - 時段前後各 0.5 秒內的影格不用來訓練也不測試，避免和測試影格幾乎相同。
  - gsplat 不能指定測試清單，所以 train 在自己的 run 建一份訓練資料夾 `dataset/`：
    - 影像用硬連結，依新的順序重新命名為 `<序號 6 位>__cam<i>__<毫秒>.jpg`；
    - 模型的 images.bin 用新檔名，排除的影像也從 3D 點的軌跡中移除。3D 點本身不刪，gsplat 的初始高斯不變。
  - 排列方式：每個測試影格後面接 m 張訓練影格，`--test-every` 設為 m + 1，gsplat 的「% test_every == 0」就剛好落在測試影格上。
    - m = ⌈訓練張數 ÷ 測試張數⌉，實際用的測試張數 k = ⌈訓練張數 ÷ m⌉ ≤ 測試張數。
    - 多出來的測試影格平均挑掉，不訓練也不測試，記錄張數。
    - 例：測試 160、訓練 2,680 張 → m = 17、k = 158，挑掉 2 張。
    - 單元測試直接用 gsplat 的切分規則，驗證測試集合完全相同。
  - gsplat 算出的 PSNR / SSIM / LPIPS 就是整段留出的指標，gsplat 不需修改。
  - 錄影太短、沒有任何測試時段時：改回每 `test_every` 張取 1 張，列為警告。
  - stats 新增 `holdout`：時段、測試 / 訓練 / 前後排除 / 挑掉的張數、實際的 test_every。
- **測試清單** `test_views.txt`（決定 3）：
  - 每行一個 COLMAP 原始影像名稱，例：`cam0/000123456.jpg`。
  - 錄影與照片模式都寫。照片模式的內容就是現在「每 8 張取 1 張」的結果，所以 stats 與指標不變。
- data_factor > 1 時，縮小影像由 `dataset/` 產生（現有 `prepare_downscaled`）。

**5. 下游的測試視角**（cleanup、export、train_sweep、dense）
- `steps/_runs.py` 新增 `views_of_train(train_run, align_run)`（名稱不以 test_ 開頭，避免 pytest 當成測試）：
  - train run 有 `test_views.txt` 時，依清單從 align 的模型取視角；
  - 沒有時（匯入的原版 run、M6b 之前的 run），照舊每 `test_every` 張取 1 張。
  - 照片模式兩種方式結果相同，parity 會確認。
- dense：現在由「用同一個 align run 的 train run」取 test_every，改成取那個 train run 的清單。
- train_sweep：「可比較」的條件從「同 align run、同 test_every」改成「同 align run、測試清單相同」。
- `core/views.py`：`select_test_views` 加一個依名稱清單取視角的版本。

**6. 不在 M6b 做**
- dense 的流程不改（錄影時影像多，patch_match 會很久；dense 是幾何參考，選用）。
- global mapper（GLOMAP）已是 sfm 設定組 `global`，影像多時可以用 `--set pipeline.colmap.preset=global` 試；預設不換。

**共通**
- 新參數寫在 `pipeline.yaml`、`params.yaml` 與 schema；範本 `_template_tabletop.yaml` 加錄影用的覆寫。
- 文件：
  - docs/steps 的 sfm、align、train、cleanup、export、train_sweep、dense；
  - data_contracts：`test_views.txt`、train 的 `dataset/`、align 的 `input_images.csv`；
  - README、CHANGELOG。
- 測試（合成資料，不依賴 box_001 的數值）：
  - `view_pairs`（照片 / 錄影、時間差、一對一）、`time_pairs`（前後張數、跨相機、片段空檔）；
  - 留出：時段、前後排除、排列，用 gsplat 的切分規則驗證，各種張數都測；
  - 模型篩選：軌跡移除後每個點的軌跡只指向留下的影像；步數倍率（上限、設定組倍率）；
  - sfm `--dry-run` 讀錄影的 preprocess run：配對清單；
  - align 的錄影相機間距（合成模型）；
  - train `--dry-run` 讀錄影的 align run：`dataset/`、`test_views.txt`、`--test-every`；
  - `views_of_train` 的清單與舊規則。
  - 實作時的差異（2026-12-14）：align 的錄影相機間距沒有步驟層級的測試（需要合成 ChArUco 影像，成本高），
    改由 `view_pairs`、`pair_dt_s` 的單元測試涵蓋；實際錄影驗收時再看 `baseline_pairs`、`baseline_err_pct`。

**使用者驗收**
1. `bash scripts/check.sh`、`pytest -m parity`、`pytest -m gpu` 全過。
2. box_001 照片模式不變：
   - `gs3d run sfm --scene box_001 --dry-run`：`commands.txt` 與 latest sfm run 用的指令相同（exhaustive）；
   - `gs3d run train --scene box_001 --dry-run`：`--test-every 8`，`test_views.txt` 15 行，和現在的測試視角相同。
3. 實際錄影：同 M6a 決定 4，等 Pi 能用時用第一份正式錄影（繞桌 3 圈以上）執行 `gs3d pipeline run --to train`，
   看 sfm 註冊率與重投影誤差、align 尺度誤差、訓練時間與整段留出的指標（第 5.6 節）。
4. 原資料夾沒有被寫入。

**需要使用者決定**（建議值寫在前面）
1. **迴路偵測的詞彙樹**：
   - 建議：先看第 0 項 `-h` 的輸出。
     - 4.2.1 支援自動下載時，`vocab_tree_path` 留空 = 用 COLMAP 預設的樹（第一次執行時下載、之後用快取）；
     - 不支援時，由使用者下載樹的檔案、填路徑。
   - 另一個選項：M6b 先不做迴路偵測，只用依時間配對，看第一份錄影的結果再加。
2. **依時間配對的範圍**：同一台前後 10 張、兩台之間 ±1.0 秒；照片 object 場景超過 400 張也改 sequential。
3. **測試清單 `test_views.txt`**：
   - 建議：照片模式也寫，下游只有一套讀法。
   - 另一個選項：只有錄影模式寫，照片模式照舊重算。
4. **留出排列挑掉少數測試影格**：
   - 建議：照上面的排列，挑掉的張數記錄在 stats（通常 < 測試張數的 2%）。
   - 另一個選項：挑掉訓練影格，讓測試影格全部保留（訓練少幾十張）。
5. **錄影範本的訓練設定**：照第 5.6 節決定 5 寫在範本（訓練時間只警告、PSNR 25 dB、每張 200 步、倍率上限 20）；
   `params.yaml` 預設不變。

**使用者的決定**（2026-12-13：「執行完畢，照建議」）
1. 詞彙樹：COLMAP 4.2.1 有編入下載功能，`vocab_tree_path` 寫官方 FAISS 樹的 URI（見第 0 項結果），第一次執行時下載並快取。
2. 依時間配對：同一台前後 10 張、兩台 ±1.0 秒；照片 object 場景超過 400 張也改 sequential。
3. `test_views.txt` 照片模式也寫。
4. 留出排列時挑掉少數測試影格，張數記在 stats。
5. 錄影範本：訓練時間只警告、PSNR 25 dB、每張 200 步、倍率上限 20；`params.yaml` 預設不變。

**驗收結果**（2026-12-14，使用者執行；輸出在 `workspace/m6b_*.log`）
1. 第一次 `bash scripts/check.sh`：
   - mypy 9 項：train、align 各有一個新變數與同一函式中既有的變數同名，改名後通過。
   - 單元測試 1 項失敗：測試資料的 align `dataset/` 模型用了原名（實際 align 用攤平的檔名），已改測試資料。
   - 第二次仍有 1 項失敗：錄影的 `test_views.txt` 原本依留出排列的順序寫出，改成依攤平後的檔名排序（同照片模式、data_contracts 第 16 節）。
   - 第三次全部通過：ruff、mypy 沒有問題，475 項單元測試通過。
2. `pytest -m parity` 20 項通過，`pytest -m gpu` 15 項通過。
3. box_001 照片模式不變：
   - sfm `--dry-run`（run_20261214_003725）的 `commands.txt` 與先前的 dry-run run_20261212_232445 相同（run 名稱除外），exhaustive。
   - train `--dry-run`（run_20261214_003725）的 `commands.txt` 與 run_20261213_010349 相同，`--test-every 8`；
     `test_views.txt` 15 行（每 8 張取 1 張）；stats 沒有錄影的鍵。
4. 原資料夾沒有被寫入（`find -newermt "2026-12-14 00:00"` 沒有輸出）。
5. 第 3 項（實際錄影）等 Pi 能用時，與 M6a 第 3 項一起驗收。

### 5.10 M6d 計劃書：同一場景的多段錄影合併（2026-12-14；**使用者同意（2026-12-15：決定 1–3 照建議，決定 4 選 (b)）**）

**目標**：同一個場景分成幾次錄影（例：table_001 的 20261214_140136、20261214_140957）時，
preprocess 把幾段錄影合成一份影像清單，sfm → export 照常一次跑完，得到**一個**模型。
照片模式（box_001）與單段錄影的結果不變。

**現況**（2026-12-14 檢查）
- table_001 第一次完整流程只用了 140136（247 秒，保留 1,695 張）；140957（231 秒）還沒匯入。
- ingest 一次只匯入一段（`--source` 一個資料夾），raw 放在 `<raw_root>/<scene>/<session>/`，兩段可以各自匯入，不衝突。
- preprocess 只讀一個 ingest run。錄影的檔名是「相對於該段開始的毫秒」，**兩段都從 0 開始，直接合併會同名**。
- sfm 依時間配對（同一台前後 10 張、兩台 ±1 秒）；兩段之間沒有時間上的相鄰，只能靠詞彙樹迴路偵測連起來（M6b 已有）。
- train 的整段留出依 `t_s` 從第 15 秒起每 30 秒取 1 秒。
- 兩段的錄影設定相同：對焦 130 / 130 / 145、串流解析度與 fps 相同、用同一份標定。
  `session.json` 的 `started`（14:01:36.206、14:09:57.904）相差 501.7 秒，與 `t0_ns` 的差（501.697 秒）一致，兩段不重疊。

**1. ingest**：不改。每段各匯入一次，各自一個 ingest run。
- `gs3d pipeline run` 的 `--source` 改為可以給多次：依序匯入每一段，再把這幾個 ingest run 交給 preprocess。
  只給一次時與現在相同。

**2. preprocess（錄影模式）**：`--input-run` 可以給多次（只限錄影；照片模式給多個時報錯）。
- 合併前檢查（任一項不符就停止，結束碼 1）：
  - 都是同一個場景、都是錄影模式；
  - 標定相同：各段 ingest 比對到的 rig.yaml SHA-256 相同，對焦值相同；
  - 串流解析度、fps、相機數相同；
  - 時間不重疊（決定 1 的時間軸上）。
- 合併的時間軸（決定 1）：第 k 段的 `t_s` 加上「第 k 段的 `started` − 第一段的 `started`」。
  - 檔名照舊是合併時間軸上的毫秒（9 位數），所以不會同名，也照時間排序；單段時位移 0，檔名與現在相同。
- 挑影格：每段各自挑（局部清晰度的前後 10 秒、去重都不跨段）；每台張數上限 `max_per_cam` 以全部段合計計算。
- `images.csv` 新增 `session` 欄（錄影 = session 名稱；照片模式空白）。沒有這一欄的舊 run 視為單段。
- stats 新增 `sessions`：每段的名稱、ingest run、位移秒數、各台保留張數。時間軸圖（timeline.jpg）每段用不同底色。

**3. sfm**
- 依時間配對只在同一段內配；跨段的配對只來自詞彙樹迴路偵測。
- 既有門檻「模型數 1 個」不變：兩段沒有連起來時會是 2 個模型，未通過，回報數據由使用者決定。
- stats 新增每段的註冊張數（只列出）。

**4. align**：不改程式。相機間距檢查本來就只配時間差 ≤ 5 ms 的影格對，不會跨段。stats 新增每段的張數（只列出）。

**5. train 的整段留出**（決定 3）：每段各自從該段的第 15 秒起每 30 秒取 1 秒，測試段不跨段。
- `test_views.txt` 格式不變。

**6. cleanup、evaluate、export**：不改。

**7. 文件**：`docs/data_contracts.md` 第 14 節（`session` 欄）、`docs/steps/{preprocess,sfm,train,pipeline}.md`、
README、CHANGELOG；先改文件再寫程式。

**8. 測試**
- 單元測試（合成資料，不需要 GPU）：
  - 合併的位移與檔名、各段之間時間重疊時停止、標定或解析度不同時停止；
  - 依時間配對不跨段；
  - 每段各自留出；
  - 沒有 `session` 欄的舊 `images.csv` 讀起來是單段。
- `pytest -m parity`、`pytest -m gpu` 全部通過（照片模式不受影響）。

**驗收**（使用者執行）
1. `bash scripts/check.sh`、`pytest -m parity`、`pytest -m gpu` 全部通過。
2. 單段不變：`gs3d run preprocess --scene table_001 --no-latest`（只給 140136）的 `images/` 與 run_20261214_071811 相同，
   `images.csv` 只多 `session` 欄；train `--dry-run` 的 `commands.txt` 與 run_20261214_121336 相同（run 名稱除外）。
3. 兩段：匯入 140957，`gs3d pipeline run --scene table_001 --source <140136> --source <140957>` 從 ingest 跑到 export。
4. 原資料夾沒有被寫入。

**時間估計**（依 table_001 第一次的實際時間粗估；決定 2 會影響）

| 總張數 | sfm（mapper 用 CPU） | train（每張 200 步） |
|---|---|---|
| 約 1,700 張（兩段合計，與第一次相同） | 約 4～5 小時 | 約 7 小時 |
| 約 3,000 張（每台上限 1,500，不改） | 約 10～20 小時（incremental mapper 的時間增加比張數快） | 約 13～14 小時（倍率接近上限 20） |

**需要使用者決定**（建議值寫在前面）
1. 合併的時間軸：
   - (a) 用 `session.json` 的 `started` 相差的秒數位移（建議；保留實際的先後與間隔）
   - (b) 依序接在一起，中間固定空 10 秒（不依賴 Pi 的時鐘）
2. 總張數：
   - (a) table_001 的場景檔把 `max_per_cam` 設 850，兩段合計約 1,700 張，sfm 和 train 時間與第一次差不多（建議）
   - (b) 維持每台 1,500 張，合計約 3,000 張；更密，但 sfm 可能要 10～20 小時
3. 整段留出：(a) 每段各自從第 15 秒起取（建議） (b) 在合併時間軸上統一取
4. 順序：(a) 先寫 M6d，用現在的 CPU 版 COLMAP 跑（建議） (b) 先編 GPU 版 COLMAP（docs/gpu_colmap_build.md），驗證後再跑兩段
   - **使用者選 (b)**（2026-12-15：「我想先編gpu版colmap」）。
     結果：GPU BA 在本資料量沒有幫助（Caspar 不支援 FULL_OPENCV；Ceres + cuDSS 反而慢 18%），
     管線維持 conda 版 COLMAP（docs/gpu_colmap_build.md 第 8.2 節）。

**使用者的決定**（2026-12-15，選單回覆）
1. 時間軸：(a) 依 `session.json` 的 `started` 相差秒數位移。
2. 總張數：(a) 約 1,700 張（table_001 場景檔 `max_per_cam: 850`）。
3. 整段留出：(a) 每段各自從第 15 秒起取。
4. 順序：(b) 先編 GPU 版 COLMAP（已完成，見上）。

**實作與計劃的差異 / 補充**（2026-12-15，寫程式時決定，行為與上面的決定一致）
- `--input-run` 只能重複給、不接受逗號（流程內部以逗號連接多個 run）；preprocess 以外的步驟給多個 → 結束碼 1。
- 單段錄影的 `images.csv` 也填 `session`（ingest 的 session 名稱），stats 的 `sessions` 也有一筆（位移 0）；
  挑出的影像、檔名、`t_s` 不變。
- 位移由 preprocess → sfm → align 的 stats `sessions[].offset_s` 帶到 train；沒有紀錄時（M6d 之前的 run）：
  單段從 0 起算（同以前），多段從該段最早影格起算。
- 流程接續時若某段 ingest 未通過，所有來源都重新 ingest（判斷條件：各段 run 都還在、最後一個是 latest）。

另外，table_001 第一次完整流程看到的三件事，與 M6d 無關，之後另寫計劃書：
- 錄影場景的 train 門檻：整段留出的 PSNR 18.48 dB，低於照片模式訂的 25 dB；
- 自動裁切框被遠處零星的背景點撐大（x 到 −1.05 m），同時右側又有 1.17% 的高斯貼邊；
- 不開雙邊網格顏色校正的訓練設定。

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
