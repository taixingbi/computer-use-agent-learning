#!/bin/zsh
# P3-K HELD-OUT chain: every experiment once, in the frozen order (docs/P3K_PROTOCOL.md section 9).
# Each step refuses to run unless the freeze hashes match and its output directory does not exist.
# Stops at the first failing step. LM Studio's original configuration is restored after every step and on exit.
# Run under: caffeinate -i -s experiments/p3k/run_heldout_chain.sh   (lid open)
cd "$(dirname "$0")/../.."
LOG=results/p3k/chain_heldout.log
LMS=~/.lmstudio/bin/lms
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  echo "$(date '+%F %T') RESTORED qwen=$($LMS ps 2>/dev/null | grep -c qwen)" >> $LOG
}
trap restore EXIT
.venv/bin/python experiments/p3k/freeze.py check || exit 2
step() {
  name=$1; mode=$2; shift 2
  echo "$(date '+%F %T') START $name $(pmset -g batt | grep -o "'.*'" | head -1)" >> $LOG
  if [ "$mode" = embed ]; then
    $LMS unload --all >/dev/null 2>&1
    $LMS load text-embedding-nomic-embed-text-v1.5 -y >/dev/null 2>&1
  fi
  .venv/bin/python -W ignore "$@" > results/p3k/console_heldout_$name.log 2>&1
  rc=$?
  echo "$(date '+%F %T') END $name rc=$rc" >> $LOG
  restore
  [ $rc -ne 0 ] && exit $rc
}
step k6det none experiments/p3k/heldout.py k6det
step k3 embed experiments/p3k/heldout.py k3
step k45 self experiments/p3k/heldout.py k45
step k6gen self experiments/p3k/heldout.py k6gen
echo "$(date '+%F %T') START analysis" >> $LOG
.venv/bin/python -W ignore experiments/p3k/analyze_heldout.py > results/p3k/console_heldout_analysis.log 2>&1
echo "$(date '+%F %T') END analysis rc=$?" >> $LOG
echo "$(date '+%F %T') CHAIN DONE" >> $LOG
