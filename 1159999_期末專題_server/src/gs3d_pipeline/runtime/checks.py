"""品質檢查（checks.json）。

- passed = 所有「非 warn_only」的檢查都通過；warn_only 的檢查只提醒，不影響結束碼。
- checks.json 格式與原資料夾相同：{"passed": bool, "checks": [...]}，執行錯誤時另有 "error"。

程式來源：
  ② 檢查的欄位、passed 的定義與 log 標記（OK / ?? / !!）沿用原資料夾 common/core/step.py 的 Step.check / finish
  ③ 自行撰寫（Check / CheckList 類別）
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str = ""
    warn_only: bool = False

    @property
    def mark(self) -> str:
        return "OK" if self.ok else ("??" if self.warn_only else "!!")

    def line(self) -> str:
        """log 用的一行（與原資料夾相同）。"""
        return f"   [{self.mark}] {self.name}：{self.detail}"


@dataclass
class CheckList:
    items: list[Check] = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str = "", warn_only: bool = False) -> Check:
        c = Check(name, bool(ok), str(detail), bool(warn_only))
        self.items.append(c)
        return c

    @property
    def passed(self) -> bool:
        return all(c.ok for c in self.items if not c.warn_only)

    def failed_names(self) -> list[str]:
        return [c.name for c in self.items if not c.ok and not c.warn_only]

    def warned_names(self) -> list[str]:
        return [c.name for c in self.items if not c.ok and c.warn_only]

    def to_json(self, error: str | None = None) -> dict[str, Any]:
        """error 不是 None 時 passed 一律 False（與原資料夾 Step.fail 相同）。"""
        if error is not None:
            return {"passed": False, "error": error, "checks": [asdict(c) for c in self.items]}
        return {"passed": self.passed, "checks": [asdict(c) for c in self.items]}
