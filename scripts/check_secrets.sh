#!/usr/bin/env bash
# 檢查要 commit 或 push 的內容有沒有 IP、帳號、埠號、主機名稱、金鑰、個人 email（規則見 CLAUDE.md）。只讀，不改檔案。
#   bash scripts/check_secrets.sh staged            這次要 commit 的內容（已經 git add 的）
#   bash scripts/check_secrets.sh push              還沒 push 的所有提交，逐一檢查
#   bash scripts/check_secrets.sh history           整個歷史
# 也可以當 git 的 pre-push hook，每次 push 前自動檢查，有疑似內容就擋下。啟用（每個 clone 做一次，在倉庫根目錄執行）：
#   ln -s ../../scripts/check_secrets.sh .git/hooks/pre-push
# 實際值的清單在 .claude/sensitive.txt（不上傳，一行一個）；沒有這個檔案時只檢查一般規則，並提醒。
# 結束碼：0 沒有發現；1 有疑似內容；2 用法錯誤。
#
# 程式來源：① git（log、diff；pre-push 的輸入格式見 githooks 說明）、GNU grep ③ 自行撰寫（2026-12-23）
set -uo pipefail
export LC_ALL=C.UTF-8
cd "$(git rev-parse --show-toplevel)" || exit 2

LIST=.claude/sensitive.txt
FOUND=0
# 可以出現的位址：本機、遮罩、RFC 5737 範例位址、測試用的 10.0.0.2、熱點的預設位址
OK_IP='^(0\.0\.0\.0|127\.[0-9.]+|255\.[0-9.]+|192\.0\.2\.[0-9]+|198\.51\.100\.[0-9]+|203\.0\.113\.[0-9]+|10\.0\.0\.2|10\.42\.0\.1)$'
# 金鑰與 token：寫成字元類別，這個檔案本身才不會被比對到
KEYS='BEGIN [A-Z ]*PRIVATE[ ]KEY|gh[pousr]_[A-Za-z0-9]{20}|github_pat[_]|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30}|xox[bap]-[0-9]'

report() {                         # 標題、內容（空的就不印）
  [[ -n "$2" ]] || return 0
  FOUND=1
  echo "!! $1"
  printf '%s\n' "$2" | cut -c1-200 | sort -u | head -20 | sed 's/^/     /'
}

scan_text() {                      # 從標準輸入讀 diff，只看新增的行（二進位檔 git 本來就不列內容）
  local tmp ips ip bad=""
  tmp=$(mktemp)
  grep -aE '^\+' > "$tmp"
  # 前後不能是數字或點；pip 的「==4.10.0.84」是版本號，不算
  ips=$(grep -aoP '(?<![\d.=])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])' "$tmp" | sort -u)
  for ip in $ips; do
    [[ $ip =~ $OK_IP ]] || bad+="$ip"$'\n'
  done
  report "IP 位址（或四段的版本號，請確認）" "${bad%$'\n'}"
  report "金鑰或 token" "$(grep -aE "$KEYS" "$tmp")"
  if [[ -s $LIST ]]; then
    report "清單 $LIST 裡的實際值" "$(grep -awF -f "$LIST" "$tmp")"
  fi
  rm -f "$tmp"
}

scan_commits() {                   # git log 的範圍
  local mails
  echo "檢查 $(git rev-list --count "$@") 個提交"
  scan_text < <(git log -p --no-color --format='+%B' "$@")
  mails=$(git log --format='%ae%n%ce' "$@" | sort -u | grep -vE '(@users\.noreply\.github\.com|^noreply@(github|anthropic)\.com)$')
  report "提交的作者 email（請改用 GitHub 的 noreply 位址）" "$mails"
}

[[ -s $LIST ]] || echo "提醒：沒有 $LIST，只檢查一般規則"

if [[ $(basename "$0") == pre-push ]]; then
  ZERO='^0+$'
  while read -r _ local_sha _ remote_sha; do
    [[ $local_sha =~ $ZERO ]] && continue                     # 刪除遠端分支：沒有要送出的內容
    if [[ $remote_sha =~ $ZERO ]] || ! git cat-file -e "$remote_sha" 2> /dev/null; then
      scan_commits "$local_sha"
    else
      scan_commits "$local_sha" --not "$remote_sha"
    fi
  done
else
  case "${1:-}" in
    staged) scan_text < <(git diff --cached --no-color) ;;
    push) scan_commits HEAD --not --remotes ;;
    history) scan_commits HEAD ;;
    *) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
  esac
fi

if (( FOUND )); then
  echo "發現疑似內容，已停止。確認後改成佔位符（CLAUDE.md 第 2 節）；確定沒有問題時才用 git push --no-verify"
  exit 1
fi
echo "沒有發現 IP、金鑰、清單中的實際值或個人 email"
