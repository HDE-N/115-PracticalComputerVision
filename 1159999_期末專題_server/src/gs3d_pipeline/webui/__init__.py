"""網頁介面（M8a 起，`gs3d serve`）：Flask 後端 + 單一 HTML 頁面（docs/webui.md）。

- app.py：Flask 應用程式（只有 GET 路由）、serve()。
- readers.py：讀 run、流程、系統狀態（不依賴 Flask）。
- static/：index.html、app.js、app.css（原生 JavaScript，不用前端建置工具）。

分層：與 diagnostics 同層（第 6 層，tests/unit/test_layering.py），cli 可以 import；本子套件不 import diagnostics。

程式來源：
  ③ 自行撰寫（M8a，2026-12-16，PLAN.md 第 5.14 節）
"""
