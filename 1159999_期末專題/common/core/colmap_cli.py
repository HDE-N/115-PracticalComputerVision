"""COLMAP 命令列參數名稱檢查（S8 sfm.py、S11 dense.py 共用；2026-12-12 自 S11/dense.py 移出，HQ_PLAN.md B 階段）。

執行前對每個要用的 COLMAP 指令跑 `colmap <指令> -h`，確認要傳入的 `--參數` 都列在說明中。
COLMAP 改版時參數名稱常會變（例：COLMAP 4 的 FeatureExtraction.* / FeatureMatching.*），名稱不符時 COLMAP 會直接報錯，
但有些情況要跑到一半才發現；先檢查可以在開始前就停下並列出相近的名稱。

程式來源：
  ① 外部套件：COLMAP（子行程執行 `colmap <指令> -h`）；Python subprocess、re、difflib（get_close_matches 找相近名稱）
  ② 本專題既有模組：無
  ③ 自行撰寫：說明文字解析、比對與提示
"""
from __future__ import annotations

import difflib
import re
import subprocess
from pathlib import Path

OPT_RE = re.compile(r"--([A-Za-z_][\w.]*)")
SKIP_OPTS = {"log_target"}            # 全域參數，S8 已實測可用（各指令的 -h 不一定列出）


def verify_options(colmap: Path, sub: str, args: list, logs: Path) -> tuple[list[str], set[str]]:
    """執行 `colmap <sub> -h`，回傳（args 中 -h 沒有列出的參數名稱, -h 列出的全部名稱）。-h 輸出存在 logs/help_<sub>.log。"""
    logs.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run([str(colmap), sub, "-h"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120)
        txt = (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        txt = f"{type(e).__name__}: {e}"
    (logs / f"help_{sub}.log").write_text(txt, encoding="utf-8")
    avail = set(OPT_RE.findall(txt))
    used = [s[2:] for s in map(str, args) if s.startswith("--")]
    return [u for u in dict.fromkeys(used) if u not in avail and u not in SKIP_OPTS], avail


def check_plan(colmap: Path, plan: dict[str, list], logs: Path) -> dict[str, str]:
    """plan = {指令: 要傳入的參數 list}。回傳 {指令: 說明}，只列出有參數不存在的指令（說明含 -h 中相近的名稱）。"""
    bad = {}
    for sub, args in plan.items():
        missing, avail = verify_options(colmap, sub, args, logs)
        if not missing:
            continue
        hint = "；".join(f"--{u}（相近：{', '.join('--' + c for c in difflib.get_close_matches(u, avail, 3)) or '無'}）"
                        for u in missing)
        if not avail:
            hint += "；-h 沒有列出任何參數，COLMAP 可能沒有這個指令"
        bad[sub] = hint
    return bad
