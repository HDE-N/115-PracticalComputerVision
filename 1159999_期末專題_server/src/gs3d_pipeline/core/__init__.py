"""純計算與檔案格式：幾何、COLMAP 模型、PLY / .splat、影像、kNN、渲染、量測……（M1 起由原資料夾 common/core/ 移植）。

規則：
  - 可以讀寫呼叫端給定路徑的檔案格式（PLY、.splat、COLMAP 模型、影像）。
  - 不知道 run 資料夾的結構（stats.json、latest、alignment.json），不讀設定檔，不呼叫子行程。
  - 不 import 本套件的其他子套件（只能 import core 內的模組）。

程式來源：
  ③ 自行撰寫（本說明）；各模組的來源見各自的 docstring
"""
