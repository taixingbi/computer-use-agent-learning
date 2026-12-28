#!/bin/zsh
# P4-A development chain: workloads W0-W6, component probe, analysis. Restores LM Studio on exit.
# Usage: experiments/p4a/run_dev_chain.sh [dev|smoke]
set -u
cd "$(dirname "$0")/../.."
TAG=${1:-dev}
LOG=results/p4a/chain_${TAG}.log
PY=.venv/bin/python
LMS=~/.lmstudio/bin/lms
mkdir -p results/p4a
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  log "RESTORED qwen=$($LMS ps 2>/dev/null | grep -c qwen/qwen3-vl-8b)"
}
trap restore EXIT
power() { pmset -g batt | head -1 | sed -E "s/.*'(.*)'.*/\1/"; }
log "START $TAG '$(power)'"
caffeinate -i -s $PY experiments/p4a/run.py $TAG > results/p4a/console_${TAG}.log 2>&1
log "END run rc=$? '$(power)'"
caffeinate -i -s $PY experiments/p4a/components.py --out results/p4a/$TAG/components.json $([[ $TAG == smoke ]] && echo --smoke) \
  > results/p4a/console_${TAG}_components.log 2>&1
log "END components rc=$?"
$PY experiments/p4a/analyze.py $TAG > results/p4a/console_${TAG}_analysis.log 2>&1
log "END analysis rc=$?"
log "CHAIN DONE"
