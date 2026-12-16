"""網頁介面（M8a 起，`gs3d serve`）：Flask 後端 + 單一 HTML 頁面（docs/webui.md）。

- app.py：Flask 應用程式、serve()。M8a 只有 GET 路由；M8b 加上送出工作的 POST 路由。
- readers.py：讀 run、流程、系統狀態（不依賴 Flask）。
- jobs.py（M8b）：組 `gs3d` 指令、檢查欄位、工作紀錄、排隊、停止（不依賴 Flask）；M8d 加部署（不排隊）。
- jobrun.py（M8b）：工作的包裝程式（`python -m gs3d_pipeline.webui.jobrun <工作資料夾>`），與網頁伺服器分開執行。
- scenes.py（M8c）：場景檔的新建（由範本）、讀取、驗證、備份與存檔（不依賴 Flask）。
- static/：index.html、app.js、app.css（原生 JavaScript，不用前端建置工具）。

分層：與 diagnostics 同層（第 6 層，tests/unit/test_layering.py），cli 可以 import；本子套件不 import diagnostics。

程式來源：
  ③ 自行撰寫（M8a–M8d，2026-12-16，PLAN.md 第 5.14–5.18 節）
"""
