#!/usr/bin/env bash
# 依序重建 park_001、park_002（ingest → … → export；PLAN.md 第 5.32 節）。
# 用法（gs3d 環境；在哪個資料夾執行都可以）：
#   bash scripts/rebuild_park.sh check             只檢查設定與資料，不建立任何結果
#   bash scripts/rebuild_park.sh run               重建兩個場景；做過的場景從停下的步驟接續，已完成的略過
#   bash scripts/rebuild_park.sh run park_002      只重建一個
#   bash scripts/rebuild_park.sh status            看目前進度
# 一個場景停止時會繼續下一個。記錄：workspace/park_logs/<場景>.log、summary.txt。
# 結束碼：0 全部完成；1 有場景沒有完成，或開始前檢查沒有通過。
#
# 程式來源：
#   ② 本專題既有模組：gs3d pipeline run / status（docs/pipeline.md）、gs3d config check
#   ③ 自行撰寫：場景與錄影的對應、開始前檢查、接續與摘要
set -uo pipefail
SELF=$(realpath "$0")              # 換資料夾之前先記住（usage 要讀本檔）
cd "$(dirname "$SELF")/.." || exit 1

ALL_SCENES=(park_001 park_002)
MIN_FREE_GB=60                     # table_002 同樣張數時每個場景約 19 GB
LOG_DIR=workspace/park_logs

sessions_of() {                    # 每個場景的錄影，依拍攝順序
  case "$1" in
    park_001) echo "20261221_122909 20261221_123141" ;;
    park_002) echo "20261221_124214 20261221_125300" ;;
  esac
}

usage() { sed -n '3,7p' "$SELF" | sed 's/^# \{0,1\}//'; }

# 這個場景要用的 gs3d 參數，放進 ARGS：有流程紀錄時接續，沒有時從錄影開始
set_args() {
  local scene=$1 s
  ARGS=(pipeline run --scene "$scene")
  if compgen -G "workspace/pipelines/$scene/run_*" > /dev/null; then
    ARGS+=(--resume)
  else
    for s in $(sessions_of "$scene"); do
      ARGS+=(--source "workspace/incoming/$scene/$s")
    done
  fi
}

check_all() {
  local fail=0 scene free_gb
  if ! command -v gs3d > /dev/null; then
    echo "找不到 gs3d：請先執行 conda activate gs3d"
    return 1
  fi
  free_gb=$(df -BG --output=avail . | tail -1 | tr -dc '0-9')
  echo "硬碟剩餘 ${free_gb} GB（需要 ≥ ${MIN_FREE_GB} GB）"
  if (( free_gb < MIN_FREE_GB )); then
    echo "硬碟空間不足"
    fail=1
  fi
  for scene in "${SCENES[@]}"; do
    echo
    echo "==== 檢查 $scene ===="
    set_args "$scene"
    if ! gs3d config check --scene "$scene" || ! gs3d "${ARGS[@]}" --dry-run; then
      echo "$scene 的檢查沒有通過（原因見上方）"
      fail=1
    fi
  done
  return "$fail"
}

run_all() {
  local scene code start mins result failed=0
  # 自己的訓練或 COLMAP 還在執行時不開始，避免搶顯示卡與 CPU
  if pgrep -u "$(id -u)" -f 'examples/simple_trainer\.py' > /dev/null || pgrep -u "$(id -u)" -x colmap > /dev/null; then
    echo "已經有訓練或 COLMAP 在執行，等它結束後再開始"
    return 1
  fi
  if ! check_all; then
    echo
    echo "開始前檢查沒有通過，沒有開始重建"
    return 1
  fi
  mkdir -p "$LOG_DIR"
  for scene in "${SCENES[@]}"; do
    echo
    echo "==== 重建 $scene（$(date '+%F %T')）===="
    set_args "$scene"
    start=$(date +%s)
    gs3d "${ARGS[@]}" 2>&1 | tee -a "$LOG_DIR/$scene.log"
    code=${PIPESTATUS[0]}
    mins=$(( ($(date +%s) - start) / 60 ))
    case "$code" in
      0) result="完成" ;;
      2) result="停止：必要條件沒有通過" ;;
      130) result="中斷" ;;
      *) result="錯誤" ;;
    esac
    echo "$(date '+%F %T')  $scene  $result（結束碼 $code，$mins 分鐘）" | tee -a "$LOG_DIR/summary.txt"
    if (( code != 0 )); then
      failed=1
      echo "停在 align 的「三角化角點數」時，代表錄影中沒有拍到（或拍不清楚）標定板；前面的 sfm 結果仍然可用"
    fi
    if (( code == 130 )); then     # 使用者中斷：不再開始下一個場景
      break
    fi
  done
  echo
  if (( failed )); then
    echo "有場景沒有完成。處理後再執行一次同樣的指令，會從停下的步驟接續"
  else
    echo "全部完成"
  fi
  return "$failed"
}

action=${1:-}
SCENES=("${ALL_SCENES[@]}")
if [[ $# -ge 2 ]]; then
  if [[ -z "$(sessions_of "$2")" ]]; then
    echo "沒有這個場景：$2（可用：${ALL_SCENES[*]}）"
    exit 1
  fi
  SCENES=("$2")
fi

case "$action" in
  check) check_all ;;
  run) run_all ;;
  status)
    for scene in "${SCENES[@]}"; do
      if compgen -G "workspace/pipelines/$scene/run_*" > /dev/null; then
        gs3d pipeline status --scene "$scene"
      else
        echo "$scene：還沒有開始"
      fi
    done
    ;;
  *) usage; exit 1 ;;
esac
