"""依序執行多個步驟、接續中斷的流程、給前端的總表（M4）。

- runner.py：gs3d pipeline run（開始前檢查、依序執行、品質門檻未過自動採用、必要條件未過即停止、接續）
- record.py：流程紀錄（pipeline.json、status.json、events.jsonl、pipeline.log）與流程鎖
- catalog.py：gs3d catalog（場景、run、主要指標與產出、網頁模型、流程）
- datasets.py（M8c）：伺服器與 Pi 上的 session、已匯入的 ingest run（gs3d pi list、網頁的資料頁）
- deploy.py（M8d）：部署到 GitHub Pages（gs3d deploy、網頁的部署頁；docs/deploy.md）
行為見 docs/pipeline.md；格式見 docs/data_contracts.md 第 10、11、18、19 節。

程式來源：
  ③ 自行撰寫
"""
