# gs3d_pipeline — 桌上物體的 3D Gaussian Splatting 重建（伺服器端）

從多台相機拍攝的影像（之後支援錄影）重建桌上物體的 3DGS 模型。流程：
- **SfM**：COLMAP
- **尺度與座標**：ChArUco 板，換成公尺、Y 朝上
- **訓練**：gsplat
- **清理、量測、網頁匯出**：網頁可旋轉、縮放觀看

本專案是 `../1159999_期末專題/`（課程期末專題）伺服器端程式的重寫版，依正規開發規範撰寫（[CONTRIBUTING.md](CONTRIBUTING.md)）。
- 原資料夾凍結，作為參考與驗收基準。
- Pi 端的拍攝與標定程式仍在原資料夾。

## 狀態

| 階段 | 內容 | 狀態 |
|------|------|------|
| M0 | 專案骨架：設定驗證、run 管理、事件 / 狀態、CLI、測試框架 | **驗收項目全過（2026-12-12）** |
| M1 | 核心模組（幾何、COLMAP 模型、PLY / .splat、kNN、量測…）＋單元測試 | **驗收通過（2026-12-12）** |
| M2 | 前段步驟：ingest、preprocess、sfm、align | **驗收通過（2026-12-12）** |
| M3 | 後段步驟：train、cleanup、evaluate、export、dense；網頁檢視器 | **驗收通過（2026-12-13）** |
| M4 | 一行執行整個流程、前端銜接（status / events / catalog） | **驗收通過（2026-12-13）** |
| M5 | 實驗工具（SfM / 訓練設定比較） | 驗收通過（2026-12-13） |
| M6 | 錄影 / 大型資料集 | 計劃書已同意（2026-12-13，PLAN.md 第 5.6 節）；順序 M6c → M6a → M6b。M6c（`crop: auto`、多物體量測、export 裁減）驗收通過（第 5.7 節）；M6a（錄影匯入、挑影格）程式驗收通過，實際錄影待 Pi 能用時隨 M6b 驗收（第 5.8 節）；M6b（錄影的 sfm、align、train）程式驗收通過，實際錄影待驗（第 5.9 節）；M6d（多段錄影合併）、M6e（流程不因品質門檻停止、錄影場景整理）驗收通過（第 5.10、5.11 節） |
| M7 | 教室場景 | 計劃書已同意（2026-12-16，PLAN.md 第 5.12 節）；M7a（拍攝準備：教室範本、拍攝要點）驗收通過（2026-12-16）；M7b（教室的自動裁切框，PLAN.md 第 5.19 節）、M7c（教室的訓練設定組，第 5.20 節）驗收通過（2026-12-16）；M7d（房間量測與平面圖，第 5.21 節）驗收通過（2026-12-16）；M7e（網頁走動模式，第 5.22 節）驗收通過（2026-12-18）；教室測試資料待拍 |
| M8 | 伺服器網頁操作介面 | 計劃書已同意（2026-12-16，PLAN.md 第 5.13 節）；M8a（唯讀頁面，第 5.14 節）驗收通過（2026-12-16）；M8b（網頁執行工作：流程、步驟、試跑、接續、採用、排隊、停止，第 5.15 節）驗收通過（2026-12-16）；M8c（資料集、從 Pi 下載、新建 / 修改場景，第 5.16 節）驗收通過（2026-12-16；Pi 下載待 Pi 能用時驗收）；網頁刪除場景檔（第 5.17 節）驗收通過（2026-12-16）；M8d（部署到 GitHub Pages，第 5.18 節）驗收通過（2026-12-16；push 到 GitHub 待建立儲存庫） |
| M9 | 讀取 B0397 四鏡頭相機的資料 | 計劃書已同意（2026-12-18，PLAN.md 第 5.23 節）；M9a（照片的 ingest、preprocess：4 合 1 的 `quad.jpg` 切成 cam0–3，docs/steps/ingest.md「B0397」）驗收通過（2026-12-18）；M9b（4 顆的 rig.yaml、場景的 `rig_file`，PLAN.md 第 5.24 節）檢查通過（2026-12-18），實際的 rig.yaml 待 Pi 標定後驗收；M9c（B0397 的錄影：`quad.mjpeg` 整張 4 合 1 一起挑、切成 cam0–3，PLAN.md 第 5.25 節，第一個場景 table_002）程式與文件完成，待驗收 |

詳細計劃與驗收條件見 [PLAN.md](PLAN.md)。

## 安裝（伺服器，conda 環境 gs3d）

環境檔在 `envs/`（M6a）：`envs/gs3d.yml`（Python 套件的版本）、`envs/colmap.yml`（COLMAP）。
新機器從環境檔建立，步驟寫在 `envs/gs3d.yml` 開頭（含 gsplat 從原始碼安裝）：

```bash
conda env create -f envs/gs3d.yml
conda env create -f envs/colmap.yml
```

已有環境時：

```bash
conda activate gs3d
cd ~/115-PracticalComputerVision/1159999_期末專題_server
pip install -e ".[dev]"       # 套件本身 + 開發工具（pytest、ruff、mypy）；numpy / torch / gsplat / OpenCV 沿用環境中已安裝的版本
                              # 網頁介面（M8a）另需 Flask：pip install -e ".[dev,web]"（gs3d 環境已有 Flask 3.1.3）
gs3d --version
gs3d doctor                   # 檢查 Python 套件、GPU、COLMAP、gsplat、ffmpeg、硬碟空間
bash scripts/check.sh         # ruff lint、mypy、單元測試（含 tests/unit/test_environment.py：已安裝版本 = envs/gs3d.yml）
```

`configs/rig.yaml` 是 **Pi 目前的標定**，Pi 重新標定後要更新：
- 2026-12-14 起是 Pi 專案（`1159999_期末專題_pi`）在 Pi 上標定的結果（object：對焦 130 / 145、間距 370 mm），table_001 起的場景使用。
  2026-12-19 起換成 B0397 4 顆的標定（Pi P5c，16:07 那一份；格式見 docs/data_contracts.md 第 23 節）。
- 例（2026-12-19，M9c）：Pi 倉庫與伺服器是同一個 git 倉庫時，Pi 的標定 commit 後直接複製（`cp -n` 不覆蓋已存在的備份）：
  `cp -n ../1159999_期末專題_pi/config/rig.yaml configs/rig_history/rig_20261219.yaml`，
  `cp ../1159999_期末專題_pi/config/rig.yaml configs/rig.yaml`；table_002 的 `rig_file` 指到 `rig_history/rig_20261219.yaml`。
- 更新方式：從 Pi 取回 `config/rig.yaml`（`scp -P <SSH 埠> <Pi 帳號>@<Pi IP>:<Pi 倉庫>/1159999_期末專題_pi/config/rig.yaml <暫存>/`），
  舊檔先存到 `configs/rig_history/rig_<標定日期>.yaml`，再換上新檔。
- **每個場景用錄影當時的標定**（M9b）：場景檔的 `rig_file` 指定 `configs/` 底下的那一份（省略 = `configs/rig.yaml`）。
  2026-12-22 起 ingest 會比對錄影當時的標定時間，不同就停止；網頁新建場景時自動寫明 `rig_file`。
  - table_001 → `rig_history/rig_20261214.yaml`（USB 2026-12-14 的標定；這份要先從目前的 `configs/rig.yaml` 複製出來）。
  - box_001 → `rig_history/rig_20261202.yaml`（拍攝時的標定，對焦 150，原資料夾 S5）。parity 測試也用這份
    （`tests/conftest.py` 的 `copy_parity_configs`）。M9b 起手動重跑 box_001 不用再換檔。
- 設定檔的相機型號要和資料相同：USB 的標定不用在 B0397 的資料，反之亦然（不符時不固定內參，ingest、sfm 會警告）。

`configs/board.yaml` 由原資料夾複製，補上 `thickness_mm: 2.4`（板子厚度，M6a；原資料夾沒有這個鍵，沒有時視為 0）。
板子是 CC400-30-22.5（方格 30 mm、marker 22.5 mm），Pi 標定用的是同一塊。

COLMAP 在另一個 conda 環境（`colmap`），路徑寫在 `configs/pipeline.yaml` 的 `colmap.bin`。

## 使用

```bash
gs3d config check --scene box_001                  # 驗證設定（pipeline / params / board / rig / 場景），列出來源與 SHA-256
gs3d config show  --scene box_001 --section params.cleanup   # 顯示合併後的設定
gs3d runs list    --scene box_001                  # 列出工作區中的 run（--json 給程式讀）
gs3d runs import  --from ../1159999_期末專題/output --scene box_001 --latest   # 匯入原資料夾的 run（唯讀連結）
gs3d run <步驟> --scene box_001                     # 執行一個步驟（M2 起）
gs3d runs adopt   --scene box_001 --step train <run>   # 看過數據後採用未達門檻的 run（設為 latest；M4）
gs3d pipeline run --scene box_001 --source <session 資料夾>   # 依序執行 ingest → export；品質門檻未過只警告並採用，必要條件未過才停止（M6e）
gs3d pipeline run --scene table_001 --source <第 1 段> --source <第 2 段>   # 多段錄影：各自 ingest 後合併（M6d）
gs3d pipeline run --scene box_001 --resume         # 接續中斷或停止的流程
gs3d pipeline status --scene box_001               # 流程目前的狀態
gs3d catalog --scene box_001 [--json]              # 場景、run、指標、網頁模型的總表（給前端）
gs3d serve [--port 8090]                           # 網頁介面（看結果、執行工作；自己的電腦 ssh -L 8090:localhost:8090 後開 http://localhost:8090）
gs3d run sfm_sweep   --scene box_001 [--presets a,b] [--resume <sweep run>]   # SfM 設定實驗（M5；latest 不變）
gs3d run train_sweep --scene box_001 [--presets a,b] [--resume <sweep run>] [--reuse 名稱=<train run>]   # 訓練設定實驗（M5）
gs3d pi list [--json]                              # Pi 上與伺服器上的 session、是否已下載 / 匯入（M8c）
gs3d pi fetch --scene table_001 --session 20261214_140136 [--kind video|photo]   # 從 Pi 下載到 workspace/incoming/（M8c）
gs3d deploy --scene table_001 [--run <export run>] [--dry-run]   # 把 export 的網頁複製到 GitHub Pages 的 clone（M8d）
```

**從 Pi 下載**（`gs3d pi`，網頁的資料頁也用它；M8c）：
- 第一次使用前（只做一次）：
  - 在伺服器執行 `ssh-copy-id -p <SSH 埠> <Pi 帳號>@<Pi IP>`，之後 `ssh -p <SSH 埠> -o BatchMode=yes <Pi 帳號>@<Pi IP> true` 不會問密碼；
  - **不要把 Pi 的 IP 填進 `configs/pipeline.yaml`**：這個檔案會上傳到 GitHub。改成讀本機設定檔之前，
    `pi.host` 保持 `null`，用 Pi 網頁「檔案」顯示的 rsync 指令下載到 `workspace/incoming/<場景>/<session>/`。
- 列出 Pi 上的 session 要開著 Pi 網頁（`python -m pi_rig`）。
- 下載到 `workspace/incoming/<場景>/.partial_<session>/`，完成才改名成 `<session>/`；中斷後再執行會接續。

**部署到 GitHub Pages**（`gs3d deploy`，網頁的部署頁也用它；M8d，細節見 [docs/deploy.md](docs/deploy.md)）：
- 第一次使用前（只做一次）：
  - 在 GitHub 建一個**公開**的 repo（例：`gs3d-pages`），Settings → Pages → Source 選「Deploy from a branch」、
    branch 選 `main` / `(root)`；
  - 伺服器要能 push 到 GitHub（ssh 金鑰加到 GitHub 帳號，`ssh -T git@github.com` 會顯示帳號名稱）；
  - 在伺服器 clone 到專案外面，例：`git clone git@github.com:<帳號>/gs3d-pages.git ~/gs3d-pages`；
  - 把路徑與網址填進 `configs/pipeline.yaml` 的 `deploy.target_dir`、`deploy.base_url`。
- `gs3d deploy` 只複製檔案（`<target_dir>/<場景>/`、首頁 `index.html` 場景列表），最後印出網址與 git 指令；
  `git add` / `commit` / `push` 由你執行。push 後約 1 分鐘網站更新。
- 限制：單一檔案 100 MiB 以下、整個網站 1 GB 以下（GitHub 的限制；超過時 gs3d deploy 停止）。

流程的細節（範圍、停止、接續、採用）見 [docs/pipeline.md](docs/pipeline.md)。

所有步驟共用的參數：

| 參數 | 用途 |
|------|------|
| `--scene` | 場景名稱：`configs/scenes/<scene>.yaml` |
| `--input-run` | 指定主要上游 run：名稱或路徑；預設讀 `latest.txt`。preprocess 可重複給，合併多段錄影（M6d） |
| `--force-latest` | 未通過門檻也更新 `latest.txt` |
| `--no-latest` | 通過門檻也不更新 `latest.txt`（實驗用） |
| `--set KEY=VALUE` | 只在本次覆寫設定，例：`--set params.cleanup.max_scale_m=0.05` |

結束碼：0 通過門檻（或 `--force-latest` 採用）；2 未通過門檻；1 執行錯誤（含設定錯誤、指令參數錯誤）；130 使用者中斷。

## 目錄

```
configs/          設定：pipeline.yaml（工具）、params.yaml（參數與門檻）、board.yaml、rig.yaml、scenes/
src/gs3d_pipeline 套件：core / config / runtime / adapters / steps（含實驗步驟 sfm_sweep、train_sweep）/ pipeline / cli
tests/            unit / gpu / parity 測試
web/              網頁檢視器（M3）
docs/             architecture.md、data_contracts.md、migration.md、pipeline.md、api.md、steps/
scripts/          check.sh 靜態檢查與測試、rebuild_park.sh 依序重建 park_001 與 park_002
workspace/        （不上傳）data/raw、runs/、pipelines/
```

新場景：複製 `configs/scenes/_template_tabletop.yaml`（桌上物體）或 `_template_room.yaml`（教室，M7a），
改檔名與 `name`，再修改 `crop` 與 `measured`；或在網頁的「新建場景」填表建立（M8c）。
場景名稱要和 Pi 上錄影時的場景名稱相同（ingest 會比對 session.json）。

## 教室場景（M7，PLAN.md 第 5.12 節）

**到現場錄影時，用 [docs/room_capture.md](docs/room_capture.md) 的路線與檢查表**（依 room_001 的經驗，2026-12-23）。

教室是由內往外拍，和桌上物體（由外往內拍）不同。拍攝要點寫在 `configs/scenes/_template_room.yaml` 的 `capture_plan`。重點如下：
- **教室內無人**，桌椅不移動；陽光直射時拉上窗簾。
- 燈光明亮穩定，**會閃爍的燈要關掉**（Pi 串流畫面有往上浮動的暗色橫帶就是閃爍）。
- ChArUco 板平放在地板、靠近教室中央，**板子的邊與牆平行**。錄影開始與結束時在板子附近繞一圈（align 靠它定尺度）。
- 沿教室內側繞圈，相機朝外、朝內各一圈，高、中兩種高度；畫面不要只有白牆。
- 反光面（窗戶、螢幕、白板）會照到拍攝者：側身經過、不要停留。
- 可以分幾段錄（例：10 分鐘、休息、再 10 分鐘），流程以 `--source` 給多次合併（M6d）。
  段與段之間不要自動調整或重新標定；每段開始與結束都繞板子一圈，下一段從上一段結束的位置接著拍。
- 第一次先拍約 5 分鐘的測試資料（例：`room_001`）。

**room 設定檔的標定**（rig.yaml 目前只有 object）：
1. Pi 網頁切到 room 設定檔 →「自動調整」（目標放在約 2–3 m 外）→「儲存」→「標定」（板子距離約 1.2–2 m，30–40 組）→「寫入 rig.yaml」。
   Pi 寫入時只取代 `profiles.room`，其他設定檔（object）保留。
2. 取回 Pi 的 `config/rig.yaml`（同上面「安裝」一節的 scp 指令），先比對 object 設定檔沒有變：
   ```bash
   diff <(sed -n '/^  object:/,/^  [a-z]*:$/p' configs/rig.yaml) <(sed -n '/^  object:/,/^  [a-z]*:$/p' <暫存>/rig.yaml)
   ```
   沒有輸出，或只多出一行 `  room:`（下一個設定檔的開頭）是正常的；object 的數值不同時先不要換，回報給 Claude。
3. 先確認目前這份已有備份，再換上新檔。**不要覆蓋 `rig_history/` 裡已有的檔案**，舊場景還在用：
   ```bash
   cmp configs/rig.yaml configs/rig_history/rig_20261219.yaml          # 沒有輸出 = 已有備份（2026-12-19 的標定）
   cp -n <暫存>/rig.yaml configs/rig_history/rig_<新的標定日期>.yaml      # 新場景的 rig_file 指到這份
   cp <暫存>/rig.yaml configs/rig.yaml
   gs3d config check --all
   ```

教室專用的處理分階段加入：M7b 裁切框、M7c 訓練設定組、M7d 房間尺寸與平面圖、M7e 網頁走動（部署已在 M8d 完成）。
- M7b 起，`type: room` 的 `crop: auto` 是教室的做法（全部稀疏點的百分位外擴 0.1 m，包含牆、天花板）：
  跑完 align 先看 `align_check.jpg`，框要包住整間教室（docs/steps/cleanup.md「教室的 crop: auto」）。
- 教室範本的 `train_preset` 是 `bilagrid_aa`（2026-12-22 起；原本的 `room` 用在 room_001 時訓練失敗，PLAN.md 第 5.28 節），不用加 `--set`。
  要換組時加 `--set pipeline.trainer.preset=<名稱>`（優先於場景檔，docs/steps/train.md）。
- M7d 起 evaluate 量房間的長、寬、高（與場景檔 `measured.room_dims_m` 比較，只列出），
  並輸出平面圖 `floorplan.png`、可走範圍 `walkable.json`（docs/steps/evaluate.md「教室模式」）。
  拍攝前量好教室的長寬高填入場景檔。
- M7e 起教室的網頁有**走動模式**（預設）與環繞模式（docs/steps/export.md「教室場景」）：
  電腦用 WASD / 方向鍵走、滑鼠拖曳轉頭、Shift 加速；手機用左下角搖桿與單指拖曳；牆與桌椅擋住不能穿過（`walkable.json`）；
  右下角小地圖點一下就移過去。
- **加導覽點**：在走動模式走到想要的位置、面向想看的方向，按「複製這個位置」，貼到場景檔的 `viewer.tour`、填上名稱，
  再執行 `gs3d run export --scene <場景>`（不用重跑其他步驟）：
  ```yaml
  viewer:
    tour:
      - {name: "講台", position: [0.0, -3.5], look_at: [0.0, 1.2, 0.0]}
  ```

## 文件

- [PLAN.md](PLAN.md)：計劃與各階段狀態
- [CONTRIBUTING.md](CONTRIBUTING.md)：開發規範
- [docs/architecture.md](docs/architecture.md)：架構與執行流程
- [docs/data_contracts.md](docs/data_contracts.md)：run 資料夾的檔案格式
- [docs/migration.md](docs/migration.md)：與原資料夾的對照
- [docs/pipeline.md](docs/pipeline.md)：`gs3d pipeline`（流程執行、接續、採用）
- [docs/api.md](docs/api.md)：前端要讀的檔案、HTTP 介面
- [docs/webui.md](docs/webui.md)：網頁介面 `gs3d serve`
- [docs/room_capture.md](docs/room_capture.md)：教室錄影的路線與現場檢查表
- [docs/deploy.md](docs/deploy.md)：部署到 GitHub Pages `gs3d deploy`
- [CHANGELOG.md](CHANGELOG.md)、[NOTICE.md](NOTICE.md)（第三方套件與方法）
