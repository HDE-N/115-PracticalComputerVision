#!/usr/bin/env bash
# 提交前的檢查：ruff（lint）、mypy、pytest（不含 gpu / parity）。
# 用法：bash scripts/check.sh          （在 gs3d 環境、專案根目錄執行）
#       bash scripts/check.sh --fix    （先讓 ruff 自動修正可安全修正的項目，例：import 排序，再檢查）
# 不使用 ruff format：本專案保留對齊的行內中文註解（CONTRIBUTING.md 第 3 節）。
#
# 程式來源：③ 自行撰寫
set -uo pipefail
cd "$(dirname "$0")/.."

fail=0
step() { echo; echo "==== $1 ===="; }

if [[ "${1:-}" == "--fix" ]]; then
  step "ruff 自動修正"
  ruff check --fix src tests || true
fi

step "ruff check（lint）"
ruff check src tests || fail=1

step "mypy（src）"
mypy src || fail=1

step "pytest（不含 gpu / parity）"
pytest -m "not gpu and not parity" || fail=1

echo
if [[ $fail -ne 0 ]]; then
  echo "檢查未通過（見上方標示的項目）"
  exit 1
fi
echo "全部通過"
