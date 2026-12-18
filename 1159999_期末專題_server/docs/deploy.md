# 部署到 GitHub Pages：`gs3d deploy`（M8d）

PLAN.md 第 5.18 節（使用者同意，六項都照建議）。把 export 產生的靜態網站放到 GitHub Pages 儲存庫的本機資料夾，
**push 由使用者執行**（伺服器不需要 GitHub 的寫入權限）。網頁的「部署」頁也是執行這個指令（docs/webui.md）。

## 1. 用法

```bash
gs3d deploy --scene table_001 --dry-run     # 只檢查，列出將複製的檔案
gs3d deploy --scene table_001               # 部署 export 的 latest
gs3d deploy --scene table_001 --run run_20261215_224916
```

結束碼：0 完成（或試跑通過）、1 錯誤（任何一項檢查沒過；不會複製任何檔案）。

## 2. 設定（`configs/pipeline.yaml` 的 `deploy:`）

| 鍵 | 說明 |
|---|---|
| `target_dir` | 伺服器上 GitHub Pages 儲存庫的本機資料夾（絕對路徑或 `~/…`）；null = 未設定 |
| `base_url` | 網站網址，例：`https://<帳號>.github.io/<儲存庫>/`；null = 不顯示網址（部署照常） |

第一次設定見 README「部署到 GitHub Pages」。

## 3. 放的位置（決定 2、3、5）

```
<target_dir>/
  index.html            首頁：已部署的場景清單（gs3d 產生；檔內有標記 gs3d-deploy-index）
  gs3d_deploy.json      每個場景目前部署的 export run（data_contracts 第 19 節）
  .nojekyll             讓 GitHub Pages 原樣發布（不經 Jekyll）
  <場景>/               export run 的 site/ 的複本：index.html、.nojekyll、assets/<場景>.json、assets/<場景>.splat
                        （教室場景另有 assets/<場景>_walkable.json，M7e）
```

- 網址：`<base_url><場景>/`；一個 Pages 儲存庫可以放多個場景（例：教室、物品）。
- 重新部署同一個場景：整個 `<場景>/` 換成新的（先複製到 `.<場景>.tmp/`，完成後才換）。
  舊的檔案仍在 git 歷史中：儲存庫每次約多一個 .splat 的大小。
- 首頁只在「沒有 index.html」或「index.html 是 gs3d 產生的」時才寫；使用者自己的首頁不動（`gs3d_deploy.json` 照常更新）。
- 每次部署在 export run 資料夾的 `deploys.jsonl` 附加一行（部署歷史）。這是 run 完成後除了「採用」以外唯一會再寫入的檔案。

## 4. 部署前的檢查（任何一項沒過就停止，不複製）

- export run：該場景 export 的 latest（或 `--run`）；狀態要是 passed，`site/` 完整（同 export 的 site 檢查）；
  不能是從原資料夾匯入的 run（它們在原資料夾，唯讀，不能寫部署紀錄）。
- `target_dir`：已設定、存在、是資料夾；
  - 不能在本專案裡面，也不能包含本專案；不能在其他 git 儲存庫的裡面（避免把模型 commit 進課程 repo）；
  - 本身沒有 `.git` 時照樣複製，但提醒「不是 git 儲存庫，要自己上傳」。
- `<target_dir>/<場景>/` 已存在但不是 gs3d 部署的（`gs3d_deploy.json` 沒有這個場景）：停止，不覆蓋使用者的檔案。
- 大小（GitHub 官方文件，2026-12-16 查）：
  - 每個檔案 ≤ 100 MiB（超過 push 會被擋）；> 50 MiB 提醒（push 時 git 會警告，但照常成功）；
  - 部署後整個網站（`.git` 以外）≤ 1 GB（Pages 發布上限）；`.git` > 1 GB 提醒（來源儲存庫的建議上限）；
  - 剩餘空間 ≥ 要複製的大小 × 1.1。

## 5. 部署之後

印出網址（有 `base_url` 時）與要由使用者執行的指令：

```bash
cd <target_dir> && git add -A <場景> index.html gs3d_deploy.json .nojekyll && git commit -m "部署 <場景>（<run>）" && git push
```

GitHub Pages 通常在 push 後一到數分鐘更新。檢視器的 three.js、GaussianSplats3D 由 CDN 載入，需要網路。
