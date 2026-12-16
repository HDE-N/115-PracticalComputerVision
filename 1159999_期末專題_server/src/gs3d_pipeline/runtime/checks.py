"""品質檢查（checks.json）。

- passed = 所有「非 warn_only」的檢查都通過；warn_only 的檢查只提醒，不影響結束碼。
- checks.json 格式與原資料夾相同：{"passed": bool, "checks": [...]}，執行錯誤時另有 "error"。
- required（M6e）：必要條件（沒過時下一步的輸入是壞的）；gs3d pipeline run 只在必要條件未過時停止，
  其他未過的檢查（品質門檻）只警告。checks.json 只在 required 時才寫 "required": true，其他項目與原版相同。

程式來源：
  ② 檢查的欄位、passed 的定義與 log 標記（OK / ?? / !!）沿用原資料夾 common/core/step.py 的 Step.check / finish
  ③ 自行撰寫（Check / CheckList 類別）；M6e（2026-12-16）：required 欄位、failed_required_names
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str = ""
    warn_only: bool = False
    required: bool = False   # M6e：必要條件

    def to_json(self) -> dict[str, Any]:
        """checks.json 的一項：required 只在 True 時才寫（其他項目的鍵與原版相同）。"""
        d: dict[str, Any] = {"name": self.name, "ok": self.ok, "detail": self.detail, "warn_only": self.warn_only}
        if self.required:
            d["required"] = True
        return d

    @property
    def mark(self) -> str:
        return "OK" if self.ok else ("??" if self.warn_only else "!!")

    def line(self) -> str:
        """log 用的一行（與原資料夾相同）。"""
        return f"   [{self.mark}] {self.name}：{self.detail}"


@dataclass
class CheckList:
    items: list[Check] = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str = "", warn_only: bool = False, required: bool = False) -> Check:
        c = Check(name, bool(ok), str(detail), bool(warn_only), bool(required))
        self.items.append(c)
        return c

    @property
    def passed(self) -> bool:
        return all(c.ok for c in self.items if not c.warn_only)

    def failed_names(self) -> list[str]:
        return [c.name for c in self.items if not c.ok and not c.warn_only]

    def warned_names(self) -> list[str]:
        return [c.name for c in self.items if not c.ok and c.warn_only]

    def failed_required_names(self) -> list[str]:
        """未通過的必要條件（M6e）。"""
        return [c.name for c in self.items if not c.ok and not c.warn_only and c.required]

    def to_json(self, error: str | None = None) -> dict[str, Any]:
        """error 不是 None 時 passed 一律 False（與原資料夾 Step.fail 相同）。"""
        if error is not None:
            return {"passed": False, "error": error, "checks": [c.to_json() for c in self.items]}
        return {"passed": self.passed, "checks": [c.to_json() for c in self.items]}
