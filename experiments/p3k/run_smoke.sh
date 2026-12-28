#!/bin/zsh
# P3-K1/K2 dev smoke. Only the embedding model is loaded (no generation model); LM Studio is restored at the end.
cd "$(dirname "$0")/../.."
LMS=~/.lmstudio/bin/lms
LOG=results/p3k/dev_smoke/console.log
mkdir -p results/p3k/dev_smoke
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  echo "$(date '+%F %T') LM Studio restored: $($LMS ps 2>/dev/null | grep -c qwen) qwen instance(s)" >> $LOG
}
trap restore EXIT
echo "$(date '+%F %T') START $(pmset -g batt | grep -o "'.*'" | head -1)" >> $LOG
$LMS unload --all >> $LOG 2>&1
$LMS load text-embedding-nomic-embed-text-v1.5 -y >> $LOG 2>&1
$LMS ps >> $LOG 2>&1
.venv/bin/python -W ignore experiments/p3k/smoke.py ${1:-all} >> $LOG 2>&1
rc=$?
echo "$(date '+%F %T') END rc=$rc" >> $LOG
exit $rc
