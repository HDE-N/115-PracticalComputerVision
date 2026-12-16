# 網頁介面：`gs3d serve`（M8a 唯讀、M8b 執行工作、M8c 資料與場景、M8d 部署）

PLAN.md 第 5.13 節（M8）、第 5.14 節（M8a）、第 5.15 節（M8b）、第 5.16 節（M8c）、第 5.18 節（M8d）。
- M8a：看場景、run、檢查、檢查圖、log、流程進度、網頁模型、系統狀態。
- M8b：執行流程（含接續）、單一步驟、試跑、採用 run；排隊、停止。
- M8c：資料頁（伺服器上的錄影 / 照片、Pi 上的 session、從 Pi 下載）、新建場景、修改場景檔。
- M8d：部署頁（部署到 GitHub Pages：試跑、確認部署、網址與 git 指令；第 5 節）。

## 1. 啟動與連線

```bash
conda activate gs3d
cd ~/115-PracticalComputerVision/1159999_期末專題_server
gs3d serve                    # 預設 http://127.0.0.1:8090；Ctrl+C 結束
gs3d serve --port 8091        # 換埠
```

網頁只聽伺服器本機（127.0.0.1）。在**自己的電腦**開 SSH 通道後，用瀏覽器開 `http://localhost:8090`
（用 VS Code 遠端連線時，也可以在「連接埠」分頁轉送 8090）：

```bash
ssh -L 8090:localhost:8090 <帳號>@<伺服器>
```

- `--host` 只接受 127.0.0.1、localhost、::1。這個網頁能啟動長時間的 GPU 工作，不開放給區網（M8 決定 2）。
- 需要 Flask：`pip install -e ".[web]"`（gs3d 環境已有 Flask 3.1.3，版本寫在 `envs/gs3d.yml`）。沒有 Flask 時 `gs3d serve` 會印出安裝指令，其他指令不受影響。
- 網頁送出的工作與網頁伺服器分開執行：**關掉或重新啟動網頁伺服器不會中斷工作**。
  - 排隊中的工作要等網頁伺服器開著才會開始，重新開啟後自動繼續（M8b 決定 5）。

## 2. 頁面

網址用 `#/…` 切換，可以加入書籤。畫面上有步驟、流程或工作正在執行時，每 2 秒自動更新；否則按「重新整理」。

| 頁面 | 網址 | 內容 |
|---|---|---|
| 場景列表 | `#/` | 每個場景的類型、說明、各步驟 latest 的狀態、網頁模型大小 |
| 場景 | `#/scene/<場景>` | 步驟表（每步的 latest 與歷史 run、主要指標）、流程列表、未過的品質門檻；「執行流程或步驟」（M8b）、「編輯設定檔」（M8c） |
| 執行 | `#/exec/<場景>`、`#/exec/<場景>/<session>` | 流程、單一步驟的表單（M8b；不自動更新，以免清掉填到一半的內容）；帶 session 時預先勾選 |
| 資料 | `#/data` | 伺服器上的 session（`workspace/incoming/`）與匯入的 ingest run；Pi 上的 session 與「下載」（M8c） |
| 新建場景 | `#/scene-new`、`#/scene-new/<名稱>/<範本>/<設定檔>` | 由範本建立場景檔（M8c）；從資料頁進入時帶入名稱、範本、設定檔 |
| 編輯設定檔 | `#/scene-edit/<場景>` | 場景檔的 YAML 文字編輯：檢查、差異、存檔、刪除（M8c） |
| run | `#/run/<步驟>/<場景>/<run>` | 檢查表、主要數字、檢查圖、摘要（summary.md）、run.log 末段、事件、執行中的進度；「採用此 run」（M8b） |
| 流程 | `#/pipeline/<場景>/<run>` | 各步驟的 run 與狀態、未過的品質門檻、pipeline.log 末段；「接續」（M8b） |
| 工作 | `#/jobs`、`#/job/<工作>` | 網頁送出的工作：排隊、執行中、已結束；指令、結束碼、相關的 run、輸出；「停止」「取消」（M8b） |
| 模型 | `#/model/<場景>` | 嵌入現有的檢視器（`web/index.html`） |
| 部署 | `#/deploy` | 部署到 GitHub Pages：設定、各場景可部署的 export run、目前部署的版本與網址；「試跑」「確認部署」（M8d） |
| 系統 | `#/system` | GPU 使用率、記憶體、溫度；使用 GPU 的程式；工作區磁碟空間；「執行 gs3d doctor」 |

**狀態的顏色**：
- 通過：綠；
- 未過品質門檻（已採用或流程自動採用）：黃；
- 未通過、錯誤：紅；
- 執行中：藍；
- 中斷、排隊：灰。

**檢查表**：
- 必要條件（checks.json 的 `required`）標「必要」；
- 只提醒（`warn_only`）未過時標黃，不算未通過。

## 3. 執行工作（M8b）

網頁只組 `gs3d` 指令，以子程序執行。結果、run、門檻、結束碼與在終端機執行相同；網頁上會顯示這行指令，也可以複製到終端機自己跑。

**執行頁**（場景頁的「執行流程或步驟」）：
- **流程**：
  - 勾選 `workspace/incoming/<場景>/` 的 session（可以多段，M6d；範圍不含 ingest 時不用勾）；
  - 選起訖步驟；`--set` 每行一個 `KEY=VALUE`。
- **單一步驟**：
  - 選步驟、輸入 run（預設 latest；preprocess 可以多選，合併多段錄影）、`--no-latest` / `--force-latest`、`--set`；
  - ingest 選 session；sfm_sweep / train_sweep 可填設定組。
- 送出前：
  - `--set` 填完就用設定檢查驗證（同 `gs3d config check --set`），送出時後端再檢查一次；
  - 能試跑的（流程、sfm、train、dense）按「試跑」顯示計劃，試跑成功（結束碼 0）才能按「確認執行」；
  - 不能試跑的按「預覽指令」顯示指令，再按「確認執行」（M8b 決定 3）；
  - 試跑或預覽之後改了表單，要重新試跑或預覽；
  - 確認後排隊，跳到工作頁。

**流程頁**：中斷、停止、錯誤的流程有「接續」（先試跑顯示計劃，再確認）。

**run 頁**：通過或未通過、不是 latest 的 run 有「採用此 run」（二次確認，同 `gs3d runs adopt`）。

**排隊**（M8b 決定 1）：
- 流程、單一步驟一次只跑一個，其他依送出順序排隊。
- **終端機啟動的 `gs3d` 工作也算**：工作區中有執行中的 run 或流程時，排隊的工作等它結束才開始。
  工作頁會說明目前在等什麼。
- 試跑與採用不排隊，按下就執行。

**停止**（M8b 決定 2）：
- 執行中：送 SIGINT 給整個 process group，同在終端機按 Ctrl+C。
  `gs3d` 會先結束 COLMAP / gsplat 子程序，run 與流程記為中斷，之後可以接續。
- 30 秒後還沒結束才送 SIGTERM（網頁伺服器要開著才會送）。
- 排隊中：直接取消。
- 試跑與採用不能停止（最多等 10 分鐘，逾時自動結束）。

**工作紀錄**：`workspace/jobs/job_*/`，全部保留（M8b 決定 6），格式見 [data_contracts.md](data_contracts.md) 第 17 節。

## 4. 資料與場景（M8c）

**資料頁**（`#/data`）：
- **伺服器上**：`workspace/incoming/<場景>/<session>/` 的每個 session：
  - 種類（錄影 / 照片）、拍攝時間、設定檔、相機數、長度、片段或組數、大小、是否正常結束；
  - 已匯入的 ingest run（狀態、是否 latest）；
  - 場景沒有設定檔：「建立場景」（名稱、範本、設定檔由 session.json 帶入；場景名稱要和 Pi 上的相同，ingest 會比對）；
  - 有設定檔：「執行流程」（到執行頁並預先勾選這個 session）。
- **Pi 上**：按「讀取 Pi 上的 session」才連線（讀 Pi 網頁的 `/api/files`，逾時 5 秒，Pi 網頁要開著）：
  - 錄影與照片 session（新的在前）：場景、時間、長度、大小、是否已結束、伺服器上是否已有；
  - 「下載」：先顯示將執行的 `gs3d pi fetch …`，按「確認下載」後排隊，跳到工作頁；
  - 正在錄或還沒結束的不能下載；標定 session 只列出。

**從 Pi 下載**（`gs3d pi fetch`，也可以在終端機執行）：
- 用 rsync 透過 ssh（金鑰，不問密碼）。第一次使用前在伺服器執行一次：
  `ssh-copy-id -p 22204 user4@<Pi IP>`，並把 Pi 的 IP 填進 `configs/pipeline.yaml` 的 `pi.host`。
- 先下載到 `incoming/<場景>/.partial_<session>/`，完成才改名成 `<session>/`；中斷後再下載會接續（M8c 決定 4）。
- 已經下載過的 session 再下載：只補新的或不同的檔案，不刪檔。
- 下載有自己的佇列：一次一個，和 GPU 工作同時進行（M8c 決定 3）；要下載的 session 正被排隊或執行中的工作使用時等待。
- 下載不驗證檔案內容：匯入（ingest）時會用每個片段的 SHA256SUMS 檢查。

**新建場景**（`#/scene-new`，M8c 決定 5）：
- 範本：物品（`_template_tabletop.yaml`）或教室（`_template_room.yaml`）；
- 只填：名稱、說明、設定檔、裁切框（auto 或手填 min / max）、物品尺寸（mm，可留空）；
- 其他內容與註解照範本；檔頭寫明由網頁從哪個範本建立；
- 存檔前用 `gs3d config check` 同樣的驗證，不合法不寫檔。

**修改場景檔**（`#/scene-edit/<場景>`）：
- 直接編輯 YAML 文字（註解保留）→「檢查」顯示驗證結果與差異 →「存檔」；
- 存檔時：
  - 再驗證一次；檔案在打開後被改過（SHA-256 不同）就拒絕；
  - 舊檔備份到 `workspace/config_backups/scenes/<場景>/<時間>.yaml`（M8c 決定 6）。
- 不能存的情況：
  - 這個場景有排隊或執行中的網頁工作，或有執行中的 run / 流程（含終端機啟動的）；
  - `name` 改了（場景名稱 = 檔名 = run 資料夾名稱）；
  - box_001：唯讀（parity 測試的基準，M8c 決定 7）。
- 網頁不能改 `params.yaml`、`pipeline.yaml`、`board.yaml`、`rig.yaml`（M8 決定 6）。

**刪除場景檔**（編輯頁最下面，PLAN.md 第 5.17 節）：
- 輸入場景名稱後才能按「刪除」；刪除是把檔案移到 `workspace/config_backups/scenes/<場景>/<時間>_deleted.yaml`，
  刪錯了可以複製回 `configs/scenes/<場景>.yaml` 復原。
- 只能刪**還沒有任何 run 或流程紀錄**的場景（例：建錯名稱、測試用的場景）；有結果的場景（例：table_001）不能刪。
- 也不能刪：box_001、`_` 開頭的範本、有排隊或執行中工作的場景（同上面「不能存」的條件）。
- 只刪場景檔：run、`workspace/incoming/` 的 session、Pi 上的檔案網頁都不刪。
- 刪除後同名的場景可以再由「新建場景」建立。

## 5. 部署（M8d）

**部署頁**（`#/deploy`，PLAN.md 第 5.18 節，做法見 [deploy.md](deploy.md)）：
- 上方：`configs/pipeline.yaml` 的 `deploy.target_dir`、`base_url`；未設定或不能用時顯示原因與設定方法；
  目標目前的網站大小與 `.git` 大小。
- 每個場景：可部署的 export run（passed 且有 `site/`；標出 latest 與大小）、目前部署的 run、時間與網址。
- 「試跑」→ 執行 `gs3d deploy --dry-run`，顯示檢查結果與將複製的檔案 →「確認部署」→ 執行 `gs3d deploy` →
  顯示網址與要由你執行的 git 指令（push 由你執行，網頁不碰 git）。
- 部署不排隊（決定 6）：同「採用」，直接執行並等它結束（複製約 100 MB，幾秒內完成）；工作紀錄照常在「工作」頁。

## 6. 安全與限制

- 讀取：
  - 檔案只送 jpg、jpeg、png、csv、md、json、txt、log；PLY、.splat 不提供下載（M8a 決定 3）；
  - 路徑不能含 `..`、不能是絕對路徑；步驟、場景、run 必須存在；不列資料夾內容。
- 送出（M8b）：
  - 只能執行固定的幾種工作（流程、接續、單一步驟、試跑、採用），參數由表單欄位組成，後端逐項檢查；
  - `--source` 只能選 `workspace/incoming/<場景>/` 底下的資料夾；`--input-run` 要是上游已存在的 run；
  - `--set` 不寫入設定檔，同終端機的 `--set`；`params.yaml` 等共用設定與門檻不能在網頁上改（M8 決定 6）。
- 寫入（M8c）：只有場景檔（`configs/scenes/<場景>.yaml`，不含 `_` 開頭的範本）與它的備份；
  刪除只限還沒有 run 的場景檔，且是移到備份資料夾（第 5.17 節）；
  部署（M8d）只寫入 `deploy.target_dir`（`<場景>/`、`index.html`、`gs3d_deploy.json`、`.nojekyll`）與 export run 的 `deploys.jsonl`；
  下載只寫入 `workspace/incoming/<場景>/`，名稱只接受 Pi 的命名規則（場景 `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`、
  session `YYYYMMDD_HHMMSS`）。
- 防止其他網站代送請求：
  - 會改動東西的請求一律是 POST，內容必須是 JSON，並帶標頭 `X-Gs3d: 1`。
    瀏覽器不允許別的網站自行加這種標頭，所以別的網頁沒辦法透過你的瀏覽器送出這些請求；
  - `Host` 必須是 localhost / 127.0.0.1 / [::1]；
  - 不合規定時回 403。
- `gs3d doctor` 以子程序執行（它會初始化 CUDA，不在網頁伺服器內佔用顯示卡記憶體），逾時 60 秒。
- HTTP 介面見 [api.md](api.md) 第 5、6 節。
