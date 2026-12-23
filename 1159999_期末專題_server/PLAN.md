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
> **M6e（流程不因門檻停止、錄影場景整理，第 5.11 節）：使用者同意（2026-12-16：「同意，七項都照建議，開始寫 M6e」），
> 驗收通過（2026-12-16：「前面的程式全部通過」）**。
> **M7（教室場景，第 5.12 節）、M8（伺服器網頁操作介面，第 5.13 節）：使用者同意（2026-12-16：「同意，全部照建議，開始寫 M7a」）**。
> 順序：M7a → 使用者標定、拍測試資料的期間做 M8a、M8b → M7b–M7e → M8c、M8d（M8 決定 7）。
> **M7a（拍攝準備：教室範本、拍攝要點、room 標定的換檔方式）驗收通過（2026-12-16：「執行完畢」；
> `workspace/m7a_check.log` ruff、mypy、500 個單元測試全過，`m7a_config.log` box_001、table_001 通過）**。
> 使用者目前暫時無法拍攝（2026-12-16），room 標定與 room_001 之後再做。
> **M8a 細節（網頁介面唯讀，第 5.14 節）：使用者同意（2026-12-16：「同意，四項都照建議，開始寫 M8a」）；
> 驗收通過（2026-12-16：「目前看起來都正常」；`workspace/m8a_check.log` ruff、mypy（71 個檔案）、524 個單元測試全過；
> 網頁各頁由使用者確認）**。驗收第 3 項（執行中的步驟在網頁上的進度）工作區沒有新的 run，當時未實際看過；M8b 驗收時確認通過（2026-12-16）。
> M6e、M7a、M8a 已 commit（0ed768d，2026-12-16，使用者授權：「請先 commit」）。
> **M8b 細節（從網頁執行工作，第 5.15 節）：使用者同意（2026-12-16：「同意，六項都照建議，開始寫 M8b」）；
> 驗收通過（2026-12-16：「有」——執行中的 run 頁進度條每 2 秒更新，M8a 第 3 項一併確認）**（實作說明、驗收數據見第 5.15 節末）。
> M8b 已 commit（47f2d62，2026-12-16，使用者授權：「請先 commit，然後撰寫 M8c 計劃」）。
> **M8c 細節（資料集、從 Pi 下載、新建 / 修改場景，第 5.16 節）：使用者同意（2026-12-16：「同意，七項都照建議，開始寫 M8c」）；
> 程式與網頁驗收通過（2026-12-16，第 1、2 項：611 個單元測試；網頁新建、修改、備份由使用者確認），
> Pi 下載待 Pi 能用時驗收（第 3 項）**（實作說明、驗收數據見第 5.16 節末）。
> **第 5.17 節（網頁刪除場景檔，使用者 2026-12-16 要求：「請你新增刪除功能」）：使用者同意（2026-12-16：
> 「同意，四項都照建議，開始寫刪除功能」）；驗收通過（2026-12-16：「檢查執行完畢，全部通過」；613 個單元測試，
> 網頁刪除 m8c_test 由使用者確認）**。
> M8c（含刪除）已 commit（b5e594c，2026-12-16，使用者授權：「請先 commit，然後撰寫 M8d 計劃」）。
> **M8d 細節（部署到 GitHub Pages，第 5.18 節）：使用者同意（2026-12-16：「同意，六項都照建議，開始寫 M8d」）；驗收通過（2026-12-16：627 個單元測試，
> table_001 試跑與兩次部署到 `~/gs3d-pages-test`，網頁部署頁由使用者確認；push 到 GitHub 待建立儲存庫時進行）**。
> M8d 已 commit（fff969a，2026-12-16，使用者授權：「網頁驗收做完了，請先 commit」）。
> **M7b 細節（教室的對齊、裁切、清理，第 5.19 節）：使用者同意（2026-12-16：「同意，六項都照建議，開始寫 M7b」）；驗收通過（2026-12-16，第 1–3 項；第 4 項 room_001 拍好後補做）**（實作說明見第 5.19 節末）。
> **M7c 細節（教室的訓練設定組，第 5.20 節）：使用者同意（2026-12-16：「同意，三項都照建議，開始寫 M7c」）；驗收通過（2026-12-16，第 1–3 項；
> 第 4 項 table_001 的比較只當觀察，使用者授權時不包括，待使用者執行）**（實作說明見第 5.20 節末）。
> - M7b + M7c 驗收執行（2026-12-16，使用者授權 Claude 執行：「現在給你權限執行驗收指令，但不包括比較」；輸出在 `workspace/m7bc_*.log`、
>   `workspace/m7b_align.log`、`workspace/m7c_dry.log`）：
>   - `bash scripts/check.sh`：第一次 3 個部署測試失敗（`m7bc_check.log`），與 M7 無關。原因：`project` fixture 複製本專案的
>     pipeline.yaml，`deploy.target_dir` 在 M8d 驗收後設成 `~/gs3d-pages-test`，部署測試真的寫進那裡
>     （多了 `unit_scene/` 與 `gs3d_deploy.json` 的一筆，要由使用者刪除或重新部署 table_001）。
>     修正 `tests/conftest.py`：複製的 pipeline.yaml 的 `target_dir` 改回 null（只改測試）。重跑全過（`m7bc_check2.log`：
>     ruff、mypy 77 個檔案、639 passed）。
>   - `pytest -m parity` 20 passed、`pytest -m gpu` 15 passed。
>   - table_001 align（run_20261216_122501，`--no-latest`，27 秒，通過門檻）：裁切框 x −0.728～+0.787、y −0.030～+0.441、
>     z −0.695～+0.722 m，與 cleanup run_20261216_061036 相同；`align_check.jpg` 與舊圖的範圍、相機、板子、10 cm 比例尺相同，
>     只有框不同（舊圖是 M6e 之前的框）。
>   - `gs3d run train --scene table_001 --set scene.train_preset=room --dry-run`：指令是 `mcmc … --strategy.cap-max 3000000
>     --use-bilateral-grid --antialiased --steps-scaler 9.6334`，log「設定組 room 來自場景檔的 train_preset」。
> M7b、M7c 已 commit 並 push（6bf9fb6，2026-12-16，使用者授權：「請先 commit並且push」；
> 同時 push 了之前未 push 的 9fb8418、0ed768d、47f2d62、b5e594c、fff969a）。
> - M7c 驗收第 4 項（table_001 的 room 比較，使用者執行，2026-12-16 12:36–20:54，`workspace/m7c_sweep.log`，
>   sweep run_20261216_123653；只當觀察，不據此調參）：bilagrid_aa（沿用 run_20261215_141252）與 room 的整張 PSNR
>   19.82 / 19.86、SSIM 0.8546 / 0.8553、LPIPS 0.2568 / 0.2562，物體區域（校正）23.40 / 23.27、×0.25（校正）22.69 / 23.02，
>   覆蓋率 58.1% / 53.2%，高斯 3,188,393 / 3,000,000，訓練 364 / 495 分，GPU 5.3 / 6.1 GB。
> **M7d 細節（房間量測與平面圖，第 5.21 節）：使用者同意（2026-12-16：「同意，六項都照建議，開始寫 M7d」）；
> 驗收通過（2026-12-16，第 1–4 項；第 5 項 room_001 拍好後補做）**（實作說明、驗收數據見第 5.21 節末）。
> M7d 已 commit（957dfcb，2026-12-16，使用者授權：「請修改成驗收通過，並commit」；未 push）。
> **M7e 細節（網頁走動模式，第 5.22 節）：使用者同意（2026-12-16：「同意，都照建議」，八項都選 (a)）；
> 驗收通過（2026-12-18，第 1–4 項；第 5 項手機延後、第 6 項 room_001 拍好後補做）**（驗收紀錄、實作說明見第 5.22 節）。
> parity 的 `site/index.html` 比法改成「原版的每一行依原順序出現在新版」（2026-12-18 使用者同意）。
> **M9（讀取 B0397 四鏡頭相機的資料，第 5.23 節）：使用者同意（2026-12-18：「都照建議」）**。分成 M9a 照片、
> M9b 4 顆標定（Pi P5c 後）、M9c 錄影（Pi P5d 後）。決定 5：先完成 M7e 的驗收與 commit，再開始 M9a。
> M7e 已 commit 並 push（cace065，2026-12-18，使用者授權：「可以commit並push，然後開始M9a」）。
> **M9a（B0397 照片的 ingest、preprocess）：驗收通過（2026-12-18，p5b_test：ingest 6 組必要條件全過、
> preprocess 保留 5/6 組、切格 PSNR ≥ 54.8 dB）**（實作說明、驗收紀錄見第 5.23 節末）。
> M9a 已 commit 並 push（206e938，2026-12-18，使用者授權：「可以commit並push，p5b_test.yaml 一起放進去」）。
> **M9b 細節（4 顆的 rig.yaml，第 5.24 節）：使用者同意（2026-12-18：「同意，四項都照建議，開始寫 M9b」），程式與文件完成；驗收第 1、2 項通過（2026-12-18：707 單元測試、parity 20），
> 第 3、4 項待 Pi P5c 標定後、第 5 項待第一個 B0397 桌面場景**（實作說明、驗收紀錄見第 5.24 節末）。
> **M9b 收尾與 M9c（B0397 的錄影，第 5.25 節）：使用者同意（2026-12-19：「同意，1–6 都照建議」），程式與文件完成；驗收第 1–3 項通過（2026-12-19：719 單元測試、parity 20；table_002 ingest、preprocess），第 4–6 項進行中**
> （實作說明、驗收指令與紀錄見第 5.25 節末；table_002 的盒子尺寸之後才量，先留空）。
> Pi P5c、P5d 已在 Pi 實機驗收通過；第一份 B0397 錄影 table_002 已傳到 `workspace/incoming/table_002/`。
> - M6e 驗收執行（2026-12-16，使用者執行；輸出在 `workspace/m6e_*.log`）：
>   - `bash scripts/check.sh`：第一次 ruff 2 項（串列寫法、測試 import 排序）未過，修正（只改寫法）後全過（499 個單元測試）；
>     `pytest -m parity` 20 passed、`pytest -m gpu` 15 passed。
>   - cleanup（run_20261216_033040，`--no-latest`）：自動裁切框 x −0.728～+0.787、z −0.695～+0.722 m（1554 個相機位置內縮 0.05 m）；
>     「裁切框邊界」x_max 1.46% → 0.00%（各面 ≤ 0.07%）；不透明區域 PSNR 19.64 → 19.64 dB；保留 1,440,493 顆。
>   - preprocess（run_20261216_033210，`--no-latest`）：兩段合併 cam0 711 → 850、cam1 847（共 1,697 張）。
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

### 5.11 M6e 計劃書：流程不因門檻停止、錄影場景的整理（2026-12-16；**使用者同意，七項都照建議**）

**目標**：
- 使用者要求（2026-12-16）：「我期望不要因為門檻達不到就停止執行，只要輸出警告即可」；
- 一併處理 M6d 之後記下的四件事：錄影場景的 train 門檻、自動裁切框、evaluate 摘要、小窗加大太粗。

**現況**（table_001，2026-12-14 單段、2026-12-15 兩段合併）
- 流程遇到結束碼 2（未達門檻）就停止。兩次 table_001 各停 1–2 次（sfm 重投影 1.026 px、train PSNR），
  都是使用者看過數據後 `runs adopt` + `--resume`；每次停下都要等人回來，最多耽誤一個晚上。
- train（整段留出）：

  | | PSNR | SSIM | LPIPS | 顏色校正後 PSNR（只列出） |
  |---|---|---|---|---|
  | 單段 | 18.48 | 0.843 | 0.290 | 22.03 |
  | 兩段合併 | 19.82 | 0.855 | 0.257 | 23.16 |
  | 門檻（照片模式訂的） | ≥ 25 | ≥ 0.85 | ≤ 0.25 | — |

- 自動裁切框（`core/crop.auto_crop`）：x、z 取「桌面點」的 1–99 百分位再外擴 5 cm。
  桌面延伸到相機拍得到的遠處，兩段合併時框為 x −1.082～+0.469、z −0.257～+0.463 m；
  相機位置的範圍是 x −0.778～+0.837、z −0.745～+0.772 m（物體在相機繞的圈內）。
  左邊被遠處桌面撐大、右邊反而切到東西（cleanup「裁切框邊界」x_max 1.46% > 1%）。
- evaluate 的上游摘要用照片模式的鍵（`n_groups` 等），錄影時顯示「1558/None 組」；多段時 S6 只列第一段。
- 挑影格超過 `max_per_cam` 時小窗一次乘 1.25：兩段合併時 cam0 從 > 850 一次掉到 711（cam1 847），兩台差 136 張。

**項目**
1. **流程不因門檻停止**（`pipeline/runner.py`、`runtime/checks.py`、各步驟的檢查）
   - 檢查分兩種：
     - **必要條件**：沒過時下一步的輸入是壞的，流程照舊停止（結束碼 2）。建議清單：
       ingest 的「有影像組 / 有錄影片段」「影像檔案完整」「匯入後 SHA-256 / 硬連結驗證」「與 Pi 端 SHA256SUMS 比對」；
       sfm「沒有產生任何模型」；align「三角化角點數」（決定不了尺度）；
       train「gsplat 結束碼與 PLY」「座標未正規化」；cleanup「清理後高斯數」「kNN 抽樣驗證」；export 的三項讀回檢查。
     - **品質門檻**：其他全部（註冊比例、重投影誤差、模型數、方格邊長、PSNR / SSIM / LPIPS、物體尺寸…）。
       流程中沒過只警告，用這個 run 繼續下一步。
   - checks.json 每項多一個 `required` 欄位；門檻數值與判定方式都不變，只改「沒過之後怎麼辦」。
   - 流程結束時的摘要列出所有未過的品質門檻（步驟、檢查、數值），流程紀錄的每一步 `status` 記 `warned`。
2. **錄影場景的 train 門檻**（設定檔，不改程式）
3. **自動裁切框**（`core/crop.py`、`steps/_runs.py`）：x、z 範圍改用相機位置的範圍向內縮 `camera_inset_m`；
   桌面點只用來定桌面高度與高度上限。照片場景 box_001 用手填框，不受影響。
4. **evaluate 摘要**（`steps/evaluate.py`）：錄影模式改列 `n_frames`、`n_kept`、各台張數；
   多段時 S6 列出每一段的 ingest run。
   只改文字，不改檢查。
5. **小窗加大**（`core/video.py`）：超過上限後，在最後兩個小窗長度之間二分搜尋（最多 8 次），
   取「保留張數 ≤ 上限」中最多的那個；沒超過上限時結果不變。

**需要使用者決定**（建議值寫在前面）
1. 不停止的範圍：
   - (a) 只有 `gs3d pipeline run`；單獨的 `gs3d run` 照舊（未過 → 結束碼 2、不更新 latest）
     （建議：手動跑一步時仍看得到明確的未通過）
   - (b) `gs3d run` 也一律只警告（結束碼 0、更新 latest）
2. 流程中未過品質門檻的 run：
   - (a) 自動採用為 latest（同 `gs3d runs adopt`，manifest 的 `adopted` 記「流程自動採用」與未過的檢查）（建議：
     接續、之後的手動指令、網頁都讀得到；CLAUDE.md 第 3 節「通過門檻才更新 latest」要加註流程例外）
   - (b) 不更新 latest，只用 `--input-run` 傳給下一步（latest 規則不變，但流程中斷後接續會重跑這一步）
3. 必要條件：(a) 照上面的清單，這些沒過仍停止（建議：避免在壞掉的資料上再跑 7 小時的訓練） (b) 全部都不停
4. 流程跑完但有未過的品質門檻時的結束碼：
   - (a) 0，流程狀態 `passed_with_warnings`，摘要列出未過的項目（建議：符合「只輸出警告」）
   - (b) 2（全部跑完，但提醒有未過的門檻）
5. 錄影場景的 train 門檻（`_template_tabletop.yaml` 與 table_001）：
   - (a) 維持 25 dB / 0.85 / 0.25（建議：配合第 1 項只會警告；目前只有一個場景兩次的結果，資料不足以訂新值）
   - (b) 改成 PSNR ≥ 18 dB、SSIM ≥ 0.80、LPIPS ≤ 0.30（依兩次結果留一點空間，當作「退步警報」）
   - (c) 錄影場景改用「顏色校正後 PSNR」判定，值另訂
6. 自動裁切框的 x、z：
   - (a) 相機位置的範圍向內縮 5 cm（建議；table_001 約 x −0.73～+0.79、z −0.70～+0.72 m）
   - (b) 桌面點百分位改成 5–95（仍會受桌面形狀影響）
   - (c) 不改，table_001 改手填框
7. 小窗加大：(a) 二分搜尋（建議） (b) 兩台用同一個小窗長度（兩台張數會更不平均） (c) 不改

**影響**
- 照片模式（box_001）：第 1 項只影響流程未過時的行為；第 3、5 項不影響（手填框、不挑影格）。parity 測試不變。
- table_001：第 3 項改變 cleanup 的框；第 5 項改變 preprocess 保留的影格（之後要重跑 sfm 之後的步驟才看得到）。

**順序與驗收**
- 順序：先更新 docs（pipeline.md、data_contracts.md、steps/*.md、CLAUDE.md），
  再寫程式：1 → 3 → 4 → 5 → 2（設定檔）。
- 驗收（使用者執行）：
  - `bash scripts/check.sh`、`pytest -m parity`、`pytest -m gpu`；
  - 單元測試：假步驟的流程未過品質門檻時繼續、自動採用、必要條件未過時停止、接續；二分搜尋；相機範圍裁切框；
  - table_001：`gs3d run cleanup --scene table_001 --no-latest` 看新的裁切框與「裁切框邊界」
    （約 2 分鐘，不用重跑訓練）；
  - preprocess 的二分搜尋：`gs3d run preprocess --scene table_001 --input-run <兩段> --no-latest`
    只看張數（約 1 分鐘）。
- 不在本計劃：不開雙邊網格顏色校正的訓練設定（之後另寫）。

**實作備註**（2026-12-16）
- 必要條件清單中的 cleanup「kNN 抽樣驗證」本來就是只提醒（warn_only），不會造成未通過，所以沒有標 required；
  其餘照清單。export 的「site/ 輸出」不在清單中，屬品質門檻。
- 結束碼 2 但讀不到未過的檢查時（不應發生）視同必要條件未過，停止。
- 自動採用用 `runtime/run.adopt_run(by="pipeline", failed_checks=…)`；使用者以 `gs3d runs adopt` 採用時紀錄同 M6e 之前。
- 自動裁切框：相機少於 2 個或內縮後沒有範圍時，退回 M6c 的桌面點百分位（單元測試的合成 align run 即是此情形，結果不變）。
- 二分搜尋寫成 `core/video.grow_window`（select_frames 與 select_frames_parts 共用）；`n_rounds` 改為總計算次數。

### 5.12 M7 計劃書：教室場景（2026-12-16；**使用者同意，全部照建議**）

**目標**（使用者，2026-12-16）
- 「未來主要是想做一個可以讓他人檢視的成果，比如重建出一個教室，未來可以用在招生」。
- 「實際錄製影像中，我們會確保教室內無人（除非反光拍到拍攝者）」。
- 成品：別人用瀏覽器（含手機）打開網址，可以在教室裡走動、環顧；主體是 3DGS。
  平面圖與體素只當輔助（走動時的碰撞、平面圖）。

**不在本計劃**
- 人臉模糊：教室內無人（使用者），不做自動模糊；反光拍到拍攝者的處理見第 1 項。
- 建築外觀（`type: outdoor`）。
- 網頁操作介面：見第 5.13 節（M8）。

**現況**：物品場景的假設，哪些在教室不成立（2026-12-16 檢查程式與設定）

| 項目 | 現在（物品，由外往內拍） | 教室（由內往外拍） |
|---|---|---|
| 場景類型 | 範本、程式都以 `type: object` 為主；只有 sfm 的配對方式看 `type`（room → 依時間的 sequential，M6b） | 其他步驟都沒有教室的分支 |
| 標定 | `configs/rig.yaml` 只有 `object` 設定檔（對焦 130 / 140，約 0.5–1 m） | Pi 的 `pi.yaml` 有 `room` 設定檔（對焦 100，約 2–3 m），但沒有標定過；內參與對焦綁定，要另外標定 |
| 曝光 | Pi 的曝光、白平衡控制項實測沒有作用（Pi PLAN.md 第 2.4 節），相機一直自動曝光 | 窗邊與室內亮度差大，自動曝光的變化更明顯；訓練已用雙邊網格（`bilagrid_aa`）吸收顏色差 |
| 尺度與座標 | 桌上的 ChArUco 板定義公尺、Y 朝上、原點 | 板子放在地板；房間大、板子小，只有靠近板子的影格看得清楚角點 |
| 自動裁切框（M6e） | x、z 用相機位置的範圍內縮 5 cm（物體在相機圈內） | 相機在房間中間，牆與桌椅都在相機範圍**外面**：會把教室切掉 |
| 張數與時間 | table_001 約 1,554 張：sfm 約 4–5 小時（mapper 的 BA 只能用 CPU）、train 約 7 小時 | 一間教室約 3,000 張（每台上限 1,500）：sfm 依 M6d 的估計約 10–20 小時 |
| evaluate | 量桌上物體的長寬高（連通的高斯區域） | 物體量測沒有意義；要量的是房間的長、寬、高 |
| 網頁 | `.splat` 上限 100 MB（約 312 萬顆，32 bytes/顆）、超過依重要度裁減（M6c）；環繞式操作 | 教室高斯數一定更多；要能走動、不穿牆、手機能開 |
| 部署 | export 輸出 `run_*/site/`，要自己複製到網站空間 | 同左，沒有自動部署 |

**子階段**（一次一個；每個子階段寫程式前先另寫「細節」一節給使用者同意，同 M6）

**M7a 拍攝準備（只有文件與設定，不改程式）**
1. 場景範本 `configs/scenes/_template_room.yaml`：`type: room`、`profile: room`、`crop: auto`（M7b 的教室做法）、
   `capture_plan`（下面的拍攝要點），train 用 M7c 的設定組 `room`。
2. 拍攝要點（寫在範本與 README）：
   - **標定**：在 Pi 用 `room` 設定檔做 P2 標定（決定 2），把新的 rig.yaml 複製到伺服器（舊檔放 rig_history，同 table_001）。
   - **板子**：ChArUco 板平放在地板、靠近教室中央，板子的邊與牆平行（之後 x、z 軸就與牆平行，量房間尺寸、平面圖才會是正的）。
     錄影開始和結束時，先在板子附近 1–1.5 m 慢慢繞一圈，讓板子角點清楚入鏡（align 靠它定尺度）。
   - **路線**：沿教室內側繞圈（離牆約 1.5–2 m），相機朝外拍牆與桌椅；再走一圈朝內。
     高、中兩種高度；圈與圈要重疊，最後回到起點（迴路偵測）。
   - **白牆**：不要整個畫面只有白牆（COLMAP 找不到特徵點）；畫面中盡量同時有桌椅、黑板、門窗等有紋理的東西。
   - **光線**：有陽光直射時拉上窗簾（自動曝光關不掉，亮暗差越小越好）。
     燈光明亮穩定，會閃爍的燈要關掉（2026-12-16 更正原本的「燈全開」：Pi 專案 CLAUDE.md 第 2 節記載
     2026-12-14 燈光閃爍造成串流畫面有浮動的暗色橫帶，關掉部分燈具後正常）。
   - **反光**：窗戶、玻璃、螢幕、白板可能反射拍攝者。經過時盡量側身、不要正對反光面停留；
     網頁上看到明顯的人影時，重拍那一區（不在程式裡處理）。
   - 教室內無人、桌椅在錄影期間不移動；可以分幾段錄（M6d 多段合併）。
3. 先用一間教室拍一份**短的測試資料**（決定 1，例：`room_001`，繞 1–2 圈，約 5 分鐘），驗證 M7b–M7e，再拍正式的。
- M7a 實作備註（2026-12-16）：
  - room 標定的板子距離寫成約 1.2–2 m。Pi README 的 0.4–0.9 m 是物品的對焦距離；板子 360 × 270 mm，
    在 1.5 m 外只佔畫面約 1/4 寬，所以建議 30–40 組。
  - Pi 寫入 rig.yaml 時只取代該設定檔（`pi_rig/calib.py` 的 `write_rig_yaml`），object 會保留。
    換到伺服器前先用 diff 確認 object 沒變（README「教室場景」），舊檔存成 `rig_history/rig_20261214.yaml`。
  - 範本在 M7b–M7d 完成前只用目前已有的鍵：房間尺寸的欄位、訓練設定組 `room` 都在之後的子階段加入。
  - 單元測試：`test_template_valid_after_rename` 改為兩個範本都檢查。

**M7b 對齊、裁切、清理**
1. align：不改做法（板子定尺度與 Y 軸）。地板高度 = 板面 − 板厚（`board.yaml` 的 `thickness_mm`，同桌面）。
   既有的「相機間距」檢查（兩台相機的距離 vs rig.yaml）在教室一樣有用：可以發現尺度錯誤。
2. 自動裁切框依場景類型分開（`core/crop.py`）：
   - object：照舊（M6e 相機範圍內縮）。
   - room（決定 3）：x、z 用 align 後稀疏點的 0.5–99.5 百分位再外擴 `room_margin_m`（預設 0.10 m）；
     y 從地板 − 0.05 m 到稀疏點高度的 99.5 百分位 + `room_margin_m`。
     窗外的零星點不會撐大框（百分位）；框照舊畫在 align_check.jpg、cleanup_check.jpg 給使用者確認，也可以改手填框。
3. cleanup：做法不變（SOR 有尺寸保護、不透明區域 PSNR 比較、裁切框邊界檢查）。

**M7c sfm 與訓練設定**
1. sfm：配對已支援 room（依時間 + 詞彙樹迴路偵測，M6b），不改。
   - mapper 照舊用 incremental（決定 5）。如果測試資料的 sfm 超過一天，另寫計劃比較 COLMAP 的 global mapper。
     - 更正（2026-12-16，寫 M7a 時查到）：global mapper 已經支援，不用另外確認。
       `pipeline.yaml` 有 `colmap.mapper: global`，sfm 設定組也有 `global`；參數名稱已在 2026-12-03 用 `colmap global_mapper -h` 確認過。
       比較時用 `gs3d run sfm_sweep --presets default,global` 就可以，不用改程式。
2. train：新增設定組 `room`（決定 6）：
   - 3DGS as MCMC + 雙邊網格 + 抗鋸齒（`--strategy.cap-max 3000000 --use-bilateral-grid --antialiased`）；
   - 高斯數上限 300 萬顆 × 32 bytes ≈ 96 MB，export 不用再裁減，網頁大小可預期；
   - 步數照錄影場景（每張 200 步、倍率上限 20）。
3. 門檻數值不變；教室的 train 門檻沿用錄影場景的 25 dB / 0.85 / 0.25，流程中只會警告（M6e）。
   有了教室的結果再決定要不要另訂。

**M7d 房間量測與平面圖（evaluate 的教室模式）**
1. evaluate 在 `type: room` 時不量物體，改量房間（決定 7）：
   - 地板 = 板面 − 板厚；天花板、四面牆 = 清理後高斯（依不透明度加權）沿 y、x、z 的高百分位位置；
   - 輸出長、寬、高，與場景檔 `measured.room_dims_m`（使用者用雷射測距儀量）比較。
2. 平面圖與可走範圍（決定 8，「voxel」用在這裡）：
   - 把清理後的高斯放進 5 cm 的體素格（GPU）；高度 0.1–1.8 m 之間有東西的格子 = 障礙；
   - 輸出 `floorplan.png`（俯視平面圖，畫上相機路線與板子）、`walkable.json`（可走範圍的 2D 格子，給網頁碰撞用）。
   - 不用 dense（稠密重建）：教室約 3,000 張時 dense 要很久，且高斯已足夠做 5 cm 的平面圖。dense 仍可單獨執行。

**M7e 網頁走動模式與部署**
1. 檢視器（`web/index.html`）加「走動」模式（決定 9）：
   - 眼睛高度固定（預設 1.5 m）；電腦用 WASD / 方向鍵走、滑鼠拖曳轉頭；手機用畫面上的搖桿與手指拖曳；
   - 用 `walkable.json` 擋住牆與桌椅；
   - 導覽點：場景檔 `viewer.tour` 列出幾個位置與名稱（例：講台、後門），點一下就移過去；
   - 保留現在的環繞模式；物品場景不受影響。
   - GaussianSplats3D 0.4.7 關掉內建操作的選項與做法，在 M7e 細節時查官方文件確認後再寫。
2. 部署：新增 `gs3d deploy --scene S`（決定 10），把 export 的 `site/` 放到設定好的目標。
   - 不改 export；部署前檢查 export run 通過、檔案大小；部署紀錄寫在 run 資料夾。
   - GitHub Pages 單一檔案上限 100 MiB（100 MB 的 .splat ≈ 95.4 MiB，不超過）；GitHub Pages 不能設 COOP/COEP 標頭，
     檢視器已用 `sharedMemoryForWorkers: false`（M3），不受影響。

**需要使用者決定**（建議值寫在前面）
1. 測試資料：(a) 先拍一間教室繞 1–2 圈（約 5 分鐘）當測試資料 `room_001`，M7b–M7e 用它驗收，再拍正式的（建議：
   sfm + train 約一天，正式的要兩天以上，先用小的找出問題） (b) 直接拍正式的
2. 教室的內參：
   - (a) Pi 上用 `room` 設定檔（對焦約 2–3 m）重新做 P2 標定（建議；與物品場景做法一致、可驗證 RMS。
     板子在 2 m 外只佔畫面約 1/5，要拍較多位置才能涵蓋整個畫面）
   - (b) 沿用 `object` 的對焦與標定（不用重新標定，但 2–3 m 外會稍微失焦）
   - (c) 不標定（`profile: null`），讓 COLMAP 自己估內參（最省事，尺度仍由板子決定；但沒有獨立驗證）
3. 教室的自動裁切框：(a) 稀疏點 0.5–99.5 百分位外擴 0.10 m（建議） (b) 只用手填方框（用捲尺量教室後填入）
4. 每台張數上限：(a) 維持 1,500（建議，合計約 3,000 張，sfm 約 10–20 小時） (b) 測試資料先降到 850（同 table_001，時間約減半）
5. sfm 的 mapper：(a) 維持 incremental，太慢再另寫計劃比較 global mapper（建議） (b) 這次就加 global mapper 選項
6. 訓練設定組 `room`：
   - (a) MCMC 上限 300 萬顆 + 雙邊網格 + 抗鋸齒（建議；網頁 ≤ 100 MB，不用裁減）
   - (b) 沿用 `bilagrid_aa`，讓 export 依重要度裁減到 100 MB
   - (c) 上限放寬到 500 萬顆，網頁上限同時改成 160 MB（畫質較好，但手機載入慢；也超過 GitHub Pages 單檔上限）
7. 房間尺寸：(a) 只列出量到的長寬高與誤差，不當門檻，有了教室的結果再訂（建議，同 M6e 決定 5）
   (b) 當品質門檻，誤差 < 2%
8. 平面圖與可走範圍：(a) 由清理後的高斯做 5 cm 體素格（建議） (b) 由 dense 點雲做（較準，但要多跑 dense） (c) 不做，網頁只限制在房間方框內
9. 網頁走動模式：(a) 走動 + 環繞兩種，碰撞、導覽點、手機搖桿都做（建議） (b) 只做走動，不做手機搖桿與導覽點
10. 部署到哪裡：
    - (a) GitHub Pages（建議：免費、有 HTTPS；之後學校網站可以用連結或內嵌）。
      `gs3d deploy` 只把 `site/` 複製到使用者指定的 Pages 儲存庫資料夾並列出要執行的 git 指令，push 由使用者執行；
      M8 的網頁介面再加「部署」按鈕
    - (b) 學校的網站伺服器（rsync / scp 到使用者指定的位置；要先知道主機與帳號）
    - (c) 只打包成 zip，由使用者自己上傳

**順序與驗收**
- 順序：M7a → 使用者標定、拍測試資料 → M7b → M7c → M7d → M7e（決定 1）。M7a 只有文件，不用等資料。
- 每個子階段：先更新 docs（pipeline.md、data_contracts.md、steps/*.md、README），再寫程式；
  單元測試用合成的「房間」（四面牆 + 地板 + 桌子的點與相機圈）。
- 驗收（使用者執行）：
  - `bash scripts/check.sh`、`pytest -m parity`、`pytest -m gpu` 全部通過（box_001、table_001 的結果不變）；
  - `room_001` 用 `gs3d pipeline run` 從 ingest 跑到 export（M7c 起），看裁切框、房間尺寸、平面圖；
  - M7e：電腦與手機的瀏覽器都能開、能走動、不穿牆（使用者確認）。
- **時間估計**（約 3,000 張，依 table_001 的實際時間粗估）：preprocess < 1 小時、sfm 10–20 小時、train 約 9 小時
  （倍率上限 20）、cleanup 到 export < 1 小時。

### 5.13 M8 計劃書：伺服器網頁操作介面（2026-12-16；**使用者同意，全部照建議**）

**目標**（使用者，2026-12-16）
- 「之後會需要做一個網頁端介面，集成伺服器端的所有操作（包括指定資料集、COLMAP、教室重建或物品重建、部署等內容）」。
- 在瀏覽器完成：選資料 → 建場景（物品 / 教室）→ 執行流程或單一步驟 → 看進度與結果 → 採用 → 部署，不用打指令。

**現有基礎**
- M4 已做好給前端讀的檔案介面（`docs/api.md`）：
  - `gs3d catalog --json`（場景、run、網頁模型、流程總表）；
  - 每個 run 與流程的 `status.json`、`events.jsonl`（gsplat、COLMAP 的進度也在裡面）；
  - 流程鎖（同一場景同時只能跑一個流程）。
- 當時決定不做 HTTP API，等前端需求明確（第 5.4 節決定 2）。現在需求明確了。
- gs3d 環境已有 Flask 3.1.3（2026-12-16 檢查 site-packages），與 Pi 端網頁（`pi_rig/app.py`）同一套。
- Pi 錄影傳到伺服器：目前由使用者執行 Pi 網頁上顯示的 rsync 指令，放到 `workspace/incoming/<場景>/<session>/`。

**架構**
- 新指令 `gs3d serve [--port 8090]`，程式在 `gs3d_pipeline/webui/`（Flask 後端 + 單一 HTML 頁面，不用前端建置工具，同 Pi 端）。
- **網頁不直接計算**：每個操作都轉成一行 `gs3d …` 指令，在背景子程序執行（決定 3）。
  - CLI 與網頁走同一段程式，結果、run、門檻、結束碼完全相同；網頁上同時顯示對應的指令，也可以複製到終端機自己跑。
  - 子程序與網頁伺服器分開（新的 process group）：重新啟動網頁伺服器不會中斷訓練。
  - 工作紀錄在 `workspace/jobs/<時間>/`（`job.json`：指令、pid、開始 / 結束時間、結束碼；`output.log`）。
  - 會用 GPU 的工作一次一個，其他排隊；`--dry-run`、`config check`、`catalog` 不排隊。
- 只能執行固定清單中的操作，參數由表單欄位組成，不接受任意指令；路徑只能在 `workspace/incoming/` 與工作區內。
- 進度：讀 `status.json`、`events.jsonl`（M4 的格式，不解析 log）；`output.log` 顯示最後幾百行。

**頁面**
1. **資料集**：列出 `incoming/` 的錄影 / 照片 session（時間、長度、相機、對焦設定檔、是否已匯入哪個場景）；
   可選「從 Pi 下載」（決定 4）。
2. **場景**：列出場景與各步驟的 latest；由範本新建場景（物品 / 教室，M7a 的 `_template_room.yaml`），
   填名稱、說明、裁切框、量測值、導覽點。寫入前跑 `gs3d config check`，舊檔先備份（決定 6）。
3. **執行**：
   - 流程：選場景、勾選 session（可多段）、起訖步驟 → 先 dry-run 顯示計劃 → 確認後執行；也可接續中斷的流程；
   - 單一步驟（含 sfm / COLMAP、dense、sfm_sweep、train_sweep）：選輸入 run、`--no-latest` 等選項；
   - 工作列表：排隊、執行中（進度條、目前階段、已用時間）、完成（結束碼、未過的門檻），可停止執行中的工作
     （送出中斷，同 Ctrl+C；之後可接續）。
4. **結果**：每個 run 的檢查表（`checks.json`，必要條件 / 品質門檻 / 只提醒分色）、主要數字（`stats.json`）、
   檢查圖（align_check.jpg、cleanup_check.jpg、平面圖…）、evaluate 的 summary.md；「採用此 run」（`gs3d runs adopt`）。
5. **模型**：內嵌現有的檢視器（`web/index.html`），可切換場景與走動 / 環繞模式（M7e）。
6. **部署**：選 export run → 部署（M7e 的 `gs3d deploy`，決定 10）→ 顯示部署紀錄與網址。
7. **系統**：`gs3d doctor`、GPU 使用率與記憶體（`nvidia-smi`）、磁碟空間。

**子階段**
- M8a：唯讀（場景、run、檢查、檢查圖、模型、系統）。
- M8b：執行工作（流程、單一步驟、dry-run、接續、停止、採用）。
- M8c：資料集與場景（列出 incoming、從 Pi 下載、新建 / 修改場景檔）。
- M8d：部署（需要 M7e 的 `gs3d deploy`）。

**需要使用者決定**（建議值寫在前面）
1. 後端：(a) Flask + 單一 HTML（建議；gs3d 環境已有，與 Pi 端一致，不用安裝新套件） (b) FastAPI（要另外安裝）
2. 誰能連：
   - (a) 只聽 127.0.0.1，從自己的電腦用 `ssh -L 8090:localhost:8090` 連（建議；這個網頁能啟動長時間的 GPU 工作，
     不應該讓區網內任何人都能用）
   - (b) 區網可連，加登入密碼（存在伺服器上，不進 git）
3. 執行方式：(a) 背景子程序執行 `gs3d` 指令（建議，理由見「架構」） (b) 在網頁伺服器的程式內直接呼叫步驟
4. Pi 傳檔：
   - (a) 網頁按鈕從 Pi rsync 下載到 `incoming/`（建議；使用者要先設好伺服器到 Pi 的 ssh 金鑰，網頁不存密碼）
   - (b) 維持手動 rsync，網頁只列出 `incoming/`
5. 刪除：(a) 網頁不提供刪除 run、原始資料（建議；沿用「原始資料只增不刪」） (b) 可刪除未採用的 run（二次確認）
   - 2026-12-16 追加（第 5.17 節，使用者同意）：網頁可以刪除**還沒有 run 的場景檔**（移到備份資料夾）；run、原始資料照舊不刪。
6. 網頁能改哪些設定：(a) 只改場景檔（`configs/scenes/*.yaml`），`params.yaml` 只能在執行時用單次 `--set`（建議；
   門檻在 params.yaml，依規則不能隨意改） (b) 也能改 params.yaml
7. 順序：
   - (a) M7a → 使用者標定、拍測試資料的期間做 M8a、M8b → 回到 M7b–M7e → M8c、M8d（建議：拍攝與標定要等 Pi，
     這段時間做不需要教室資料的 M8a、M8b）
   - (b) M7 全部完成後才做 M8

### 5.14 M8a 細節：網頁介面（唯讀）（2026-12-16；**使用者同意，四項都照建議**）

**範圍**：只看、不執行。
- 看得到：場景、各步驟的 run、檢查、數字、檢查圖、log、流程進度、網頁模型、系統狀態。
- 執行、採用、新建場景、下載、部署都不在 M8a（M8b–M8d）。

**現況**（2026-12-16 檢查）
- `pipeline/catalog.build_catalog(paths, scene)` 已能產生總表（M4，唯讀、不快取）；
  status.json、events.jsonl 格式見 docs/api.md、data_contracts.md。
- 分層檢查（`tests/unit/test_layering.py`）已預留與 cli 同層的 `api`（第 7 層）。
- Flask 3.1.3、Werkzeug 3.1.9 已在 gs3d 環境中，但沒寫進 `pyproject.toml`、`envs/gs3d.yml`。
- `gs3d doctor` 會 import torch 並初始化 CUDA：不能在網頁伺服器的程序內呼叫（會一直佔用顯示卡記憶體）。

**1. 指令**：`gs3d serve [--port 8090] [--host 127.0.0.1]`
- `--host` 只接受 127.0.0.1、localhost、::1（M8 決定 2）；其他值 → 結束碼 1，訊息說明用 `ssh -L`。
- 啟動時印出連線方式：`ssh -L 8090:localhost:8090 <帳號>@<伺服器>`，再開 `http://localhost:8090`。
- 找不到 Flask 時印出安裝指令（同 Pi 端 `pi_rig/app.py` 的做法），結束碼 1。
- Flask 的 debug 模式關閉；Ctrl+C 結束。

**2. 程式位置**（新子套件 `gs3d_pipeline/webui/`，第 7 層，與 cli 同層；`test_layering.py` 的 RANK 加 `webui: 7`）
- `webui/app.py`：`create_app(paths) -> Flask`，只有 GET 路由。
- `webui/readers.py`：讀 run 與流程資料夾的函式（不依賴 Flask，單元測試直接測）。
- `webui/static/index.html`（單一頁面，原生 JavaScript，不用前端建置工具）、`app.js`、`app.css`。
  `pyproject.toml` 加 package-data。
- 讀取在網頁伺服器的程序內進行（catalog、JSON、圖檔）。M8 計劃說的「背景子程序」只用在會執行計算的操作（M8b）；
  例外是 `gs3d doctor`，它會初始化 CUDA，所以也用子程序執行。

**3. HTTP 介面**（全部 GET，回傳 JSON，寫進 `docs/api.md` 新的一節）

| 路徑 | 內容 |
|---|---|
| `/` | 單一頁面 |
| `/api/catalog[?scene=S]` | `build_catalog` 的結果（同 `gs3d catalog --json`） |
| `/api/run/<步驟>/<場景>/<run>` | manifest、checks、stats、timing、status（各檔不存在時為 null）、主要產出清單、summary.md 全文（有的話） |
| `/api/run/<步驟>/<場景>/<run>/log?tail=N` | run.log 最後 N 行（預設 300，上限 5000） |
| `/api/run/<步驟>/<場景>/<run>/events?after=K` | events.jsonl 第 K 行之後的事件（給輪詢） |
| `/api/pipeline/<場景>/<run>` | 流程的 pipeline.json、status.json、pipeline.log 最後 300 行 |
| `/api/system` | GPU（`nvidia-smi --query-gpu=…` 子程序：使用率、記憶體、溫度）、工作區磁碟空間；沒有 nvidia-smi 時為 null |
| `/api/doctor` | 以子程序執行 `gs3d doctor --json`（按鈕觸發，逾時 60 秒） |
| `/files/<工作區內的相對路徑>` | 只送 jpg、png、csv、md、json、txt、log（決定 3） |
| `/viewer/…` | `web/` 資料夾（現有的檢視器與 assets），模型頁以 iframe 嵌入 `/viewer/?scene=S` |

- 路徑安全：`<步驟>` 必須是已註冊的步驟、`<場景>` 必須在場景清單中、`<run>` 必須是該步驟、場景下已存在的 run 資料夾
  （名稱不能含 `/`、`..`；同一秒建立的 run 會有 `_2` 這類字尾，例：run_20261212_232445_2，所以不用固定格式比對）；
  `/files/`、`/viewer/` 的路徑解析後必須在工作區或 `web/` 之內（Werkzeug `safe_join` + `resolve()` 再確認），否則 404。
- 不提供目錄列表；不寫入任何檔案。

**4. 頁面**（網址用 `#/…` 切換；有東西在執行時每 2 秒更新，否則按「重新整理」）
- **場景列表**：每個場景的類型、說明、各步驟 latest 的狀態（通過 / 未過品質門檻已採用 / 執行中 / 中斷）、網頁模型大小。
- **場景頁**：
  - 步驟表：每步的 latest 與歷史 run（時間、狀態、主要指標）；
  - 流程列表：狀態、目前步驟、進度條；
  - 未過的品質門檻（M6e 的 `warned`）。
- **run 頁**：
  - 檢查表：必要條件、品質門檻、只提醒用不同顏色；
  - 主要數字；檢查圖縮圖（點一下放大）；summary.md；
  - run.log 末段、事件列表；執行中時有進度條與目前階段；
  - 「採用此 run」只顯示對應的指令（`gs3d runs adopt …`）給使用者複製，按鈕在 M8b。
- **模型頁**：iframe 嵌入現有檢視器，可切換場景。
- **系統頁**：GPU、磁碟；「執行 gs3d doctor」按鈕。

**5. 相依套件**（決定 1）：`pyproject.toml` 新增選用套件組 `web = ["flask>=3.0"]`，`envs/gs3d.yml` 的 pip 段加 `flask==3.1.3`
（`test_environment.py` 會比對）。已安裝，不用重新安裝。

**6. 文件**：
- 新增 `docs/webui.md`（啟動、連線、各頁內容）；
- `docs/api.md` 加 HTTP 介面一節；`docs/architecture.md` 的分層加 webui；
- README、CHANGELOG。先改文件再寫程式。

**7. 測試**（單元測試，不需要 GPU；用 Flask 的 `test_client` 與 conftest 的合成工作區）
- 各路由的 JSON 內容；檔案不存在時為 null；
- 路徑安全：`..`、絕對路徑、不在清單的副檔名、不存在的步驟 / 場景 / run 名稱 → 404；
- `--host 0.0.0.0` → 結束碼 1；
- events 的 `after`、log 的 `tail`；
- 沒有 nvidia-smi（monkeypatch）時 `/api/system` 的 GPU 為 null；
- 分層檢查（webui 不被下層 import）。

**需要使用者決定**（建議值寫在前面）
1. Flask 寫進哪裡：(a) 選用套件組 `[web]` + 環境檔固定 3.1.3（建議；沒裝 Flask 時 CLI 其他功能照常） (b) 寫進必要相依套件
2. 預設埠：(a) 8090（建議；Pi 網頁用 8000、`python -m http.server` 常用 8080，不衝突） (b) 其他（請指定）
3. 網頁可取得的檔案：
   - (a) 只有圖、CSV、文字（建議；PLY、.splat 動輒數百 MB，M8a 不提供下載）
   - (b) 也可以下載 PLY、.splat
4. summary.md 的顯示：(a) 自己轉換標題、表格、清單（建議；不加外部套件） (b) 用 CDN 的 markdown 套件 (c) 純文字

**驗收**（使用者執行）
1. `bash scripts/check.sh` 全部通過（不改計算，不用跑 parity、gpu）。
2. `gs3d serve`；在自己的電腦 `ssh -L 8090:localhost:8090 …`，開 `http://localhost:8090`：
   box_001、table_001 的場景頁、run 頁（檢查表、檢查圖、summary.md、log）、模型頁、系統頁都正常（使用者確認）。
3. 另開終端機跑一個短步驟（`gs3d run cleanup --scene table_001 --no-latest`，約 2 分鐘），
   網頁上看得到它出現、進度更新、結束後的檢查表（使用者確認）。

**實作與計劃的差異 / 補充**（2026-12-16，寫程式時決定）
- 分層：webui 放第 6 層（與 diagnostics 同層），不是第 7 層。
  `test_layering.py` 不允許同層互相 import，放第 7 層時 cli 無法 import webui；webui 不 import diagnostics（doctor 用子程序）。
- 路徑檢查：不用 `resolve()` 判斷是否在工作區內。
  由原資料夾匯入的 run 是工作區內指向原資料夾的符號連結，解析後會在工作區外；
  改成檢查路徑本身（不能含 `..`、不能是絕對路徑，Werkzeug `safe_join`），再接在工作區或 `web/` 之下。
- 多一個「流程」頁（`#/pipeline/<場景>/<run>`）：場景頁的流程列表點進去，看各步驟的 run 與 pipeline.log。
- run 頁的檢查圖只列 run 資料夾第一層的 jpg / png（`images/` 等子資料夾有數千張，不列）。
- summary.md：列出 run 資料夾第一層檔名以 `summary.md` 結尾的檔案（evaluate、sfm_sweep、train_sweep）。
- run 名稱用 `runtime/run.py` 的 `RUN_NAME_RE` 檢查（本來就允許 `_2` 字尾，與 `gs3d runs list`、catalog 列出的 run 相同），
  再確認資料夾存在；不會含 `/` 或 `..`。
- 系統頁另列「使用 GPU 的程式」（`nvidia-smi --query-compute-apps`），並且每 2 秒更新。
- 相依套件：`pyproject.toml` 加 `[web]` 與 package-data（`webui/static/*`）；`envs/gs3d.yml` 加 `flask==3.1.3`。
- 驗收第 3 項（執行中的進度）這次沒有新的 run，留到 M8b 驗收時一起看（從網頁執行的 cleanup 就會經過）。

### 5.15 M8b 細節：從網頁執行工作（2026-12-16；**使用者同意：「同意，六項都照建議，開始寫 M8b」；驗收通過（2026-12-16）**）

**範圍**
- 在網頁上執行流程（含接續）、單一步驟、試跑（dry-run）、採用 run，看工作的排隊、進度、結果，停止工作。
- 不在 M8b：
  - 資料集頁與從 Pi 下載、新建 / 修改場景檔（M8c）；
  - 部署（M8d）；
  - 教室專用的處理（M7b–M7e）。

**原則**
- **網頁只組 `gs3d` 指令**，不直接呼叫步驟（M8 決定 3）。
  - 每個工作都是一行 CLI 指令，網頁上顯示這行指令，也可以複製到終端機自己跑；
  - 結果、run、門檻、結束碼與在終端機執行完全相同。
- 只能執行固定的幾種工作；參數由表單欄位組成，後端逐項檢查，不接受任意指令或任意路徑。
- 依規則（CLAUDE.md 第 1 節）這些指令仍由使用者觸發：網頁按鈕 = 使用者執行；Claude 不會透過網頁執行任何東西。

**1. 工作種類**（後端白名單；`<…>` 都要通過檢查）

| 種類 | 指令 | 排隊 |
|---|---|---|
| 流程 | `gs3d pipeline run --scene S [--source D …] [--from A] [--to B] [--set K=V …]` | 是 |
| 流程接續 | `gs3d pipeline run --scene S --resume [RUN]` | 是 |
| 單一步驟 | `gs3d run STEP --scene S [--input-run R …] [--source D] [--no-latest / --force-latest] [--set K=V …]` | 是 |
| 試跑 | 上面三種加 `--dry-run`（流程都支援；單一步驟只有 sfm、train、dense 支援） | 否，馬上執行 |
| 採用 | `gs3d runs adopt --scene S --step STEP RUN` | 否，馬上執行 |

- 檢查：
  - 場景要在場景清單中；步驟要已註冊；`--input-run` 要是該步驟上游已存在的 run；
  - `--source` 只能是 `workspace/incoming/<場景>/` 底下的資料夾（M8c 再加資料集頁）；
  - `--set` 的鍵要在設定中存在（送出前以 `gs3d config check --scene S --set …` 驗證，失敗就不送出）。
- 步驟專用參數（sfm_sweep / train_sweep 的 `--presets`、`--resume`、`--reuse`）：M8b 只開放 `--presets`；其他用終端機。

**2. 執行方式**（`webui/jobs.py`）
- 工作紀錄在 `workspace/jobs/<job_YYYYMMDD_HHMMSS>/`：
  - `job.json`：種類、指令、場景、狀態、建立 / 開始 / 結束時間、pid、結束碼；
  - `output.log`：指令的終端機輸出。
- 每個工作由一個很小的包裝程式執行（`python -m gs3d_pipeline.webui.jobrun <job 資料夾>`）：
  - 用新的 process group 啟動，與網頁伺服器分開。**重新啟動網頁伺服器不會中斷工作**；
  - 包裝程式等 `gs3d` 結束後自己把結束碼寫進 job.json。網頁伺服器重開過也不會遺失結果。
- 狀態：`queued`（排隊）→ `running` → `finished`（結束碼：0 通過、2 未達門檻、1 錯誤、130 中斷）；
  另有 `cancelled`（排隊中取消）、`lost`（程序已不存在但沒有結束碼，例：伺服器關機）。
- **排隊**（決定 1）：
  - 會用到 GPU / 長時間的工作一次只跑一個，其他排隊，依送出順序開始；
  - 終端機啟動的 `gs3d` 工作也算：工作區中有 `running` 的 run 或流程時，排隊的工作等它結束才開始。
- 網頁伺服器關著的時候，排隊的工作不會開始；重新開啟後繼續（決定 5）。
- **停止**（決定 2）：
  - 對執行中的工作送 SIGINT 給整個 process group（同在終端機按 Ctrl+C）：
    `gs3d` 先結束 COLMAP / gsplat 子程序，run 與流程記為中斷，之後可以接續；
  - 30 秒後還沒結束才送 SIGTERM；
  - 排隊中的工作直接取消。

**3. 頁面**
- **工作**（新頁 `#/jobs`，頁首加連結）：
  - 排隊中、執行中、已結束的工作；每個工作顯示指令、狀態、耗時、結束碼的意思；
  - 「相關的 run」：該場景在工作期間建立的 run / 流程，點進去就是 M8a 的 run 頁或流程頁；
  - `output.log` 末段；「停止」「取消」按鈕（二次確認）。
- **場景頁**加「執行」區：
  - 流程：勾選 `incoming/<場景>/` 的 session（可多段）、起訖步驟、`--set`（每行一個）；
  - 單一步驟：步驟、輸入 run（預設 latest；preprocess 可多選）、`--no-latest` / `--force-latest`、`--set`；
  - 送出流程（決定 3）：
    - 支援試跑的（流程、sfm、train、dense）先自動試跑並顯示計劃，再按「確認執行」；
    - 其他步驟顯示將執行的指令，按「確認執行」；
    - 送出後跳到工作頁。
- **流程頁**：中斷、停止、錯誤的流程加「接續」按鈕（先試跑顯示計劃，再確認）。
- **run 頁**：已結束、不是 latest 的 run 把 M8a 的「採用指令」改成「採用此 run」按鈕（二次確認，顯示結果）。

**4. HTTP 介面**（新增；寫進 docs/api.md 第 5 節）
- `GET /api/jobs`、`GET /api/jobs/<job>`（含 output.log 末段）、`GET /api/incoming/<場景>`（session 資料夾清單）。
- `POST /api/jobs`：送出工作，或試跑時直接回傳結果。
- `POST /api/jobs/<job>/stop`、`POST /api/adopt`、`POST /api/config-check`。
- **防止其他網站代送請求**：
  - 會改動東西的請求一律 POST，內容必須是 JSON，並帶自訂標頭 `X-Gs3d: 1`。
    瀏覽器不允許別的網站自行加這種標頭，所以別的網頁沒辦法透過你的瀏覽器送出這些請求；
  - `Host` 必須是 localhost / 127.0.0.1 / [::1]（擋 DNS rebinding）；
  - 伺服器仍只聽本機（M8a）。

**5. 文件**：docs/webui.md（執行、排隊、停止、工作紀錄）、docs/api.md、docs/data_contracts.md（新的一節：jobs/ 的格式）、
README、CHANGELOG。先改文件再寫程式。

**6. 測試**（單元測試，不需要 GPU；用合成工作區）
- 指令組合與檢查：
  - 不合法的場景、步驟、run、路徑（`..`、incoming 以外）、`--set` 都拒絕；
  - 合法的組出與 CLI 相同的參數。
- 執行：
  - 用假的指令（立刻結束、結束碼 0 / 2 / 1、睡幾秒）測排隊順序；
  - 一次只跑一個；
  - 偵測到 running 的 run 時等待；
  - 包裝程式寫入結束碼；
  - 停止 → 130、取消、`lost` 的判斷；
  - 伺服器重開後讀回工作。
- POST：沒有 `X-Gs3d` 標頭、不是 JSON、Host 不對都回 403。
- 採用：結果同 `gs3d runs adopt`。

**需要使用者決定**（建議值寫在前面）
1. 排隊：
   - (a) 一次一個，終端機啟動的工作也算（建議；COLMAP 的 BA 吃滿 CPU、gsplat 吃 GPU，兩個同時跑都會變慢）
   - (b) 一次一個，但不管終端機的工作
   - (c) 可以同時兩個
2. 停止：(a) 先 SIGINT（同 Ctrl+C，可接續），30 秒後 SIGTERM（建議） (b) 直接 SIGTERM
3. 執行前確認：(a) 能試跑的先試跑顯示計劃，再確認執行；不能試跑的顯示指令後確認（建議） (b) 按下就執行
4. `--set`：(a) 表單可以填，送出前用 config check 驗證（建議；同終端機的 `--set`，不寫入設定檔） (b) 不開放
5. 網頁伺服器關掉又開啟時，排隊中的工作：(a) 自動繼續（建議） (b) 改成暫停，要按「繼續」
6. 工作紀錄：(a) 全部保留（建議；只增不刪，每個工作只有幾 KB 到幾 MB 的 log） (b) 只保留最近 100 個

**驗收**（使用者執行；不含手動停止工作，停止只用單元測試驗證）
1. `bash scripts/check.sh` 全部通過。
2. `gs3d serve`，在網頁上：
   - 場景 table_001 → 流程試跑（`--from cleanup --to export`）：顯示計劃，不建立 run；
   - 單一步驟 `cleanup`（勾 `--no-latest`）→ 確認執行：
     - 工作頁看到排隊 → 執行 → 結束（結束碼 0）；
     - run 頁看到進度條與每 2 秒更新（M8a 第 3 項）；
     - latest 不變。
3. 同時在終端機看 `gs3d runs list --scene table_001 --step cleanup`：多一個 run，與網頁一致。

**實作說明**（2026-12-16，與上面計劃不同或補充的地方）
- 表單放在獨立的**執行頁** `#/exec/<場景>`（場景頁只放連結），不放在場景頁裡：
  場景頁在有東西執行時每 2 秒重畫，會清掉填到一半的表單；執行頁不自動更新。
- `POST /api/jobs` 加 `preview: true`：只檢查欄位、回傳指令，不建立工作（給不能試跑的步驟「預覽指令」用）。
  加 `GET /api/form/<場景>`：表單的選項（步驟、各步驟的 run 與 latest、流程 run、session）。
- 試跑成功（結束碼 0）才能按「確認執行」；試跑或預覽後改了表單要重做。
- `--set` 的驗證在網頁伺服器內呼叫 `config/loader.load_config`（與 `gs3d config check --set` 同一個函式），不另開子程序。
- 工作紀錄的狀態分成幾個檔（job.json、started.json、result.json、stop.json、cancelled.json），各由一方寫入，
  不會出現網頁伺服器和包裝程式同時改 job.json 的情況（data_contracts 第 17 節）。
  job.json 記下實際執行的指令 `cmd`（`<python> -m gs3d_pipeline --root … --workspace …`，同網頁伺服器的環境與工作區）。
- 包裝程式對 SIGINT、SIGTERM 裝空的處理函式（自己不結束，等 `gs3d` 結束後寫結束碼）；被訊號結束的程序記為 128 + 訊號編號。
- 程序還在不在：`/proc/<pid>/cmdline` 含工作資料夾名稱（避免 pid 被重複使用時誤判）。
- 試跑、採用在送出的請求內執行，最多等 10 分鐘（逾時送 SIGTERM）；不能停止。
- 「採用此 run」：通過或未通過（`runs adopt` 接受的狀態）、不是 latest 的 run 都顯示。
- 新檔：`webui/jobs.py`、`webui/jobrun.py`、`tests/unit/test_webui_jobs.py`；排隊的背景執行緒只在 `gs3d serve` 啟動，
  單元測試直接呼叫 `tick()`，停止的 30 秒用假的時鐘。

**驗收結果**（2026-12-16，使用者執行）
1. `bash scripts/check.sh`：第一次 mypy 2 項未過（jobs.py `related_runs` 的清單型別推斷，只改型別註記），
   修正後全過（`workspace/m8b_check2.log`：ruff、mypy 73 個檔案、566 個單元測試）。
2. 網頁：
   - 流程試跑 `--from cleanup --to export`（job_20261216_060742、job_20261216_060935）：結束碼 0、約 0.2 秒，列出計劃，
     「沒有建立任何 run」，`pipelines/table_001/` 沒有新增；
   - 單一步驟 cleanup `--no-latest`（job_20261216_061035）：排隊 → 執行 → 完成，結束碼 0、89 秒，
     建立 run_20261216_061036（清理後 1,440,493 顆、不透明區域 PSNR 19.64 → 19.64 dB，全部通過，與 M6e 的 cleanup 一致）；
   - run 頁的進度條每 2 秒更新（使用者確認：「有」；M8a 第 3 項一併通過）。
3. `gs3d runs list --scene table_001 --step cleanup`（`workspace/m8b_runs.log`）：多一個 run，latest 仍是 run_20261215_224753。

### 5.16 M8c 細節：資料集、從 Pi 下載、新建 / 修改場景（2026-12-16；**使用者同意：「同意，七項都照建議，開始寫 M8c」**）

**範圍**
- 網頁上看伺服器已有的錄影 / 照片（`workspace/incoming/`）、看 Pi 上的 session 並下載到伺服器、由範本新建場景、修改場景檔。
- 做完後網頁可以走完：Pi 錄好 → 下載 → 建場景 → 執行流程（M8b）→ 看結果 / 採用（M8a、M8b）。部署在 M8d。
- 不在 M8c：
  - 改 `params.yaml`、`pipeline.yaml`、`board.yaml`、`rig.yaml`（M8 決定 6；room 標定換檔照 README 手動做）；
  - 刪除任何東西（M8 決定 5：不刪場景檔、incoming 的 session、Pi 上的檔案）；
  - Pi 端的操作（錄影、標定、備註、刪除仍在 Pi 網頁做）；標定 session 只列出，不下載。

**現況（2026-12-16 查過）**
- Pi 網頁（`pi_rig/app.py`）聽 `0.0.0.0:8000`；`GET /api/files` 回傳資料根目錄 `root` 與每個 session 的
  種類（photo / calib / video）、場景、時間、設定檔、片段數、未正常結束的片段數、長度、大小、是否已結束、是否正在錄。
- 目前傳檔：使用者照 Pi 網頁顯示的指令手動 rsync，table_001 兩段共 5.7 GB。
- ingest 要求 `--source` 底下有 `session.json`，且其中的 `scene` 等於 `--scene`：所以**場景名稱要和 Pi 上的場景名稱相同**。
  ingest 會用各片段的 SHA256SUMS 檢查檔案，下載時不用另外驗證。
- 伺服器有 `~/.ssh/id_ed25519`、rsync、ssh；Pi 是否已接受這把金鑰未知（下載前要設定，見「驗收」第 0 項）。
- 場景檔有很多說明用的註解（例：table_001.yaml）；gs3d 環境沒有能保留註解的 YAML 套件（只有 PyYAML）。

**1. 從 Pi 下載：新的 CLI 指令**（網頁仍只組 `gs3d` 指令，M8 決定 3）
- `gs3d pi list [--json]`：讀 Pi 網頁的 `/api/files`，列出 Pi 上的 session，並標出伺服器上是否已有、已匯入哪個 ingest run。
- `gs3d pi fetch --scene S --session X [--kind video|photo]`：
  - 下載前檢查：Pi 上有這個 session、不是正在錄（`open`）、已結束；工作區剩餘空間 ≥ session 大小 × 1.1；
  - `rsync -a --partial -e "ssh -p <埠> -o BatchMode=yes"`（不問密碼，沒設金鑰就直接失敗並說明怎麼設）；
  - 先下載到 `incoming/<場景>/.partial_<session>/`，rsync 成功後才改名成 `incoming/<場景>/<session>/`
    （決定 4；ingest 與網頁都不列 `.` 開頭的資料夾，所以不會讀到下載一半的資料）；
  - 已經下載過：再執行只補新的或不同的檔案（rsync 不加 `--delete`，只增不刪），用於 Pi 上接續過的 session；
  - 進度：每 10 秒印一行（已傳 / 總量、速度、預估剩餘），寫進工作的 output.log；
  - 結束碼：0 完成、1 錯誤（連不上、金鑰、空間不足…）、130 中斷（下次再執行會從 `.partial_` 接續）。
- Pi 的連線設定（決定 1）：`host`（Pi 的 IP）、`user`（Pi 帳號）、`ssh_port`（SSH 埠）、`web_port`（8000）、
  `data_root`（`/mnt/ssd/3dgs_capture`，與 `/api/files` 的 `root` 不同時停止）。不存密碼。
- 程式：`adapters/pi.py`（讀 Pi 網頁、組 rsync 指令、解析 rsync 進度；第 3 層），`cli.py` 加 `pi` 子指令。

**2. 頁面**
- **資料集**（新頁 `#/data`，頁首加連結）：
  - 伺服器上（`incoming/<場景>/<session>/`）：種類（錄影 / 照片）、拍攝時間、設定檔、相機、長度、片段數、大小、
    是否正常結束、已匯入的 ingest run（讀 ingest run 的 stats.json：`scene`、`session`）；
  - 場景沒有設定檔時顯示「建立場景 <名稱>」（名稱、設定檔、類型由 session.json 帶入）；
  - 有設定檔時顯示「執行流程」，連到執行頁並預先勾選這個 session。
- **Pi**（資料集頁的第二個區塊；按「讀取 Pi 上的 session」才連線，逾時 5 秒）：
  - 列出錄影與照片 session（新的在前）：場景、時間、長度、大小、是否已結束；伺服器上已有的標「已下載」；
  - 「下載」→ 顯示將執行的 `gs3d pi fetch …`（M8b 決定 3 的預覽）→ 確認 → 工作頁；
  - 標定 session 只列出（灰色），正在錄的不能下載。
- **新建場景**（`#/scene-new`，也可從資料集頁帶入）（決定 5）：
  - 範本：物品（`_template_tabletop.yaml`）或教室（`_template_room.yaml`）；
  - 表單只填：名稱（同 Pi 的命名規則 `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`，不能已存在、不能以 `_` 開頭）、說明、
    設定檔（rig.yaml 的設定檔清單 + session 的設定檔）、裁切框（auto 或手填 min / max）、量測值（物品尺寸 mm，可留空）；
  - 由範本的文字改出新檔（只替換這幾個鍵的那一行，其他內容與註解照範本），檔頭加一行「由網頁從 <範本> 建立（日期）」；
  - 存檔前以 `config/loader` 驗證（同 `gs3d config check --scene`）；不合法時顯示錯誤，不寫檔。
- **修改場景檔**（場景頁的「編輯設定檔」→ `#/scene-edit/<場景>`）：
  - 整個 YAML 文字編輯（保留註解）；「檢查」→ 顯示驗證結果與和目前檔案的差異（逐行）→「存檔」；
  - 存檔前：再驗證一次；舊檔備份（決定 6）；用讀取時的 SHA-256 確認檔案沒有被別人改過，改過就拒絕；
  - 以下情況不能存（避免改到執行中的設定）：這個場景有排隊或執行中的網頁工作，或有執行中的 run / 流程（含終端機）；
  - `name` 不能改（場景名稱 = 檔名 = run 資料夾名稱）；box_001 唯讀（決定 7）。
- **執行頁**（M8b）：網址可帶 session（`#/exec/<場景>/<session>`）預先勾選。

**3. 排隊**（決定 3）
- `pi fetch` 是新的工作種類 `fetch`，有自己的佇列：下載一次一個，不等 GPU 工作，GPU 工作也不等下載。
- 例外：要下載的 session 正被排隊或執行中的工作使用（指令中的 `--source` 是它）時，下載等待。

**4. HTTP 介面**（docs/api.md 第 6 節）
- `GET /api/data`：伺服器上的 session（上面「資料集」的欄位）。
- `GET /api/pi/sessions`：同 `gs3d pi list --json`（在網頁伺服器內讀 Pi 網頁，逾時 5 秒；不開子程序）。
- `POST /api/jobs` 新種類 `fetch`：`{"kind": "fetch", "scene", "session", "kind_on_pi": "video" | "photo"}`。
- `GET /api/scene-file/<場景>`：`{"text", "sha256", "editable", "reason"}`。
- `POST /api/scene-check`：`{"scene", "text"}` → `{"ok", "error", "diff"}`（不寫檔）。
- `POST /api/scene-file/<場景>`：`{"text", "sha256"}` → 驗證、備份、原子寫入。
- `POST /api/scene-new`：`{"template", "name", "description", "profile", "crop", "object_dims_mm"}` → 建檔。
- POST 的防護同 M8b（JSON、`X-Gs3d: 1`、本機 Host）。

**5. 文件**：docs/webui.md（資料集、Pi、新建 / 修改場景）、docs/api.md、docs/data_contracts.md（備份的位置；
`pi list --json` 的格式）、docs/cli.md 或 README（`gs3d pi`）、configs 說明（Pi 連線設定）、CHANGELOG。先改文件再寫程式。

**6. 測試**（單元測試，不連真的 Pi）
- `adapters/pi.py`：用假的 HTTP 回應測 session 清單、`open` / 未結束 / 標定的過濾、`root` 不同時停止；
  rsync 指令的組成（埠、BatchMode、`.partial_`、不含 `--delete`）；rsync 進度行的解析。
- `pi fetch`：用假的 rsync（寫檔後結束碼 0 / 非 0 的小程式）測改名、失敗時保留 `.partial_`、空間不足拒絕、已存在時補檔。
- 新建場景：範本替換後的檔案通過驗證且保留註解；名稱不合規則 / 已存在 / `_` 開頭拒絕；不合法的裁切框拒絕。
- 修改場景：驗證失敗不寫檔；SHA-256 不同拒絕；有執行中的工作或 run 拒絕；`name` 改了拒絕；box_001 拒絕；備份有寫。
- 資料集：已匯入的對應（ingest stats.json）；`.partial_` 不列出。
- 佇列：fetch 與 GPU 工作同時執行；兩個 fetch 依序；fetch 等待使用該 session 的工作。
- POST 的防護（403）沿用 M8b 的測試方式。

**需要使用者決定**（建議值寫在前面）
1. Pi 連線設定放哪裡：
   - (a) `configs/pipeline.yaml` 新增 `pi:` 區段（建議；與其他工具設定一起驗證；只有 IP、帳號、埠，沒有密碼）
   - (b) `workspace/pi.yaml`（不進 git）
2. 列出 Pi 上的 session：
   - (a) 讀 Pi 網頁的 `/api/files`（建議；有長度、是否結束、是否正在錄，且與 Pi 網頁看到的一致；Pi 網頁要開著）
   - (b) 用 ssh 列資料夾（Pi 網頁沒開也能列，但沒有這些資訊）
3. 下載的排隊：
   - (a) 下載自己一個佇列，一次一個，與 GPU 工作同時進行（建議；下載吃網路與硬碟，不影響 GPU）
   - (b) 和 GPU 工作同一個佇列（訓練幾小時期間不能下載）
4. 下載的位置：
   - (a) 先下載到 `.partial_<session>/`，完成才改名（建議；中途失敗不會被當成完整的 session）
   - (b) 直接下載到最終位置
5. 場景檔的編輯方式：
   - (a) 新建用表單（從範本，只改名稱、說明、設定檔、裁切框、量測值）；修改用 YAML 文字編輯，存檔前驗證並顯示差異（建議；保留註解）
   - (b) 全部用表單（存檔時重寫整個 YAML，註解會消失）
6. 修改前的備份：
   - (a) `workspace/config_backups/scenes/<場景>/<時間>.yaml`（建議；不進 git，git 本身有歷史）
   - (b) `configs/scenes/_history/`（進 git）
7. box_001：(a) 網頁上唯讀（建議；它是 parity 測試的基準，改了 parity 會不過） (b) 可以改

**驗收**（使用者執行；不含手動停止工作）
0. （只做一次）讓伺服器能免密碼連 Pi：`ssh-copy-id -p <SSH 埠> <Pi 帳號>@<Pi IP>`，再 `ssh -p <SSH 埠> -o BatchMode=yes <Pi 帳號>@<Pi IP> true` 不問密碼；
   把 Pi 的 IP 填進決定 1 的位置。
1. `bash scripts/check.sh` 全部通過。
2. `gs3d serve`：
   - 資料集頁：列出 incoming 的 table_001 兩段錄影，標出已匯入的 ingest run；
   - 新建場景：從物品範本建 `m8c_test`（說明隨意、裁切框 auto），檔案通過 `gs3d config check --scene m8c_test`，註解保留；
   - 修改場景：把 `m8c_test` 的說明改掉 → 檢查顯示差異 → 存檔；`workspace/config_backups/scenes/m8c_test/` 有一份備份；
     box_001 顯示唯讀；
   - 驗收後 `m8c_test.yaml` 由使用者自己刪除（網頁不提供刪除）。
3. Pi（Pi 開機、Pi 網頁開著時；暫時不能用就延到下次錄影時驗收）：
   - 資料集頁讀到 Pi 上的 session，與 Pi 網頁的檔案頁一致；
   - 下載一個小的 session（例：幾十秒的測試錄影）→ 工作頁有進度 → 完成後出現在 incoming，`.partial_` 不在了；
   - 同一個 session 再下載一次：很快結束，沒有新的檔案；
   - 下載的 session 用 `gs3d run ingest --scene <場景> --source …` 或網頁的 ingest 匯入，ingest 的檔案檢查通過。

**實作說明**（2026-12-16，與上面計劃不同或補充的地方）
- HTTP 介面寫在 docs/api.md 第 7 節（第 6 節是 M8b 的工作）；`fetch` 種類寫在第 6 節。
- `GET /api/pi/sessions`：讀不到 Pi（沒設 `pi.host`、Pi 網頁沒開、逾時）時照樣回 200，`pi.ok: false`、`pi.error` 說明，
  `local` 照常列出（同 `gs3d pi list --json`；只有 CLI 的結束碼是 1）。
- Pi 連線設定多一個 `timeout_s`（預設 5 秒）；`host`、`user`、`data_root` 的格式由 schema 檢查（只接受主機名稱 / IP 的字元）。
- 佇列（`webui/jobs.py` 的 `_tick_lane`）：GPU 與下載各自依送出順序，一次一個。
  - 下載等待：佇列最前面的下載要寫的 `incoming/<場景>/<session>` 出現在排隊或執行中的 GPU 工作的參數（`--source`）中；
    它等待時，後面的下載也等（依送出順序）。
  - GPU 工作等待：執行中的下載要寫的資料夾出現在它的參數中。流程接續（`--resume`）的參數沒有 `--source`，不在此列。
  - `/api/jobs` 的 `busy` 是兩個佇列等待原因以「；」相連。
- 新建場景：
  - 名稱規則同 Pi（`[A-Za-z0-9][A-Za-z0-9_-]{0,63}`），所以不會以 `_` 開頭；YAML 會讀成其他型別的名稱（例：`001`）寫成加引號的字串；
  - 資料頁的「建立場景」依 session 的設定檔帶入範本（`room` → 教室，其他 → 物品）與設定檔；
    設定檔不在 rig.yaml 時仍列出並註明，驗證照 `gs3d config check`（沒有標定時 sfm 讓 COLMAP 自行估計內參）；
  - 說明留白時沿用範本的說明；替換後讀回比對，範本格式不符時停止並請改用文字編輯。
- 修改場景：不能存的場景（box_001、有工作或 run 執行中）仍可在網頁上改文字並「檢查」看差異，只是「存檔」不能按；
  下載工作（fetch）不算這個場景的工作（不影響設定）。
- 工作頁：下載的「停止」說明改成「已下載的部分留在 .partial_ 資料夾，再下載時接續」；場景連結到資料頁（場景可能還沒有設定檔）。
- `gs3d pi fetch --kind calib`：argparse 的參數錯誤（結束碼 1），標定不下載。
- 測試：`tests/unit/test_adapters_pi.py`（adapters/pi、pipeline/datasets、`gs3d pi`）、`tests/unit/test_webui_scenes.py`（新建、
  檢查、存檔、唯讀、路由）、`tests/unit/test_webui_jobs.py` 加下載的欄位檢查與兩個佇列。

**驗收結果**（2026-12-16，使用者執行）
- 第 1 項 `bash scripts/check.sh`（`workspace/m8c_check.log`）：第一次 ruff 2 項（測試的 `match=` 未跳脫）、mypy 1 項
  （scenes.py 型別收窄）、1 個測試（測試輔助函式的參數撞名）未過，只改寫法後全過：ruff、mypy（76 個檔案）、611 個單元測試。
- 第 2 項（網頁）通過（使用者：「網頁驗收做完了」）：
  - 新建 `m8c_test`（物品範本、裁切框 auto）：`gs3d config check --scene m8c_test` 為 OK（`workspace/m8c_config.log`），
    檔頭兩行由網頁寫入，範本的註解保留；
  - 修改說明後存檔：備份 `workspace/config_backups/scenes/m8c_test/20261216_103304.yaml`（`workspace/m8c_backup.log`），
    內容是修改前的檔案。
- 第 3 項（Pi）：待 Pi 能用時驗收。
- 驗收後使用者要求網頁可以刪除（第 5.17 節）；`m8c_test.yaml` 先保留，用來驗收刪除功能。

### 5.17 M8c 追加：網頁刪除場景檔（2026-12-16，使用者要求：「請你新增刪除功能」；**使用者同意：「同意，四項都照建議，開始寫刪除功能」**）

決定 1–4 都照建議：只刪場景檔；移到備份資料夾（`_deleted.yaml`）；已有 run 或流程紀錄的場景不能刪；輸入場景名稱確認。

**背景**
- M8 決定 5（第 5.13 節）與 M8c 範圍（第 5.16 節）原本是「網頁不刪除任何東西」，所以 M8c 驗收的 `m8c_test.yaml` 要使用者手動刪。
  這次由使用者要求改變，只改「場景檔」這一項；run、incoming 的 session、Pi 上的檔案照舊不刪（除非決定 1 選其他）。
- 每個 run 都存有當時的 `config_used.yaml`，所以刪掉場景檔不影響已有 run 的檢視；但之後不能再執行、接續或修改這個場景。

**做法**
- 場景的編輯頁（`#/scene-edit/<場景>`）最下面加「刪除這個場景檔」區塊：說明刪除後的影響 → 輸入場景名稱 →「刪除」。
- 後端（`webui/scenes.py` 的 `delete_scene`，與修改同一個模組，不開子程序；網頁伺服器內直接處理，同 M8c 的存檔）：
  - 不能刪的情況（回 400，網頁上直接顯示原因、按鈕不能按）：
    - box_001（M8c 決定 7）；`_` 開頭的範本；
    - 這個場景有排隊或執行中的網頁工作、執行中的 run 或流程（同修改的條件）；
    - 決定 3 選 (a) 時：這個場景已有任何 run 或流程紀錄；
    - 輸入的名稱和場景名稱不同。
  - 刪除：依決定 2，把檔案移到 `workspace/config_backups/scenes/<場景>/<YYYYMMDD_HHMMSS>_deleted.yaml`（與修改的備份同一個資料夾）。
- 刪除後回到場景列表；同名的場景之後可以再由「新建場景」建立（備份不影響）。
- HTTP：`POST /api/scene-delete/<場景>`，內容 `{"confirm": "<場景名稱>"}` → `{"scene", "backup"}`；防護同 M8b（JSON、`X-Gs3d: 1`、本機 Host）。
  `GET /api/scene-file/<場景>` 多回傳 `deletable`、`delete_reason`，讓網頁事先知道能不能刪。
- 不加 CLI 指令（終端機直接刪檔即可）。

**文件**：docs/webui.md 第 4、5 節（刪除與寫入範圍）、docs/api.md 第 7 節、docs/data_contracts.md 第 18 節（`_deleted` 備份）、
PLAN 第 5.13 節決定 5 註記此變更、CHANGELOG、README。先改文件再寫程式。

**測試**（`tests/unit/test_webui_scenes.py`）：刪除後檔案移到備份、場景清單不再列出、可以再新建同名場景；
box_001、範本、有工作 / run / 流程、名稱不符、不存在時拒絕且檔案不動；路由的 403 / 400 / 200。

**需要使用者決定**（建議值寫在前面）
1. 刪除的範圍：
   - (a) 只有場景檔（建議；run 與原始資料沿用「只增不刪」，佔空間的是它們，但它們是結果與證據）
   - (b) 場景檔 + 沒有採用（不是 latest）的 run
   - (c) 場景檔 + run + incoming 的 session（全部可刪；需要另寫更完整的計劃，包括磁碟空間、Pi 上是否還有原檔）
2. 刪除的方式：
   - (a) 移到 `workspace/config_backups/scenes/<場景>/…_deleted.yaml`（建議；刪錯了可以複製回 `configs/scenes/` 復原）
   - (b) 直接刪除檔案
3. 已有 run 的場景：
   - (a) 不能刪（建議；只能刪還沒執行過的場景，例如建錯名稱、測試用的 m8c_test；table_001 這類有結果的場景不會被誤刪）
   - (b) 可以刪，run 保留，場景頁顯示「沒有設定檔」
4. 確認方式：
   - (a) 輸入場景名稱才能按「刪除」（建議；避免誤按）
   - (b) 瀏覽器的確認視窗

**驗收**（使用者執行）
1. `bash scripts/check.sh` 全部通過。
2. 網頁：
   - `m8c_test` 的編輯頁 → 輸入名稱 → 刪除：場景列表不再有它，`workspace/config_backups/scenes/m8c_test/` 多一個 `_deleted.yaml`；
   - table_001 的編輯頁：顯示不能刪（已有 run，決定 3 (a)），按鈕不能按；box_001 顯示唯讀。

**實作說明**（2026-12-16）
- `webui/scenes.py`：`delete_blocked`（不能刪的原因）、`delete_scene`；修改與刪除的備份共用 `_backup_path`（同一秒加 `_2`…）。
  刪除是先寫備份、再刪原檔（`configs/` 與 `workspace/` 可能不在同一個檔案系統，不用 rename）。
- 檢查順序：先檢查能不能刪，再比對輸入的名稱；不能刪時編輯頁不顯示輸入框，只顯示原因。
- 「已有 run」包含所有步驟的 run（含匯入的）；「流程紀錄」是 `workspace/pipelines/<場景>/` 的流程 run。
- 刪除後網頁跳回場景列表；同名場景可再新建（新建只檢查 `configs/scenes/`，不看備份）。
- 測試：`tests/unit/test_webui_scenes.py` 加 `test_delete_scene`、`test_delete_blocked` 與路由。

**驗收結果**（2026-12-16，使用者執行：「檢查執行完畢，全部通過」）
- 第 1 項 `bash scripts/check.sh`（`workspace/m8c_delete_check.log`）：ruff、mypy（76 個檔案）、613 個單元測試全過。
- 第 2 項（網頁）：刪除 `m8c_test` 後 `configs/scenes/` 不再有它，備份 `workspace/config_backups/scenes/m8c_test/20261216_105614_deleted.yaml`
  （`workspace/m8c_delete.log`）；table_001 顯示不能刪、box_001 顯示唯讀，由使用者確認。

### 5.18 M8d 細節：部署到 GitHub Pages（2026-12-16；**使用者同意：「同意，六項都照建議，開始寫 M8d」**）

**範圍**
- 把 export 產生的靜態網站（`runs/14_export/<場景>/<run>/site/`）放到 GitHub Pages 的儲存庫資料夾，讓別人用網址看模型。
- 終端機 `gs3d deploy` 與網頁的「部署」頁都做；網頁照舊只組 `gs3d` 指令（M8 決定 3）。
- 部署到哪裡沿用 M7 決定 10 (a)：GitHub Pages；`gs3d deploy` 只複製檔案並列出 git 指令，**push 由使用者執行**。
- 不在 M8d：走動模式、導覽點（M7e）；export 本身不改；學校網站、zip 打包（M7 決定 10 (b)(c)，沒選）。

**現況（2026-12-16 查過）**
- export 通過門檻時產生 `site/`：`index.html`（預設場景改成這個場景）、`.nojekyll`、`assets/<場景>.json`、
  `assets/<場景>.splat`（硬連結）。table_001 最新的 export run `run_20261215_224916`（passed）的 .splat 為 44 MB。
- 檢視器以相對路徑讀 `assets/<場景>.json`、`.splat`，three.js 與 GaussianSplats3D 由 CDN 載入：整個 `site/` 放在任何子資料夾都能用。
- export 的 log 目前只提示「cp -r site … 再放到 GitHub Pages，不要放進課程 repo」，沒有部署指令。
- GitHub 的限制（2026-12-16 查官方文件）：
  - 單一檔案超過 100 MiB 時 push 會被擋，超過 50 MiB 有警告（.splat 上限 100 MB ≈ 95.4 MiB，不會被擋，但會有警告）；
  - 發布的網站不能超過 1 GB；來源儲存庫建議不超過 1 GB；頻寬每月 100 GB（軟性限制）；
  - 重新部署同一個場景時舊的 .splat 會留在 git 歷史裡：table_001 每部署一次儲存庫約多 44 MB。

**1. 新指令 `gs3d deploy --scene S [--run R] [--dry-run]`**（決定 1）
- 輸入：export run（省略 `--run` = 該場景 export 的 latest）；必須是 passed 且 `site/` 完整（同 export 的 site 檢查）。
- 目標：`configs/pipeline.yaml` 新增 `deploy:`：
  - `target_dir`：伺服器上 GitHub Pages 儲存庫的本機資料夾（使用者先 `git clone` 好；預設 null = 未設定）；
  - `base_url`：網站網址（例：`https://<帳號>.github.io/<儲存庫>/`，預設 null，只用來顯示網址）。
- 放的位置（決定 2）：`<target_dir>/<場景>/`，網址是 `<base_url><場景>/`；一個 Pages 儲存庫可以放多個場景。
- 部署前檢查（不通過就停止，結束碼 1；`--dry-run` 只做檢查並列出將複製的檔案）：
  - `target_dir` 已設定、存在；不能在本專案（課程 repo）或其他 git 儲存庫的裡面（避免把 100 MB 的模型 commit 進課程 repo）；
    `target_dir` 本身沒有 `.git` 時照樣複製，但提醒「不是 git 儲存庫，要自己上傳」；
  - `<target_dir>/<場景>/` 已存在但不是 gs3d 部署的（`gs3d_deploy.json` 沒有記錄）：停止，不覆蓋使用者自己的檔案；
  - 每個檔案 ≤ 100 MiB（超過停止）、> 50 MiB 提醒；
  - 部署後整個網站（`target_dir` 中 `.git` 以外）≤ 1 GB（超過停止）；`.git` 超過 1 GB 時提醒（儲存庫建議上限）；
  - 剩餘空間足夠。
- 複製：先複製到 `<target_dir>/.<場景>.tmp/`（實際複製，不用硬連結），完成後換掉舊的 `<場景>/`
  （舊的是之前部署的複本，在 git 歷史中仍有；原始的 export run 不動）。
- 首頁（決定 3）：`<target_dir>/index.html` 列出所有已部署的場景（名稱、說明、部署時間、連結）。
  只在沒有首頁、或首頁是 gs3d 產生的（檔內有標記）時才寫；使用者自己寫的首頁不動。
- 紀錄（決定 5）：
  - `<target_dir>/gs3d_deploy.json`：每個場景目前部署的是哪個 export run、時間、大小（首頁也讀它）；
  - export run 資料夾的 `deploys.jsonl`：每次部署附加一行（時間、目標、網址）。這是 run 完成後唯一會再寫入的檔案（同採用的標記）。
- 結束時印出（決定 4）：網址（有 `base_url` 時），與要由使用者執行的指令：
  `cd <target_dir> && git add -A <場景> index.html gs3d_deploy.json && git commit -m "部署 <場景>（<run>）" && git push`。
- 程式：`pipeline/deploy.py`（第 5 層；用 `steps/export.py` 的 site 檢查），`cli.py` 加 `deploy` 子指令。

**2. 網頁：部署頁 `#/deploy`**（頁首加「部署」）
- 上方：部署設定（`target_dir`、`base_url`；未設定時顯示設定方法）、目標目前的大小與 `.git` 大小。
- 每個場景：可部署的 export run（passed 且有 `site/`；標出 latest、大小）、目前部署的 run 與時間、網址連結。
- 「部署」→ 先以 `--dry-run` 試跑（顯示檢查結果與將複製的檔案）→「確認部署」→ 執行 → 顯示結果、網址與 git 指令（可複製）。
- 場景頁加「部署」連結（有 passed 的 export run 時）。
- 部署不排隊（決定 6）：同「採用」，網頁伺服器直接執行並等它結束（複製約 100 MB，數秒內完成）；工作紀錄照常寫在 `workspace/jobs/`。
- HTTP：`GET /api/deploy`（設定、各場景可部署的 run、目前部署狀態）；`POST /api/jobs` 新種類
  `{"kind": "deploy", "scene", "run", "dry_run"}`；防護同 M8b。

**3. 文件**：docs/pipeline.md 或新的 docs/deploy.md（部署的做法與檢查）、docs/webui.md、docs/api.md、docs/data_contracts.md
（`gs3d_deploy.json`、`deploys.jsonl`）、README（第一次設定 GitHub Pages：建立儲存庫、clone 到伺服器、Settings → Pages
選分支、伺服器的 GitHub ssh 金鑰）、CHANGELOG。先改文件再寫程式。

**4. 測試**（單元測試，不連 GitHub、不執行 git）
- 合成的 export run（`site/` 四個檔）與暫存的目標資料夾：第一次部署、重新部署（換掉舊的）、`--dry-run` 不寫檔；
- 拒絕：未設定、目標不存在、在其他 git 儲存庫裡面、`<場景>/` 不是 gs3d 部署的、run 不是 passed 或沒有 `site/`、
  檔案或總大小超過上限（測試時把上限改小）；
- 首頁：沒有首頁時產生、gs3d 產生的會更新、使用者自己的首頁不動；`gs3d_deploy.json`、`deploys.jsonl` 的內容；
- CLI 結束碼；網頁的 `GET /api/deploy`、deploy 工作（試跑、執行、不排隊）、POST 防護。

**需要使用者決定**（建議值寫在前面）
1. `gs3d deploy` 什麼時候做：
   - (a) 現在做（從 M7e 提前；不需要教室資料，用 table_001 驗收；M7e 只剩走動模式與導覽點）（建議）
   - (b) 等 M7e 一起做
2. 目標資料夾的結構：
   - (a) 每個場景一個子資料夾 `<target_dir>/<場景>/`，一個 Pages 儲存庫放多個場景（建議；教室、物品可以放在同一個網站）
   - (b) 一個儲存庫只放一個場景（放在根目錄）
3. 首頁：
   - (a) 自動產生簡單的場景清單（只在沒有首頁或首頁是 gs3d 產生的時候寫）（建議）
   - (b) 不產生，使用者自己寫首頁
4. git 操作：
   - (a) 只複製檔案，列出 git add / commit / push 指令由使用者執行（建議；同 M7 決定 10，伺服器不用有 GitHub 的寫入權限）
   - (b) `gs3d deploy` 也執行 git add / commit，push 由使用者執行
   - (c) 全部自動（伺服器要設好 GitHub 的 ssh 金鑰，網頁按一下就上線）
5. 部署紀錄：
   - (a) 目標的 `gs3d_deploy.json`（目前狀態）+ export run 的 `deploys.jsonl`（歷史）（建議；同 M7 計劃「部署紀錄寫在 run 資料夾」）
   - (b) 只寫在 `workspace/deploys/`
6. 網頁上的部署：
   - (a) 不排隊，直接執行（同採用；幾秒內完成）（建議）
   - (b) 排進 GPU 佇列（訓練期間不能部署）

**驗收**（使用者執行；不含手動停止）
0. （只做一次）準備目標：在 GitHub 建一個公開的儲存庫並開啟 Pages，clone 到伺服器（例：`~/gs3d-pages`），
   填入 `deploy.target_dir`、`deploy.base_url`。不想先上 GitHub 時，可以先用一個空資料夾驗收第 1、2 項。
1. `bash scripts/check.sh` 全部通過。
2. 網頁部署頁：table_001 列出 `run_20261215_224916`（latest）→ 試跑顯示檢查與檔案 → 確認部署：
   `<target_dir>/table_001/` 有 index.html、.nojekyll、assets 的兩個檔；首頁列出 table_001；
   `gs3d_deploy.json` 與 export run 的 `deploys.jsonl` 有紀錄；再部署一次照常換掉、不重複。
3. （有 GitHub 儲存庫時）照網頁顯示的 git 指令 push，用電腦與手機開 `<base_url>table_001/`，模型正常顯示。

**實作備註（2026-12-16，實作時補充的細節；計劃的範圍與決定不變）**
- 拒絕從原資料夾匯入的 export run（box_001）：它們是指向原資料夾的符號連結，寫 `deploys.jsonl` 會寫進原資料夾（不可修改）。
- 目標資料夾也不能包含本專案或工作區；重新部署時舊的 `<場景>/` 先改名成 `.<場景>.old/`，新的換上後才刪。
- 同一時間只能一個部署：`workspace/deploy.lock`（flock，終端機與網頁共用）；`--dry-run` 不取鎖、不寫任何檔案。
- git 指令多加 `.nojekyll`（目標根目錄沒有時 gs3d 會建立）；首頁不是 gs3d 產生的時候不列 `index.html`；
  目標不是 git 儲存庫時不印 git 指令，改成提醒自己上傳。
- 部署頁的連結放在場景頁（有網頁模型時）；部署頁不自動更新（同執行頁）。
- export 的 log 提示改成 `gs3d deploy --scene <場景>`（只改提示文字，計算、檢查、stats 不變）。
- 程式：`pipeline/deploy.py`（新）、`config/schema.py`（DeployConfig）、`cli.py`（deploy）、`webui/jobs.py`（kind = deploy，不排隊）、
  `webui/app.py`（`GET /api/deploy`）、網頁（部署頁）；測試 `tests/unit/test_pipeline_deploy.py`。

**驗收結果**
- 第 1 項（2026-12-16，`workspace/m8d_check.log`）：第一次 ruff 2 項（PTH118 `os.path.join`、PTH121 `os.path.samefile`）
  未過，改成 pathlib 寫法（行為不變）後全過：ruff、mypy（77 個檔案）、627 個單元測試。
- 第 0、2、3 項（2026-12-16，使用者授權 Claude 執行一次：「現在提供你權限，用於執行你前面所提供的這些指令（僅限此次）」）：
  - 第 0 項：目標用空資料夾 `~/gs3d-pages-test`（不是 git 儲存庫），`deploy.target_dir` 填入；`base_url` 保持 null；
  - 第 2 項（`workspace/m8d_dry.log`）：`gs3d deploy --scene table_001 --dry-run` 結束碼 0，六項 [OK]、
    列出 4 個檔案（.splat 44.1 MB）、提醒「不是 git 儲存庫」；目標資料夾維持空的；
  - 第 3 項（`workspace/m8d_deploy.log`、`workspace/m8d_result.log`）：以網頁工作執行的同一個指令
    `gs3d deploy --scene table_001 --run run_20261215_224916` 部署兩次，結束碼都是 0；第二次顯示「換掉目前部署的 …」。
    `table_001/` 有 index.html（預設場景 table_001）、.nojekyll、assets 的兩個檔；.splat 內容與 export 相同，
    是獨立的複本（硬連結數 1，inode 不同）；首頁只列一次 table_001；`gs3d_deploy.json` 一個場景；
    export run 的 `deploys.jsonl` 兩行；沒有留下 `.table_001.tmp/`、`.table_001.old/`。
  - 網頁部署頁（畫面、試跑、確認部署）：使用者確認（2026-12-16：「網頁驗收做完了」）。
  - （選做）push 到 GitHub、以電腦與手機開網址：待使用者建立 GitHub Pages 儲存庫時進行。
- **M8d 驗收通過（2026-12-16）**。`configs/pipeline.yaml` 的 `deploy.target_dir` 暫時是驗收用的 `~/gs3d-pages-test`，
  建立 GitHub Pages 儲存庫的 clone 後改成它的路徑。

### 5.19 M7b 細節：教室的對齊、裁切、清理（2026-12-16；**使用者同意：「同意，六項都照建議，開始寫 M7b」**）

**範圍**（第 5.12 節 M7b；M7 決定 3 已選 (a)：稀疏點 0.5–99.5 百分位外擴 0.10 m）
- `type: room` 的場景，`crop: auto` 改用教室的做法；物品場景（`object`、`outdoor`）的框、stats、檢查圖都不變。
- align、cleanup 的做法與門檻不變；只讓檢查圖在教室的尺度下看得到整個框。
- 不在 M7b：訓練設定組 `room`（M7c）、evaluate 的房間量測與平面圖（M7d）、網頁走動（M7e）。
  M7d 之前，教室跑到 evaluate 時，物體量測沒有意義（只會有警告，流程照常往下）。

**現況（2026-12-16 查過程式）**
- `core/crop.py` 的 `auto_crop` 只有物品的做法：
  - x、z = 相機位置範圍內縮 5 cm。教室的牆與桌椅在相機範圍**外面**，會被切掉；
  - 需要板面附近（|y| ≤ 1 cm）≥ 200 個稀疏點。教室的板子在地板上，地板常沒有紋理，可能不夠；
  - 高度只看 ≤ 1.0 m 的點。教室天花板約 3 m，會被切掉。
- 用到框的地方：align、train、train_sweep、cleanup、dense。
  - 這幾處都經 `steps/_runs.py` 的 `crop_of` 從同一個 align run 算框，同一個 run 一定得到同一個框；
  - `crop_of` 目前不知道場景類型。
- align 的檢查不用改：
  - 「相機在桌面上方」在教室是「相機在地板上方」，教室相機約 1–1.7 m，照樣成立；
  - 「三角化角點數」「方格邊長」「角點對齊殘差」「相機間距尺度」都與場景大小無關。
- cleanup 的參數在教室的情況：
  - `max_scale_m` 0.5 m、SOR（鄰居距離相對於全體）在教室照樣適用；
  - `knn_radius_m` 只影響速度；
  - 「裁切框邊界」只看框內側 1 cm，教室框外擴 10 cm，牆不會貼在框上。
- 檢查圖：
  - `align_check.jpg` 的範圍只算相機與板子（外擴 15%）。教室的框比相機範圍大 1.5–2 m，框和牆的點會被畫在圖外；
  - 比例尺固定 10 cm，在 10 m 的教室只有幾個像素；
  - `gaussians_check.jpg`（train、cleanup）的範圍已包含框，不用改。

**做法**
1. 教室的自動裁切框：`core/crop.py` 新增 `auto_crop_room`（純函式，沒有隨機）。
   - x、z：align 後**全部**稀疏點的 `room_xz_percentile`（0.5、99.5）百分位，各邊外擴 `room_margin_m`（0.10 m）。
     不用相機範圍，也不需要地板上有足夠的點。
   - y 上限：x、z 在框內的點，y 的 `room_y_percentile`（99.5）百分位 + `room_margin_m`。
     天花板、燈都在範圍內，沒有 `max_height_m` 的限制。
   - y 下限：固定 `room_y_min_m`（決定 1）。
   - 稀疏點少於 `room_min_points`（1,000）時報錯，請改手填方框（決定 4）。同物品做法：align 只警告，用到框的步驟停止。
   - 計算紀錄（stats 的 `crop_auto`）加 `method: room`、用到的百分位、框外點數、相機範圍、框比相機範圍各邊多出幾公尺。
     物品場景的紀錄不加鍵、不變。
2. 依場景類型分開：`steps/_runs.py` 的 `crop_of`、`auto_crop_of_points` 加 `scene_type` 參數。
   - `room` 用新做法，`object`、`outdoor` 照舊；
   - align、train、train_sweep、cleanup、dense 五個呼叫處傳入場景的 `type`。
3. 參數：`params.yaml` 的 `crop_auto:` 加 `room_xz_percentile`、`room_y_percentile`、`room_margin_m`、`room_y_min_m`、
   `room_min_points`，schema 檢查百分位範圍。物品的鍵不變。可以在場景檔的 `params_override.crop_auto` 覆寫。
4. 檢查圖（決定 2）：
   - `align_check.jpg` 的範圍改成「相機、板子、裁切框」一起算；
   - 比例尺依圖的大小：範圍 > 3 m 時改成 1 m。
   - 物品場景的框在相機範圍內，範圍不變；比例尺仍是 10 cm，圖與原本相同。
5. 文件與範本：
   - `_template_room.yaml`、README「教室場景」：拿掉「M7b 完成前 crop: auto 會把教室切掉、先跑到 align」；
   - `docs/steps/align.md`、`docs/steps/cleanup.md`：教室的框怎麼算、要在檢查圖上確認什麼；
   - `docs/data_contracts.md`：`crop_auto` 的教室鍵。
   - 先改文件再寫程式。

**需要使用者決定**（建議值寫在前面）
1. 框的底面：
   - (a) 固定在板面下 0.05 m（`room_y_min_m: -0.05`；地板在板面下約 2.4 mm，所以約是地板下 4.8 cm）。
     地板反光造成的「地板下方的點」不影響（建議；最單純）
   - (b) 由板厚算地板高度，再往下 0.05 m（要把 board.yaml 傳進算框的函式，多改幾處）
2. 檢查圖：
   - (a) `align_check.jpg` 的範圍加上裁切框，比例尺依大小改 10 cm / 1 m（建議；物品場景的圖不變）
   - (b) 不改（教室的框與牆會畫在圖外，要看 train 的 `gaussians_check.jpg` 才看得到整個框）
3. 窗外的點（窗戶外面的大樓、樹也會有稀疏點）：
   - (a) 只靠百分位；框畫在檢查圖上給你確認，撐大時改手填方框（建議，同 M7 決定 3）。
     log 會列出框比相機範圍多出幾公尺，方便判斷
   - (b) 再加上限：框的各邊最多到相機範圍外 `room_max_reach_m`（例：6 m），超過就截斷並警告
4. 稀疏點太少：
   - (a) 少於 1,000 個時報錯，請改手填方框（建議；同物品場景「桌面點不足」的做法）
   - (b) 不檢查，有多少點就用多少點算
5. 驗收：
   - (a) 現在用合成的教室驗收，box_001、table_001 的結果要完全不變。
     room_001 拍好後，再補「實際教室的框有包住整間教室」這一項（建議；你目前不能拍攝）
   - (b) 等 room_001 拍好再一起驗收
6. cleanup：
   - (a) 做法與參數都不變，room_001 的結果出來後再看要不要另訂（建議，同第 5.12 節 M7b 第 3 項）
   - (b) 現在就在 `_template_room.yaml` 為教室另訂清理參數

**測試**（單元測試；合成的房間）
- 合成房間：
  - 8 × 6 × 3 m 的四面牆、地板、天花板、幾張桌子的稀疏點，相機繞中間一圈；
  - 加 0.3% 的窗外點，在牆外 5–15 m。
- 檢查框：
  - 包住四面牆與天花板（外擴 0.10 m）、底面 −0.05 m；
  - 窗外的點不會撐大框；
  - 點不足時報錯。
- 依場景類型分開：`room` 用新做法；`object` 的框與計算紀錄與現在完全相同（既有的 crop 測試不改）。
- align 對合成的教室跑一次：框寫進 stats，`align_check.jpg` 的範圍包含框。
- schema：教室參數的範圍檢查。

**驗收**（使用者執行；不含手動停止）
1. `bash scripts/check.sh` 全部通過。
2. `pytest -m parity`、`pytest -m gpu` 全部通過（box_001 不變）。
3. table_001（物品、`crop: auto`）：
   - `gs3d run align --scene table_001 --no-latest`：log 的裁切框與目前 latest align run 的 stats 相同；
   - 對照新舊的 `align_check.jpg`：範圍、框、比例尺（10 cm）都相同。
4. （room_001 拍好後補做）用 `gs3d pipeline run --scene room_001 --to align` 檢查 `align_check.jpg`：
   框包住整間教室，log 中框比相機範圍多出的距離合理。

**時間估計**：程式與文件約半天；驗收第 3 項的 align 約 10–20 分鐘（table_001 約 1,554 張，含 undistort）。

**實作說明**（2026-12-16）
- `core/crop.py`：`auto_crop_room`；`steps/_runs.py`：`auto_crop_of_points`、`crop_of` 的 `scene_type`，
  `describe_crop` 的教室那一行（百分位、框外點數、比相機範圍多出的距離）。
- 五個呼叫處（align、train、train_sweep、cleanup、dense）傳入 `scene.type`；物品場景走原本的 `auto_crop`，程式路徑不變。
- `core/plots.py` 的 `draw_align_check`：框超出「相機 + 板子」外擴 15% 的範圍時，範圍擴大到包含框再外擴 5%；
  圖的寬度 > 3 m 時比例尺改 1 m。物品的框在範圍內，圖與原本逐像素相同。
- 驗收第 3 項的對照（2026-12-16 查 workspace 時發現）：
  - table_001 的 latest align（run_20261215_141226）是 M6e 之前跑的，stats 裡的框是舊做法（桌面點）。
  - 所以框改成和 latest cleanup run_20261216_061036 對照。那個框是 M6e 程式從同一個 align run 算出來的，
    log 是「x −0.728～+0.787、y −0.030～+0.441、z −0.695～+0.722 m」。
  - 新舊 `align_check.jpg` 的範圍與比例尺（10 cm）應該相同。
  - 框會不同，因為舊圖畫的是舊做法的框，這不是 M7b 造成的。
- 測試（與上面的測試計劃的差別）：
  - 「align 對合成的教室跑一次」改成兩個較小的測試：align 用的框來自同一個 `crop_of`
    （cleanup 的端對端測試 `test_cleanup_crop_auto_room` 驗框與 stats），`align_check.jpg` 的範圍直接測
    `draw_align_check`（教室的框整個在兩個面板內；物品的框與沒有框只差框線本身）。
    合成資料的 align 端對端要做 ChArUco 偵測的影像，成本高，又不測新的程式路徑。
  - `test_core_crop.py`：合成的 8 × 6 × 3 m 教室（窗外 0.3% 的點、地板下方的反光點）、沒有相機、錯誤訊息。
  - `test_steps_back.py`：cleanup 端對端（`--set scene.type=room`）、`auto_crop_of_points` 依類型分開、
    同一組教室的點用物品的做法會報「桌面附近」點不足。
  - `test_config.py`：`room_xz_percentile` 上下限顛倒、`room_y_min_m` ≥ 0 報錯。

### 5.20 M7c 細節：教室的訓練設定組（2026-12-16；**使用者同意：「同意，三項都照建議，開始寫 M7c」**）

**背景**：Pi 還不能用（使用者 2026-12-16：「Pi依舊還不能用，只能先繼續開發伺服器端的程式」），所以先寫不用教室資料的部分。
原本寫 M7b 驗收通過後才開始寫程式；使用者同意時指示直接開始（「開始寫 M7c」），M7b、M7c 一起驗收。

**範圍**（第 5.12 節 M7c）
- 新增訓練設定組 `room`，讓教室場景**不用每次加 `--set`** 就會用它。
- sfm 不改（配對已支援 room，M6b；mapper 維持 incremental，第 5.12 節決定 5）。
- 門檻不變：沿用錄影場景的 25 dB / 0.85 / 0.25，流程中只警告（M6e）。
- 不在 M7c：房間量測、平面圖（M7d）；網頁走動（M7e）。

**現況（2026-12-16 查過程式與 gsplat 原始碼）**
- 訓練設定組只有一個全域設定：`pipeline.yaml` 的 `trainer.preset`（目前 `bilagrid_aa`）。場景檔不能選設定組，
  `params_override` 只能改 params。要換設定組只能每次加 `--set pipeline.trainer.preset=…`，網頁與流程都要記得加，容易漏。
- train_sweep 用子行程跑每一組，靠 `--set pipeline.trainer.preset=<名稱>` 換組（`train_sweep.py`）：
  新的做法不能蓋過這個 `--set`，否則比較會全部跑成同一組。
- gsplat v1.5.3 的 `simple_trainer.py mcmc` 子指令會自動帶入 MCMC 的預設值：
  `init_opa 0.5`、`init_scale 0.1`、`opacity_reg 0.01`、`scale_reg 0.01`（`~/gsplat/examples/simple_trainer.py` 第 1213–1219 行）。
  - `--steps-scaler` 對 MCMC 也會縮放 `refine_start_iter`、`refine_stop_iter`、`refine_every`（同檔第 203–206 行），
    所以錄影場景的步數放大照常可用。
  - `room` 要用的參數名稱（`--strategy.cap-max`、`--use-bilateral-grid`、`--antialiased`）都已在現有的設定組中，
    train 執行前也會用 `<策略> --help` 比對。
- **風險（原資料夾 HQ_PLAN.md，box_001 的訓練設定比較）**：
  - `mcmc` 整張 PSNR +0.82 dB，但在雜訊範圍內；同設定重跑就差 1.00 dB。
  - 裁切後的不透明覆蓋率只有 20.8%：MCMC 的不透明度正則化讓桌面變成半透明。
  - `mcmc_bilagrid` 也只有 18.6%，`bilagrid` 則是 48.1%：雙邊網格補不回 MCMC 的透明表面。
  - HQ_PLAN 當時的結論：「教室 / 古蹟沒有裁切、背景就是內容，屆時 mcmc 要用整張指標加重跑雜訊重新評估」。
  - 教室的牆、地板如果也變半透明，走動時會看穿牆。第 5.12 節決定 6 (a) 選 MCMC，是為了把高斯數控制在
    300 萬（網頁 ≤ 100 MB），但上面這個風險當時沒有寫進計劃。
- table_001 目前的訓練（`bilagrid_aa`，run_20261215_141252）：PSNR 19.82 dB、3,188,393 顆、6.1 小時。
  train_sweep 可以用 `--reuse` 沿用它，不用重訓。

**做法**
1. 場景檔新增選填鍵 `train_preset`（決定 1）：
   - 預設 null = 用 `pipeline.yaml` 的 `trainer.preset`。
   - 優先順序：`--set pipeline.trainer.preset=…`（train_sweep 與手動指定）> 場景檔的 `train_preset`
     （含 `--set scene.train_preset=…`）> `pipeline.yaml`。
   - 在 `config/loader.py` 合併時處理，下游（train、train_sweep、網頁、config_used.yaml）都看到同一個生效的設定組。
     所以 train.py 不用改選組的程式。
   - schema 檢查名稱必須在 `trainer.presets` 中，錯誤訊息指出是場景檔的哪個鍵。
   - 只有場景檔有寫 `train_preset` 時，train 的 stats 才加 `preset_source`（同 M6c「使用時才加鍵」，
     box_001 的 parity 比對鍵名不受影響）。
2. `pipeline.yaml` 新增設定組 `room`（決定 2），內容照第 5.12 節決定 6 (a)：
   `strategy: mcmc`、`args: ["--strategy.cap-max", "3000000", "--use-bilateral-grid", "--antialiased"]`。
   - 300 萬顆 × 32 bytes ≈ 96 MB，export 不用裁減。
   - 抗鋸齒：cleanup、export、網頁依 train 的 `rasterize_mode` 渲染（既有機制）。
3. `_template_room.yaml` 加 `train_preset: room`，更新註解；物品範本不加（維持 `bilagrid_aa`）。
4. 文件：`docs/steps/train.md`（設定組怎麼選、優先順序）、`docs/steps/train_sweep.md`（比較時會蓋過場景的設定組）、
   `docs/data_contracts.md`（`preset_source`）、README「教室場景」。先改文件再寫程式。
5. 在 table_001 先比較一次（決定 3，GPU 現在空著）：
   `gs3d run train_sweep --scene table_001 --presets bilagrid_aa,room --reuse bilagrid_aa=run_20261215_141252`。
   - 只多訓練 `room` 一組（約 6–7 小時）。
   - 看整張 PSNR、物體區域 PSNR、不透明覆蓋率、高斯數、訓練時間，確認 `room` 會不會也讓桌面、牆變半透明。
   - **結果只記錄為觀察**，不依 table_001 改程式或參數（使用者規則：測試資料不調參）；
     教室最後用哪一組，等 room_001 的結果再決定。如果 `room` 明顯變透明，會回報數據，由使用者決定要不要改決定 6。

**需要使用者決定**（建議值寫在前面）
1. 場景怎麼選設定組：
   - (a) 場景檔的 `train_preset` 鍵，優先順序如上（建議；只多一個鍵，網頁與流程不用記得加 `--set`）
   - (b) 場景檔新增通用的 `pipeline_override`（同 `params_override`，可以覆寫 pipeline.yaml 的任何設定；
     彈性大，但場景檔也能改到工具路徑、指令等不該每個場景不同的東西）
   - (c) 不改程式，教室每次都加 `--set pipeline.trainer.preset=room`（網頁的流程頁要另外加欄位）
2. `room` 的內容：
   - (a) 照第 5.12 節決定 6 (a)：MCMC 上限 300 萬 + 雙邊網格 + 抗鋸齒；透明的風險由決定 3 的比較確認
     （建議；先照已同意的決定做，有數據再改）
   - (b) 改成 `bilagrid_aa` 的內容（同物品），超過 100 MB 時由 export 依重要度裁減（第 5.12 節決定 6 (b)）
3. 在 table_001 先比較：
   - (a) 做，用上面的 train_sweep 指令；只訓練 `room` 一組，約 6–7 小時；結果只當觀察（建議；Pi 不能用時 GPU 空著，
     先知道 MCMC 在大場景會不會變透明，room_001 拍好時就少一個未知數）
   - (b) 不做，驗收只用試跑（dry-run）確認指令，等 room_001 再比較

**測試**（單元測試）
- loader：
  - 場景檔的 `train_preset` 生效；
  - `--set pipeline.trainer.preset` 蓋過場景檔；
  - `--set scene.train_preset` 生效；
  - 名稱不在 presets 中時報錯，訊息指出場景檔。
- 兩個範本都通過（既有的 `test_template_valid_after_rename`）；教室範本生效的設定組是 `room`。
- train 試跑（假的 gsplat）：教室範本的指令是 `mcmc` 子指令，帶 `--strategy.cap-max 3000000 --use-bilateral-grid --antialiased`；
  stats 有 `preset_source: scene`；沒有寫 `train_preset` 時 stats 不加鍵。
- train_sweep：場景檔有 `train_preset` 時，各組照樣用各自的設定組（子行程的 `--set` 優先）。

**驗收**（使用者執行；不含手動停止）
1. `bash scripts/check.sh` 全部通過。
2. `pytest -m parity`、`pytest -m gpu` 全部通過（box_001 不變）。
3. `gs3d run train --scene table_001 --set scene.train_preset=room --dry-run`：
   指令是 `mcmc` 子指令並帶上面三個參數，log 寫出設定組 `room`（來源：場景檔）。
4. （決定 3 選 (a) 時）上面的 train_sweep 指令跑完，看比較表與對照圖。這一項只記錄結果，不是通過條件。

**時間估計**：程式與文件約半天；驗收第 4 項約 6–7 小時（GPU，可以用 tmux 放著跑）。

**實作說明**（2026-12-16）
- `config/loader.py`：
  - `_apply_scene_train_preset` 在套用 `--set` 之後、schema 驗證之前處理，所以 `--set scene.train_preset` 也算數；
  - `--set` 有指定 `pipeline.trainer.preset`（或整個 `pipeline.trainer`、`pipeline` 區段）時不處理，與 `--set` 的順序無關；
  - 名稱檢查放在 loader 而不是 schema：schema 的錯誤會指向 `pipeline.trainer.preset`（pipeline.yaml），
    使用者會找錯檔案。
- `config/schema.py`：`SceneConfig.train_preset: str | None = None`。
- `steps/train.py`：`preset_source` 依「生效的設定組是否等於場景檔的」判斷：相同是 `scene`，不同是 `--set`。
  `--set` 指定的設定組剛好和場景檔相同時記成 `scene`，結果一樣，所以不另外區分。
- `pipeline.yaml` 新增 `room`；`_template_room.yaml` 加 `train_preset: room`。`box_001.yaml`、`table_001.yaml` 不改。
- 測試：
  - `test_config.py`：兩個範本的設定組、`test_scene_train_preset`（優先順序、場景檔、null、名稱錯誤）；
  - `test_steps_back.py`：`test_train_room_preset_dry_run`（mcmc 子指令與參數、`preset_source`），
    原本的試跑測試加「沒有 train_preset 時不加鍵」；
  - `test_sweeps.py`：`test_train_sweep_overrides_scene_train_preset`。
- 驗收第 4 項的指令加 `--set params.sweep.ref_preset=bilagrid_aa`：
  `params.sweep.ref_preset` 預設是 `baseline`，不在這次的兩組中，會出現「基準組沒有完成，改用第一組」的警告。

### 5.21 M7d 細節：房間量測與平面圖（evaluate 的教室模式）（2026-12-16；**使用者同意：「同意，六項都照建議，開始寫 M7d」**）

**背景**：使用者 2026-12-16：「現在正在執行中，請先撰寫 M7d 計劃」（table_001 的 room 比較執行中）。
M7 決定 7 (a)（房間尺寸只列出，不當門檻）、決定 8 (a)（由清理後的高斯做 5 cm 體素格）已同意。

**範圍**（第 5.12 節 M7d）
- `type: room` 時，evaluate 不量物體，改量房間（長、寬、高），並輸出平面圖與可走範圍。
- 物品場景（`object`、`outdoor`）的 evaluate 完全不變（box_001 的 parity、table_001 的結果相同）。
- 不在 M7d：
  - 網頁走動、把 `walkable.json` 與房間尺寸放進網站（M7e；export 不改）；
  - dense 的教室量測（dense 照舊量「物體」，教室時只會有警告）。

**現況（2026-12-16 查過程式）**
- evaluate 只有物品的做法（`steps/evaluate.py`、`core/measure.py`）：
  - 高於桌面 1 cm 的不透明高斯 → 5 mm 俯視格點 → 最大的連通區域 = 物體。
  - 「找到物體」是品質門檻：教室會被當成一個超大的物體，或者不通過。
- 追溯各步、目標達成表、metrics.json、summary.md 與場景類型無關，可以沿用。
- 地板高度：`table_y_of`（M6a）= −板厚；教室的板子平放在地板上，所以就是地板（不用新的鍵）。
- 相機位置：`steps/_runs.py` 的 `camera_centers`（M6e）可以從 align run 取得，用來找「人走過的地方」。
- export 讀 evaluate 的 `metrics.json` 的 `object`：教室時是 null，網頁就不顯示物體尺寸，不會出錯。
- evaluate 目前不用 GPU。

**做法**
1. 新模組 `core/room.py`（純函式，沒有隨機；抽樣用固定種子），evaluate 在 `type: room` 時改走房間的流程：
   - 輸入：cleanup 的 `cleaned.ply`，只用不透明度 ≥ `object_min_alpha`（0.5）的高斯。
   - **牆的方向**（決定 1）：在牆的高度（地板以上 0.3–2.0 m）的高斯中抽樣 20 萬顆，
     旋轉角 −45°～+45°、每 0.5° 算一次 x、z 百分位範圍的面積，取面積最小的角度 = 牆的方向。
     長、寬在這個方向上量；平面圖與可走範圍仍用 align 的座標軸（網頁直接用）。
   - **長、寬、高**（決定 2）：轉正後 x、z 的 `room_dim_percentile`（1、99）百分位範圍 = 長、寬；
     y 的 99 百分位 − 地板 = 高。長邊叫「長」。
   - **與實測比較**：場景檔新增 `measured.room_dims_m: [長, 寬, 高]`（公尺，可為 null）；
     長寬依大小配對、高另外比。只列出誤差，不當門檻（M7 決定 7 (a)）。
2. **平面圖與可走範圍**（決定 3）：
   - 裁切框範圍內、5 cm 的俯視格點（align 座標的 x、z）。
   - 每格計算地板以上 `obstacle_y_m`（0.1–1.8 m）之間的不透明高斯數；≥ `obstacle_min_count`（5）= 障礙。
     用 GPU（torch 的 bincount）計數；沒有 GPU 時用 NumPy，記錄在 stats 的 `gpu_used`（同 cleanup 的做法）。
   - 可走範圍 = 不是障礙、離障礙 ≥ `walk_clearance_m`（0.25 m，人的半徑）的格子，
     而且要和相機位置（人走過的地方）連通；其他和相機路線不連通的空地（例：櫃子後面）不算。
   - 輸出：
     - `floorplan.png`：俯視平面圖，畫出障礙、可走範圍、相機路線、板子、量到的房間方框（含牆的方向）、
       1 m 比例尺、長寬高文字（英文與數字；OpenCV 不能畫中文，同 measure_check.jpg）；
     - `walkable.json`（決定 5）：`{schema_version, cell_m, origin_xz, nx, nz, floor_y, rows}`，
       `rows` 每列一個 `0` / `1` 字串（10 × 8 m 的教室約 200 × 160 = 3.2 萬字元）；M7e 的網頁碰撞用；
     - `room_check.jpg`：側視圖（x–y、z–y 兩個方向），畫出地板、天花板、牆的位置，檢查百分位有沒有被窗外的點拉偏。
3. **檢查**（決定 4；教室模式取代「找到物體」「物體尺寸」）：

   | 檢查 | 門檻 | 只警告 |
   |---|---|---|
   | 找到房間 | 不透明高斯 ≥ 10,000 顆，長、寬 ≥ 1.0 m，高 ≥ 1.5 m | |
   | 房間尺寸 | 有實測值時列出誤差；沒有實測值時提醒填入 | 是（M7 決定 7 (a)） |
   | 相機位置在空地上 | ≥ 90% 的相機位置所在的格子不是障礙（人走過的地方不該有東西；不通過代表障礙門檻太低或有漂浮物） | 是 |

   「上游各步通過門檻」照舊。
4. **metrics.json、summary.md、stats.json**：
   - 教室模式時 `object` 為 null，另加 `room`：
     `length_m, width_m, height_m, yaw_deg, floor_y_m, ceiling_y_m, percentile, measured_m, err_pct, n_gaussians,
     walkable{cell_m, n_cells, area_m2, n_obstacle, camera_free_ratio}`。
   - 目標達成表的「物體尺寸誤差」換成「房間尺寸誤差（只列出）」。
   - summary.md 的物體一節換成房間一節。
   - 不寫 `components.csv`、`measure_check.jpg`（物品才有）。
   - 物品場景：鍵與檔案都和原本相同。
5. 參數：`params.yaml` 的 `evaluate:` 加
   `room_dim_percentile: [1, 99]`、`room_wall_y_m: [0.3, 2.0]`、`room_yaw_step_deg: 0.5`、`room_sample: 200000`、
   `floor_cell_m: 0.05`、`obstacle_y_m: [0.1, 1.8]`、`obstacle_min_count: 5`、`walk_clearance_m: 0.25`。
   數值是依教室尺度估計的初始值，room_001 的結果出來後，要改需經使用者同意。
6. 文件：
   - `docs/steps/evaluate.md`：教室模式一節（做法、輸出、檢查）；
   - `docs/data_contracts.md`：`walkable.json`、`metrics.json` 的 `room`；
   - `_template_room.yaml`：`measured.room_dims_m`；
   - README「教室場景」。
   - 先改文件再寫程式。

**需要使用者決定**（建議值寫在前面）
1. 牆的方向：
   - (a) 由資料估計（旋轉找面積最小的方框），板子沒有擺正也量得準；log 列出角度（建議）
   - (b) 假設板子與牆平行（拍攝要點有寫），不估計
2. 牆、天花板的位置：
   - (a) 不透明高斯的 1–99 百分位（建議；同 M7 決定 7 的說法，簡單；窗外的點可能把尺寸拉大，所以只列出，並畫在 room_check.jpg）
   - (b) 找牆面的密度峰值（直方圖最高處；對玻璃牆外的點較不敏感，但做法較複雜、參數較多）
3. 障礙與可走範圍：
   - (a) 地板以上 0.1–1.8 m、每 5 cm 格 ≥ 5 顆不透明高斯 = 障礙；離障礙 0.25 m 內不可走；
     只保留和相機路線連通的空地（建議）
   - (b) 同 (a) 但不留離牆距離（網頁的人可以貼著牆走）
4. 新檢查：
   - (a) 「找到房間」是品質門檻（流程中只警告，M6e），另外兩項只警告（建議）
   - (b) 三項都只警告
5. `walkable.json` 的格式：
   - (a) JSON：每列一個 0 / 1 字串，人看得懂、網頁讀取簡單（建議）
   - (b) 黑白 PNG 遮罩 + 一個小 JSON 記原點與格大小（檔案較小，但多一個檔案）
6. 驗收：
   - (a) 現在用合成的教室（單元測試）驗收；table_001、box_001 的 evaluate 結果要和原本相同；
     另外以 `--set scene.type=room` 對 table_001 跑一次，當作真實資料的冒煙測試（只看能跑完、圖畫得出來，數值沒有意義）；
     room_001 拍好後再補「量到的長寬高與實測相符、平面圖合理」（建議）
   - (b) 等 room_001 拍好再一起驗收

**測試**（單元測試；合成的教室高斯）
- 合成教室：
  - 8 × 6 × 3 m 的四面牆、地板、天花板，整個房間旋轉 10°；
  - 兩排桌子（障礙）、一圈相機路線、一些窗外的點。
- `core/room.py`：
  - 方向 ≈ 10°（誤差 ≤ 0.5°）；長、寬、高與合成值相差 ≤ 2 cm；
  - 桌子的格子是障礙、走道可走、離牆 0.25 m 內不可走；
  - 和相機路線不連通的空地不算可走；
  - 沒有 GPU 時與 GPU 結果相同（有 GPU 時比較兩者）；點不足時報錯。
- evaluate 端對端（合成的 cleanup run，`--set scene.type=room`）：
  - 輸出 `floorplan.png`、`room_check.jpg`、`walkable.json`；
  - metrics.json 的 `room`、`object: null`，沒有 `components.csv`；
  - 有 / 沒有 `measured.room_dims_m` 時「房間尺寸」的訊息。
- 物品場景的既有 evaluate 測試不改，全部照樣通過。
- schema：`room_dims_m` 必須是 3 個正數；新參數的範圍檢查。

**驗收**（使用者執行；不含手動停止）
1. `bash scripts/check.sh` 全部通過。
2. `pytest -m parity`、`pytest -m gpu` 全部通過（box_001 的 evaluate 不變）。
3. `gs3d run evaluate --scene table_001 --no-latest`：metrics.json 的物體與目標達成表與目前 latest 的 evaluate 相同。
4. （決定 6 選 (a) 時）`gs3d run evaluate --scene table_001 --no-latest --set scene.type=room`：能跑完並輸出三個檔案（只看是否正常）。
5. （room_001 拍好後補做）房間長寬高與實測比較、平面圖與可走範圍合理。

**時間估計**：程式與文件約 1 天；驗收第 3、4 項各約 1–2 分鐘（table_001 清理後約 140 萬顆高斯）。

**實作說明**（2026-12-16；寫的時候 table_001 的比較還在執行，沒有執行任何程式，沒有改 train、train_sweep、比較與 plots 的模組）
- 新模組 `core/room.py`（純函式，抽樣用固定種子 0）：`rotate_xz` / `unrotate_uv`、`wall_yaw`、`measure_room`、
  `room_dims_err`、`floor_grid`（GPU `torch.bincount`，沒有 GPU 或失敗時 `np.bincount`）、`cells_of`、`walkable_cells`、
  `walkable_json`、`draw_floorplan`、`draw_room_check`。
- `steps/evaluate.py`：讀完 cleaned.ply 後，`type: room` 改走 `run_room`；追溯各步、「上游各步通過門檻」照舊。
  - 物品場景的程式只做了不改變結果的整理：summary.md 的物體一節拆成 `object_section`、metrics 的 runs 拆成 `runs_of`；
    `build_targets` 多一個參數 `room`（物品場景不傳，結果相同）。
  - 牆的方向、長寬只用地板以上 `room_wall_y_m` 的不透明高斯；高用全部不透明高斯 y 的上百分位。
  - 「找到房間」的長寬條件檢查短邊（寬）≥ `room_min_side_m`，長邊一定也符合。
  - 「房間尺寸」：有實測值時通過並列出誤差（只列出）；沒有實測值時不通過、只警告；量不到房間時不通過、只警告。
  - 格點範圍：場景的方框；`crop: auto` 時用 cleanup stats 記錄的框；都沒有時用不透明高斯的範圍（log 寫出來源）。
  - 相機位置：S9（align run）的 `sparse_aligned` 模型；找不到時只警告，可走範圍為空，「相機位置在空地上」不通過（只警告）。
  - 量不到房間時仍輸出 `floorplan.png`、`walkable.json`（沒有房間方框），不輸出 `room_check.jpg`；metrics 的 `room` 為 null。
  - metrics.json 的 `components` 為空清單（鍵保留，讀取的程式不用分辨場景類型）。
- `runtime/layout.py`：evaluate 的產出加 `floorplan.png`、`room_check.jpg`、`walkable.json`，指標加 `room.*`
  （網頁與 catalog 只列存在的檔案與鍵，物品場景不變）。
- 測試：
  - `tests/unit/test_core_room.py`：合成教室 8 × 6 × 3 m（旋轉 0°、10°、−30°；兩排桌子、窗外的點、幾乎透明的點）的
    方向（≤ 0.5°）、長寬高（≤ 2 cm）；抽樣結果固定；點不足時報錯；格點、障礙、離牆距離、和相機不連通的空地；
    手做的格點連通性；沒有 GPU 時的備案；walkable.json 格式；兩張圖畫得出來。
  - `tests/gpu/test_gpu_room.py`：GPU 與 CPU 的格點計數相同（200 萬點）。
  - `tests/unit/test_steps_back.py` 的 `test_evaluate_room`：端對端（有 / 沒有實測值、量不到房間時結束碼 2）。
  - `tests/unit/test_config.py`：`room_dims_m` 與新參數的範圍檢查、預設值。

**驗收**（2026-12-16，比較跑完後；使用者授權 Claude 執行：「現在給你權限執行驗收指令，僅限這次」；輸出在 `workspace/m7d_*.log`）
- 第 1 項 `bash scripts/check.sh`：第一次 ruff 1 項未過（RUF059：`test_core_room.py` 解包的 `info` 沒用到），
  改成檢查 `info` 的格點大小後全過（ruff、mypy 78 個檔案、663 passed）。
- 第 2 項：`pytest -m parity` 20 passed、`pytest -m gpu` 16 passed（含 `test_gpu_room.py`）。
- 第 3 項 table_001 evaluate（run_20261216_223057，`--no-latest`，結束碼 0）：物體量測、components.csv、目標達成表與
  latest（run_20261215_224915）相同；不同的只有錄影摘要與 S6 run 清單（latest 是 M6e 之前產生的）。
- 第 4 項 `--set scene.type=room`（結束碼 2，符合預期：桌子場景「找到房間」未過）：寫出 `floorplan.png`、
  `room_check.jpg`、`walkable.json`；1554 個相機位置中 727 個在格點範圍內，95.3% 在空地上。
  - 修正（驗收時發現）：格點範圍外的相機也畫在平面圖上，蓋到標題與比例尺；`draw_floorplan` 改為只畫格點範圍內的相機
    （範圍外的數量照舊寫在 log），`test_drawings` 加對應的檢查。修正後重跑第 1、4 項（run_20261216_223229）全過，圖正常。

### 5.22 M7e 細節：網頁走動模式（2026-12-16；**使用者同意：「同意，都照建議」**）

**背景**：使用者 2026-12-16：「請撰寫 M7e 計劃」。M7 決定 9 (a)（走動 + 環繞兩種，碰撞、導覽點、手機搖桿都做）已同意；
M7 決定 10（部署）已在 M8d 完成（`gs3d deploy`），M7e 只剩走動模式與導覽點。

**範圍**（第 5.12 節 M7e 第 1 項）
- 教室場景（`type: room`）的網頁加「走動」模式：固定眼睛高度、電腦用鍵盤與滑鼠、手機用搖桿與手指，用 `walkable.json` 擋牆與桌椅；
  保留「環繞」模式；導覽點。
- export 把 `walkable.json`、房間尺寸、走動設定放進網頁設定與 `site/`（M7d 時 export 不改，這次改）。
- 物品場景（`object`）的網頁與 export 輸出不變：網頁設定 json 不加鍵，檢視器走原本的程式（box_001 的 parity 照樣通過）。
- 不在 M7e：
  - 手機版較小的模型（決定 6）；
  - 碰撞以外的物理（樓梯、跳躍、上下樓）；教室只有一層地板；
  - 建築外觀、多個房間的連接。

**現況（2026-12-16 查過程式與官方文件）**
- 檢視器 `web/index.html`（單一檔案，export 只把它複製到 `site/`）：GaussianSplats3D 0.4.7 的 `Viewer`，用內建的環繞操作
  （OrbitControls），初始視角來自場景檔 `viewer`（`camera_up`、`position`、`look_at`）。
- export（`steps/export.py`）讀 evaluate latest 的 `metrics.json` 的 `object` 給網頁；教室時是 null，網頁不顯示尺寸。
  不讀 `walkable.json`、`room`。
- 流程順序 cleanup → evaluate → export：export 時 evaluate 已經有結果。
- export 門檻通過就更新 `web/assets/`（`--no-latest` 也一樣，見決定 5）；`site/` 在 run 資料夾。
- 網頁介面（M8）的「模型」頁用 iframe 開 `/viewer/?scene=`（`web/`），部署（M8d）整個複製 `site/`：
  `site/` 多一個檔案時，兩者都不用改做法，只要 `check_site` 認得。
- GaussianSplats3D 0.4.7（2026-12-16 讀 v0.4.7 的 README、`src/Viewer.js`、`src/DropInViewer.js`）：
  - `useBuiltInControls: false`：不建立 OrbitControls，也不註冊滑鼠與 `keydown` 事件（內建快捷鍵 C、I、P、O、方向鍵等都不作用）；
  - `camera`：可以傳入自己的 three.js 相機（`usingExternalCamera`），`cameraUp`、`initialCameraPosition` 只用在它自己建的相機；
  - `selfDrivenMode`（預設 true）：`start()` 後每個畫面呼叫 `update()`、`render()`，用 `this.camera` 畫，
    相機位置或方向有變就重畫，所以自己移動相機即可；
  - 沒有設定 fov / near / far 的選項（內建相機 fov 50°、near 0.1、far 1000）：自己的相機自己設；
  - README 的已知問題：「Sub-optimal performance on mobile devices」（手機效能較差）。
  - 自己的相機時，視窗大小改變要不要自己更新 `aspect`：`updateForRendererSizeChanges` 沒讀到，實作時讀原始碼確認，沒處理就自己更新。
- 伺服器環境沒有 node.js（2026-12-16 `which node` 沒有結果）：網頁的 JavaScript 無法自動測試（決定 8）。

**做法**
1. **網頁設定 json**（export，只有 `type: room` 時加鍵；物品場景的鍵不變）：
   - `type: "room"`；
   - `room`：evaluate 的 `length_m`、`width_m`、`height_m`、`yaw_deg`、`floor_y_m`、`measured_m`（沒有量到房間時 null）；
   - `walk`：`file`（`<場景>_walkable.json`）、`floor_y`、`eye_height_m`、`speed_mps`、`fov_deg`、`evaluate_run`；
     沒有 `walkable.json` 時 `file` 為 null（決定 4）；
   - `tour`：導覽點清單（下面第 4 項）。
2. **export 的改動**（`steps/export.py`）：
   - evaluate run：latest；新參數 `params.export.evaluate_run`（null = latest）可指定（驗收用 `--set` 指定沒有設成 latest 的 run）。
   - `walkable.json` 複製成 `<run>/<場景>_walkable.json`，門檻通過時再放到 `web/assets/` 與 `site/assets/`。
   - 新檢查（都只警告）：
     | 檢查 | 內容 |
     |---|---|
     | 可走範圍 | 有 `walkable.json` 且至少 1 格可走；沒有時網頁的走動只限制在裁切框內（決定 4） |
     | 可走範圍與模型一致 | `walkable.json` 的 `cleanup_run` = export 的 cleanup run；不同時照樣使用（同一座標系），只提醒重跑 evaluate |
     | 導覽點在可走範圍內 | 每個導覽點的格子可走；不可走的列出名稱，網頁上仍顯示（移過去時移到最近的可走格子） |
   - `check_site`：網頁設定 json 有 `walk.file` 時，也檢查 `assets/<場景>_walkable.json` 存在（部署的檢查跟著生效）。
   - `--no-latest`：不更新 `web/assets/`，只產生 run 內的 `site/`（決定 5）。
3. **檢視器 `web/index.html`**（仍是單一檔案；物品場景走原本的程式，一行都不改它的行為）：
   - 教室場景（設定 json 的 `type: "room"`）：
     - 自己建立 three.js 的 `PerspectiveCamera`（fov `fov_deg` 預設 60°、near 0.05、far 200），傳給 `Viewer`，
       並設 `useBuiltInControls: false`（決定 1）；
     - **走動模式**（預設）：
       - 眼睛高度 = 地板 y + `eye_height_m`（預設 1.5 m），不能上下移動；
       - 電腦：W / S / ↑ / ↓ 前後、A / D 左右平移、← / → 轉身、滑鼠左鍵拖曳轉頭（上下最多 ±80°）、Shift 加速 2 倍（決定 2）；
       - 手機：左下角虛擬搖桿（前後左右）、其他地方單指拖曳轉頭；
       - 速度 `speed_mps`（預設 1.2 m/s）；每個畫面依實際經過的時間移動（不同手機的畫面更新率不影響速度）。
     - **碰撞**：位置 (x, z) → 格子 `(floor((z − z0) / cell), floor((x − x0) / cell))`（同 `core/room.py` 的 `cells_of`），
       只能站在 `1` 的格子：
       - 每次移動拆成不超過半格的小步，不會一次跨過一格寬的牆；
       - 整步不能走時，分別試只走 x、只走 z（沿著牆滑動）；
       - 起點：第一個導覽點；沒有導覽點時用場景檔 `viewer.position`（高度換成眼睛高度），
         所在格子不能走時移到最近的可走格子（網頁上提示）。
       - 離障礙的距離已經在 evaluate 留了 0.25 m（`walk_clearance_m`），網頁用點碰撞即可。
       - 沒有 `walkable.json` 時：只限制在場景的裁切框（x、z）內，資訊框提示「沒有可走範圍，不擋牆」。
     - **環繞模式**：three.js 0.160.0 的 `OrbitControls`（`three/addons/controls/OrbitControls.js`，與 GaussianSplats3D 同版本的 three），
       繞房間中心看整間教室（不碰撞，可以飛到房間外俯看）；切回走動時回到切換前的位置。
     - **導覽點**：資訊框列出名稱，點一下用約 1 秒平滑移動過去（走動模式）。
     - **小地圖**（決定 3）：右下角畫可走範圍、障礙、目前位置與面向；點小地圖上可走的地方就移過去。
     - **目前座標**：資訊框顯示 x、z 與面向角度；「複製這個位置」按鈕把目前位置與看的方向複製成場景檔的一行
       `- {name: "", position: [x, z], look_at: [x, y, z]}`（決定 3；給使用者加導覽點）。
       瀏覽器剪貼簿只在 https 或 localhost 可用，不能用時改成顯示文字讓使用者自己選取複製。
     - 資訊框：房間尺寸（量測、實測）、操作說明（依模式與電腦 / 手機切換）、走動 / 環繞切換按鈕。
   - 程式來源標註與 `[引用]`：同現在的 index.html（GaussianSplats3D 的選項、three.js 的 OrbitControls）。
4. **場景檔**（`config/schema.py` 的 `Viewer`，都可以省略）：
   - `eye_height_m`（預設 1.5，0.3–2.5）、`walk_speed_mps`（預設 1.2，0.1–5）、`fov_deg`（預設 60，30–110）；
   - `tour`：`[{name, position: [x, z], look_at: [x, y, z]}]`（預設空），名稱 1–20 字、不重複；
   - 物品場景寫了這些鍵也不會用到（不報錯，網頁照舊環繞）。
   - `_template_room.yaml`：加上這些鍵與註解（`tour` 用註解的範例，room_001 走過一次後再填）。
5. **參數**：`params.yaml` 的 `export:` 加 `evaluate_run: null`。
6. **文件**（先改文件再寫程式）：
   - `docs/steps/export.md`：教室場景一節（加的檔案與鍵、檢查、`--no-latest`）；
   - `docs/data_contracts.md`：網頁設定 json 的教室鍵、`site/` 的檔案；
   - `docs/deploy.md`：`site/` 的檔案清單；
   - README「教室場景」：網頁操作、加導覽點的步驟；`_template_room.yaml`。

**需要使用者決定**（建議值寫在前面）
1. 走動模式的相機與操作：
   - (a) 教室場景用自己的 three.js 相機（`useBuiltInControls: false`），走動、環繞都由自己的程式控制，
     切換模式不用重新載入模型；物品場景照舊用內建操作（建議）
   - (b) 用網址參數 `?mode=walk` / `?mode=orbit` 切換，環繞模式沿用內建操作（程式較少，但切換時重新下載、處理約 100 MB 的模型）
2. 電腦的操作：
   - (a) WASD / 方向鍵、滑鼠拖曳轉頭、Shift 加速（建議；不用鎖定滑鼠，資訊框的按鈕照常可點）
   - (b) 同 (a)，另加「點畫面鎖定滑鼠」（Pointer Lock，像電腦遊戲，移動滑鼠就轉頭，按 Esc 解除）
3. 小地圖與座標：
   - (a) 右下角小地圖（點一下移過去）+ 顯示目前座標、「複製這個位置」按鈕（建議；手機上找方向、加導覽點都方便）
   - (b) 只顯示座標，不做小地圖
4. 沒有 `walkable.json`（evaluate 沒跑、沒有量到可走範圍）時：
   - (a) 走動模式照樣可用，只限制在裁切框內，網頁與 export 的 log 提示（建議）
   - (b) 不提供走動模式，只有環繞
5. `gs3d run export --no-latest`：
   - (a) 不更新 `web/assets/`，只產生 run 內的 `site/`；物品場景也一樣（建議；試跑不會蓋掉網頁介面與本機檢視器看到的正式模型。
     這是行為的改變：目前 `--no-latest` 仍會更新 `web/assets/`）
   - (b) 照舊（驗收時改用 `--set params.export.web_dir=…` 指到另一個資料夾，但要先放一份 index.html）
6. 手機效能：
   - (a) 這次電腦與手機用同一個模型；驗收時記錄手機的載入時間與流暢度，不夠時另寫計劃做手機版較小的模型（建議；
     要有教室的模型才知道實際效能）
   - (b) 這次就做手機版（依重要度裁成約 100 萬顆，網頁依裝置自動選擇；site/ 多一個 .splat）
7. 手機驗收：
   - (a) 這次只驗收電腦；手機在 GitHub Pages 儲存庫建好後（或 room_001 時）再驗收（建議；網頁介面只聽本機，手機連不到）
   - (b) 這次用區網：在伺服器的 `site/` 資料夾執行 `python -m http.server 8080 --bind 0.0.0.0`，手機連同一網路開
     （要伺服器與手機在同一網路、防火牆允許）
8. 網頁程式的測試：
   - (a) 不加 JavaScript 自動測試（伺服器沒有 node.js）；碰撞的程式保持簡短，靠瀏覽器驗收清單（建議）
   - (b) 在 gs3d 環境安裝 nodejs（由使用者執行 conda install），把走動與碰撞的程式拆成 `web/walk.js` 加 node 測試
     （`site/` 多一個檔案，export、部署要跟著改）

**測試**（單元測試）
- export 端對端（合成的教室：沿用 `test_evaluate_room` 的 cleanup 與 evaluate，再跑 export）：
  - 網頁設定 json 的 `type`、`room`、`walk`、`tour`；`<場景>_walkable.json` 在 run、`site/assets/`、`web/assets/`；
  - 沒有 `walkable.json`、`cleanup_run` 不同、導覽點不可走時的警告；`params.export.evaluate_run` 指定 run；
  - `--no-latest` 時不寫 `web/assets/`（決定 5 選 (a) 時）。
- 物品場景：既有的 export 測試不改；加一項「網頁設定 json 沒有教室的鍵」。
- `check_site`：有 `walk.file` 時缺檔要不通過；部署（`test_pipeline_deploy.py`）複製教室的 `site/`。
- schema：`viewer` 新鍵的範圍、`tour` 的格式與名稱不重複。
- 檢視器：`web/index.html` 的 import map 有 `three/addons/`、`<meta name="default-scene">` 仍只有一個（`build_site` 依賴）。

**驗收**（使用者執行；不含手動停止）
1. `bash scripts/check.sh` 全部通過。
2. `pytest -m parity`、`pytest -m gpu` 全部通過（box_001 的 .splat 位元組相同）。
3. `gs3d run export --scene table_001 --no-latest`：.splat 與 latest 的 export 位元組相同，網頁設定 json 的鍵相同
   （時間與 run 名稱以外）；`web/assets/` 沒有被改（決定 5 選 (a) 時）。
4. 教室模式的冒煙測試（桌子場景，只看功能，尺度沒有意義）：
   `gs3d run export --scene table_001 --no-latest --set scene.type=room --set params.export.evaluate_run=run_20261216_223229
   --set scene.viewer.eye_height_m=0.3 --set scene.viewer.walk_speed_mps=0.3`，
   在該 run 的 `site/` 執行 `python -m http.server 8080`（從自己的電腦用 `ssh -L 8080:localhost:8080`），電腦瀏覽器確認：
   - 走動：鍵盤、滑鼠拖曳、Shift；不能走進小地圖上的灰色格子、沿牆滑動；
   - 環繞與走動切換；小地圖點一下移動；座標顯示與「複製這個位置」；
   - 物品場景（`?scene=table_001` 的正式網頁）照舊。
5. （決定 7）手機：載入、搖桿、拖曳轉頭、記錄載入時間與流暢度。
6. （room_001 拍好後補做）在教室裡走動不穿牆、導覽點、整體觀感。

**驗收紀錄**（第一次執行 2026-12-16，使用者執行；`workspace/m7e_*.log`，2026-12-18 Claude 讀 log 確認）
- 第 1 項：ruff、mypy、675 個單元測試全過（`m7e_check.log`）。
- 第 2 項：gpu 16 passed（`m7e_gpu.log`）；parity 19 passed、1 failed（`m7e_parity.log`）：
  `test_export_matches_original` 的 `site/index.html` 比對。原因是計劃寫錯：M7e 把物品場景的程式移進 `else` 區塊
  （新版多約 400 行），「M6a 的兩行換回原版後逐位元組相同」不可能成立；程式本身沒有問題。
  - 比對原版與新版：檔頭註解、M6a 的兩行以外，原版的每一行都依原順序留在新版。
  - 使用者同意（2026-12-18：「同意，照建議修改 parity 測試」）：改成「原版的每一行（檔頭註解以外；預設場景那一行換成
    M6a 的寫法）都依原順序出現在新版」。`.splat`、網頁設定、stats 的比對不變。
  - 重跑（2026-12-18）：`check.sh` 675 passed、全部通過（`m7e_check2.log`）；parity 20 passed（`m7e_parity2.log`）。
- 第 3 項通過（`m7e_export_object.log`，run_20261216_235403）：`.splat` 與 latest（run_20261215_224916）位元組相同，
  網頁設定 json 的鍵相同；`web/assets/table_001.*` 的修改時間仍是 2026-12-15（`--no-latest` 沒有改寫）。
- 第 4 項通過：export（`m7e_export_room.log`，run_20261216_235422：可走 103 格、site/ 5 個檔案）；
  瀏覽器確認（走動、環繞切換、小地圖、座標與複製、物品場景照舊）使用者完成（2026-12-18：「瀏覽器確認也做完了」）。
- 第 5 項依決定 7 延後；第 6 項等 room_001。

**時間估計**：程式與文件約 1 天（大部分是 index.html 的走動程式）；驗收第 3、4 項各約 1–2 分鐘（.splat 約 44 MB）。

**實作說明**（2026-12-16；沒有執行任何程式）
- `steps/export.py`：
  - `evaluate_dir`：`params.export.evaluate_run` 指定時找不到就是執行錯誤；null 時用 latest，沒有 latest 照舊只提示。
    物體尺寸也改從這個 run 讀（null 時與原本相同）。
  - `room_web`：教室的 `type`、`room`、`walk`、`tour` 與三項只警告的檢查；`walkable.json` 沒有可走的格子時當成沒有
    （`walk.file` 為 null，網頁只限制在裁切框內，不會被困在原地）。導覽點的格子用 `core/room.py` 的 `cells_of`。
    地板高度：`walkable.json` 的 `floor_y`，沒有時用 evaluate `room` 的 `floor_y_m`，再沒有時用 board.yaml 推得的值。
  - `walkable.json` 原樣複製（文字相同）成 `run_*/<scene>_walkable.json`，再硬連結到 `web/assets/`、`site/assets/`。
  - `site_files`、`check_site`：網頁設定有 `walk.file` 時多檢查一個檔，且檔名必須是 `<scene>_walkable.json`
    （部署讀的是 run 內的 json，檔名固定就不會複製到 `assets/` 以外）。物品場景的檢查內容與訊息不變。
  - `--no-latest`：`web/assets/` 不更新，stats 的 `web_assets` 為 null（決定 5）；`site/` 照常產生。
- `config/schema.py`：`Viewer` 加 `eye_height_m`、`walk_speed_mps`、`fov_deg`、`tour`（`TourPoint`，名稱不重複）；
  `ExportParams.evaluate_run`。預設值會出現在 `config_used.yaml`（同 M7d 的 `room_dims_m`）。
- `web/index.html`：
  - 物品場景的程式移到 `else` 裡，內容不變（縮排也沒改，方便比對）。
  - 教室場景：`startRoom` 用動態 `import()` 載入 three.js 與 OrbitControls（物品場景不多載入）；
    自己的 `PerspectiveCamera` 傳給 `Viewer`（`useBuiltInControls: false`），每個畫面自己更新相機，繪製仍由檢視器自己的迴圈負責。
  - 視窗大小改變時網頁自己更新相機的 `aspect`（沒有確認檢視器對外部相機會不會做；做兩次也沒有影響）。
  - 拖曳轉頭是「拖曳畫面」的方向（往右拖 = 往左轉，同街景）；← / → 約每秒 90°；手機搖桿只在 `(pointer: coarse)` 的裝置顯示。
  - 點標題可以收合資訊框（手機畫面小）。
- 測試（伺服器沒有 node.js，網頁的程式只檢查關鍵字，行為靠驗收第 4 項）：
  - `test_steps_back.py`：`test_export_room`（教室的網頁設定、可走範圍放進 run / site / web、三項檢查、
    指定 evaluate run、cleanup run 不同、沒有可走的格子、指定的 run 不存在）、`test_export_no_latest_keeps_web`、
    物品場景沒有教室的鍵、`test_export_site_helpers` 的可走範圍、`test_viewer_html_room_mode`；
  - `test_pipeline_deploy.py`：`test_deploy_room_site`（部署一起複製、少了就不部署）；
  - `test_config.py`：`viewer` 新鍵的範圍、導覽點格式與名稱重複、預設值。

### 5.23 M9 計劃書：讀取 B0397 四鏡頭相機的資料（2026-12-18；**使用者同意：「都照建議」**）

**背景**：拍攝端從 2 台 USB 相機換成 B0397（4 顆 IMX477，一張 4 合 1 畫面；`../1159999_期末專題_pi/PLAN.md` 第 10 節）。
Pi 端 P5b（拍照）2026-12-18 驗收通過，照片格式已確定；P5 決定 7：「P5b 驗收後寫伺服器計劃」。
伺服器目前只讀得懂 USB 的格式（`group_xxxxx/cam0.jpg、cam1.jpg`），B0397 的照片 session 匯入時會因為沒有 cam0.jpg 失敗。

**B0397 照片的格式**（Pi PLAN 第 10.13 節，已驗收）
```
<session>/session.json   format_version: 2（沒有這個欄位 = USB）、camera: "B0397"、
                         quad: {size [4056, 3040], tile [2028, 1520], bit_depth, frame_duration_us, expected_fps,
                                jpeg_quality, tiles {"0": [列, 行]…}, display_rotation {"0": 90…}}、
                         cameras: [{id: 0–3, name: "RX0"…, tile: [列, 行], rect: [x, y, 寬, 高]}]、
                         controls: {wanted, readback, mismatch}（4 顆共用）
<session>/group_xxxxx/quad.jpg      4 合 1 原始 JPEG（Pi 的編碼器輸出，品質 90、YUV 4:2:0）
<session>/group_xxxxx/group.json    frames: [{cam: "quad", file: "quad.jpg", t_mono, t_wall, t_sensor, bytes, raw_mjpeg}]、
                                    controls_wanted、controls_readback、throttled、temp_c、retake、retake_reasons
                                    （沒有 skew_ms、focus_readback）
session_summary.json、SHA256SUMS、notes.txt：同 USB
```
- 4 顆的邏輯相機 cam0–cam3 = RX0–RX3，各自是 `quad.jpg` 中 `rect` 的那一格（2028×1520）。
- 影像不轉正（Pi 決定：方向交給標定；`display_rotation` 只給人看）。COLMAP、gsplat 不需要影像是正的。
- 上下兩排差約一幀（Pi PLAN 第 10.8 節，平均 0.13 秒）。拍照時 rig 不動，照片不受影響；錄影才要處理（M9c）。

**子階段**（一次一個；格式由 Pi 端先定）
| 子階段 | 內容 | 何時 |
|------|------|------|
| **M9a 照片** | ingest、preprocess 讀 B0397 的照片 session；切格輸出 `images/cam0–3/`；之後的 sfm（不固定內參）、align 以後照舊 | 現在（本節細節） |
| M9b 4 顆標定 | rig.yaml 4 顆相機的格式、align 的相機間距檢查改成 3 對、sfm 的 rig 設定與外參檢查（程式已支援任意台數，確認並測試） | Pi P5c（4 顆標定）驗收後另寫細節 |
| M9c 錄影 | ingest、preprocess 讀 `quad.mjpeg`；下排比上排晚一幀的處理 | Pi P5d（錄影）驗收後另寫細節 |

**M9a 細節**
1. **ingest**（照片模式，依 `session.json` 的 `format_version` 分支；USB 的程式與輸出不變）
   - 每組檢查 `quad.jpg`：SHA-256、JPEG 結構、可解碼、大小 = group.json、解析度 = `quad.size`（4056×3040）。
   - `manifest.csv`：每組 4 列（cam 0–3），`file` 都是 `group_xxxxx/quad.jpg`，另加 `crop` 欄（`x,y,寬,高`）。
     **USB session 的 CSV 欄位與內容不變**（box_001 的 parity 測試照舊通過）。
   - stats 的 `image_size` = 格的大小 `quad.tile`（2028×1520），`cameras` = [0, 1, 2, 3]，另記 `camera: "B0397"`、`quad`。
   - 標定比對：rig.yaml 的設定檔要有 4 顆、解析度 2028×1520；目前沒有 → 「設定檔已標定」只警告，sfm 讓 COLMAP 自行估內參（同現在沒有標定時）。
   - **不適用的檢查**（決定 3）：「時間差 ≤ 20 ms 的組比例」（4 格是同一張畫面）、「對焦讀回與標定相同」（B0397 讀不到對焦）。
   - 新記錄（只記錄，不檢查）：每組 Pi 讀回的曝光、增益寫進 `groups.csv`。Pi 已經依讀回檢查標記待重拍，ingest 照舊統計待重拍的組。
   - 縮圖總覽：每組 4 格依 `display_rotation` 轉正後排列（只給人看）。
2. **preprocess**（照片模式）
   - 每組解碼一次 `quad.jpg`，依 `rect` 切成 4 格；模糊、重複、曝光的判定照舊（每格當成一台相機，門檻不變）。
   - 輸出 `images/cam<i>/<組>.jpg`：切出的格重新壓成 JPEG（決定 1）。檔名、`images.csv` 的格式和 USB 相同，sfm 以後的步驟不用改。
   - stats 記 `tile_jpeg`（品質、取樣方式）與切格來源，方便追查。
3. **文件**：`docs/data_contracts.md`（B0397 的 session 格式）、`docs/steps/ingest.md`、`docs/steps/preprocess.md`、README。
4. **測試**（合成資料，不需要 Pi）：
   - 合成一個 B0397 照片 session（4 格各塗不同顏色與紋理、tiles 不是預設順序）→ ingest → preprocess：
     `images/cam<i>/` 的內容是對的那一格、和原圖切格的差異很小（PSNR 下限寫在測試裡）、images.csv 有 4 台相機。
   - ingest 的檢查：缺 `quad.jpg`、大小不符、解析度不符、`rect` 超出畫面；不適用的兩項不出現在 checks.json。
   - USB 的既有測試與 parity 全部照舊。

**M9a 驗收**（使用者）
1. `bash scripts/check.sh` 全過；`pytest -m parity` 照舊通過。
2. 把 Pi P5b 驗收拍的 `p5b_test` 傳到伺服器（rsync，Pi 網頁檔案頁有指令），新增 `configs/scenes/p5b_test.yaml`
   （從 `_template_tabletop.yaml` 複製，只供驗收，之後可刪）。
3. `gs3d run ingest --scene p5b_test --source <資料夾>`：必要條件全過；縮圖總覽 4 格都正確、轉正。
4. `gs3d run preprocess --scene p5b_test`：`images/cam0–3/` 各 6 張（或扣掉 Pi 標記待重拍的組），
   切格的 PSNR（相對原圖切格）記在 stats（只記錄）。
5. （選做，只當觀察）`gs3d run sfm --scene p5b_test`：6 組 × 4 張 = 24 張，不固定內參，看能不能重建。

**時間估計**：程式與文件約半天；驗收約 10 分鐘（不含選做的 sfm）。

**需要使用者決定**（建議值寫在前面）
1. **切出的格怎麼存**：
   - (a) 重新壓成 JPEG，品質 100、色彩不降取樣（4:4:4；OpenCV `IMWRITE_JPEG_SAMPLING_FACTOR`，gs3d 環境的 cv2 有這個選項，
     實作前再查文件確認值）。檔名照舊 `.jpg`，下游不用改；多一次壓縮，誤差很小（測試量 PSNR）。每張約 2–4 MB（未實測）（建議）
   - (b) PNG 無損：下游約 8 處寫死 `.jpg`（images.csv 重建、sfm 配對清單、views、plots 等）都要改；每張較大（未實測）。
   - 不能無損裁切原 JPEG：寬 2028 不是 16 的倍數，右邊兩格的起點不在 JPEG 區塊邊界上。
2. **在哪一步切格**：
   - (a) preprocess（raw 只保存 Pi 的 `quad.jpg`，原始資料只增不刪；切出的格是 preprocess run 的產出）（建議）
   - (b) ingest 時就切好存進 raw（raw 多一份資料，且不是 Pi 的原檔）
3. **不適用的檢查**：B0397 的 session 不做「時間差比例」與「對焦讀回與標定相同」兩項（檢查定義的變更，需要同意）。
   - (a) 不做，checks.json 不列（建議）
   - (b) 列出但標成「不適用」並通過
4. **Pi 讀回的曝光、增益**：
   - (a) 只記錄在 `groups.csv`，不另加檢查（Pi 已標記待重拍）（建議）
   - (b) 另加檢查：整個 session 的曝光、增益一致（新門檻）
5. **和 M7e 的順序**：M7e（網頁走動模式）實作完成、待驗收，15 個檔案還沒 commit。
   - (a) 先完成 M7e 的驗收與 commit，再開始 M9a（一次一個階段）（建議）
   - (b) M7e 先放著，先做 M9a（之後兩者分開 commit）

**使用者的決定**（2026-12-18：「都照建議」）
1. 切出的格重新壓成 JPEG（品質 100、4:4:4），檔名照舊 `.jpg`。
2. 在 preprocess 切格；raw 只保存 Pi 的 `quad.jpg`。
3. B0397 的 session 不做「時間差比例」與「對焦讀回與標定相同」兩項，checks.json 不列。
4. Pi 讀回的曝光、增益只記錄在 `groups.csv`，不另加檢查。
5. 先完成 M7e 的驗收與 commit，再開始 M9a。

**M9a 實作說明**（2026-12-18；沒有執行任何程式）
- 新模組 `core/quad.py`：版面解析（`parse_layout`）與檢查（`layout_problems`）、縮圖總覽的轉正（`tile_thumbs`）、
  切格量測（`measure_tiles`）、重新壓縮與 PSNR（`split_tiles`：OpenCV `IMWRITE_JPEG_QUALITY` 100 +
  `IMWRITE_JPEG_SAMPLING_FACTOR_444`，名稱已查 gs3d 環境 cv2 的 `__init__.pyi`）。
- `core/capture.py`：`measure_image` 的計算拆成 `measure_gray`（USB 的算法、數值不變；B0397 每格共用）。
- ingest（`steps/ingest.py`）：
  - `format_version: 2` → `collect_quad_groups`；其他值或 `mode: video` 加 `format_version` → 結束碼 1（錄影在 M9c）。
  - 標定的判斷用 sfm 的 `select_rig_profile`（設定檔要有 cam0–3、解析度 = 格），目前的 rig.yaml 不符 → 只警告。
  - **新增一項檢查**「4 格的位置（session.json 的 rect）」（必要條件）：細節第 4 項的「rect 超出畫面」做成檢查；
    另外也檢查大小 = tile、編號與位置不重複。門檻沒有數值，不影響 USB。
  - `_import.calib_checks`：`focus_mismatch` 給 None 時不做對焦的檢查；可以指定沒有標定時的說明（USB 呼叫不變）。
  - `total_mb`、`mean_kb_per_image` 以檔案計（4 列是同一個 quad.jpg）；`n_images` 以相機計。
- preprocess（`steps/preprocess.py`）：`measure_quad_groups`（每組灰階解碼一次）、`write_quad_tiles`（保留的組彩色解碼一次、
  寫 4 個新檔；8 個執行緒）。解碼與編碼用 CPU：照片組數少；4:4:4 只有 OpenCV 能設定（docs/steps/preprocess.md）。
- evaluate 的 summary：B0397 的 S6 一行不寫時間差。`core/plots.draw_contact_sheets`：組可以沒有 `skew_ms`。
- 測試：`tests/unit/test_core_quad.py`（版面、轉正方向逐像素、4:4:4 取樣係數、PSNR）、
  `tests/unit/test_steps_quad.py`（合成 4 組的 session → ingest → preprocess → sfm --dry-run；缺檔、大小、解析度、rect 四種問題；
  不支援的 format_version）。USB 的測試與 parity 沒有改。
- `configs/scenes/p5b_test.yaml`：驗收用（profile: object，要和 Pi 拍攝時相同），驗收後可刪。

**M9a 驗收紀錄**
- 第一次執行（2026-12-18，`workspace/m9a_*.log`）：單元測試 695 passed，但 ruff 1 項（測試的 SIM300 比較順序）、
  mypy 1 項（ingest.py 的 `frame` 要標型別）未過，已修正（只改寫法）；parity 20 passed。
  `gs3d pi list`：`pi.host` 沒有設定，讀不到 Pi；指令中的 `<S>` 被照字面執行，ingest 沒有執行，preprocess、sfm 因此找不到上游。
  驗收指令改成 rsync 下載整個場景資料夾、session 名稱用 `ls` 取得。
- 第二次執行（2026-12-18，使用者執行；Claude 讀 log 與 run 確認）：
  - 第 1 項：`check.sh` 全部通過（695 passed，`m9a_check.log`）；parity 第一次已 20 passed（修正只改寫法，未重跑）。
  - 第 3 項 ingest（run_20261218_093616，session 20261218_154336）：6 組 / 24 張，必要條件全過，結束碼 0；
    「4 格的位置」4 格各 2028×1520；SHA256SUMS 14 個檔案相符；待重拍 0；「設定檔已標定」警告
    （rig.yaml 的 object 缺 cam2、cam3 → COLMAP 自行估內參，同計劃）。`groups.csv` 讀回曝光 8317 µs、增益 5.99、
    白平衡 2.469 / 2.213（6 組相同）。縮圖總覽（Claude 看過 contact_sheet_p01.jpg）：每組 4 格都轉正、場景方向正確。
  - 第 4 項 preprocess（run_20261218_093616）：保留 5/6 組、各相機 5 張（group_00002 的 cam0、cam2 模糊 → 整組剔除，
    規則與門檻不變）；切格 JPEG 品質 100、4:4:4，共 46.14 MB（每張約 2.3 MB）；與原圖切格的 PSNR 最低 54.8 dB、平均 55.41 dB。
  - 第 5 項（選做、只當觀察）sfm（run_20261218_093617）：註冊 8/20（每台 2 張），重投影 0.854 px，1 個模型；
    「註冊比例」未過門檻（latest 未更新）。這 6 組是在房間裡朝不同方向拍的測試照片（縮圖總覽可見重疊很少），
    不是重建用的拍法；依規定不為測試資料調整程式或門檻。
  - **M9a 驗收通過**（第 1–4 項）。

**M9a 驗收指令**（使用者執行）
```bash
cd ~/115-PracticalComputerVision/1159999_期末專題_server && conda activate gs3d
bash scripts/check.sh 2>&1 | tee workspace/m9a_check.log
python -m pytest -m parity 2>&1 | tee workspace/m9a_parity.log
# pipeline.yaml 的 pi.host 沒有設定（2026-12-18 第一次執行時 gs3d pi list 提示），改用 rsync 下載整個 p5b_test 場景
rsync -av --progress -e "ssh -p <SSH 埠>" <Pi 帳號>@<Pi IP>:/mnt/ssd/3dgs_capture/photo/p5b_test/ workspace/incoming/p5b_test/
S=$(ls workspace/incoming/p5b_test | tail -1)       # session 資料夾名稱
gs3d run ingest --scene p5b_test --source workspace/incoming/p5b_test/$S 2>&1 | tee workspace/m9a_ingest.log
gs3d run preprocess --scene p5b_test 2>&1 | tee workspace/m9a_preprocess.log
gs3d run sfm --scene p5b_test 2>&1 | tee workspace/m9a_sfm.log      # 選做，只當觀察
```

### 5.24 M9b 細節：4 顆的 rig.yaml（2026-12-18；**使用者同意：「同意，四項都照建議，開始寫 M9b」**）

**背景**：Pi P5c（4 顆標定，`../1159999_期末專題_pi/PLAN.md` 第 10.14 節）的程式已完成，伺服器檢查通過（commit f8bd2ff），
Pi 實機標定待做。rig.yaml 的格式由 P5c 的程式決定，計劃先寫（使用者 2026-12-18：「先寫 M9b 計劃書」），
程式以合成的 rig.yaml 測試，實際的 rig.yaml 在 Pi P5c 驗收後拿來驗收。

**B0397 的 rig.yaml**（Pi `pi_rig/calib.py` 的 `_quad_profile`；USB 的設定檔格式不變）
```
profiles.object:
  calibrated、source、passed：同 USB
  camera: B0397                       ← 新（USB 沒有這個鍵）
  image_size: [2028, 1520]            ← 格的大小
  tiles: {0: [0, 0], 1: [0, 1], …}    ← 新：標定時 4 格的位置（列, 行）
  cameras.<0–3>: model、params（FULL_OPENCV）、image_size、rms_px、n_images、coverage、
                 display_rotation、suggested_display_rotation（新，只記錄）、cam_from_rig {R, t}
                 （cam0 = 單位矩陣；cam_b = cam0–cam_b 那一對的外參，不串接）；沒有 focus_absolute
  stereo_rms_px、baseline_m、baseline_measured_mm、baseline_err_pct：{1: …, 2: …, 3: …}（USB 是單一數字）
```

**現在的程式讀到它會怎樣**（2026-12-18 讀程式確認）
- `config/schema.py`：rig.yaml 允許額外欄位，可以讀進來。
- `core/rig.py`：`select_rig_profile`（相機齊全、解析度相同、passed）、`rig_config_entries`、`two_view_rig_check`、
  `model_rig_check` 都以 `cams[0]` 為參考、對 `cams[1:]` 逐台處理，cam_from_rig 的定義和 P5c 相同。
  4 台時應該可以用，但沒有測試過。
- **`steps/align.py` 的相機間距檢查會出錯**：只比 `cams[0]`–`cams[1]` 一對，而且把 `baseline_measured_mm` 當成單一數字
  （`float(meas)`）。B0397 的設定檔是 dict，charuco 模式的 align 會 TypeError 中斷。
- `steps/evaluate.py`、`steps/sfm_sweep.py` 讀 align stats 的 `baseline_err_pct`（單一數字）。
- **USB 的標定會被覆蓋**：Pi 寫入時用同一個設定檔名稱 `object`（P5c 決定）。把 Pi 的 rig.yaml 複製到 `configs/rig.yaml` 後，
  table_001 的 2026-12-14 USB 標定就不在了：解析度不符 → table_001 以後改成 COLMAP 自行估內參。
  box_001 現在讀的也不是它拍攝時的標定（parity 測試另外換成 `rig_history/rig_20261202.yaml`）。

**M9b 細節**
1. **每個場景指定 rig.yaml**（決定 1）
   - 場景檔加選填的 `rig_file`：`configs/` 底下的相對路徑，例：`rig_history/rig_20261214.yaml`。
     省略或 null 時用 `configs/rig.yaml`（同現在）。
   - 路徑正規化後必須在 `configs/` 內，檔案不存在時報設定錯誤（結束碼 1）。manifest 的 `config.sources.rig` 記實際讀的檔案與 SHA-256。
   - `--set scene.rig_file=…` 不改變讀哪個檔（rig 在 --set 之前就讀了），用了就報錯說明，避免以為有效。
   - `table_001.yaml` 指定 `rig_history/rig_20261214.yaml`（使用者先把現在的 `configs/rig.yaml` 複製過去，見驗收第 1 項）；
     `box_001.yaml` 指定 `rig_history/rig_20261202.yaml`（它拍攝時的標定，parity 測試已經在用）。
   - 網頁「新建場景」的設定檔選項照舊讀 `configs/rig.yaml`；場景檔有 `rig_file` 時網頁照樣能編輯（schema 允許）。
2. **B0397 的標定比對**（ingest、sfm 共用 `select_rig_profile`；決定 3）
   - 多傳 session 的 `camera` 與 `tiles`（ingest 從 session.json，sfm 從 preprocess stats；preprocess 的 B0397 stats 加 `tiles`）。
   - 設定檔的 `camera` 和 session 不同（USB 的設定檔沒有這個鍵，當成 USB）、或 `tiles` 不同 → 不使用標定、警告原因
     （「rig.yaml 設定檔 object 是 B0397 的標定，這個 session 是 USB」「4 格的位置和標定時不同」）。同 Pi 的 rig_state。
   - USB 的呼叫不傳這兩個參數，判斷與訊息不變。
3. **align 的相機間距檢查**（決定 2）
   - USB（`baseline_measured_mm` 是數字）：照舊，stats 與訊息不變（parity）。
   - B0397（dict）：cam0 和每一顆各算模型中同組距離的中位數，和那一顆的實測值比；每對一項
     「相機間距尺度 cam0–cam<b>（獨立檢查）」，只警告，門檻 `baseline_check_max_err_pct` 不變。
     沒有實測值的那一對只寫 log。
   - stats：`baselines: {"cam1": {model_mm, measured_mm, err_pct, n_groups}, …}`；
     `baseline_err_pct` = 有實測值的各對中最大的誤差（evaluate、sfm_sweep 照舊讀這個鍵；evaluate 的說明改成「3 對中最大」）。
   - 錄影模式的 B0397 在 M9c 處理；B0397 的錄影目前 ingest 就擋下。
4. **sfm**（不改判斷與門檻；決定 4）
   - 4 台時 `rig_config_entries` 寫 4 個 sensor（cam0 為參考）、外參一致性檢查逐對（cam0→cam1/2/3）；
     先查 COLMAP 文件（rigs）確認 rig 設定檔允許 2 台以上，再補測試。
   - `params.sfm.use_rig: true` 照舊套用到 B0397 的照片（4 格同一時刻，正是 rig 的情況）。
   - B0397 的相對旋轉含 90°、180° 的滾轉（鏡頭裝的方向），「拍攝時相對旋轉」會顯示很大的角度，和 rig.yaml 比的是差異，判斷不受影響。
5. **文件**：`docs/data_contracts.md`（B0397 的 rig.yaml）、`docs/steps/align.md`、`sfm.md`、`ingest.md`、README
   （Pi 標定後怎麼更新 `configs/rig.yaml`：先備份到 `rig_history/`，舊場景用 `rig_file` 指定）、場景範本的 `rig_file` 註解。
6. **測試**（合成，不需要 Pi）
   - 合成 4 顆的 rig.yaml（十字排列、含 90° / 180° 滾轉，同 Pi 測試的設計）：`select_rig_profile` 的 camera / tiles 不符、
     `rig_config_entries` 4 個 sensor 的外參、`two_view_rig_check` / `model_rig_check` 逐對的差異 ≈ 0。
   - align：合成 4 台的模型，3 對的間距誤差、缺一對實測值、`baseline_err_pct` 取最大；USB 照舊。
   - loader：`rig_file` 讀到指定的檔案、超出 `configs/`、檔案不存在、`--set scene.rig_file` 報錯。
   - USB 的既有測試與 parity 全部照舊。

**M9b 驗收**（使用者）
1. 先備份現在的 USB 標定（table_001 要用）：
   `cp configs/rig.yaml configs/rig_history/rig_20261214.yaml`（要在第 2 項之前，因為 table_001.yaml 會指到這個檔）。
2. `bash scripts/check.sh` 全過；`pytest -m parity` 照舊通過；`gs3d config check --scene table_001` 顯示讀 `rig_20261214.yaml`。
3. Pi P5c 驗收後：把 Pi 的 rig.yaml 複製成 `configs/rig.yaml`；`gs3d config check --scene p5b_test` 通過。
4. `p5b_test` 重新 ingest：「設定檔已標定」通過（4 顆、2028×1520、tiles 相同）。sfm（選做，只當觀察）：固定內參、
   使用 rig、外參一致性 cam0→cam1/2/3 的數值記錄下來（p5b_test 是標定前拍的測試照片，重疊少，不據此調整）。
5. align 的 3 對間距在第一個有 ChArUco 板的 B0397 桌面場景補做（p5b_test 沒有板子）。

**時間估計**：程式與文件約半天；驗收約 15 分鐘（第 4 項選做的 sfm 另計）。

**需要使用者決定**（建議值寫在前面）
1. **USB 的標定怎麼保留**：
   - (a) 場景檔加 `rig_file` 指定 rig.yaml；table_001 → `rig_20261214.yaml`、box_001 → `rig_20261202.yaml`；
     `configs/rig.yaml` 放最新的 B0397 標定（建議）
   - (b) Pi 的 B0397 設定檔改名（例：`object4`）：要改 Pi（P5c 已決定沿用 `object`），場景與 session 的設定檔名稱也要跟著改
   - (c) 不保留：table_001、box_001 以後重跑就不固定內參
2. **align 的相機間距（B0397）**：
   - (a) 3 對各一項檢查（只警告，門檻不變）；stats 的 `baseline_err_pct` 取 3 對中最大（建議）
   - (b) 只比 cam0–cam1 一對（同 USB）
   - (c) 3 對各一項檢查，`baseline_err_pct` 取平均
3. **B0397 的標定比對**：
   - (a) 除了相機與解析度，再比 `camera` 與 `tiles`，不符就不用標定並警告（同 Pi 的 rig_state）（建議）
   - (b) 照現在只比相機與解析度
4. **B0397 照片的 rig 約束**：
   - (a) 照 `params.sfm.use_rig: true` 使用；外參一致性照舊是門檻（建議）
   - (b) B0397 先不用 rig（只做外參一致性檢查、只警告），確認外參可靠後再開
   - 風險：B0397 的鏡頭間距小，平移方向的差異（門檻 3°）比 USB 時容易變大；未過時回報數據，門檻不自行改。

**使用者的決定**（2026-12-18：「同意，四項都照建議，開始寫 M9b」）
1. 場景檔加 `rig_file`；table_001 → `rig_history/rig_20261214.yaml`、box_001 → `rig_history/rig_20261202.yaml`；
   `configs/rig.yaml` 放最新的 B0397 標定。
2. B0397 的相機間距 3 對各一項檢查（只警告，門檻不變）；`baseline_err_pct` 取 3 對中最大。
3. B0397 的標定比對再比 `camera` 與 `tiles`，不符就不用標定並警告。
4. B0397 的照片照 `params.sfm.use_rig: true` 使用 rig 約束；外參一致性照舊是門檻。

**M9b 實作說明**（2026-12-18；沒有執行任何程式）
- `config/schema.py`：`SceneConfig.rig_file`（選填，預設 None）。
- `config/loader.py`：`_scene_rig_file`（路徑正規化後要在 `configs/` 內、檔案要存在、要是非空字串）；
  讀場景檔後改讀那一份，`sources["rig"]` 記實際的檔案與 SHA-256；`--set scene.rig_file` 報錯；驗證錯誤的來源指向那一份。
- `core/rig.py`：`select_rig_profile(…, camera=None, tiles=None)`。順序：設定檔存在 → `camera` 相同（沒有 = USB）→
  B0397 時 session 有 tiles、tiles 相同（鍵是字串或數字都一樣）→ 相機齊全 → 解析度 → passed。USB 的呼叫不傳，結果不變。
  `rig_config_entries`、`two_view_rig_check`、`model_rig_check` 不用改（cams[0] 為參考、逐台處理）。
- `core/quad.py`：`quad_tiles(session)`；ingest（B0397）傳 `camera`、`tiles`，stats 的 `quad.tiles`；
  preprocess（B0397）stats 加 `tiles`；sfm 傳 preprocess stats 的 `camera`、`tiles`（USB 沒有這兩個鍵 → None）。
  M9b 之前的 B0397 run 沒有 tiles → 不算已標定，訊息提示重跑。
- `steps/align.py`：`quad_baselines`（實測值是 dict 時）；USB 的分支沒有改。
- `steps/evaluate.py`：目標達成表「尺度誤差（相機間距）」的說明在 B0397 時改成「取各對中最大」。
- COLMAP 文件 rigs（colmap.github.io/rigs.html，2026-12-18 查）：rig 設定檔是 JSON 陣列，每個 rig 有 `cameras`
  （`image_prefix`、`ref_sensor`、`cam_from_rig_rotation`、`cam_from_rig_translation`）；文件的 ETH3D 範例一個 rig 有 4 台相機；
  同一組的影像在各相機資料夾中檔名相同（本專案 `cam<i>/<組>.jpg`）。
- 場景檔：table_001 → `rig_history/rig_20261214.yaml`、box_001 → `rig_history/rig_20261202.yaml`；兩個範本 `rig_file: null`。
  `rig_history/rig_20261214.yaml` 由使用者從目前的 `configs/rig.yaml` 複製（驗收第 1 項；Claude 不執行 cp）。
- 測試：`tests/unit/test_rig_quad.py`（合成十字排列、含 90° / 180° 滾轉：設定檔比對 5 種不符、rig 設定 4 個 sensor、
  模型與兩視幾何的外參檢查逐對、align 3 對間距與缺實測值 / 缺 cam0、rig_file 的讀取與 4 種錯誤）；
  `tests/unit/test_steps_quad.py`：USB 設定檔的訊息改成「是 USB 相機的標定」，新增 `test_quad_calibrated`
  （B0397 設定檔 → ingest 已標定、preprocess 的 tiles、sfm --dry-run 固定內參 + rig_configurator；tiles 不同 → 警告）。
  `tests/unit/test_config.py` 的 `test_real_configs_valid` 會載入 table_001，所以要先做驗收第 1 項。

**M9b 驗收指令**（使用者執行；第 1 行一定要先做）
```bash
cd ~/115-PracticalComputerVision/1159999_期末專題_server && conda activate gs3d
cp -n configs/rig.yaml configs/rig_history/rig_20261214.yaml     # 第 1 項：備份 USB 2026-12-14 的標定（-n：已存在就不覆蓋）
sha256sum configs/rig.yaml configs/rig_history/rig_20261214.yaml  # 兩個值要相同
bash scripts/check.sh 2>&1 | tee workspace/m9b_check.log
python -m pytest -m parity 2>&1 | tee workspace/m9b_parity.log
gs3d config check --scene table_001 2>&1 | tee workspace/m9b_config.log
```
Pi P5c 驗收後（第 3、4 項，之後另給指令）：把 Pi 的 rig.yaml 換成 `configs/rig.yaml`、p5b_test 重新 ingest。

**M9b 驗收紀錄**
- 第 1 項：`configs/rig_history/rig_20261214.yaml` 已存在，SHA-256 與 `configs/rig.yaml` 相同（15f34ade05f5…）。
- 第一次檢查（2026-12-18，`workspace/m9b_*.log`）：ruff 通過；parity 20 passed；`gs3d config check --scene table_001`
  讀 `configs/rig_history/rig_20261214.yaml`。未過：
  - mypy 2 項（`select_rig_profile` 以 `{None: …}.get` 組訊息的型別）；同一處的訊息多一個空格（「USB 相機 的標定」），
    使兩個測試的訊息比對失敗 → 改寫訊息的組法（判斷不變）。
  - `test_scene_rig_file`：schema 驗證後 `image_size` 是 tuple，測試拿 list 比 → 改測試。
  - `test_two_view_rig_check_four_cams`：cam1 的第 2 組兩視幾何估不出來（內點 0），第 1 組與模型的 4 台檢查都正確 →
    合成資料改成桌上物體的距離（1.5–2.5 m）、3 組，每一對要求多數組（≥ 2/3）一致（sfm 本來就取中位數判斷）。
    程式與門檻不變。
  - 單元測試 703 passed、4 failed（以上 4 個）。
- 第二次檢查（2026-12-18，`workspace/m9b_check2.log`）：ruff 全過、mypy 沒有問題（79 個檔案）、707 passed → **第 2 項通過**
  （parity 第一次已 20 passed，之後只改訊息的組法與測試，未重跑）。
- 第 3、4 項待 Pi P5c 標定驗收後做；第 5 項在第一個有 ChArUco 板的 B0397 桌面場景補做。

### 5.25 M9b 收尾與 M9c 計劃書：B0397 的錄影（2026-12-19；**使用者同意：「同意，1–6 都照建議」**）

**背景**（2026-12-19）
- Pi P5c 標定與 P5d 錄影都在 Pi 實機驗收通過（`../1159999_期末專題_pi/PLAN.md` 第 10.14、10.15 節）。
- 標定：14:10 的標定後 RX0 被動到，16:07 重新標定（內參 RMS 0.21–0.24 px、外參 0.95 px、基線誤差 0.14 / 0.28 / 0.75%）。
  這份在 Pi 專案 `config/rig.yaml`（commit 5596fdd）；14:10 那份作廢，不放進伺服器。
- 第一份 B0397 錄影 `table_002`（16:07 標定之後，走走停停繞桌子）已傳到 `workspace/incoming/table_002/`：
  - `20261219_161721`：10 段、540 秒、2703 張；最後一段只有約 0.2 秒（停止時剛好跨過切段點）。
  - `20261219_162713`：5 段、264 秒、1323 張。
  - 兩段都是 5.0 fps、掉幀 0、時鐘 sensor（延遲中位數約 355 ms）、讀回不同 / metadata 對不到 / 相機重新啟動都是 0。
- 伺服器現在的 `configs/rig.yaml` 還是 USB 2026-12-14 的標定（已備份為 `rig_history/rig_20261214.yaml`，M9b 驗收第 1 項）。

#### A. M9b 收尾（第 5.24 節驗收第 3–5 項；不改程式）
1. 第 3 項：把 Pi 的 16:07 標定放進伺服器（使用者執行 cp，Claude 不執行）。
   - `configs/rig.yaml` ← `../1159999_期末專題_pi/config/rig.yaml`（M9b 決定 1：放最新的 B0397 標定）。
   - 另存一份 `configs/rig_history/rig_20261219.yaml`，`table_002.yaml` 用 `rig_file` 指到它（決定 6），
     下次重新標定換掉 `configs/rig.yaml` 時，table_002 照樣讀它拍攝時的標定。
   - `gs3d config check --scene p5b_test`、`--scene table_001` 通過（table_001、box_001 指定舊檔，不受影響）。
2. 第 4 項：`p5b_test` 重新 ingest，「設定檔已標定」通過（B0397、4 顆、2028×1520、tiles 相同）。
   - p5b_test 是 12-18 標定前拍的測試照片，之後 RX0 還被動到；sfm 只當觀察（同 M9b 計劃）。
3. 第 5 項（align 的 3 對相機間距）改在 M9c 驗收用 table_002 做（table_002 是錄影；桌上要有 ChArUco 板，見決定 7）。
4. 文件：README「Pi 標定後怎麼更新 `configs/rig.yaml`」補上本次的例子；第 5.24 節的驗收紀錄。

#### B. M9c：讀 B0397 的錄影

**錄影格式**（Pi 第 10.15 節，table_002 實際的 session.json 已確認）
```
<session>/session.json   mode: video、format_version: 2、camera: B0397、profile、segment_s、clock（sensor / monotonic）、
                         clock_check、t0_ns、quad {size [4056, 3040], tile [2028, 1520], frame_duration_us 100000,
                         expected_fps 5.0, jpeg_quality 90, tiles, display_rotation}、cameras [{id, name, tile, rect}]、
                         controls（4 顆共用）、rig_state
<session>/seg_xxxx/quad.mjpeg   4 合 1 JPEG 依序相接（原始 bytes）
<session>/seg_xxxx/quad.csv     frame,t_ns,t_read_ns,offset,bytes（t_ns = 感光元件時間；第 1 段開頭可能有早於 t0 的 1–2 張）
<session>/seg_xxxx/segment.json cameras {"quad": {frames, fps, drops, drop_ratio, max_gap_ms, gap_from_prev_ms,
                                queue_dropped, restarts, controls_mismatch, md_missing}}、溫度、電壓
session_summary.json、SHA256SUMS、notes.txt：同 USB
```

**下排比上排晚約一幀的影響**（Pi 第 10.8 節：0.075–0.21 秒，平均 0.13 秒）
- 同一張 4 合 1 裡，下排（cam2、cam3）的拍攝時間比上排（cam0、cam1）晚約一幀。相機在移動時，上下兩排拍到的位置不同。
- 影響的是「把同一張 4 合 1 的 4 格當成同一時刻」的地方：
  - rig 約束（同一組的相對位姿固定成 rig.yaml）：會把移動中的位置差硬拉成 rig.yaml 的值 → 錄影不用 rig（決定 1）。
  - sfm 的外參一致性檢查、align 的相機間距檢查：比的是同一張 4 合 1 的 4 格。錄影時兩項本來就只警告，
    cam0–cam2、cam0–cam3 的數值會包含移動量（只記錄）。
- 不影響的地方：不用 rig 時，SfM 為每張影像各自估位姿，拍攝時間差不影響重建；配對清單用 1 秒的時間窗，0.1 秒的差不影響。
- 挑影格偏好清晰的影格，走走停停時停下來的影格最清晰，被挑中的多半是靜止的影格，檢查的數值也會比較準。

**細節**
1. **ingest**（錄影模式，依 `format_version` 分支；USB 的程式、輸出與 parity 不變）
   - 每段讀 `quad.csv` 與 `quad.mjpeg`：SHA256SUMS、索引（超出檔案長度、首尾相接）、影格數 = segment.json，同 USB。
   - 每張影格：JPEG 結構、GPU 批次解碼（nvJPEG；不能解的改用 CPU）、解析度 = `quad.size`（4056×3040）。
   - 時間：遞增；每段的 fps（決定 3 的門檻；短於 1 秒的段不判定，同 USB 的 `MIN_FPS_DURATION_S`）；
     掉幀比例（T = 1 / `quad.expected_fps` = 200 ms，算法同 USB；門檻 `max_drop_ratio` 1% 不變）。
   - 沿用 M9a：「4 格的位置」（必要條件）；標定比對用 `select_rig_profile`（camera、tiles，M9b）。
   - 不適用的檢查不列（決定 5）：「兩台錄影時間重疊」（只有一個 4 合 1 串流）、「對焦讀回與標定相同」（B0397 讀不到對焦）。
   - 只記錄：segments.csv 加 Pi 的 `controls_mismatch`、`md_missing`、`restarts`；stats 記 `clock`、`clock_check`、
     `quad`（含 `frame_duration_us`，即下排晚一幀的時間）。`clock` 是 `monotonic` 時加一項警告（時間戳較不準）。
   - manifest.csv：同 M9a，每張影格 4 列（cam 0–3，同一個 file / offset / bytes，加 `crop` 欄）；segments.csv 的 cam 是 `quad`。
   - 縮圖總覽：每 `contact_every_s` 秒一列，4 格依 `display_rotation` 轉正（同 M9a，只給人看）。
2. **preprocess**（錄影模式）
   - 量測：每張 4 合 1 GPU 解碼一次，切 4 格，每格算清晰度、亮度、過曝比例、差異小圖（參數同 USB 錄影）。
   - 挑影格（決定 2）：以「整張 4 合 1」為單位挑，4 格一起保留或一起不要：
     - 任何一格模糊（低於 `blur_abs_min`，或低於該格前後 `local_window_s` 秒中位數 × `local_ratio`）→ 整張不要；
     - 每 `window_s` 秒的小窗取一張：分數 = 4 格中最差的一格（各格清晰度先除以該格的局部中位數）；
     - 和上一張保留的相比，4 格的差異小圖平均灰階差 < `dedupe_min_diff` → 重複，只留較清晰的（停下來的那幾張只會留一張）；
     - 超過 `max_per_cam`（決定 4）時小窗加大重算（同 USB 錄影，M6e 的二分搜尋）。
     - 實作時補（2026-12-19）：早於 t0 的影格（`t_s < 0`，第 1 段開頭 1–2 張）不用，否則檔名（`t_s` 的毫秒，負的變 0）會同名。
   - 輸出 `images/cam<i>/<t_ms 補零 9 位>.jpg`：4 格同名（同一張 4 合 1），時間都用 4 合 1 的 `t_ns`；
     切出的格重新壓成 JPEG（品質 100、4:4:4，同 M9a 決定 1；錄影的 USB 是原始 bytes，B0397 不能無損切格）。
   - 多段合併（M6d）照舊：table_002 兩個 session 各自 ingest，preprocess 給兩個 `--input-run`。
   - frames.csv：每張 4 合 1 各 4 列（cam 0–3），keep 相同；stats 加 `camera`、`tiles`、`tile_jpeg`（sfm 的標定比對要用 tiles）。
3. **sfm**：錄影模式本來就不用 rig（`use_rig` 在錄影時強制關閉，M6b），內參照 rig.yaml 固定（4 顆）；
   配對清單照 `time_pairs`（4 台，同一段內、1 秒時間窗）。外參一致性檢查（只警告）逐對 cam0→cam1/2/3，
   同一張 4 合 1 的 4 格時間差 = 0，自然配成一組。程式預計只需要確認與補測試。
4. **align**：相機間距 3 對（M9b 的 `quad_baselines`，只警告）；錄影的配對同上。這是 M9b 驗收第 5 項。
5. **train 以後**：不改。整段留出（`video_holdout`）依時間，4 格同時間，會一起留出。
6. **evaluate 的摘要**：B0397 錄影不寫兩台重疊，改寫 4 合 1 的 fps 與掉幀。
7. **場景檔 `configs/scenes/table_002.yaml`**（Claude 依範本寫）：`profile: object`、`rig_file: rig_history/rig_20261219.yaml`、
   `align.mode: charuco`、`crop: auto`、`use_rig: false`、`max_per_cam`（決定 4）、錄影的 train 設定（同範本）。
   description 與 `measured`（物體尺寸）要請使用者提供（決定 7）。
8. **文件**：`docs/data_contracts.md`（B0397 錄影）、`docs/steps/ingest.md`、`preprocess.md`、`sfm.md`（下排晚一幀的說明）、README。
9. **測試**（合成，不需要 Pi）：
   - 合成 B0397 錄影 session：2 段，4 格不同顏色與紋理、tiles 不是預設順序；含早於 t0 的影格、一張模糊、
     一串靜止的重複影格、最後一段只有 1 張 → ingest → preprocess → sfm --dry-run。
   - 檢查：fps 門檻、掉幀、SHA256SUMS 不符、索引超出檔案長度、rect 超出畫面；不適用的兩項不在 checks.json；
     `images/cam<i>/` 4 格同名、內容是對的那一格、切格 PSNR 下限；靜止的重複影格只留一張；模糊那張整張 4 合 1 不要。
   - USB 錄影與照片的既有測試、parity 全部照舊。

**M9c 驗收**（使用者）
1. `bash scripts/check.sh` 全過；`pytest -m parity` 照舊通過。
2. ingest table_002 的兩個 session：必要條件全過；縮圖總覽 4 格轉正；「設定檔已標定」通過（rig_20261219.yaml）。
3. preprocess（兩段合併）：每台保留 ≥ `min_kept_per_cam`（200）且 ≤ `max_per_cam`；保留張數、最長空檔記錄下來。
4. sfm：門檻照舊（註冊比例 ≥ 95%、重投影 ≤ 1 px、1 個模型）；3 對的外參一致性數值記錄下來（只警告）。
5. align：必要條件全過；3 對相機間距誤差記錄下來（M9b 第 5 項，只警告）。
6. train 以後用 `gs3d pipeline run` 照舊跑完（只當觀察；PSNR 等門檻照舊）。

**時間估計**：程式與文件約 1 天；驗收的 ingest + preprocess 約 15 分鐘，sfm 約 1 小時（約 2,000 張，未實測），train 數小時。
（2026-12-19 更正：sfm 的估計太低。table_001 約 1,554 張時 sfm 約 4–5 小時（mapper 的 BA 只能用 CPU），
2,000 張估計約 5–7 小時；train 約 7–8 小時。）

**需要使用者決定**（建議值寫在前面）
1. **下排晚一幀的處理**：
   - (a) 錄影不用 rig（同 USB 錄影），4 格各自估位姿；4 格的時間都用 4 合 1 的時間；外參一致性、相機間距兩項檢查
     比同一張 4 合 1 的 4 格（只警告，下排的數值含移動量）（建議）
   - (b) 同 (a)，但下排的時間加一幀（`frame_duration_us`，100 ms）：兩項檢查的配對要求時間差 ≤ 5 ms，
     上下兩排永遠配不到 → 只剩 cam0–cam1 一對有數值
   - (c) 只對「靜止」的影格用 rig：要新增靜止的判定（新門檻）與部分影格用 rig 的處理，程式較多；
     建議先看 (a) 的結果，品質不夠再另外計劃
2. **挑影格的單位**：
   - (a) 整張 4 合 1 一起挑，4 格同名（建議；分數取最差的一格；之後要用 rig 也可以）
   - (b) 每格各自挑（同 USB 錄影的每台各自挑）：每格可以挑到自己最清晰的一張，但 4 格不再同時，解碼的 4 合 1 比較多
3. **fps 門檻**（USB 是 `min_fps: 24`）：
   - (a) 新增 `ingest.video.min_fps_b0397: 4.5`（同 Pi P5d 的驗收門檻）（建議）
   - (b) 用 session.json 的 `expected_fps` × 0.9 自動算（不另設參數；`expected_fps` 改了門檻跟著變）
4. **table_002 的張數上限**（每台，4 格同一張 4 合 1，所以也等於保留的 4 合 1 張數）：
   - (a) `max_per_cam: 500`（4 台共 2,000 張，和 table_001 的 1,700 張相近；約每 1.6 秒一張 4 合 1）（建議）
   - (b) 850（共 3,400 張；sfm、train 時間約多 70%）
   - (c) 預設 1,500（共 6,000 張；train 的步數上限 60 萬步也不夠每張 200 步）
5. **不適用的檢查**：「兩台錄影時間重疊」「對焦讀回與標定相同」：
   - (a) 不列在 checks.json（同 M9a 決定 3）（建議）
   - (b) 列出但標成「不適用」並通過
6. **table_002 用哪一份標定**：
   - (a) 另存 `rig_history/rig_20261219.yaml`，table_002 的 `rig_file` 指到它（以後重新標定不影響 table_002）（建議）
   - (b) `rig_file: null`，讀 `configs/rig.yaml`（下次標定換掉後，table_002 重跑就用到新的標定）
7. **table_002 的說明與物體尺寸**：請提供桌上放了什麼、有沒有 ChArUco 板（align 需要），
   以及要不要量物體的長寬高（`measured`；不量時 evaluate 的尺寸門檻只警告，同 table_001）。

**使用者的決定**（2026-12-19：「同意，1–6 都照建議」）
1. 錄影不用 rig；4 格的時間都用 4 合 1 的時間；外參一致性、相機間距比同一張 4 合 1 的 4 格（只警告）。
2. 整張 4 合 1 一起挑，4 格同名；分數取最差的一格。
3. 新增 `ingest.video.min_fps_b0397: 4.5`。
4. table_002 的 `max_per_cam: 500`。
5. 「兩台錄影時間重疊」「對焦讀回與標定相同」不列在 checks.json。
6. 另存 `rig_history/rig_20261219.yaml`，table_002 的 `rig_file` 指到它。
7. 桌上：盒子、雨傘、張開的書、外套、耳機；有 ChArUco 標定板；只量盒子（`measured.objects` 只列盒子，尺寸待使用者提供）。

**M9c 實作說明**（2026-12-19；沒有執行任何程式）
- `configs/params.yaml`、`config/schema.py`：`ingest.video.min_fps_b0397: 4.5`（決定 3）。
- `steps/ingest.py`：`format_version: 2` + `mode: video` 交給 `ingest_video.run_video`（之前報「不支援」）。
- `steps/ingest_video.py`：`is_quad_session` 時讀 `quad.mjpeg / quad.csv`（串流鍵 `quad`），fps 用 `quad.expected_fps`、
  解碼檢查比對整張 4 合 1 的解析度；manifest 每張 4 列加 `crop`（`QUAD_VIDEO_MANIFEST_FIELDS`），segments.csv 的 cam 是 `quad`，
  加 Pi 的 `controls_mismatch, md_missing, restarts`（`QUAD_SEGMENT_FIELDS`）；檢查名稱加「（B0397 4 合 1）」、不列「每台」；
  stats 刪 `overlap_ratio`、加 `camera`、`quad`（`n_frames` = 4 合 1 張數、`n_images` = 4 倍）。縮圖總覽 `contact_thumbs_quad`。
  USB 錄影的程式路徑、訊息與輸出不變（`contact_thumbs` 只是拆出 `_decode_at`、`_nearest`）。
- `core/jpeg_gpu.py`：`measure_jpeg_tiles`（每張 4 合 1 灰階解碼一次，GPU 時在 GPU 上切格後用原本的 `_gpu_measure`）。
- `core/video.py`：`quad_scores`（逐格局部中位數、模糊原因寫哪一格、分數取最差）；`select_frames` / `select_frames_parts`
  加選填的 `blur`（給了時第 2 步用它，省略時與之前相同）。
- 新模組 `steps/preprocess_video_quad.py`；`preprocess_video.run_video_sessions` 遇到 B0397 交給它（和 USB 混合 → 報錯）。
  早於 t0 的影格不用（見上面第 2 項的補充），stats 記 `n_quads_before_t0`。frames.csv 的 `lap_rel_local` 是各格自己的比值。
- `steps/evaluate.py`：摘要的 B0397 錄影改寫 4 合 1 的張數、fps、掉幀。
- sfm、align、train：確認不用改（`view_pairs`、`time_pairs` 支援 4 台；align 用 M9b 的 `quad_baselines`；
  `video_holdout` 只看時間）。
- 場景檔 `configs/scenes/table_002.yaml`：`measured.objects` 先註解，等盒子的尺寸。
- 測試：新增 `tests/unit/test_steps_quad_video.py`（合成 3 段、21 張 4 合 1：ingest 的檢查與輸出、6 種問題、
  preprocess 的挑選與切格、sfm --dry-run、B0397 標定、兩段合併、`quad_scores` 與 `blur`）；
  `test_steps_quad.py` 的 `test_quad_unsupported_format_version` 拿掉 `mode: video`（現在支援）。

**M9c 驗收指令**（使用者執行；前 3 行是 M9b 收尾 A-1，一定要先做，否則 table_002 的場景檔讀不到 rig_file）
```bash
cd ~/115-PracticalComputerVision/1159999_期末專題_server && conda activate gs3d
cp -n ../1159999_期末專題_pi/config/rig.yaml configs/rig_history/rig_20261219.yaml
cp ../1159999_期末專題_pi/config/rig.yaml configs/rig.yaml
sha256sum ../1159999_期末專題_pi/config/rig.yaml configs/rig.yaml configs/rig_history/rig_20261219.yaml
bash scripts/check.sh 2>&1 | tee workspace/m9c_check.log
python -m pytest -m parity 2>&1 | tee workspace/m9c_parity.log
gs3d config check --scene table_002 2>&1 | tee workspace/m9c_config.log
```

**M9c 驗收紀錄**
- 第一次檢查（2026-12-19，`workspace/m9c_*.log`）：`configs/rig.yaml` 與 `rig_history/rig_20261219.yaml` 的 SHA-256 相同
  （ccb12e98519c…）；`gs3d config check` p5b_test、table_001（讀 rig_20261214）、table_002（讀 rig_20261219）都 OK；
  單元測試 719 passed（含新的 test_steps_quad_video 11 項）；parity 20 passed。未過：
  - ruff 1 項：行內 import 的註解前多一個空格 → 改寫法。
  - mypy 12 項（`preprocess_video_quad.py`）：frames.csv 迴圈重複用了前面型別不同的變數名（`r`、`m`、`k`、`med`、`t`），
    `tile_jpeg` 沒標型別 → 改名、加型別標註（判斷與輸出不變）。
- 第二次檢查（2026-12-19，`workspace/m9c_check2.log`）：ruff 全過、mypy 沒有問題（80 個檔案）、719 passed →
  **驗收第 1 項通過**（parity 第一次已 20 passed，之後只改變數名與型別標註，未重跑）。
- 盒子的尺寸之後才量（使用者 2026-12-19：「盒子需要之後才能量測，可以先留空」）：`measured.objects` 先留註解，
  evaluate 的尺寸門檻只警告（同 table_001）；量好後填入再重跑 evaluate。
- 第 2 項（2026-12-19，`workspace/m9c_*ingest*.log`）**通過**：
  - p5b_test 重新 ingest（run_20261219_093622）：「解析度與標定相同」通過、沒有「設定檔已標定」的警告 → M9b 第 4 項通過。
  - table_002 第 1 段（run_20261219_093622）：10 段、2703 張、540.3 秒、6.3 GB；第 2 段（run_20261219_093640）：
    5 段、1323 張、264.3 秒、3.1 GB。兩段必要條件全過、沒有警告：fps 5.00、掉幀 0、時鐘 sensor、已標定（rig_20261219）；
    第 1 段 seg_0010 短於 1 秒不判定 fps。GPU 解碼。縮圖總覽 4 格轉正正確（Claude 看過 contact_sheet_p01.jpg：
    地板朝下、牆面直立；桌上的盒子、雨傘、書、外套、耳機、ChArUco 板都看得到）。
- 第 3 項（2026-12-19，run_20261219_093649，`workspace/m9c_preprocess.log`）**通過**：
  - 第 2 段位移 592.19 秒（session_summary 的開始時間差）；早於 t0 的 4 合 1 共 3 張不用（第 1 段 1、第 2 段 2）。
  - 有效 4023 張 → 保留 500 張（每台 500 張，= `max_per_cam`；各段 326 / 174）；小窗加大到 1.524 秒（重算 17 次）。
    剔除：小窗內較模糊 3494、模糊 29、畫面相同 0。GPU 量測。
  - 每台保留 ≥ 200 通過；切格 JPEG PSNR 最低 54.66 dB（平均 55.07）、共 5.0 GB；過曝 0、過暗 0。
  - 警告（只警告）「時間覆蓋」：274.6 秒起 8.2 秒沒有保留。frames.csv：這段每個小窗最好的那張都有一格模糊
    （cam1 / cam2，清晰度低於前後 10 秒中位數 × 0.5），整張不要（決定 2）；不調參數（不為測試資料調整）。
  - 各格清晰度中位數：cam0 572、cam1 395、cam2 504、cam3 627。
- 張數的比較（使用者 2026-12-19：「照建議，先跑 2000 張，之後再跑 850 張比較」）：決定 4 的 500 是為了 sfm / train 時間
  和 table_001 相近而定，不是比較過的值。先用 500（共 2,000 張）跑完 sfm → align → train（驗收第 4–6 項，當基準），
  之後用 `max_per_cam: 850`（共 3,400 張）再跑一次，比較 sfm 註冊比例、train 測試 PSNR 與畫面；
  只用 `--set` 與 `--no-latest` 試跑，不改參數預設值與場景檔。
  - 使用者要一個指令跑完（2026-12-19）：`workspace/m9c_run_all.sh`（工作區，不進 git）：
    1. 基準 `gs3d pipeline run --scene table_002 --from sfm --to export`（開始前確認 preprocess 的 latest 是 run_20261219_093649）；
    2. 結束後（不論結果）比較：`gs3d run` preprocess（兩段 ingest、`--set …max_per_cam=850`）→ sfm → align → train，
       每步 `--no-latest`、`--input-run` 接上一步；結束碼 0 / 2 繼續，其他停止。
    輸出在 `workspace/m9c_logs/`（`summary.txt` 記各步的結束碼與 run）。以 tmux 執行。
- 第 4–6 項（基準 500 張，2026-12-19 09:54–21:05；數值記錄如下，**待使用者確認驗收**）：
  - 第 4 項 sfm（run_20261219_095408）：2000/2000 註冊、1 個模型、軌跡長度 18.25；**重投影 1.122 px 未過 < 1.0**（品質門檻，流程照規則繼續）。
    外參一致性 3 對都在範圍內（旋轉差異中位數 0.91–1.18°、平移方向 1.10–1.46°）。
  - 第 5 項 align（run_20261219_132028）：全部通過；方格誤差 0.01%、RMS 0.057 mm；相機間距誤差 0.58 / 0.39 / 0.82%
    （M9b 第 5 項的數值）。
  - 第 6 項 train（run_20261219_132059）：376,800 步、461 分鐘；PSNR 24.49（未過 ≥ 25）、SSIM 0.8518（過）、LPIPS 0.467（未過 ≤ 0.25）。
    cleanup → evaluate → export 完成（run_20261219_210410、210500、210500；.splat 14.8 MB）。
- **500 與 850 的比較**（2026-12-21；850 組全部 `--no-latest`，網頁用的仍是 500 組）：

  | | 500（共 2,000 張） | 850（共 3,396 張） |
  |---|---|---|
  | sfm run / 時間 | run_20261219_095408 / 3.4 小時 | run_20261219_210652 / 19.8 小時 |
  | 註冊、模型數 | 100%、1 | 100%、1 |
  | 重投影誤差（< 1.0） | 1.122 px 未過 | 1.157 px 未過 |
  | 3D 點 / 軌跡長度 | 339,920 / 18.25 | 537,880 / 20.95 |
  | 方格誤差 / RMS / 相機間距最大誤差 | 0.01% / 0.057 mm / 0.82% | 0.00% / 0.073 mm / 0.79% |
  | train run / 步數 / 時間 | run_20261219_132059 / 376,800 / 7.7 小時 | run_20261220_165605 / 600,000（上限）/ 16.6 小時 |
  | 每張訓練影像的步數 | 200 | 190 |
  | PSNR / SSIM / LPIPS | 24.49 / 0.852 / **0.467** | **26.06** / 0.859 / 0.480 |
  | 色彩校正 PSNR / SSIM / LPIPS | **30.30** / 0.873 / 0.467 | 29.99 / 0.870 / 0.481 |
  | 高斯數 | 1,066,444 | 1,202,237 |
  | 測試影像 | 48 張 | 113 張 |

  - 測試視角不同（同樣 27 個時間窗，850 組每窗較多張；有 40 張相同），所以數字只能參考。
    原始 PSNR 高 1.57 dB，但校正顏色後沒有比較好（−0.31 dB），差別主要在亮度與顏色，不在細節。
  - 看圖（`val_compare.jpg` 各 6 個視角、相同視角 cam0/000045623 的原始解析度）：文字、棋盤格、物品邊緣兩組一樣清楚；
    木地板的紋路、牆上的小黑點兩組都不見了，850 組沒有改善。
  - 結論：在這個場景，張數加到 1.7 倍，總時間約 3.3 倍，看不出畫質變好。500 張已經足夠。

### 5.26 room_001：第一份教室資料（2026-12-20；執行準備，待使用者執行）

**資料**：`workspace/incoming/room_001/`，B0397 錄影 6 段、29,108 張 4 合 1、約 97 分鐘、62 GB；設定檔 object、
標定 2026-12-19T16:07:19（同 table_002，`rig_history/rig_20261219.yaml`）。
- 使用 5 段：20261219_172048（1328 秒）、174437（1701 秒）、181653（904 秒）、183647（1498 秒）、190314（351 秒），掉幀都是 0。
- 不用 20261219_183451：37 秒、電壓不足 3 次、掉幀 1.6%（門檻 1%）。

**設定**（`configs/scenes/room_001.yaml`，由教室範本複製；不改程式、參數預設值與門檻）
- `profile: object`：錄影時沒有重新對焦，所以用 object 的標定，不用範本的 room。
- `max_per_cam: 1200`（4 台共 4,800 張，平均每 4.8 秒一張 4 合 1）：原提案 750（共 3,000 張，第 5.12 節決定 4 的總張數），
  使用者要求增加（2026-12-20：「可以多取一些圖片，因為接下來長時間都不會在」）。
  - 時間粗估：sfm 約 1–2 天（依 table_002 兩組的 mapper 時間外推）、train 約 13–17 小時。
  - train 的步數上限 60 萬步（`max_steps_scaler: 20`）不變，所以平均每張約 130 步，不到 `steps_per_image: 200`。
  - 風險：間隔仍比 table_002（1.5 秒）大，重疊不足時 sfm 可能分成多個模型；段與段之間只靠詞彙樹連接。
- `train_preset: room`、`crop: auto`（M7b、M7c）。房間的長寬高沒有量（使用者 2026-12-20：「教室沒有量」），evaluate 只列出量到的值。
  - 2026-12-23 使用者提供實際尺寸 10.95 × 8.74 × 3.00 m，已填入場景檔 `measured.room_dims_m`（只比較，不當門檻，不用來縮放模型）。
- **地板的洞**（2026-12-23，使用者：「當前教室的"地板"存在許多破洞」）：
  - 原因：訓練結果的地板幾乎沒有洞；部分地板被重建在實際地板下方 20–60 cm，`room_y_min_m: -0.7`（地板下 18 cm）
    把它們裁掉。這些地方很少有近距離、朝下的照片：5 段錄影只有 172048 朝下拍（平均俯角 25°），其他 4 段 2–7°。
  - 處理：`crop_auto.room_y_min_m` −0.7 → −1.5（地板下約 1 m），只改 room_001。cleanup run_20261223_121258：
    沒有地板的面積 19.8% → 0.9%（俯視 20 cm 格點估計），測試視角整張 PSNR 25.52 → 26.21 dB。
  - 限制：約 18% 的地板仍靠位置偏低的點，走動時可能像凹陷，也比較糊；要補拍朝下的照片才能根治。
  - 使用者在網站上看過：「入口很明顯」。入口、書櫃一帶低 18–34 cm，而入口是起始位置（第一個導覽點）；
    導覽點改從「沙發區」開始（附近地板誤差 6 cm 以內），繞教室的順序不變。
- **離標定板越遠越糊：兩個短測試**（2026-12-23，各 3 萬步、`--no-latest`，同樣 121 張測試影像）：

  | 訓練 | 高斯 | PSNR | SSIM | LPIPS | 色彩校正 PSNR |
  |---|---|---|---|---|---|
  | 原本的短測試 run_20261222_050538 | 62.7 萬 | 28.34 | 0.826 | 0.561 | 29.29 |
  | A 增加高斯的門檻減半 run_20261223_034645 | 110.4 萬 | 26.81 | 0.812 | 0.587 | 28.07 |
  | B = A + 訓練時微調相機位置 run_20261223_044855 | 110.4 萬 | 26.64 | 0.807 | 0.591 | 27.97 |

  - 結論：兩者都沒有變好，不採用，也不再用這批影片調參數；要根本改善需重錄。
- **重錄的路線與檢查表**：[docs/room_capture.md](docs/room_capture.md)（2026-12-23，使用者：「可以，開始撰寫」）。新場景用 `room_002`，room_001 保留。
  - 寫的時候另外查到：相機在壁畫牆 1.3 m 內的照片只有 0.9%，右上角（地板最低的地方）0%；保留的照片平均亮度中位數 45；
    上次用 object（約 0.5–1 m）的對焦拍 1–5 m 的教室，影響多少還不知道，試錄時確認。

**執行**：`workspace/room_001_run.sh`（工作區，不進 git）
1. `prep`：5 段 ingest → preprocess。完成後看縮圖總覽：ChArUco 板是否入鏡並平放在地板（align 的必要條件）、是否有人。
2. `full`：等 `m9c_run_all.sh` 結束後，sfm → align → train → cleanup → evaluate → export。
3. `all`：依序執行 `prep`、`full`（使用者不在時用）。

**執行紀錄**
- 階段 1（2026-12-20 09:17–09:28，使用者執行 `all`，結束碼 0）：
  - ingest 5 段（run_20261220_091700、091809、091926、091959、092116）：必要條件全過，fps 5.00、掉幀 0、SHA-256 全部相符。
    第 4、5 段警告「電壓 / 降頻旗標」：Pi 記錄的是「曾經」電壓不足、降頻（0x50000），這兩段錄影中沒有偵測到電壓不足。
  - preprocess（run_20261220_092130）：有效 28,917 張 → 保留 1198 張 4 合 1（4792 張影像，11.6 GB），小窗 4.614 秒；
    各段 287 / 365 / 178 / 303 / 65。保留的影像中過暗（平均亮度 < 25）134 張（2.8%）。
    警告「時間覆蓋」：5639.2 秒起 54 秒沒有保留（拍近乎全黑的牆面、門）。
  - 縮圖總覽（Claude 看了 12 張中的 5 張）：ChArUco 板清楚入鏡，**但放在小圓桌上，不是地板**；沒有看到人。現場偏暗。
- 因此場景檔加 `crop_auto.room_y_min_m: -0.7`（預設 −0.05 會切掉地板）、`evaluate.table_y_m: -0.5`（地板高度，目測暫用值；
  align 後修正，只需重跑 evaluate、export）。參數預設值與門檻不變。

**改成每台 1500 張的授權**（使用者 2026-12-20：「我現在給你自動改成1500張的權限」「你有權對已經執行中的tmux room做刪除，並換成新的room指令」）
- 時機：table_002 的 850 組跑完、和 500 組比較後，張數多確實較好才改；否則維持 1200。
- Claude 可以做的只有：把場景檔的 `max_per_cam` 改成 1500、停止 tmux `room001`、啟動
  `tmux new -d -s room1500 'bash workspace/room_001_run_1500.sh'`（沿用已匯入的 5 段，重跑 preprocess → export）。
  其他參數（步數、高斯數量上限、門檻）仍要使用者同意。
- 時間重估（2026-12-20 16:55，850 組的 sfm 結束後）：850 組（3,396 張）的 mapper 19.3 小時，500 組（2,000 張）3.2 小時；
  張數 1.7 倍、時間約 6 倍（約張數的 3.4 次方）。依此外推教室的 sfm：1200 張（約 4,800 張）約 2.5 天，1500 張（6,000 張）
  約 5–6 天（教室影像重疊較少，實際可能較快，誤差大）。上面「sfm 約 1–2 天」估得太少。
- 使用者確認（2026-12-20）：「我可以接受多等3天（但要真得有明顯差異）」。Claude 判斷「明顯差異」的做法
  （兩組的測試視角不同；box_001 同一設定訓練兩次，PSNR 就差了約 1 dB：train run_20261211_093700 23.30、
  run_20261211_141040 22.31），以下都要成立才改成 1500：
  1. 數字：LPIPS 低 0.05 以上，或色彩校正 PSNR 高 1.0 dB 以上（只差在誤差範圍內不算）；
     而且 PSNR、SSIM、LPIPS 沒有一項明顯變差。
  2. 畫面：兩組的 `val_compare.jpg`，850 組肉眼看得出比較清楚（文字、邊緣、細紋）。
  3. 850 組正常結束（sfm 一個模型、全部註冊；align 通過）。
  - 判斷時把兩組的數字與看圖的結果寫在這裡；不成立時維持 1200，不動執行中的 room001。
- **決定（2026-12-21 09:37，Claude 依上面的授權與標準判斷）：維持每台 1200 張，不改成 1500**。
  - 第 1 條不成立：LPIPS 0.467 → 0.480（沒有變低）、色彩校正 PSNR 30.30 → 29.99 dB（沒有變高）。
  - 第 2 條不成立：同一視角看不出 850 組比較清楚。第 3 條成立。數字與圖的細節在第 5.25 節「500 與 850 的比較」。
  - 限制：這是桌面場景的結果；教室間隔較大（每 4.6 秒一張），不能證明教室增加張數也沒用，只是沒有證據支持多花約 1.5–3 天。
  - room001 沒有停止、場景檔沒有修改；階段 2 已於 2026-12-21 09:36:09 開始（sfm run_20261221_093610）。

完成後補做 M7b 第 4 項、M7d 第 5 項、M7e 第 6 項的驗收。

### 5.27 M10 計劃書：全新的網站（探索介面、重建精靈、任務排程、參數說明）（2026-12-20；**使用者同意：「同意，都照建議，開始寫 M10a」**）

**目標**（使用者，2026-12-20）
- 「當前的網站實在太過簡陋，請設計一個全新的UI（你可以參考apple的設計），並且針對使用者做優化，以使用者為導向」
- 「展示介面，我希望可以做成類似小遊戲的感覺，有地圖，點擊可直接傳送，以及wasd移動（現在已經有）」
- 「這個網站還要能夠做任務排程等功能，使用者可以調用現有的資料集，調整參數並重建（依先後順序做排程）」
- 「考慮到使用者可能不是此項專業的，因此每個參數都要有附註的說明」
- 「在不影響到當前運行的情況下」

**現況與問題**
- 現有網頁（M8）功能齊全，但照程式的結構排列：要先懂 run、latest、`--set KEY=VALUE` 才會用；參數要自己打鍵名，沒有說明。
- 檢視器（M7e）只有教室場景能走動；物品場景只能環繞。小地圖只有可走 / 不可走兩色，看不出哪裡是什麼。
- 排隊只能依送出順序，不能調整、暫停或指定時間。
- **排隊的漏洞**：排隊的工作只看「有沒有執行中的 run 或流程」。終端機腳本（例：`m9c_run_all.sh`）兩步之間有幾秒空檔，
  `room_001_run.sh` 等待時最多有 60 秒空檔，網頁排隊的工作會趁空檔開始，和腳本搶 CPU / GPU。
  → M10c 修正；**在那之前，table_002、room_001 跑完以前不要從網頁送出重建工作**（只看結果沒有影響）。

#### A. 不影響目前執行的做法
- 每個 `gs3d` 指令啟動時都會載入 `webui/` 的 Python；export 會讀 `web/index.html`。所以 850 組、room_001 全部跑完前：
  - **不修改任何現有的 `.py`、`web/index.html`、`params.yaml`、`schema.py`**；
  - 只新增檔案：新檢視器在 `web_next/`、新網站在 `src/gs3d_pipeline/webui/app_next/`、新的後端模組（沒有其他程式 import）。
- 預覽：新的唯讀伺服器 `python -m gs3d_pipeline.webui.preview --port 8091`（使用者執行）。
  只提供讀取，不啟動排隊，也不能送出工作；不用 GPU（3D 畫面由使用者自己電腦的顯示卡繪製）。
- 執行期間只跑新檔案的單元測試（CPU，短時間）；parity 與整套檢查等全部跑完再做。
- 切換（M10d）在 room_001 跑完後才做。room_001 的 `site/` 會先用舊檢視器產生，切換後重跑 export（幾分鐘）即可換新。

#### B. 網站架構：四個主要頁面
| 頁面 | 給使用者看的內容 |
|---|---|
| **探索**（首頁） | 每個場景一張大圖卡片（封面、名稱、一句說明、「進入」）；點進去就是 3D 畫面 |
| **建立** | 重建精靈：選資料 → 選類型與品質 → 調參數（可略過）→ 確認 → 加入排程 |
| **排程** | 目前在跑什麼、到哪裡、大約還要多久；後面排了什麼；拖曳調整順序 |
| **資料** | 伺服器與 Pi 上的錄影；下載；「用這份資料重建」 |

- 右上角「進階」：現有功能全部保留（每一步的 run、檢查表、log、單一步驟、YAML 編輯、部署、系統），套用新的外觀。
- 用語：畫面上用日常說法，專業名詞放在說明裡（例：「計算相機位置」，說明寫「SfM / COLMAP」）。
- 結果用白話呈現：「畫面還原度 24.5 dB，接近標準（25）」，點開才看到檢查表。
- 失敗時說明發生什麼事、可以怎麼做（例：「照片重疊不足，3D 模型分成兩塊 → 增加張數再試」），附原始訊息。

**外觀**（參考 Apple 的設計原則，不使用 Apple 的商標、字型檔與圖示）
- 大標題、大量留白、圓角卡片、半透明導覽列、單一強調色；淺色與深色跟隨系統。
- 字型用系統內建字型；圖示自行繪製（SVG）。
- 動畫短而一致；系統設定「減少動態效果」時關閉。手機、平板、電腦都能用；可用鍵盤操作，文字對比符合 WCAG AA。
- 不使用前端建置工具；JavaScript 分成多個 ES module 檔案。

#### C. 探索介面（小遊戲的感覺）
```
┌──────────────────────────────────────────────────────┐
│ ‹ 教室                                      ⛶  ?  ⚙ │
│                                                      │
│                  （全螢幕 3D 畫面）                  │
│                                                      │
│                                      ┌─────────────┐ │
│  ● 講台  已到達                      │   俯視地圖  │ │
│  探索度 62%　地點 3 / 6              │    ▲ 你     │ │
│  W A S D 移動　M 地圖　1–9 傳送      └─────────────┘ │
└──────────────────────────────────────────────────────┘
```
- **地圖**：
  - 右下角小地圖，會跟著轉向；按 M 開全螢幕大地圖，可縮放。
  - 底圖是**真實顏色的俯視圖**：瀏覽器由 `.splat` 的高斯位置與顏色算出（去掉天花板），不用改重建流程，舊場景也能用。
  - **點擊直接傳送**（畫面淡出淡入，約 0.3 秒）；點到牆或障礙物時，傳到最近的可走位置並提示。
  - 地點圖釘（場景檔的 `viewer.tour`）：點圖釘或按數字鍵 1–9 傳送，並面向設定好的方向。
- **移動**：WASD、Shift 加速、滑鼠轉視角（點畫面後鎖定滑鼠，Esc 放開；也可改成拖曳）、手機用搖桿；牆與桌椅會擋住（沿用 M7e）。
- **探索元素**：走過的區域在地圖上點亮、探索度、到達地點時提示、開場運鏡（可略過）。進度只存在瀏覽器，可以清除、可以關閉。
- **物品場景**（table_002 等）：同樣有地圖、傳送與 WASD（縮小的飛行視角，限制在桌面範圍內），並保留環繞模式。
- **地點編輯**（只在伺服器版）：走到想要的位置按「新增地點」、輸入名稱；存進場景檔的 `viewer.tour` 與網頁設定，不用複製貼上、不用重跑 export。
- **封面**：在檢視器按「設為封面」截取目前畫面；沒有設定時用一張實拍影像。
- **版本**：同一場景的每個匯出版本都能開來看，可左右對照兩個版本（例：500 張與 850 張）。
- 部署到 GitHub Pages 的版本用同一個檢視器（沒有編輯、排程功能）。

#### D. 重建精靈與參數說明
1. **選資料**：伺服器上現有的錄影（縮圖、時間、長度）；可多選合併。也可以從現有場景按「調整參數重建」進入。
2. **選類型與品質**：桌上物品 / 教室；品質三種：快速預覽、標準、精細。每種寫明張數、預估時間、適合的用途。
3. **調參數**（可略過）：
   - 預設只顯示約 10 個常用參數（每台張數、訓練步數、高斯數量上限、裁切範圍、檔案大小上限…）；「顯示全部」列出其餘參數。
   - **每個參數都有**：白話名稱、它控制什麼、調高會怎樣、調低會怎樣、建議範圍、對時間與品質的影響、會從哪一步開始重跑。
   - 滑桿、開關、選單依型別產生；和預設值不同時標示，可一鍵還原；超出範圍立即提示。
   - 說明寫在新的 `configs/param_help.yaml`；單元測試檢查**每一個可調參數都有說明**，以後新增參數漏寫就不會通過。
   - 參數的預設值不變：調整只套用到這次重建（同 `--set`），並記錄在該次結果裡。
4. **確認**：
   - 列出改了什麼、從哪一步開始。**自動找出最早受影響的步驟**，前面沒變的結果直接沿用
     （例：只改訓練步數時，不用重算花 1–2 天的相機位置）。
   - 預估時間與硬碟用量：依工作區過去的 run（影像數與 `timing.json`）推估，資料不足時寫「無法預估」。
   - 加入排程，或指定開始時間（例：今晚 23:00 之後）。

#### E. 任務排程（後端）
- 佇列可以：拖曳排序、暫停整個佇列、單項暫停 / 取消 / 複製後重排、指定最早開始時間。一次只跑一個 GPU 工作（沿用 M8b）。
- 顯示白話進度（「正在計算相機位置：3396 張中完成 2694 張」）、已用時間、預估剩餘時間；單靠階段無法估計時不顯示百分比。
- 前一個工作失敗時：其他不相干的工作繼續；依賴它的工作停住並說明原因。
- **終端機腳本**：新增「外部工作」登記（腳本執行期間持有鎖定檔），佇列看到鎖定就等待，修正上面的空檔漏洞；
  另外看到 `workspace/*_run*.sh` 正在執行時也會等待。
- 完成或失敗時瀏覽器通知（網頁要開著）。
- 重建結果預設**存成新版本，不直接取代**目前展示的版本；看過後按「使用這個版本」才更換（同 `gs3d runs adopt`，並更新 `web/assets/`）。
- 安全限制照舊：只聽本機、只能執行固定種類的指令、不提供刪除 run 與原始資料。

#### F. 子階段
| 階段 | 內容 | 什麼時候做 |
|---|---|---|
| **M10a** | 外觀基礎、新檢視器（地圖、傳送、探索元素、物品場景走動）、唯讀預覽伺服器 | 同意後就能開始，只新增檔案 |
| **M10b** | 探索、排程（唯讀）、資料、結果頁；`param_help.yaml` 全部參數的說明 | M10a 驗收後，只新增檔案 |
| **M10c** | 重建精靈、排程後端、地點編輯、版本與對照 | 新模組先寫；修改現有檔案的部分等 room_001 跑完 |
| **M10d** | 切換成正式網站、整套檢查與 parity、文件、重跑 export、部署 | room_001 跑完後 |

每個階段由使用者在瀏覽器看過並通過後才做下一個。

**需要使用者決定**（建議值寫在前面）
1. 滑鼠轉視角：(a) 點畫面後鎖定滑鼠，像第一人稱遊戲，Esc 放開；設定裡可改成拖曳（建議） (b) 只用拖曳
2. 探索元素：(a) 點亮地圖、探索度、地點到達提示（建議） (b) 再加任務與計時（例：「找到 5 個物品」） (c) 只要地圖與傳送
3. 門檻（PSNR、重投影誤差等品質標準）在網頁上：
   - (a) 只顯示並說明，不能改（建議；門檻改了，結果的「通過」就失去意義）
   - (b) 可以只為單次重建調整
4. 重建的結果：(a) 存成新版本，看過再決定是否取代（建議） (b) 完成後直接取代
5. 參數說明的範圍：(a) 全部可調參數都寫，預設只顯示約 10 個（建議） (b) 只寫並只開放常用的
6. 物品場景：(a) 加上 WASD 飛行與地圖，保留環繞（建議） (b) 維持只有環繞
7. 誰能連：(a) 照舊只聽伺服器本機，經 SSH / VSCode 轉送（建議；能啟動長時間的 GPU 工作） (b) 開放區網並加登入密碼

決定：七項都選 (a)（使用者 2026-12-20：「同意，都照建議，開始寫 M10a」）。

#### G. M10a 細節與實作說明（2026-12-20；待使用者在瀏覽器驗收）
**新增的檔案**（沒有修改任何現有的 `.py`、`web/`、`configs/`）
| 檔案 | 內容 |
|---|---|
| `web_next/index.html` | 新檢視器的頁面（`?scene=<名稱>`，沒有時用 `default-scene`，同舊檢視器） |
| `web_next/css/base.css`、`viewer.css` | 共用外觀（顏色、字級、按鈕、卡片）；檢視器版面 |
| `web_next/js/main.js` | 載入、相機、移動、傳送、環繞、開場、畫面更新 |
| `web_next/js/world.js` | 可走範圍、擋牆、已探索範圍與地點紀錄（不碰畫面） |
| `web_next/js/map.js`、`map-worker.js` | 小地圖與大地圖；由 `.splat` 算俯視圖（在背景執行緒） |
| `web_next/js/input.js` | 鍵盤、滑鼠（鎖定 / 拖曳）、觸控、搖桿 |
| `web_next/js/ui.js`、`icons.js` | 介面元件、使用者設定；自行繪製的圖示 |
| `src/gs3d_pipeline/webui/app_next/` | 首頁（場景卡片）；M10b 再加排程、資料、結果 |
| `src/gs3d_pipeline/webui/preview.py` | 唯讀預覽伺服器（8091），只有 GET |
| `tests/unit/test_webui_next.py` | 預覽伺服器、檔案引用、`default-scene` 的檢查 |

**做法**
- 網頁設定檔 `assets/<scene>.json`、`<scene>_walkable.json` 的格式不變，舊的匯出結果直接能用。
- `.splat` 只下載一次：自己下載（顯示進度）後，同一份資料給 GaussianSplats3D 與俯視圖。大小和設定檔的高斯數不符時報錯。
- 俯視圖：依高度由低到高，把每顆高斯的水平投影（橢圓）疊上去，長邊 1024 px；教室只取地板以上 2 m（去掉天花板）。
  偏暗的場景會把俯視圖調亮（最多 1.8 倍），只影響地圖，不影響 3D 畫面。
- 教室場景：沿用 M7e 的擋牆。物品場景：飛行視角（E / Q 上升、下降），限制在場景範圍附近、桌面以上，物體本身不擋。
- 地點：教室用 `viewer.tour`，沒有時只有「起點」；物品場景自動給正面、右側、背面、左側、俯視。
- 探索度：教室 = 走過的位置周圍 1.5 m 占可走範圍的比例；物品場景 = 看過的桌面比例。存在瀏覽器（依場景與匯出版本分開）。
- 滑鼠：點一下畫面鎖定（Esc 放開），按住拖曳也能轉；瀏覽器不允許鎖定時自動只用拖曳。

**驗收**（使用者）
1. 單元測試：`python -m pytest tests/unit/test_webui_next.py tests/unit/test_layering.py -q`。
2. `python -m gs3d_pipeline.webui.preview` → `http://localhost:8091`：首頁列出 3 個場景，能進入 table_002、table_001。
3. table_002：WASD、滑鼠鎖定與拖曳、小地圖點擊傳送、M 大地圖、數字鍵、環繞、設定。
4. 教室的走動、擋牆等 room_001 跑完後再驗收（目前沒有教室模型）。

**驗收紀錄**（2026-12-20，使用者授權 Claude 執行，僅此一次：「現在給你執行驗收程式的權限（僅限此次）」）
- 第 1 項通過：93 個測試（`workspace/m10a_test.log`）。
- 第 2 項的伺服器部分通過：首頁、所有 js / css、3 個場景的封面、設定檔、`.splat`（大小 = 高斯數 × 32）都能讀；
  POST 回 405、非本機 Host 回 403。
- 以 VSCode 內附的 Node 檢查：js 語法全部通過；擋牆、最近可走位置、探索紀錄、地圖座標換算正確。
- 俯視圖以 3 個場景實際計算（0.2–0.7 秒）：方向正確、文字沒有左右顛倒。修正兩點：
  小於 1 像素的高斯變成白色雜點（改成依面積降低不透明度）；範圍切到雨傘與耳機（外擴 8% → 15%）。
- 待使用者在瀏覽器確認：第 2 項的 3D 畫面、第 3 項的操作與外觀（伺服器沒有瀏覽器）。
- 還沒做：ruff、mypy 與整套檢查（M10d 一起做，或使用者先執行 `bash scripts/check.sh`）。
- 使用者瀏覽器確認（2026-12-20）：3D 能正常顯示，「外觀先這樣」；移動與滑鼠鎖定還沒測試（目前只能遠端瀏覽）。
- 追加（使用者：「我希望可以讓使用者調整滑鼠靈敏度」）：滑鼠靈敏度放在設定第一項，範圍 0.1–3 倍並顯示數值；
  移動中按 `[`、`]` 直接調低、調高（每次 0.1，不用打開設定）；設定加「恢復預設值」。
- 滑鼠與移動的測試延後（使用者 2026-12-20：「滑鼠相關，未來再測試就好，請先撰寫M10b」）。

#### H. M10b 細節與實作說明（2026-12-20；驗收通過，文字待找人試看）
**新增的檔案**（同樣不修改任何流程會讀的檔案；`configs/param_help.yaml` 沒有程式會自動載入，設定雜湊不變）
| 檔案 | 內容 |
|---|---|
| `configs/param_help.yaml` | 每個可調參數的白話說明 |
| `src/gs3d_pipeline/webui/param_help.py` | 讀說明檔；由 `config/schema.py` 列出全部可調參數與型別、範圍 |
| `src/gs3d_pipeline/webui/phrases.py` | 步驟、檢查項目的白話說明 |
| `src/gs3d_pipeline/webui/overview.py` | 排程、結果、資料三頁的內容（只讀檔案） |
| `src/gs3d_pipeline/webui/app_next/` | 首頁改成多頁：`#/`、`#/queue`、`#/results/<場景>`、`#/data`、`#/params` |
| `tests/unit/test_webui_next_pages.py` | 以上的單元測試 |

**頁面**
- **探索**：場景卡片加「重建結果」連結。
- **排程**（唯讀）：
  - 正在執行的步驟：白話名稱、目前在做什麼、已用時間、進度。
    - 計算相機位置：由 COLMAP 的 log 讀「已完成 / 全部張數」；這一步越後面越慢，所以不預估剩餘時間。
    - 訓練：用步驟回報的進度與剩餘時間。
  - 終端機腳本（`workspace/*.sh` 正在執行的）：名稱與紀錄檔最後一行，看得出是在執行還是在等待。
  - 接下來：網頁排隊中的工作；最近完成的步驟；GPU 與硬碟空間。
  - 每 5 秒更新。暫停、排序、取消在 M10c。
- **重建結果**：畫面還原度、相機位置、尺寸準確度三個重點，各附「這代表什麼」；每一步的耗時、檢查結果、檢查圖；
  同一場景每次訓練的比較表（張數、PSNR、SSIM、LPIPS、高斯數、時間）。
- **資料**：伺服器上的錄影與照片，以場景分組：縮圖、拍攝時間、長度、大小、有沒有匯入。
- **參數說明**：搜尋、依步驟分組；每個參數的用途、調高 / 調低的影響、建議範圍、影響時間或品質、從哪一步開始重跑、預設值。

**參數說明的範圍**：`params.yaml` 全部、`pipeline.yaml` 的 colmap / trainer / dense、場景檔。
不列：Pi 連線、部署、Python 路徑（系統設定），板子與相機標定（量測值），場景的 name、params_override、capture_plan。
單元測試檢查說明檔和 schema 的鍵完全一致：少寫或多寫都不通過。
- 分類：`common` 常用、`advanced` 進階、`standard` 品質標準（門檻；網頁只顯示不能改，決定 3）、`experiment` 實驗工具。

**驗收**
1. `python -m pytest tests/unit/test_webui_next.py tests/unit/test_webui_next_pages.py tests/unit/test_layering.py -q`。
2. 重新啟動預覽，看過五頁；排程頁的內容和 `workspace/m9c_logs/summary.txt` 一致。

**驗收紀錄**（2026-12-20，使用者授權 Claude 執行測試，不含預覽）
- 第 1 項通過：109 個測試（`workspace/m10b_test.log`）；新檔案的 ruff、mypy 無錯誤；JavaScript 語法檢查通過。
- 另外以實際工作區的資料，在沒有瀏覽器的環境（假的 DOM）跑過五頁與 5 個場景的結果頁，檢查圖都讀得到；排程頁的內容與紀錄檔一致。
- 過程中修正：
  - `config_used.yaml` 的設定在 `config:` 底下，原本讀錯位置，相機位置的進度沒有總張數；測試的假資料也寫錯，已改成實際格式。
  - 整體校正時張數會停一兩個小時（850 張那組上一次 112 分鐘），排程頁加說明，避免看起來像當掉。
  - 檢查名稱改成中性說法（「供電正常：提醒」會互相矛盾），並補齊現有 run 的所有檢查說明。
- 第 2 項通過（使用者 2026-12-20：「排程看得到進度，結果與參數說明先維持這樣就好，之後我會找人來看看是否看得懂」）。
- 待辦：使用者找不熟悉這個專業的人試看結果頁與參數說明，再依意見修改文字（`webui/phrases.py`、`configs/param_help.yaml`）。
- 完整單元測試與 parity 留到 M10d。

#### I. M10c-1 細節：建立重建、排程、版本（2026-12-22；使用者：「現在的網站似乎沒辦法新增排程，我希望你可以為其加入此功能」）
M10c 拆成兩部分：**M10c-1**（本節：建立重建、排程後端、看過再採用版本）、**M10c-2**（地點編輯、封面、兩個版本左右對照；之後再做）。
只新增檔案、修改 M10a / M10b 的新網站檔案；**不修改流程會讀的任何現有程式與設定**，room_001 訓練期間也能開發與使用。

**新增的檔案**
| 檔案 | 內容 |
|---|---|
| `src/gs3d_pipeline/webui/rebuild.py` | 場景可以調整的參數與目前的值、檢查送出的內容、找出從哪一步開始、預估時間 |
| `src/gs3d_pipeline/webui/rebuild_run.py` | 執行一次重建（`python -m gs3d_pipeline.webui.rebuild_run`），每一步都不更新 latest |
| `src/gs3d_pipeline/webui/schedule.py` | 排程：順序、暫停、開始時間、取消、重新排入；等伺服器空閒才開始 |
| `src/gs3d_pipeline/webui/versions.py` | 每個匯出的版本；「使用這個版本」 |
| `src/gs3d_pipeline/webui/app_next/build.js` | 「建立」頁、排程的操作、版本清單 |
| `tests/unit/test_webui_next_schedule.py` | 以上的單元測試（假的步驟、假的指令） |

**建立**（`#/build/<場景>`）
1. 選場景與錄影：預設是目前版本用的錄影；選了不同的錄影時從「挑選影像」（沒匯入過的從「匯入」）開始。
2. 選品質：「標準」（場景的設定）、「快速預覽」（`params.train.max_steps_scaler = 1`，約 3 萬步）。
   原本計劃的「精細」不做：500 / 850 張的比較（第 5.25 節）沒有明顯差別，沒有數據支持一組更好的設定。
3. 調參數：常用的先列出，可以顯示全部；欄位的預設值是**這個場景目前的值**（含場景檔的覆寫）。
   - 不能改：品質標準（決定 3a）、實驗工具、不在流程中的步驟、執行檔與路徑等文字欄位、結構（範圍、清單）、場景類型、`export.site`。
   - 訓練方法（`pipeline.trainer.preset`）列為常用，附白話說明。
   - 伺服器再檢查一次：鍵在可改的清單內，且以 `load_config` 驗證（同 `gs3d config check --set`）。
4. 確認：從哪一步開始、為什麼、沿用哪些結果、預估時間；可以指定最早的開始時間（瀏覽器的時區）。

**從哪一步開始**：取最早的一個——改到的參數（`param_help.yaml` 的 `rerun`）、錄影不同、快速預覽（訓練）、還沒有做過的步驟；
上游沒有可沿用的結果時再往前。使用者可以指定更早的步驟，不能指定更晚的。沒有任何改變時不能加入。
沿用的結果在**加入時**就決定（目前網頁模型的來源，`overview.result_chain`），之後採用別的版本不影響已經排好的工作。

**執行**：同 `gs3d pipeline run` 的規則（品質門檻未過繼續、必要條件未過停止），差別：
- 每一步都不更新 latest（同 `--no-latest`），並明確指定輸入的 run；匯出時指定同一次重建的 evaluate（`params.export.evaluate_run`）。
  所以跑完不會改變目前展示的版本，`web/assets/` 也不變。
- 取得該場景的流程鎖，和 `gs3d pipeline run` 不會同時跑同一個場景。
- 紀錄 `version.json`（每一步的 run 與結果）放在排程的工作資料夾；不寫進 `workspace/pipelines/`，
  避免之後 `gs3d pipeline run --resume` 誤接到它而更新 latest。

**排程**：`workspace/schedule/`（和舊網站的 `workspace/jobs/` 分開，舊網站不會誤啟動這裡的工作）
- `queue.json`：順序、是否暫停、每個工作的最早開始時間；`job_*/`：格式同 `workspace/jobs/`，加 `plan`。
- 一次一個。開始前要等：這裡的其他工作、舊網站的工作、執行中的 run 與流程、`workspace/*.sh` 腳本、終端機的 `gs3d run / pipeline run`；
  全部結束並持續 15 秒才開始（避免趁兩步之間的空檔搶 GPU，E 的漏洞）。
- 時間還沒到的工作不擋後面的工作。
- 停止同 M8b（SIGINT，30 秒後 SIGTERM）。失敗、停止的工作可以「重新排入」，從沒完成的那一步接著跑。
- **每個資料集用自己的標定**（使用者 2026-12-22：「每個資料集，都有其對應的內外參，這點要注意」）：
  - 標定時間以拍攝當時的紀錄（`session.json` 的 `rig_state`）為準，和場景檔 `rig_file` 指到的標定比對；
    不同的錄影不能選（要分成另一個場景、指定自己的 `rig_file`），沒有紀錄的（較舊的錄影）可以選，但會提醒。
  - 沿用的相機位置（sfm）、對齊（align）若是用另一份標定算的，從那一步重跑，不混用。
  - 加入排程時記下標定檔的 SHA-256；開始前再比對一次，中間換過標定檔時停止並說明。
- 工作由網站開始：網站要開著，排隊的工作才會開始；已經開始的工作不受網站關閉影響。
- 同時開兩個網站時，只有先開的負責排程（`flock`），後開的只能看。

**版本**（結果頁）：列出每一個匯出成功的版本（含終端機跑的），可以先進去看，再按「使用這個版本」：
把該版本每一步的 run 設為 latest（同 `gs3d runs adopt`），並把它的 `site/assets/` 放進 `web/assets/`。原本的版本留著，可以換回去。

**安全**：同 M8（只聽本機、POST 要 JSON 與 `X-Gs3d: 1`）；沒有刪除功能；`create_preview_app` 不給排程時仍然只有 GET。

**驗收**
1. `python -m pytest tests/unit/test_webui_next.py tests/unit/test_webui_next_pages.py tests/unit/test_webui_next_schedule.py
   tests/unit/test_layering.py -q`；新檔案的 ruff、mypy。
2. 重新啟動網站：建立頁選 table_002、改匯出的檔案大小上限 → 從「匯出」開始；加入排程、調整順序、暫停、取消。
3. GPU 空閒時實際跑一次（只重跑匯出，幾分鐘）：目前的版本不變，看過後「使用這個版本」才更換。

**驗收紀錄**（2026-12-22，使用者授權 Claude 執行測試：「給你權限執行測試程式」）
- 第 1 項通過：151 個測試（新的 38 個）；`src/gs3d_pipeline/webui` 的 ruff、mypy 無錯誤；JavaScript 語法檢查通過。
- 另外以實際工作區唯讀檢查 5 個場景的建立表單、重建計劃、版本清單：起始步驟與沿用的結果正確，沒有寫入檔案。
- 第 2 項：使用者看過（2026-12-22：「我看過了，感覺還可以」）；第 3 項還沒有實際排過工作。

#### J. M10e 細節：豐富網站內容（2026-12-22；使用者：「網站太過單調，請多設計一些內容，使網站豐富起來，並且還要保持使用者體驗」）
原則：內容都來自實際的錄影與結果，不放假的圖或數字；每一頁仍然只有一個主要用途，不因內容變多而更難找。
同樣只動新網站的檔案；全部唯讀。

| 頁 | 新內容 |
|---|---|
| **探索**（首頁） | 可以拖曳的「實拍 / 3D 模型」比較；場景卡片加影像張數、點數、你的探索進度；挑戰與原理的入口；整個專題的累計數字 |
| **挑戰**（新，`#/play`） | 「實拍還是模型？」8 題小遊戲：看一張圖猜是照片還是 3D 模型，答完可以拖曳比較，並說明可以從哪裡看出來；最高分存在瀏覽器 |
| **原理**（新，`#/how/<場景>`） | 從錄影到 3D 的 8 個步驟：白話說明、這個場景實際的圖與數字、花的時間；名詞小辭典 |
| **結果** | 多個角度的「實拍 / 模型」比較、每一步花多少時間的長條圖 |

- 上方選單：探索、挑戰、原理、建立、排程、結果、資料；「參數說明」移到頁尾、建立頁與原理頁的連結，避免選單太長。
- 比較用的影像：訓練時的測試視角（`gsplat/renders/val_step*.png`，左實拍、右模型；**沒有拿來訓練**，所以比較是公平的）。
  - 鏡頭在支架上是歪的，影像依相機姿態轉正（世界的上方朝上），再裁成 4:3；兩邊用同一個轉換，不調整亮度與顏色。
  - 依拍攝時間平均分成 12 段，每段選一張細節最多的（以 PNG 大小判斷）；優先用較平視的角度，張數不夠才放寬；
    接近正上、正下方看的不用（沒有明確的上方）。
  - 相機姿態由**訓練實際讀的 dataset**（train 的 stats `dataset_dir`）的 `images.bin` 讀取，略過二維點
    （教室的檔案數百 MB，只讀開頭的欄位）。轉好的 JPEG 只留在記憶體。
    不能用 `test_views.txt` 對照編號：錄影的整段留出會改名、改變順序，清單的第 i 張不是 `val_step*_{i}` 那一張。
- 新增 `webui/showcase.py`、`app_next/showcase.js`、`tests/unit/test_webui_next_showcase.py`；
  檢視器的探索紀錄加存探索度，首頁才能顯示。

**驗收**
1. `python -m pytest tests/unit/test_webui_next*.py tests/unit/test_layering.py -q`、webui 的 ruff、mypy。
2. 使用者在瀏覽器看過首頁、挑戰、原理、結果。

**驗收紀錄**（2026-12-22，使用者授權 Claude 執行測試：「先執行網站測試」）
- 第 1 項通過：169 個測試；webui 的 ruff、mypy 無錯誤；JavaScript 語法檢查通過。
- 以實際資料檢查時發現影像轉錯方向：原本用 `test_views.txt` 對照編號，對到別張影像的姿態；測試的假資料有同樣的錯誤假設，所以沒抓到。
  修正後逐張比對 4 個場景全部 234 張對照圖，左半和推得的影像完全相同；挑出的視角都已轉正。測試的假資料改成和實際相同（改名、順序不同）。
- 標定（第 I 節）：5 個場景的標定、錄影比對結果正確，只有 p5b_test 沒有標定紀錄而提醒。
- 待使用者確認：第 2 項。

### 5.28 每個資料集用自己的標定；教室改用 bilagrid_aa（2026-12-22，使用者同意：「可以，請你先做1、2」）

**背景**
- 使用者（2026-12-22）：「每個資料集，都有其對應的內外參，這點要注意」。已核對 box_001、table_001、table_002、room_001
  每一步實際讀的 rig.yaml（SHA-256）和拍攝當時的標定一致。
- 漏洞：ingest 只比對解析度、相機型號、4 格位置（USB 另比對焦）。B0397 重新標定後這些都不變，用錯標定不會被發現；
  新建的場景 `rig_file: null`（= 最新的標定），之後重新標定，舊場景就會用到新的。
- 設定組 `room`（MCMC）用在 room_001 時失敗（2026-12-22，run_20261221_235346）：約 9 萬步起幾乎 100% 的高斯不透明度低於門檻，
  15 萬步時記憶體用完（45 GB）。換 `bilagrid_aa` 的短測試（3 萬步，run_20261222_050538）正常：62.7 萬顆、PSNR 28.34、記憶體 10 GB。

**1. 標定**
- 拍攝當時的標定時間在 `session.json` 的 `rig_state`（Pi 錄影時寫入）；場景的標定時間在 rig.yaml 設定檔的 `calibrated`。
  共用的讀法放在 `core/rig.py`（`session_calibration`、`profile_calibration`；網頁的「建立」頁也改用它）。
- ingest（照片、錄影）新增檢查「拍攝時的標定與場景相同」：**必要條件**，不同時流程停止，訊息說明改場景檔的 `rig_file`；
  `require_calib_match: false` 時只警告（同其他標定比對）。
- 沒有紀錄（照片 session、沒有標定時的錄影）：只在 log 提醒，checks.json 不加項目，所以 box_001 的 parity 不變。
- 網頁新建場景：`rig_file` 直接寫明檔案，不再是 null。
  - 這個場景在 `workspace/incoming/` 已有錄影時，依錄影記錄的時間在 `configs/rig.yaml`、`configs/rig_history/` 找同一份；
    找不到、或錄影用了不同的標定時不建立，說明原因。
  - 還沒有錄影時用目前的 `configs/rig.yaml`。
  - 用到 `configs/rig.yaml` 時先在 `rig_history/` 留一份（已有相同內容的就用那一份），場景指到 `rig_history/`。
- 不改：既有場景檔（p5b_test 沒有標定紀錄，是測試資料）、sfm 與 preprocess 的檢查。

**2. 教室的訓練方法**
- `room_001.yaml`、`_template_room.yaml` 的 `train_preset` 改成 `bilagrid_aa`；設定組 `room` 保留（table_001 的比較用過），註明不建議用在教室。
- `bilagrid_aa` 沒有點數上限；網頁檔案超過 100 MB 時由 export 依重要度裁減（既有功能）。

**驗收**
1. 完整的單元測試、ruff、mypy。2. parity 不變（等 GPU 空閒）。3. `gs3d config check --all`。

**驗收紀錄**（2026-12-22，使用者授權 Claude 執行）
- 第 1 項通過：813 個單元測試（含新網站）、ruff、mypy（89 個檔案）；第 3 項通過。
- 以實際的錄影唯讀檢查：table_001、table_002、room_001 共 10 段的標定都和場景相同；box_001、p5b_test 沒有紀錄，只提醒；
  故意以 table_001 的標定檢查 table_002 的錄影時停止。
- 第 2 項通過（2026-12-22，和 room_001 的訓練同時執行）：parity 20 個、GPU 測試 15 個全部通過；
  顯示卡記憶體合計最高 11.8 GB，期間訓練速度約為平常的一半（約 8 分半）。

### 5.29 發現：錄 room_001 時 RX1、RX2 的角度逐漸偏移（2026-12-22，只分析，沒有改程式）

原本想規劃「同一排的鏡頭（cam0+cam1、cam2+cam3）綁定成 rig」，先用現有的重建驗證前提，結果前提不成立，另外發現鏡頭鬆動。

**1. 同排沒有比跨排一致**：重建中兩顆鏡頭的距離，同排與跨排的散布相近（room_001 四分位距 4.4–5.9% 對 3.8–5.8%；
table_002 1.4–2.3% 對 1.6–2.4%）。下排晚一幀（Pi 第 10.8 節）不是主要誤差來源。

**2. 鏡頭角度隨時間偏移**：重建中每顆相對 cam0 的平均旋轉，和 rig.yaml（2026-12-19 16:07 標定）的差；括號是各照片離平均的中位數：

| 錄影（開始時間） | cam1（RX1） | cam2（RX2） | cam3（RX3） |
|---|---|---|---|
| table_002（16:17、16:27） | 0.52°（0.77°） | 0.18° | 0.11° |
| room_001 172048 | 2.35°（0.54°） | 0.82° | 0.55° |
| room_001 174437 | 2.97°（0.45°） | 1.27° | 0.63° |
| room_001 181653 | 3.15°（0.27°） | 1.20° | 0.50° |
| room_001 183647 | 4.64°（0.32°） | 2.34° | 0.55° |
| room_001 190314 | 6.01°（0.84°） | 2.61° | 1.12° |

- cam1 每一段都比前一段大、每段內很集中：是固定的偏移，不是雜訊。兩張照片直接比對（sfm 的外參一致性）也看到同樣的差
  （共同點 > 400 的對仍差 2.4°）。cam3 幾乎不變，所以不是 cam0 動了；判斷是 RX1（其次 RX2）的固定鬆動。
- **標定檔本身沒有用錯**（標定時間相符），但拍攝中實際的外參已經改變，第 5.28 節的標定時間檢查看不出來。
- 對現有結果的影響：錄影不用 rig 約束，每張影像各自估位置，所以 room_001 的重建不受外參偏移影響；
  內參假設不變（鏡頭與感光元件是一體的，沒有另外驗證）。align 的相機間距檢查用距離中位數，仍在 0.52% 以內。
- 如果之後對 room_001 使用 rig 約束，**不能用 rig.yaml 的外參**，要用每一段錄影自己估計的外參。

**3. 建議**
- 下次拍攝前：鎖緊 RX1、RX2，重新標定；錄影中途和結束後各拍幾組標定板，確認沒有移動。
- 伺服器：sfm 之後加一項提醒，依錄影分段列出各鏡頭相對標定的角度差（要使用者同意後再做）。
- 照片沒有算出位置（15%）和位置散布大的原因仍未確認，較可能是光線暗、紋理少；要另外測試才能確定。

### 5.30 計劃書：鏡頭移位提醒、訓練中途存檔與異常停止、標定板搜尋（2026-12-22；**使用者同意：「按建議進行」**，四項決定都選 (a)）

三項都來自 room_001 實際發生的問題。目標是「早一點發現、少白跑」，不改變重建的方法；box_001 的結果與指令不變（parity）。

#### 1. 鏡頭移位提醒（sfm）
**問題**：RX1 在錄 room_001 時逐漸偏了 2.4°–6.0°（第 5.29 節）。現有的「外參一致性」把所有錄影合在一起取中位數，
看不出是固定偏移還是雜訊，也看不出越偏越多。

**做法**
- 重建完成後，**每一段錄影、每一顆鏡頭**各算一次（多段錄影依 `input_images.csv` 的 session 分開）：
  - 偏移 = 該段所有同時刻影像「cam_i 相對 cam0 的旋轉」的平均，和 rig.yaml 的角度差；
  - 集中度 = 各組離平均的角度（中位數）。偏移大、集中度小 = 鏡頭真的移動了；兩者都大 = 位置算得不準，不能判斷。
  - 離 rig.yaml 超過 15° 的組不算（算錯的影像）；少於 20 組時只列數字、不判斷。
- 寫 `rig_drift.csv`、stats 的 `rig_drift`；新增檢查「鏡頭有沒有移位」，**只警告**，列出哪一段、哪一顆、偏多少，
  並提醒鎖緊、重新標定。網頁加白話說明。
- 不使用 rig 時才有這一項（使用 rig 時相對位置是固定的，另有外參檢查）。box_001 用 rig，所以 checks.json 不變。

**門檻的依據**：正常的 table_002 最大 0.52°；room_001 第一段 RX1 已經 2.35°。提案：偏移 > 1.5° 且大於集中度的 2 倍。

#### 2. 訓練中途存檔（train）
**限制（2026-12-22 查 `simple_trainer.py`）**：gsplat 的 checkpoint 只有高斯本身，沒有最佳化器與增密的狀態，
`--ckpt` 只能用來評估，**不能接續訓練**。所以中途存檔的作用是：中斷時還有一個可以用的模型，並且看得到品質隨步數的變化。

**做法**
- 只用在拉長的訓練（`--steps-scaler` > 1，也就是錄影場景）：在 25%、50%、75% 各存一次模型並評估一次。
  步數不拉長時（box_001）指令完全不變。
- 正常跑完：保留每次的評估數字（stats 的 `progress_eval`：步數、PSNR、SSIM、LPIPS、點數），刪除中途的模型與對照圖（省約 2–3 GB）。
- 中斷：用最後一次存的模型當這個 run 的結果；檢查「gsplat 結束碼與 PLY」照舊不通過、流程停止，
  log 說明「可用的模型是第 N 步」，使用者看過後可以 `gs3d runs adopt` 再接著 cleanup。
- 額外時間：每次評估約 1–2 分鐘（room_001 121 張），相對 17 小時可以忽略。

#### 3. 訓練異常時自動停止（train）
**問題**：room_001 用 MCMC 時，4.4 萬步就有 95% 的高斯失效，到 15 萬步記憶體用完才停，白跑約 4 小時。

**做法**：訓練時讀 gsplat 的輸出，符合下列任一項就停止，錯誤訊息寫明原因與建議：
- 訓練誤差變成 nan；
- MCMC：連續 5 次重新配置都有 > 90% 的高斯失效，而且已經超過總步數的 5%
  （以實際 log 計算：room_001 失敗那次會在 44,000 步停止，約 1.5 小時處，可省約 3.5 小時；
  正常的 table_001 共 245 次重新配置，沒有一次超過 90%，不會誤停）。
- 只提醒、不停止：點數低於初始的 20%；顯示卡記憶體超過 80%。

#### 4. 標定板搜尋（align）
**問題**：預設平均抽 300 張找標定板，room_001 只抽到 3 張有板子，align 失敗；全部 4,069 張只要 18 秒，找到 48 張。

**做法**：抽樣後看到板子的影像少於 20 張時，自動把其餘影像也找一遍（新參數 `align.min_board_images: 20`）。
夠多時照舊，所以現有場景（236 張以上）與 box_001（120 張，本來就全部都找）的結果不變。

#### 要改的檔案
`core/rig.py`、`steps/sfm.py`、`steps/train.py`、`steps/align.py`、`adapters/gsplat.py`、`config/schema.py`、
`configs/{params,pipeline,param_help}.yaml`、`webui/phrases.py`、文件與單元測試。
正在執行的 room_001 訓練開始時已經載入程式與設定，不受影響；這次訓練也**不會**有中途存檔。

#### 驗收
1. 完整的單元測試、ruff、mypy；parity 不變。
2. 鏡頭移位：以現有的 table_001、table_002、room_001 唯讀計算，數字和第 5.29 節一致，table_002 不提醒、room_001 提醒 RX1、RX2。
3. 異常停止：以 room_001 失敗那次（run_20261221_235346）與 table_001 正常那次的實際 log 重播，前者停止、後者不停。
4. 標定板：room_001 用預設 300 張時會自動擴大搜尋並通過。
5. 中途存檔：短訓練（倍率 2，約 2 小時；GPU 空閒時）實際看到 25% / 50% / 75% 的紀錄。

#### 需要使用者決定（建議值寫在前面）
1. 鏡頭移位：(a) 只警告（建議；不用 rig 的重建不受影響） (b) 列為品質門檻
2. 提醒的角度：(a) 1.5°（建議） (b) 1.0°，較敏感，可能誤報 (c) 2.0°
3. 中途存檔：(a) 25 / 50 / 75% 存模型並評估（建議） (b) 只存模型 (c) 另寫可以真正接續的訓練程式
   （要複製並修改 gsplat 約 250 行的訓練迴圈，之後 gsplat 更新要跟著改，結果也要重新驗證；不建議）
4. 異常時：(a) 自動停止（建議） (b) 只提醒

#### 實作與驗收紀錄（2026-12-22，Claude 執行）
**和計劃不同的地方**：判斷「算錯的組」時，不是和 rig.yaml 比，而是和其他組比（離中心 > 15°）；
否則鏡頭偏超過 15° 時，正確的組會全部被當成算錯。檢查的名稱是「鏡頭移位」。`configs/pipeline.yaml` 不用改。

1. 單元測試 825 個、ruff、mypy（89 個檔案）、`gs3d config check --all` 通過；parity 20 個通過
   （和 room_001 的訓練同時執行，8 分 44 秒，顯示卡記憶體合計最高 11.9 GB；parity 開始後只再改了「壞掉時只回報一次」，由單元測試涵蓋）。
2. 鏡頭移位（唯讀）：room_001 五段和第 5.29 節一致，提醒 cam1（5 段，2.35°–6.01°）、cam2（最後 2 段，2.34°、2.61°）；
   table_001 最大 0.33°、table_002 最大 0.64°，都不提醒。
3. 異常停止（重播 log）：run_20261221_235346 停在 44,000 步（1 小時 23 分處）；table_001 的 3 次完整訓練、
   room_001 的短測試與執行中的完整訓練（到 11 萬步）都沒有觸發。
4. 標定板（唯讀，沒有另外產生 align run）：抽 300 張只找到 3 張 → 擴大搜尋，全部 4,069 張找到 48 張，
   每張的角點數和已通過的 run_20261221_233641 相同。
5. 中途存檔：只用假的 gsplat 測過；**實際的短訓練還沒做**，等 GPU 空閒。

### 5.31 M11 計劃書：一個網站做完所有事（2026-12-23；**使用者同意：「同意，都照建議進行，開始做三種風格樣稿」**，五項都選 (a)）

**目標**（使用者，2026-12-23）
- 「我期望未來使用者能夠直接透過網站做處理所有事情，包括訓練、瀏覽等內容」
- 「網站要盡可能設計得好看且精美」

**完成的標準**：一個沒用過終端機的人，從 Pi 錄完影之後，只用網站就能建立場景、訓練、看懂結果、發布，
中間出問題時知道發生什麼事、下一步要做什麼。

#### A. 現況
| 工作 | 舊網站（`gs3d serve`，8090） | 新網站（預覽版，8091） | 還缺什麼 |
|---|---|---|---|
| 從 Pi 下載錄影 | 有 | 只能看已下載的 | 搬到新網站 |
| 建立場景 | 有，要改 YAML | 沒有 | 表單，不用碰 YAML |
| 訓練前檢查 | 沒有（執行後才知道） | 只比對標定 | 亮度、清晰度、標定板 |
| 重建、排程 | 有，要懂步驟與 `--set` | 有（M10c-1），**還沒實際跑過一次** | 實測；第一次重建也能從這裡開始 |
| 看進度 | log 為主 | 白話進度 | 途中的品質、曲線 |
| 看結果 | 檢查表、數字 | 比較圖、數字、版本 | 哪裡清楚、哪裡糊 |
| 瀏覽 3D | 舊檢視器 | 地圖、傳送、走動 | 地點編輯、封面（原 M10c-2） |
| 發布 | 有 | 沒有 | 搬到新網站 |

**兩個實際發生的問題，網站要能提早告訴使用者**
- room_001 的平均分數看不出「離標定板越遠越糊」，是使用者實際走過才發現的：地板的高斯從 0–1 m 的 2,004 顆/m²、8 mm，
  到 3–4 m 變成 281 顆/m²、27 mm（train run_20261222_062735 的清理結果）。
- 鏡頭在錄影途中移位（第 5.29 節）、畫面偏暗，都是花了很多小時計算之後才知道。

#### B. 頁面
上方選單由 7 項減為 4 項，每一項對應使用者想做的事：

| 選單 | 內容 | 合併的現有頁面 |
|---|---|---|
| **探索** | 場景展示、3D 瀏覽、挑戰、原理 | 探索、挑戰、原理 |
| **我的場景** | 每個場景一頁：狀態、版本、品質、發布 | 結果、版本 |
| **新增** | 一步一步建立場景 | 建立、資料 |
| **工作** | 執行中、排隊、完成、失敗；伺服器狀態 | 排程 |

「設定」（右上角）：Pi 連線、標定、參數說明、外觀、時區；「進階」：檢查表、log、YAML、單一步驟（保留舊網站的全部功能）。

**場景頁**是新的中心：最上面是大圖與「進入 3D」；下面依序是「現在的狀態與下一步」、品質地圖、實拍比較、版本、發布。

#### C. 新增場景的流程
```
① 選錄影 → ② 自動檢查 → ③ 描述場景 → ④ 選品質 → ⑤ 確認並開始 → ⑥ 看結果 → ⑦ 發布
```
1. **選錄影**：Pi 與伺服器上的錄影放在同一個清單（縮圖、時間、長度、大小）；沒下載的按一下就下載。可以選多段。
2. **自動檢查**：只用 CPU，抽樣解碼，預計一兩分鐘內。每項用「良好 / 注意 / 不能用」加一句建議：
   | 檢查 | 看什麼 | 不好時的建議 |
   |---|---|---|
   | 亮度 | 平均亮度、過暗的比例 | 多開燈 |
   | 清晰度 | 模糊的比例（同 preprocess 的 `lap_var`） | 走慢一點 |
   | 標定板 | 幾張看得到、分布在哪幾段 | 開頭、中途、結束都拍 |
   | 鏡頭 | 標定時間是否相符；中途拍到標定板時，比較鏡頭之間的角度 | 鎖緊、重新標定 |
   | 錄影 | 掉幀、電壓不足、長度 | 換電源、重錄那一段 |
   - 沿用現有的檢查定義；沒有現成門檻的項目（例：亮度分級）先只列數字，累積幾份錄影後再由使用者決定標準。
   - 「注意」可以繼續；「不能用」只用在現有的必要條件（例：標定不符），並說明原因。
3. **描述場景**：名稱、桌上物品或教室、一句說明；物品可以填實際尺寸。其餘設定由範本帶入，產生場景檔時沿用 M8c 的驗證與備份。
4. **選品質**：快速預覽、標準，並顯示預估時間與硬碟用量。
   - 「精細」先不提供：第 5.25 節的 500 / 850 張比較、room_001 的 3 萬 / 60 萬步比較，都沒有證明多花時間會明顯變好。
     room_001 的 A、B 測試若找到有效的設定，再加入。
   - 進階參數收在「更多設定」，沿用 M10c-1 的表單與說明。
5. **確認並開始**：列出要做什麼、大約何時完成；可以指定開始時間。
6. **看結果**：完成後先看品質地圖與新舊比較，再決定「使用這個版本」。
7. **發布**：預覽發布的網頁 → 確認 → 發布；顯示網址與 QR code，可以下架前一版換回舊版（沿用 M8d，不自動發布）。

中途離開可以接著做：進度存成草稿（`workspace/drafts/`）。

#### D. 看懂訓練與結果
**訓練中**
- 8 個步驟（匯入到匯出）的進度列、已用時間、預計完成的**時刻**（台灣時間），不只寫剩餘小時數。
- 訓練曲線（誤差、高斯數），加上 25%、50%、75% 的品質（第 5.30 節的 `progress_eval`）。
- 別人也在用顯示卡時說明「速度可能變慢」，只顯示用量，不顯示對方的指令。
- 失敗時：發生什麼事、有沒有可用的模型、建議的下一步、一鍵用建議的設定重排；原始訊息收在下面。
- 完成或失敗時瀏覽器通知（要先允許；網站要開著）。

**品質地圖**（新）
- 在俯視平面圖上，把場景分成小格，用顏色表示「細緻 / 普通 / 粗糙 / 資料不足」。點一格可以看原因與那個位置的 3D 畫面。
- 每一格的依據，都由現有的 run 計算，不改重建流程：
  | 數字 | 來源 | 意義 |
  |---|---|---|
  | 高斯的密度與大小 | cleanup 的 `cleaned.ply` | 模型畫得多細 |
  | 看得到這一格的照片數、距離、角度範圍 | align 的相機位置與可走範圍 | 拍得夠不夠 |
  | 附近測試照片的誤差 | train 的對照圖 | 和實拍差多少 |
- 「粗糙」再分成兩種建議：照片夠但模型粗 →「調整訓練設定」；照片少或太遠 →「補拍這裡」，並在地圖上標出來。
- **先驗證再上線**：地圖判為粗糙的區域，附近測試照片的誤差要確實比較大；room_001 要看得出離板子越遠越粗糙。
  對不上時不使用這個分級。分級的標準由資料算出後給使用者決定，不當成通過或未過的門檻。

**版本比較**：同一個視角左右滑動比較兩個版本；兩邊的相機同步移動。3D 同時載入兩個模型較吃記憶體，手機改用靜態圖。

#### E. 外觀
- **M11a 先做三種風格的樣稿**，內容都用同一批真實資料，做首頁、場景頁、工作頁三個畫面，由使用者選一種：
  | 風格 | 特色 | 適合 |
  |---|---|---|
  | 展場 | 深色、3D 畫面占滿、文字很少 | 期末展示、第一印象 |
  | 圖錄 | 淺色、大標題、像作品集的排版 | 閱讀、說明成果 |
  | 測繪 | 平面圖、格線、尺寸標示為主視覺 | 突顯本專題是「量得到」的 3D |
- 共用規則：一套間距、字級、圓角、顏色與動畫，寫成 CSS 變數；3D 與照片是主角，介面顏色保持安靜。
- 展示頁可以華麗，工作頁以清楚為先；兩者用同樣的元件。
- 首頁的 3D 等使用者點選或畫面閒置時才載入，先顯示靜態圖，避免開啟很慢。
- 淺色、深色、手機都要完整；鍵盤可操作、對比符合 WCAG AA、「減少動態效果」時關閉動畫。
- 狀態不只用顏色表示，一律加圖示或文字。

#### F. 技術
- 沿用 Flask 與原生 ES module，不加前端建置工具；後端沿用既有的下載、場景檔、排程、部署模組，**不另外寫一份**。
- three.js 與 GaussianSplats3D 改放在專案內（保留授權文字），版本不變（0.160.0、0.4.7）：現在從 CDN 載入，會場沒有網路時 3D 打不開。
- 時間在伺服器與檔案中照舊存 UTC，畫面依瀏覽器的時區顯示。
- 新模組（暫名）：`webui/intake.py`（訓練前檢查）、`webui/quality_map.py`（品質地圖）、`webui/drafts.py`（草稿）。
  計算結果放 `workspace/cache/`，可以隨時重算。
- **安全**：照舊只聽本機、只能執行固定種類的指令、POST 要 `X-Gs3d: 1`、不提供刪除 run 與原始資料。
  發布到 GitHub Pages 的只有瀏覽功能，沒有任何可以執行工作的介面。
- 不做：多人帳號、對外開放訓練、在瀏覽器裡訓練、手機 App。

#### G. 階段
| 階段 | 內容 | 使用者看得到的成果 |
|---|---|---|
| **M11a** | 三種風格樣稿；選定後做共用元件、首頁、場景頁、四項選單；3D 函式庫放進專案；當地時間 | 網站的新外觀 |
| **M11b** | 新增場景的流程：Pi 下載、自動檢查、場景表單、草稿；第一次重建由網站排程 | 不開終端機就能開始訓練 |
| **M11c** | 工作頁的曲線、失敗說明、通知；品質地圖；版本左右比較 | 知道哪裡糊、該怎麼改善 |
| **M11d** | 地點編輯、封面、發布；「進階」補齊舊功能；切換成正式網站、整套檢查與 parity、文件 | 只剩一個網站 |

- 取代原本的 **M10c-2** 與 **M10d**（內容併入 M11c、M11d）。
- 每個階段都由使用者在瀏覽器看過才做下一個。舊網站在 M11d 驗收前一直保留。
- 訓練或測試執行中只新增檔案，不改流程會載入的程式；要改的部分等執行完再做。

#### H. 驗收
1. 每個階段：單元測試、ruff、mypy；M11d 另外跑 parity。
2. M11a：電腦與手機寬度、淺色與深色都看過；拔掉外部網路後 3D 仍能開啟。
3. M11b：用一段已下載的錄影，只用網站建立新場景並以「快速預覽」跑到完成。全程不開終端機。
4. M11c：room_001 的品質地圖和第 A 節的距離分析一致；故意用一次失敗的紀錄，說明要正確。
5. M11d：請一位沒參與專題的人，依畫面完成「進入教室 → 找到指定地點 → 說出哪裡比較糊」，記錄卡住的地方。

#### I. 需要使用者決定（建議值寫在前面）
1. 使用對象：(a) 訓練與管理只給自己用，對外只公開瀏覽（建議；不需要帳號） (b) 開放組員登入操作（要加登入、權限、HTTPS，另寫計劃）
2. 外觀：(a) 先看三種風格的樣稿再選（建議） (b) 現在就指定一種
3. 順序：(a) M11a → b → c → d（建議） (b) 先做 M11c 的品質地圖，直接幫助改善教室
4. 資料來源：(a) 只收 Pi 的錄影（建議；有標定、時間與檢查紀錄） (b) 也可以上傳手機影片（沒有標定，尺寸準確度沒有驗證過，要另外開發）
5. 刪除：(a) 網站不能刪除重建結果與錄影（建議，同現在） (b) 可以移到回收區，保留 30 天

決定：五項都選 (a)（使用者 2026-12-23：「同意，都照建議進行，開始做三種風格樣稿」）。

#### K. 正式風格：掃描（2026-12-23 使用者決定）
- 使用者：「特效很棒，請把掃描定為正式風格」「我希望每頁都能像首頁往下切換的流暢感」。
- 其他三種風格不再使用；樣稿資料夾只留「掃描」，網址改為 `#home`、`#scene`、`#work`。
- **每一頁都用同一種捲動**（`samples/flow.js`）：一頁分成幾段，每段占滿一個畫面，靠近時自動對齊；右側有章節，
  捲到哪一段，背景就換成對應的畫面。之後做的頁面（新增、設定）也照這個規則。
  | 頁面 | 段落（背景） |
  |---|---|
  | 首頁 | 開始（環繞）、尺寸（俯視與外框）、地點（站到現場）、場景 |
  | 場景 | 概況（環繞）、比較（調暗）、清晰度（俯視，點雲依離標定板的距離上色）、地點（站到現場）、版本（調暗） |
  | 工作 | 進行中、最近完成、伺服器（弧線） |
- **點雲全站共用一個**：換頁時不重新載入，相機從目前位置移過去；工作頁停止繪製點雲。
- 工作頁每 5 秒只更新段落裡的內容，不影響捲動位置。
- 場景頁的平面圖改成從上方看的真實點雲；檢視器裡的地圖不變。
- 比一個畫面高的段落（手機、內容多時）照一般方式捲動，不強制對齊。
- **搬到正式頁面**（使用者 2026-12-23：「捲動很順，請把這套外觀搬到正式頁面」）：
  - 選單 4 項；原有功能與網址都保留，沒有改後端與 API：
    | 選單 | 網址 | 段落 |
    |---|---|---|
    | 探索 | `#/` | 開始、尺寸、地點、場景、挑戰、累計 |
    | 我的場景 | `#/results/<場景>` | 概況、比較、清晰度、地點、版本、花費時間、每一步、訓練紀錄 |
    | 新增 | `#/build/<場景>` | 錄影、品質、參數、確認 |
    | 工作 | `#/queue` | 進行中、接下來、紀錄、伺服器 |
    | （頁尾、頁內連結） | `#/how`、`#/play`、`#/data`、`#/params` | 原理每一步一個畫面；資料每個場景一個畫面 |
  - 挑戰是單一畫面的遊戲；參數說明是查詢用的長清單，照一般方式捲動。
  - 每個場景用自己的點雲當背景。桌面場景放大 8 倍來畫，滑鼠旁的距離仍是實際距離。
  - 「清晰度」改由瀏覽器從目前的 `.splat` 計算：地板上下 5 公分內、不透明度 > 0.5 的高斯，取最長軸的中位數，依離標定板的距離每公尺一組，
    少於 200 顆的不列。算法和第 A 節不完全相同，數字可能略有差異。
  - 場景名稱取說明文字中括號前面的部分，不再寫死。
  - 目前只有深色（背景是點雲）；第 E 節的淺色版先不做，由使用者決定。
  - 檔案：新的 `flow.js`、`world.js`；`cloud.js`、`effects.js` 由使用者從 `samples/` 移過來，再刪除 `samples/`。
  - 之後完成：檢視器本身的外觀（L）、3D 檢視器的函式庫放進專案與當地時間（M）。

#### M. M11a 最後兩項：離線的 3D 函式庫、當地時間（2026-12-23；使用者：「繼續完成M11a」；待驗收）
- **3D 函式庫**放在 `web_next/vendor/`，版本不變（three.js 0.160.0、GaussianSplats3D 0.4.7），內容不修改：
  `three.module.js`、`OrbitControls.js`、`gaussian-splats-3d.module.js` 與兩份授權文字（`LICENSE.*.md`）。由使用者下載。
  - 不能放在名為 `build/` 的資料夾：倉庫的 `.gitignore` 會略過。
  - 舊檢視器 `web/` 不改，M11d 切換時移除；匯出 `site/` 時要一起複製 `vendor/`，也在 M11d 做（現在匯出的仍是舊檢視器）。
- **當地時間**：紀錄檔照舊。伺服器記的時間沒有時區（這台是 UTC），所以 `/api/` 的回應加上標頭 `X-Gs3d-Utc-Offset`
  （伺服器時區和 UTC 差幾秒），由 `dom.js` 的 `when()` 換算成瀏覽器的時區。
  - 拍攝與標定時間由 Pi 記錄，Pi 用的是台灣時間（標定檔記 12-19 16:07，伺服器在 12-19 09:36 UTC 已經用它匯入），
    所以照原樣顯示：`shotTime()`。
  - run 名稱（`run_日期_時間`）仍是伺服器時間；檢視器「關於」的製作日期取自匯出檔，也仍是伺服器的日期。
- **清掉 p5b_test**（使用者：「這個要刪掉吧?」）：M9a 驗收用的 6 組照片，場景檔註明驗收後可刪。刪除場景檔；
  照片與 run 移到 `workspace/archive/p5b_test/`，不再出現在網站，需要時可以移回。
- 驗收：關掉外部網路後 3D 仍能開啟；工作頁的時間和自己的電腦一致；單元測試、ruff、mypy。

#### N. M11b 細節：從錄影建立場景（2026-12-23；使用者：「然後開始做M11b」；M11a 驗收通過：「網站正常」；使用者看過：「網站正常」，單元測試 843 個、ruff、mypy 通過；**實際建立一個場景並跑完快速預覽、Pi 下載，還沒驗收**）
- **頁面** `#/new`，四段：選錄影 → 檢查 → 描述 → 建立。建立後接到現有的 `#/build/<場景>`（品質、參數、確認、排程），
  後半段不另寫。「新增」沒有指定場景時，最上面是「用錄影建立新場景」。
- **選錄影**：伺服器上的錄影依場景資料夾分組，一次用同一組的一份或多份；下面列出 Pi 上還沒下載的，按一下下載（一次一份）。
  `pi.host` 還沒設定時說明要改哪一行（共用設定不能從網頁改，M8 決定 6）。
- **檢查**（`webui/intake.py`，只用 CPU，在網站的背景執行緒）：每份錄影平均抽最多 240 張。
  | 項目 | 判斷 |
  |---|---|
  | 錄影 | 掉幀 > `ingest.video.max_drop_ratio`、有警告（例：電壓不足）、沒有正常結束 → 注意 |
  | 標定 | 伺服器上沒有拍攝當時的那一份標定 → 不能用；沒有紀錄 → 注意 |
  | 標定板 | 看得到（角點 ≥ `align.min_corners`）的影像少於 `align.min_views` 張 → 注意；另外列出開頭、中間、結尾各幾張 |
  | 鏡頭 | B0397：同一張裡 cam0 和另一顆都看到板子時，算出兩顆的角度，和標定比。判斷沿用 5.30 的 `rig_drift`、`moved_lenses`；組數不夠時只列數字 |
  | 亮度、清晰度 | 過暗、過曝、模糊的比例（`dark_mean_min`、`saturated_max_ratio`、`blur_abs_min`）。**只列數字**，沒有分級標準 |
  - 結果存 `workspace/cache/intake/<場景>/<錄影>.json`（與一張縮圖），錄影的大小變了就重新檢查。
- **描述**：名稱、物品或教室、說明、物品尺寸（選填）；教室另外問「標定板離地板多高」。
  - 名稱預設是錄影的場景名稱。ingest 要求兩者相同，所以用別的名稱時，在 `incoming/<新名稱>/` 建立同一批檔案的硬連結（不佔空間），
    只有 `session.json` 是新的：`scene` 改成新名稱，另記 `copied_from`。原本的錄影不動，ingest 的檢查也不改。
  - B0397 的錄影帶入 `preprocess.video.max_per_cam`：物品 500、教室 1200（同 table_002、room_001；範本的預設是給 2 顆相機的）。
  - 標定板不在地板上時帶入 `evaluate.table_y_m` = −（高度 + 板厚）、`crop_auto.room_y_min_m` = 再往下 0.18 m（同 room_001 的差距）。
- **草稿**存在瀏覽器（`localStorage`），不建 `workspace/drafts/`：內容只有幾個欄位，檢查結果本來就存在伺服器。
- **時間**：第一次重建沒有過去的紀錄，改列同類型場景實際花的時間當參考，不推估。
- 第一次重建完成後照舊不自動採用，場景頁提示先看過再按「使用這個版本」。
- 驗收：單元測試、ruff、mypy；檢查一份 room_001 的錄影；用 table_002 的一段錄影以新名稱建立場景，以「快速預覽」跑到完成，全程不開終端機
  （啟動網站除外）。Pi 下載等 `pi.host` 設定後再驗收。

#### O. M11c 細節：看懂訓練與結果（2026-12-23；使用者：「然後開始做M11c」）
分兩批。第 D 節規定品質地圖要先驗證，所以地圖的頁面等使用者看過驗證數據、決定分級後才做。
| 批次 | 內容 | 狀態 |
|---|---|---|
| **c-1** | 訓練曲線、預計完成時刻、失敗說明與重排、通知、版本比較；品質地圖的**計算與驗證** | 程式已寫，待驗收 |
| **c-2** | 品質地圖的分級與頁面 | 分級已同意；程式已寫，待驗收 |

- **訓練曲線**（`webui/progress.py`）：
  - 從 `logs/gsplat_train.log` 讀誤差（loss）與點數，誤差每 1/240 的步數取平均。只讀新增的部分：60 萬步的 log 有 118 MB。
  - 兩張圖分開畫，不用雙座標軸。有中途評估時列出 25%、50%、75% 的品質。
- **預計完成的時刻**：目前這一步的剩餘時間，加上後面各步過去的耗時（同建立頁的預估）。
  - 訓練用「已用時間 ÷ 已完成的步數」推算，不用 tqdm 的瞬間速度（同一分鐘內會在 12.2 與 12.8 小時之間跳動）。
  - 其他步驟用過去的耗時減掉已經過的時間；超過過去的耗時、或沒有紀錄時，不顯示時刻，不猜。
- **別人也在用顯示卡**：以程序的擁有者判斷，只顯示用了多少記憶體；程式名稱不再送到網頁。
- **失敗說明**（`webui/failures.py`，頁面 `#/problem/…`）：發生什麼事、有沒有可用的模型、建議、重新排入、原始訊息。
  | 判斷依據 | 說明 | 建議的設定 |
  |---|---|---|
  | log 最後一次重新配置有超過 90% 的點失效，或 train 的「高斯已經失效」 | 模型壞掉 | 換成 `bilagrid_aa`（已經是時不建議） |
  | `loss=nan` | 訓練發散 | 同上 |
  | `CUDA out of memory` | 顯示卡記憶體用完 | 不改設定；先確認別人沒有在用 |
  | `No space left on device` | 硬碟滿了 | 不改設定；先清出空間 |
  | 結束碼 −9、137 | 被系統強制結束，通常是主記憶體不足 | 不改設定 |
  | 必要條件未過 | 用 `phrases.py` 的說明 | 不改設定 |
  | 其他 | 寫明「沒有對應的說明」，附原始訊息 | 不改設定 |
  - 先判斷模型壞掉再判斷記憶體：room_001 的 run_20261221_235346 兩者都有，原因是前者。
  - 排程的工作從失敗的那一步接著跑；終端機跑的，用目前的版本從那一步開始建立一個新的工作。
- **通知**：網站開著時才有，每 30 秒看一次；排程的工作結束、終端機的訓練結束或步驟出錯時通知。
- **版本比較**（`#/compare/<場景>/<A>/<B>`）：
  - 3D：兩個檢視器疊在一起，拖曳分界；檢視器加上 `pair=1`，用 `postMessage` 同步相機，只接受同一個網站的訊息。電腦才有。
  - 照片：兩個版本都沒有拿來訓練的同一張照片，依原始檔名配對；手機也能看。
- **品質地圖的計算**（`webui/quality_map.py`，`python -m gs3d_pipeline.webui.quality_map <場景>`）：
  - 教室 0.5 m 一格、物品 5 cm 一格；教室只看地板到 2 m 高。結果存 `workspace/cache/quality/<場景>/<export run>.json`。
  | 數字 | 算法 |
  |---|---|
  | 點的大小、密度 | `cleaned.ply` 中不透明度 > 0.5 的高斯：最長軸的中位數、每平方公尺的顆數 |
  | 照片數、距離、角度範圍 | 用 COLMAP 稀疏點的觀測紀錄：一張訓練照片在這一格有 3 個以上的點才算看得到，**已排除被擋住的** |
  | 和實拍的差異 | 測試照片中看得到的稀疏點位置：1 − SSIM 的對比與結構項。不比亮度，因為每張照片的曝光不同 |
  | 細節保留 | 同一位置，模型的明暗變化量 ÷ 照片的；1 = 一樣清楚，越小越糊 |
  - 印出的驗證：離標定板的距離表（對照第 A 節）、每個數字和「差異」「細節保留」的等級相關、依點的大小分四等份後的差異。
  - 限制：稀疏點都在有紋理的地方，白牆這類沒有紋理的地方資料少；會標成資料不足，不判斷。
  - 用 CPU（NumPy、OpenCV）：不影響執行中的訓練。
- 驗收 c-1：單元測試、ruff、mypy；room_001 的失敗紀錄說明正確；兩個版本可以同步走動；執行 `quality_map` 後由使用者看數據。
- **驗證結果**（room_001，版本 run_20261223_032542，452 格，224 格有測試照片的數字）：**第 D 節原訂的條件沒有通過**。
  - 「和實拍的差異」與點的大小幾乎無關（等級相關 0.04），而且離標定板越遠越小（0.275 → 0.10），和實際走過的感受相反。
    可能的原因：照片多半從遠處拍，模型粗一點在照片裡也看不出來。所以**不用差異分級，也不放進頁面**。
  - 「點的大小」方向正確：分四等份的細節保留是 0.65、0.58、0.53、0.34；大於 30 mm 的格子在 1 m 內占 17%、3–4 m 占 75%、
    6–7 m 占 84%（只算模型有 20 個點以上的格子）。
  - 點大於 50 mm 的 107 格中，71 格的照片不到 50 張。
- **分級**（2026-12-23；使用者：「同意，照建議分級，開始做品質地圖頁面」）：代表模型畫得多細，不是和實物的誤差，也不是門檻。
  | 等級 | 點的大小 | room_001 的格數 |
  |---|---|---|
  | 細緻 | < 15 mm | 54 |
  | 普通 | 15–30 mm | 68 |
  | 偏粗 | 30–50 mm | 77 |
  | 粗糙 | ≥ 50 mm | 107 |
  | 資料不足 | 這一格不到 20 個點 | 146 |
  - 偏粗、粗糙的建議：照片不到 50 張 →「補拍這裡」（註明也可能是表面沒有紋理）；50 張以上 → 調整訓練設定，或檢查那段錄影。
  - 界線只由 room_001 決定。物品場景的尺度不同，只用顏色顯示相對的大小，不分級、不給建議；等 table_002 算過再決定。
- **c-2 頁面**：「我的場景」新增一段「品質地圖」（`app_next/quality.js`），用目前採用的版本。
  - 俯視圖：藍（細）到橘（粗），資料不足用斜線，建議補拍的格子加圓點；標出標定板、距離圈、房間外框。
  - 點一格（或方向鍵移動）看數字、建議，並可以「到 3D 看這裡」（檢視器新增 `look=x,z`）。另有各距離的格數表。
  - 還沒算過時按「開始計算」：以另一個程序執行 `quality_map`，一次一個，只用 CPU。結果檔不存等級，讀取時才分，改界線不用重算。
- 驗收 c-2：單元測試；room_001 的格數和上表相同；點外圍的粗糙格子能到 3D 對應的位置。

#### L. 3D 檢視器的新外觀（2026-12-23；使用者：「開始做3D檢視器的新外觀」；使用者看過：「檢視器正常」）
- 只改 `web_next/` 的介面。移動、擋牆、傳送、環繞、探索紀錄、模型的畫質與載入方式都不變；舊檢視器（`web/`）與 `base.css` 不動。
- 顏色、斜切按鈕、窄體數字、游標和網站相同。準星不搬過來：走動時會遮住畫面，也多一份繪製負擔；鎖定滑鼠時中間是四角框。
- 載入畫面：大的百分比與雷達圈；完成時從畫面中心往外打開。
- 地圖：加上離標定板的距離圈（空間每 1 公尺、桌面每 10 公分），沒去過的地點是藍色、去過的是橘色。
- 左下多一行「離標定板」的目前距離。
- 特效沿用網站的開關（瀏覽器的 `gs3d.effects`），檢視器的「設定」也能改；「減少動態效果」時固定關閉。
- 檢視器匯出後會單獨放到 GitHub Pages，所以不引用 `app_next/` 的檔案。
- 不在這一步：three.js 與 GaussianSplats3D 放進專案。

#### J. M11a 第一步：風格樣稿（2026-12-23；已選定「掃描」，見 K）
- 位置：`src/gs3d_pipeline/webui/app_next/samples/`（`index.html`、`samples.js`、`common.css` 與三個風格的 CSS）。
  只新增檔案，由現有的預覽伺服器提供：`http://localhost:8091/app/samples/index.html`。選定後移除這個資料夾。
- 三種風格 × 三個畫面（首頁、場景、工作），網址 `#stage|catalog|survey/home|scene|work`，下方有切換列。
- 內容都讀實際資料；「哪裡清楚，哪裡模糊」先用第 A 節的 4 圈距離，不是正式的品質地圖。
- 樣稿還沒有：淺色與深色兩套、3D 函式庫放進專案、「新增」頁。展場只做深色，圖錄、測繪只做淺色，選定後再補另一套。
- **第四種「掃描」**（2026-12-23；使用者：「我期望網站看起來有科技感」，並提供原神、Unreal Engine 5、鳴潮、ROG Phone 9 的網站）：
  - 背景是教室**真實的點雲**（`cloud.js`，WebGL2，讀現有的 `room_001.splat`，不用 CDN），從標定板往外一圈一圈出現；
    捲到「尺寸」「地點」時相機移到對應的位置，點地點會走過去。
  - 借用的手法：ROG 的斜切造型、特大的規格數字、側邊章節；鳴潮的深色底與細弧線（這裡的圈 = 離標定板 1–5 公尺）；
    原神的全螢幕場景與動態。沒有使用它們的圖片、字型、商標或程式碼。
  - 查看範圍：ROG 讀到完整內容與樣式；鳴潮、原神只讀到樣式與主視覺圖（內容由 JavaScript 產生）；Unreal 拒絕自動讀取（403），沒有參考到。
  - 使用者選定方向（2026-12-23：「我覺得現在的叟苗風格很棒，但是我感覺背景過於單調，我希望你可以加入一些背景特效」
    「另外滑鼠換成特殊造型」）。加入的特效：
    - 首頁：每 8 秒一道從標定板往外的掃描波、地面的雷達掃描線與刻度、微粒、背景光；滑鼠附近的點會亮起並讓開，
      點地板會發出波紋，鏡頭隨滑鼠輕微移動。
    - 場景頁、工作頁：往外擴散的弧線（`effects.js`）；伺服器在訓練時波比較快、比較亮。
    - 游標：斜切的箭頭（CSS `cursor`，由系統繪製，不會延遲）加上跟隨的準星；指到按鈕時框住按鈕，
      首頁指到地板時顯示離標定板幾公尺。
    - 右上角「特效」可以關閉（記在瀏覽器）；「減少動態效果」與觸控裝置不啟用；畫得太慢時自動降低解析度。
    - 數字鍵 1–9 直接到地點。
  - 不支援 WebGL2 時改用靜態圖；「減少動態效果」時不播放掃描與旋轉。
- 使用者已在瀏覽器看過「掃描」與特效並選定；K 搬到正式頁面後也看過（2026-12-23：「我看過了，網站正常」），
  網站單元測試（`test_webui_next.py`、`test_webui_next_pages.py`）沒有失敗項目。手機寬度、加入排程的實際操作還沒有確認。

### 5.32 park_001、park_002：重建腳本（2026-12-23；使用者：「請你撰寫一個腳本，用於重建兩個新數據集」；待執行）

**定位**：專題的附帶內容，主軸是教室（使用者 2026-12-23），所以不改程式、門檻與參數預設值，也不為它們調整參數。

**資料**（B0397 錄影，profile object，掉幀 0；檔案大小與 Pi 的 `session_summary.json` 相同）

| 場景 | 段 | 長度 | 4 合 1 影格 |
|---|---|---|---|
| park_001 | 20261221_122909、20261221_123141 | 145 + 538 秒 | 726 + 2,690 |
| park_002 | 20261221_124214、20261221_125300 | 588 + 351 秒 | 2,941 + 1,758 |

**標定**：用 `rig_history/rig_20261219.yaml`，和 session.json 記錄的標定時間相同。錄影前 12/21 另外做的標定外參沒有通過、
沒有寫入 rig.yaml，不使用。錄影不用 rig 外參（`use_rig: false`），外參偏移只會出現警告；內參固定用 12/19 的值。

**設定**（`configs/scenes/park_001.yaml`、`park_002.yaml`）
- `type: room`：`outdoor` 目前和物品的處理相同，自動裁切框只到 1 公尺高，會切掉樹與周圍；`room` 用全部稀疏點的範圍，
  網頁也能走動。副作用：evaluate 會列出「房間」尺寸，在戶外沒有意義。
- `max_per_cam: 500`（共約 2,000 張，每張平均間隔約 1.4 / 1.9 秒）：同 table_002 的結論（第 5.25 節）。
- `crop_auto.room_xz_percentile: [2, 98]`（預設 0.5–99.5）：戶外遠處的點會讓框和平面圖格點過大。
- `crop_auto.room_y_min_m: -1.0`（預設 −0.05）：地面可能有高低差，標定板也可能不在地面上。
- 其他同教室範本（`bilagrid_aa`）。

**腳本** `scripts/rebuild_park.sh`：`check`（只檢查）、`run`（依序重建，做過的場景自動接續）、`status`。
一個場景停止時繼續下一個，最後列出結果；記錄在 `workspace/park_logs/`。

**未知**：錄影中有沒有標定板。沒有拍到板子時 align 會停止（必要條件「三角化角點數」），前面的 sfm 仍可用，
再決定如何定尺度與方向。

### 5.33 計劃書：把地板壓平（2026-12-23；使用者：「可以，請你先寫「把地板壓平」的計畫書」；**使用者同意：「同意，四項都照建議進行」**，四項都選 (a)）

**目標**：room_001 部分地板被重建在實際地板下方，走過去像凹陷（使用者：「入口很明顯」）。清理時把這些點移回地板高度，
不重新訓練。只修正高度，地板不會因此變清楚。

#### A. 現況（room_001，train run_20261222_062735、cleanup run_20261223_121625）
- **真正的地板是平的**：以 align 的稀疏點擬合平面（0.5 m 格的中位數，180 格），傾斜 0.31°、殘差 RMS 0.7 cm、最大 1.9 cm。
- **訓練出來的地板**：俯視 20 cm 格點估計，16.8% 的面積低 15 cm 以上，最深約 58 cm（高腳桌旁的角落）；
  低於地板 5 cm 以上的點 28,326 顆，96% 不透明，所以大部分是地板本身，不只是燈的倒影。
- **原因**：這些地方多半只從一側、低角度拍到（5 m 內、在畫面中的照片，不考慮遮擋；方向集中度 1 = 全部同方向、0 = 四面八方）：

  | 位置（x, z） | 照片 | 平均仰角 | 方向集中度 |
  |---|---|---|---|
  | 高腳桌旁角落（2.5, −4.3） | 138 | 21° | 0.88 |
  | 入口（2.5, 3.7） | 136 | 26° | 0.74 |
  | 書櫃（3.5, 4.7） | 40 | 19° | 0.90 |
  | 正常的地板（−0.5, 0.7） | 961 | 25° | 0.05 |

  只有同一側的照片時，地板放高或放低，照片看起來都差不多，訓練分不出來。

#### B. 做法（新模組 `core/floor.py`）
1. **找地板平面**：用 align run 的稀疏點（`evaluate.table_y_m` 上下 8 cm），分格取中位數後最小平方擬合，去掉離群的格再算。
   格數 < 30、殘差 RMS > 2 cm 或傾斜 > 2° 時不壓平，只警告（代表地板不是平面，或高度設錯）。
2. **選點**：裁切框內、低於平面 3 cm 以上的高斯。高於平面的點（桌腳、椅腳、牆）一律不動。
3. **沿視線移到地板**，不是直接往上移：
   - 取看得到該點的照片位置（5 m 內、在畫面中），依距離加權平均成一個代表位置，把點沿「代表位置 → 點」的線移到地板平面。
   - 理由：低 30 cm、仰角 20° 時，直接往上移會讓花紋和影子在畫面上偏約 80 cm；沿視線移動時，從原本的方向看過去位置不變。
   - 四面八方都有照片的地方，代表位置接近正上方，結果自然等於往上移。
4. **形狀**：整顆沿同一條視線投影到地板，厚度改成 5 mm；從代表位置看過去的大小與形狀不變。顏色、不透明度不變。
   - 寫程式前的檢查（2026-12-23）：低 15 cm 以上的點，43% 的垂直厚度（σ）超過 3 cm、20% 超過 6 cm（正常地板平均 0.6 cm）。
     原本寫的「只移動中心、等比例縮小」會讓它們凸出地板，所以改成連形狀一起投影。
   - 視線太低（< 15°）時，形狀以 15° 計算，避免被拉得太長。
5. **保留前後順序**：原本上下重疊的點不壓在同一高度，依原本的深度排在平面下 3–5 cm（原本寫 0–2 cm；
   平面下 3 cm 以內的點不移動，排在它們後面才不會前後顛倒、顏色混在一起）。
6. **範圍**：只處理相機活動範圍（1–99 百分位）外擴 1 m 以內的點，窗外與玻璃牆外的不動。沒有照片看到的點直接往上移。

#### C. 放在哪裡
- cleanup 的「裁切」之後、「不透明度」之前。新參數（`params.cleanup`）：
  `flatten_floor: false`（預設關閉）、`flatten_min_depth_m: 0.03`。只有場景 `type: room` 能開啟，其他類型開啟時報錯。
- 預設關閉時，所有場景的輸出與現在完全相同（box_001 的 parity 不變）。
- `room_y_min_m: -1.5` 要保留：先留住偏低的點，才有東西可以移。

#### D. 輸出與檢查
- `filter_steps.csv` 多一列「壓平地板」（刪 0 顆、移動幾顆、PSNR）；stats 新增 `floor`（平面、移動數、移動距離的分布、
  壓平前後偏低面積的比例）。
- 新的檢查圖 `floor_check.jpg`：從人眼高度（1.5 m）看偏低最嚴重的 3 處與入口，左邊壓平前、右邊壓平後。
  測試照片都是從原本的角度拍的，看不出凹陷，所以需要這張圖。
- 新檢查「地板平整」：低於平面 15 cm 以上的面積比例，**只警告**，不擋流程。

#### E. 檔案
- 新增：`core/floor.py`、`tests/unit/test_core_floor.py`、`tests/gpu/test_gpu_floor.py`（GPU 與 CPU 結果相同）。
  **已寫好，測試通過（2026-12-23，使用者授權 Claude 執行：單元 15 項、GPU 1 項、ruff、mypy）**；下面的修改等 park 跑完。
- 接上時要注意：壓平會把點沿視線拉長，之後的「尺度」過濾（最大軸長 0.5 m）可能多刪一些，要列出數量。
- 修改：`steps/cleanup.py`、`config/schema.py`、`configs/params.yaml`、`configs/param_help.yaml`、`configs/scenes/room_001.yaml`、
  `docs/steps/cleanup.md`、`docs/data_contracts.md`、CHANGELOG。
- 單元測試（合成資料）：平面擬合（含傾斜與離群點）；單側照片時，從代表位置投影回畫面的位置與大小不變；四周都有照片時約等於往上移；
  高於平面的點不變；前後順序不變；地板不平時不執行；關閉時輸出逐位元相同。

#### F. 驗收（room_001，`--no-latest`，不影響網站）
1. 偏低 15 cm 以上的面積：16.8% → 1% 以下。
2. 測試照片整張 PSNR 比不壓平（26.21 dB）下降不超過 0.3 dB。測試照片的角度和訓練相同，這項只確認沒有弄壞，不能證明變好。
3. 使用者看 `floor_check.jpg`：凹陷消失，桌腳、牆角、影子沒有明顯錯位或接縫。
4. 三項都通過才在 `room_001.yaml` 開啟並更新網站，再由使用者到入口走一次；任何一項不行就維持關閉。

#### G. 風險與限制
- 燈在地板上的倒影會變成畫在地板上的亮塊，走動時不會跟著移動。
- 代表位置沒有考慮遮擋（例如桌子後面的地板），那裡可能有小錯位。
- 不同方向的照片各占一部分的交界，可能出現接縫或小破洞；F 的檢查圖會看得到。
- 地板的清晰度不變；要變清楚仍需補拍朝下的照片。

#### H. 時程
- park 的重建執行中，不改既有的程式與設定（park_002 開始時會讀到）。`core/floor.py` 與它的測試是新檔案，沒有被引用，可以先寫；
  接上 cleanup 與改設定等 park 跑完。

#### I. 需要使用者決定
1. 移動方式：(a) 沿視線移到地板（建議） (b) 直接往上移：比較簡單，但花紋、影子會偏移
2. 開啟範圍：(a) 預設關閉，只有 room_001 通過驗收後開啟（建議） (b) 教室範本也一併開啟
3. 驗收標準：(a) 照 F（建議） (b) 只由使用者看圖決定
4. 何時開始：(a) 先寫新檔案與測試，其餘等 park 跑完（建議） (b) 全部等 park 跑完

### 5.34 計劃書：連線資訊不進 git（2026-12-23；使用者：「這些內容（比如ip）都千萬不可以push上github」；**待使用者同意**）

規則已寫進倉庫根目錄的 `CLAUDE.md`，兩個專案文件裡的 SSH 埠、帳號、主機名稱已換成佔位符。這一節是還要改程式的部分。

#### A. 現況
- `configs/pipeline.yaml` 受 git 追蹤，而程式與說明都請使用者把 Pi 的 IP 填進它的 `pi.host`：填了就會跟著 push。目前是 `null`，還沒有發生。
- 同一段的 `user`、`ssh_port` 是實際值，`tests/unit/test_adapters_pi.py` 也用同樣的值；這兩項已經在 GitHub 的歷史裡。

#### B. 做法
1. 新的本機檔案 `configs/pi.local.yaml`（`.gitignore` 的 `*.local.*`，不會上傳）放 `host`、`user`、`ssh_port`。
   只有 `gs3d pi` 與網站的下載功能讀它，**不併入** `load_config`：重建的 `config_used.yaml`、設定的 hash 都不會有連線資訊，
   換 IP 也不會讓既有的 run 被當成設定不同。
2. `configs/pipeline.yaml` 的 `pi` 只留 `web_port`、`data_root`、`timeout_s`；schema 刪除三個連線欄位。
   沒有本機檔案時照舊提示，訊息改成說明要建立哪個檔案、內容怎麼寫。
3. 測試改用範例值（`192.0.2.x`、`piuser`）；Pi 專案 `config/pi.yaml` 的註解也去掉帳號。
4. push 前自動檢查：倉庫根目錄的 `scripts/check_secrets.sh`，同一個檔案也能當 git 的 `pre-push` hook。
   有疑似的內容就擋下並列出內容；使用者自己 push 時也有效。hook 由使用者執行一次指令啟用（見腳本開頭）。

#### C. 檔案與驗收
- 改：`config/schema.py`、`adapters/pi.py`、`configs/pipeline.yaml`、`webui/app_next/create.js`、`webui/static/app.js`（提示文字）、
  `test_adapters_pi.py`、README、`docs/webui.md`、`docs/data_contracts.md`。新增：`scripts/check_secrets.sh`、`scripts/hooks/pre-push`。
- 驗收：`scripts/check.sh` 全過；填好本機檔案後 `gs3d pi list` 列得出錄影、`git status` 看不到這個檔案；
  在暫存的測試檔放一個假 IP，檢查指令會擋下。
- 會改到既有的設定與 schema：**等 park 重建跑完才做**。

#### D. 需要使用者決定
1. 本機設定檔：(a) 照 B（建議） (b) 只用環境變數，每次開終端機都要設定
2. push 前自動檢查：(a) 加 hook（建議） (b) 只靠 `CLAUDE.md` 的規則，由 Claude 檢查
3. 已經在 GitHub 歷史裡的 SSH 埠、帳號、主機名稱：(a) 不改寫歷史（建議：沒有 IP、金鑰、密碼，而且是校內網；改寫要 force push，
   Pi 上的倉庫也要重新下載） (b) 改寫歷史

### 5.35 M12 計劃書：瀏覽錄影、標記不要用的時間段（2026-12-23；使用者：「我希望可以新增影片瀏覽與簡單的剪輯功能（只要能夠讓使用者標注哪些時間段不要使用即可）」；**待使用者同意**）

錄影裡可能有不好的片段（有人入鏡、晃動、相機沒對著場景），程式判斷不出來，要由人看過並標記。
重建時跳過標記的時間段，**原始錄影完全不動**，標記隨時可以改或取消。

#### A. 現況
- 網站只能看到每份錄影的抽樣縮圖，不能播放。`quad.mjpeg` 是 4056×3040 的 JPEG 依序相接，每張約 2.5 MB、每秒約 5 張，瀏覽器不能直接播放。
- preprocess 只依清晰度、畫面有沒有變、張數上限挑影格，沒有地方排除指定的時間。
- room_001 的 6 段錄影共約 97 分鐘，用 1 倍速看太久，要能快轉。

#### B. 頁面（新網站，「掃描」風格）
`#/footage/<場景>/<錄影>`，從兩個地方進入：「用錄影建立新場景」的錄影清單、「建立」頁的來源錄影。

- **播放**：4 顆鏡頭一起看（依拍攝時的顯示旋轉轉正）；點其中一格放大看。1、2、4、8 倍速；可以逐張前後移動。
- **時間軸**：整份錄影一條，顯示目前位置、標記的範圍（色塊加斜線，不只靠顏色）。拖曳移動；可以放大到前後 1 分鐘。
- **標記**：按「從這裡開始不用」，播到結束處按「到這裡為止」。標記後可以調整頭尾、改原因、刪除、復原上一步。
- **原因**（選填）：有人入鏡、晃動或模糊、太暗或過曝、沒有對著場景、其他。
- **清單**：每個標記的起訖時間、長度、原因，按一下跳過去看；下面寫合計不用幾分幾秒、占多少。
- **鍵盤**：空白鍵播放或暫停、左右鍵前後一張（加 Shift 是 5 秒）、`I` 開始、`O` 結束、`Z` 復原。
- 每次改動自動儲存，畫面寫「已儲存」；存不進去時保留在畫面上並說明原因。
- 播放遇到標記的範圍照樣播，畫面加上「不使用」；另有「跳過標記的部分」開關，用來確認剩下的內容。

#### C. 怎麼播放
每一張由伺服器即時解碼成小圖（1/4 尺寸，4 格約 1014×760）送出，瀏覽器先抓好後面幾張。
- 不用先轉檔，也不佔硬碟。快轉時跳著取，每秒取的張數不變，所以 8 倍速不會更吃力。
- 單顆放大時取 1/2 尺寸。解碼用 CPU，不佔訓練的 GPU；實際速度還沒量過，做好後先量，播不順再改成預先轉成小影片。

#### D. 標記存在哪裡
`configs/video_marks/<場景>/<錄影>.yaml`，每份錄影一個檔案：
```yaml
session: "20261219_172048"
ranges:                        # 秒，從按下開始錄影算起（同 frames.csv 的 t_s）；含頭尾，依時間排序、不重疊
  - {start_s: 312.4, end_s: 327.0, reason: person}
```
- 存檔前檢查：時間在錄影範圍內、開始早於結束；重疊的自動合併。先寫暫存檔再換名稱，不會留下寫一半的檔案。
- 兩個分頁同時改時，後存的會被擋下並請使用者重新載入，不會蓋掉另一邊。
- 用別的名稱建立場景（M11b 的硬連結）時，標記一起複製。

#### E. 重建時怎麼用（preprocess）
- 量測之前就排除標記內的 4 合 1。`frames.csv` 仍列出這些影格，原因寫「人工標記：有人入鏡」等，查得到為什麼沒用。
- 時間軸圖標出人工排除的範圍；「連續幾秒沒有保留影格」的檢查扣除人工排除的時間，不誤報。
- 用到的標記存一份在 run 資料夾（`video_marks.json`），`stats.json` 記段數、秒數、張數。之後改標記，不影響已經完成的結果。
- 張數上限不變，所以排除之後，剩下的時間會分到更多張。
- 「建立」頁顯示這份錄影標記了幾段；標記和目前結果用的不同時，從 preprocess 開始重跑，並寫出原因。
- **沒有標記時，結果和現在完全相同**（用 parity 測試確認）。
- 限制：排除很長一段時，前後兩部分要拍到相同的東西才接得起來。頁面會提醒，不阻止。

#### F. 階段與檔案
| 階段 | 內容 | 檔案 | 何時 |
|---|---|---|---|
| **M12a** | 播放、標記、儲存 | 新增 `webui/footage.py`、`webui/app_next/footage.js` 與測試；改 `webui/preview.py`、`app.js`、`create.js`、`app.css` | park 重建不會讀這些檔案，可以現在做 |
| **M12b** | preprocess 排除標記；「建立」頁的提示 | 改 `core/video.py`、`steps/preprocess_video*.py`、`webui/rebuild.py`、`intake.py`、`build.js`、`docs/`、測試 | 等 park 跑完 |

M12a 完成到 M12b 完成之間，頁面會寫明「標記已儲存，重建功能還沒有套用」。

#### G. 驗收
1. 單元測試、ruff、mypy；M12b 另外跑 parity。
2. 使用者在瀏覽器看 room_001 的一段錄影：播放順暢、4 倍速看得完；標記兩段，重新整理後還在。
3. M12b：標記 table_002 一段錄影的 20 秒，只重跑 preprocess（`--no-latest`）。`frames.csv` 中那 20 秒全部是「人工標記」，
   `images/` 沒有那段時間的檔案；刪除標記後再跑一次，保留的影像和原本相同。

#### H. 這次不做
剪輯後輸出新影片、裁切畫面、照片模式、USB 相機的錄影（table_001）、依清晰度自動建議片段（可以之後加）。

#### I. 需要使用者決定（建議值寫在前面）
1. 標記存放：(a) `configs/video_marks/`，和場景檔一起進 git，有備份（建議；內容只有時間與固定的原因） (b) `workspace/`，只在本機
2. 播放：(a) 即時產生小圖（建議；不用等、不佔空間） (b) 先轉成小影片，較順但每段要先等轉檔
3. 標記範圍：(a) 4 顆鏡頭一起不用（建議；4 顆是同一瞬間，挑影格本來就以整張為單位） (b) 每顆鏡頭分開標記
4. 原因：(a) 5 個固定選項（建議） (b) 可以自由輸入（會跟著標記檔上傳到 GitHub）
5. 順序：(a) 現在先做 M12a，park 跑完再做 M12b（建議） (b) 全部等 park 跑完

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

## 8. 之後有空時再做（未排程）

### 8.1 大資料量時重測 GPU 版的 BA（2026-12-21 記錄；使用者：「先把這個寫入計劃中，未來有空閒再測試，現在先不加排程」）

**為什麼要重測**
- 2026-12-15 的實測（table_001 約 1,700 張，docs/gpu_colmap_build.md 第 8.2 節）：Ceres + cuDSS 比 CPU 版慢 18%，
  結果幾乎相同；當時 GPU 版的 CPU 使用率只有約 320%（CPU 版約 1,650%），原因未確認。
- table_002 的 850 組（3,396 張，sfm run_20261219_210652）mapper 19.3 小時，其中 16.2 小時（84%）是 log 沒有輸出的長空檔
  （20 次，後期每次 80–112 分鐘；空檔前一行都是「Retriangulation and Global bundle adjustment」），也就是整體 BA。
  資料量變大後整體 BA 成為主要瓶頸，正好是 cuDSS 接手的部分，所以大資料量時結論可能不同；沒有實測不能確定。

**做法**（伺服器沒有其他工作時；約 20 小時，期間 CPU 吃滿）
1. 用已編好的 `~/opt/colmap-cudss/bin/colmap`（路線 B，參數同管線的 `--Mapper.ba_use_gpu 1`），
   在 850 組 `database.db`（7.6 GB）的**複本**上只跑 mapper，輸出到工作區的新資料夾；原 run 不動。
2. 比較：mapper 時間（CPU 版 69,606 秒）、每次整體 BA 的時間、CPU / GPU 使用率、註冊數、3D 點數、
   平均重投影誤差（1.157 px）、軌跡長度（20.95）。
3. 一併查 GPU 版 CPU 使用率偏低的原因（例：Ceres 的執行緒數設定）。
4. 結果寫進 docs/gpu_colmap_build.md 第 8.2 節。

**之後**
- 明顯變快、結果相同時，才提換執行檔（`pipeline.colmap.bin`），要使用者同意；切換前要過 parity（docs/gpu_colmap_build.md 第 9 節）。
- 變慢或結果不同時，維持 CPU 版。
- 指令到時候由 Claude 寫，使用者執行。
