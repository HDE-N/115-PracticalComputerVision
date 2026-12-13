"""系統狀態：溫度、電壓旗標（vcgencmd get_throttled）、記憶體、本行程的 CPU 使用率與執行緒數。

不是 Pi 的機器上（例：在伺服器跑測試）vcgencmd 不存在，相關數值為 None，不會出錯。

程式來源：
  ① Python 標準函式庫 subprocess、os.times、threading；Raspberry Pi `vcgencmd get_throttled`、`vcgencmd measure_temp`
  ② run_cmd、THROTTLE_BITS、get_throttled、decode_throttled、undervoltage_now、read_temp_c、read_mem_used_mb
     移植自原資料夾 common/pi_common.py
  ③ 自行撰寫：ProcessMeter（本行程 CPU 使用率；P0 驗收用來確認重新整理後資源回到原值）
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path


def run_cmd(args: list[str], timeout: float = 5.0) -> tuple[int, str]:
    """執行系統指令，回傳 (結束碼, stdout + stderr)；找不到指令 127、逾時 124。"""
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, f"找不到指令 {args[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"{args[0]} 逾時"


# ---------------------------------------------------------------- 供電、溫度
THROTTLE_BITS = {
    0: "目前電壓不足", 1: "目前 CPU 頻率受限", 2: "目前降頻", 3: "目前達溫度軟限制",
    16: "曾經電壓不足", 17: "曾經 CPU 頻率受限", 18: "曾經降頻", 19: "曾經達溫度軟限制",
}


def get_throttled() -> int | None:
    code, out = run_cmd(["vcgencmd", "get_throttled"])
    m = re.search(r"0x([0-9a-fA-F]+)", out)
    return int(m.group(1), 16) if code == 0 and m else None


def decode_throttled(value: int | None) -> list[str]:
    if value is None:
        return ["無法讀取（vcgencmd 不可用）"]
    return [text for bit, text in THROTTLE_BITS.items() if value & (1 << bit)]


def undervoltage_now(value: int | None) -> bool:
    return value is not None and bool(value & 1)


def read_temp_c() -> float | None:
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text().strip()) / 1000.0
    except (OSError, ValueError):
        code, out = run_cmd(["vcgencmd", "measure_temp"])
        m = re.search(r"([\d.]+)", out)
        return float(m.group(1)) if code == 0 and m else None


def read_mem_used_mb() -> float | None:
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0])
        return (info["MemTotal"] - info["MemAvailable"]) / 1024.0
    except (OSError, KeyError, ValueError):
        return None


class ProcessMeter:
    """本行程的 CPU 使用率（兩次呼叫之間；100% = 一個核心滿載）與執行緒數。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last = (time.monotonic(), self._cpu_s())
        self._pct = 0.0

    @staticmethod
    def _cpu_s() -> float:
        t = os.times()
        return t.user + t.system

    def sample(self) -> dict[str, float | int]:
        now, cpu = time.monotonic(), self._cpu_s()
        with self._lock:
            t0, c0 = self._last
            if now - t0 >= 0.5:
                self._pct = max(0.0, (cpu - c0) / (now - t0) * 100.0)
                self._last = (now, cpu)
            return {"cpu_pct": round(self._pct, 1), "threads": threading.active_count()}


def system_status(meter: ProcessMeter) -> dict[str, object]:
    thr = get_throttled()
    mem = read_mem_used_mb()
    temp = read_temp_c()
    return {
        "temp_c": None if temp is None else round(temp, 1),
        "throttled_hex": None if thr is None else hex(thr),
        "throttled": decode_throttled(thr),
        "undervoltage_now": undervoltage_now(thr),
        "mem_used_mb": None if mem is None else round(mem),
        **meter.sample(),
    }
