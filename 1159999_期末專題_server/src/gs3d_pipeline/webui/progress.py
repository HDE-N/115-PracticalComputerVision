"""工作頁的訓練曲線、預計完成的時刻、其他使用者的顯示卡用量（M11c，PLAN.md 第 5.31 節 O）。

- training_view()：一次訓練的誤差、點數，以及中途評估的品質。
  來源是 gsplat 的 log；60 萬步時有 118 MB，所以每次只讀新增的部分，累計的結果留在記憶體。
- add_finish()：把預計完成的時刻加進排程頁的內容。沒有依據時為 None，不猜。
- hide_other_users()：其他使用者的程式只留下合計的記憶體用量，程式名稱與 pid 不送到網頁。
- 全部只讀檔案。

程式來源：
  ① Python 標準函式庫 os、re、threading；Linux 的 /proc/<pid>（程序的擁有者）
     - [引用] log 的格式：tqdm 的進度列（gsplat simple_trainer.py 的 pbar.set_description）、
       gsplat strategy/default.py 與 mcmc.py 印出的「Step N: … Now having M GSs」、Runner.eval 的 stats/val_step*.json
  ② 本專題既有模組：webui/rebuild（step_seconds）、adapters/gsplat（step_of）
  ③ 自行撰寫（M11c，2026-12-23）
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline.adapters.gsplat import step_of
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import RUN_NAME_RE
from gs3d_pipeline.webui.phrases import step_text
from gs3d_pipeline.webui.readers import NotFound, read_json_safe
from gs3d_pipeline.webui.rebuild import step_seconds

log = logging.getLogger("gs3d.webui")

BINS = 240                                  # 曲線最多這麼多點
CHUNK = 8 * 1024 * 1024
CACHE_MAX = 8                               # 記憶體裡最多留幾次訓練的曲線
MIN_FRACTION = 0.01                         # 訓練進度少於這個比例時，速度還不穩定，不推估
LOSS_RE = re.compile(rb"loss=([\d.]+)\|[^\r\n]*?(\d+)/(\d+) \[")
COUNT_RE = re.compile(rb"Step (\d+): [^\r\n]*?Now having (\d+) GSs")
TRAIN_RE = re.compile(r"訓練 (\d+)/(\d+)，已 ([\d:]+)")          # steps/train.py 寫進 status.json 的訊息


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


# ================================================================ 訓練曲線
class LogCurve:
    """一個 gsplat log 的誤差與點數；update() 只讀上次之後新增的內容。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()
        self._reset()

    def _reset(self) -> None:
        self.offset = 0
        self.rest = b""                                 # 還沒寫完的最後一行
        self.step = self.total = 0
        self.sums = [0.0] * BINS
        self.hits = [0] * BINS
        self.counts: dict[int, int] = {}

    def update(self) -> None:
        with self.lock:
            size = self.path.stat().st_size
            if size < self.offset:                      # 檔案被換掉
                self._reset()
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                while chunk := f.read(CHUNK):
                    self.offset += len(chunk)
                    data = self.rest + chunk
                    cut = max(data.rfind(b"\n"), data.rfind(b"\r")) + 1
                    self.rest = data[cut:]
                    self._feed(data[:cut])

    def _feed(self, data: bytes) -> None:
        for m in LOSS_RE.finditer(data):
            step, total = int(m[2]), int(m[3])
            if total <= 0:
                continue
            self.step, self.total = step, total
            k = min(step * BINS // total, BINS - 1)
            self.sums[k] += float(m[1])
            self.hits[k] += 1
        for m in COUNT_RE.finditer(data):
            self.counts[int(m[1])] = int(m[2])          # 同一步會先增加再刪減：留最後的數字

    def view(self) -> dict[str, Any]:
        with self.lock:
            loss = [[round((k + 0.5) * self.total / BINS), self.sums[k] / self.hits[k]]
                    for k in range(BINS) if self.hits[k]]
            counts = [list(x) for x in sorted(self.counts.items())]
            if len(counts) > BINS:
                counts = [*counts[::len(counts) // BINS + 1], counts[-1]]
            return {"step": self.step, "total": self.total, "loss": loss, "count": counts}


_curves: OrderedDict[str, LogCurve] = OrderedDict()
_curves_lock = threading.Lock()


def _curve_of(path: Path) -> LogCurve:
    with _curves_lock:
        c = _curves.setdefault(str(path), LogCurve(path))
        _curves.move_to_end(str(path))
        while len(_curves) > CACHE_MAX:
            _curves.popitem(last=False)
        return c


def training_view(paths: ProjectPaths, scene: str, run: str) -> dict[str, Any]:
    """GET /api/next/training/<場景>/<run>；scene 由呼叫端檢查過。"""
    rd = step_dir(paths.runs_dir, "train", scene) / run
    path = rd / "logs" / "gsplat_train.log"
    if not RUN_NAME_RE.match(run) or not path.is_file():
        raise NotFound(f"場景 {scene} 沒有這次訓練的紀錄：{run}")
    c = _curve_of(path)
    c.update()
    evals = []
    for p in sorted((rd / "gsplat" / "stats").glob("val_step*.json"), key=step_of):
        d = _dict(read_json_safe(p))
        if d.get("psnr") is not None:
            evals.append({"step": step_of(p) + 1, **{k: d.get(k) for k in ("psnr", "ssim", "lpips")}})
    return {"scene": scene, "run": run, **c.view(), "evals": evals}


# ================================================================ 預計完成的時刻
def _clock_seconds(text: str) -> int:
    """tqdm 的時間 "19:25:31"、"25:31" → 秒。"""
    out = 0
    for part in text.split(":"):
        out = out * 60 + int(part)
    return out


def step_left(entry: Mapping[str, Any], usual: float | None) -> float | None:
    """執行中的這一步還要幾秒；沒有依據時 None。entry：overview.running_entry；usual：這一步過去的耗時。"""
    if entry.get("step") == "train" and (m := TRAIN_RE.search(str(entry.get("message") or ""))):
        i, n, used = int(m[1]), int(m[2]), _clock_seconds(m[3])
        if n > 0 and i / n >= MIN_FRACTION:
            return used * (n - i) / i
    elapsed = entry.get("elapsed_s")
    if usual is None or elapsed is None or elapsed >= usual:
        return None
    return usual - float(elapsed)


def _rest_of(job: Mapping[str, Any], step: str) -> list[str]:
    steps = [str(s) for s in _dict(job.get("plan")).get("steps", [])]
    return steps[steps.index(step) + 1:] if step in steps else []


def add_finish(paths: ProjectPaths, queue: dict[str, Any], jobs: Iterable[Mapping[str, Any]], now: datetime) -> None:
    """queue["running"] 的每一項加上 finish_ts（這一步）、job_finish_ts（整個重建）與 unknown（沒有紀錄的步驟）。"""
    active = {str(j["scene"]): j for j in jobs if j.get("state") == "running"}
    for e in queue["running"]:
        scene, step = str(e["scene"]), str(e["step"])
        job = active.get(scene, {})
        rest = _rest_of(job, step)
        e.update(finish_ts=None, job_finish_ts=None, unknown=[])
        if step not in PIPELINE_ORDER:                 # 比較實驗等：沒有可以對照的紀錄
            continue
        try:
            cfg = load_config(paths, scene, list(_dict(job.get("plan")).get("sets", [])))
            usual = step_seconds(paths, scene, [step, *rest], cfg)
        except Exception:                              # 只影響顯示，不能讓整個工作頁讀不到
            log.exception("無法預估完成時間")
            continue
        left = step_left(e, usual[step])
        if left is None:
            continue
        e["finish_ts"] = now.timestamp() + left
        if rest:
            e["unknown"] = [step_text(s).title for s in rest if usual[s] is None]
            if not e["unknown"]:
                e["job_finish_ts"] = e["finish_ts"] + sum(usual[s] or 0.0 for s in rest)


# ================================================================ 其他使用者
def hide_other_users(system: Mapping[str, Any], proc_root: Path = Path("/proc")) -> dict[str, Any]:
    """gpu_apps 換成 others_mib：其他使用者的程式合計用了多少顯示卡記憶體。"""
    mine, others = os.getuid(), 0.0
    for a in system.get("gpu_apps") or []:
        try:
            owner = (proc_root / str(a.get("pid"))).stat().st_uid
        except OSError:                                # 程式剛結束
            continue
        if owner != mine:
            others += float(a.get("memory_used_mib") or 0)
    return {**{k: v for k, v in system.items() if k != "gpu_apps"}, "others_mib": others}
