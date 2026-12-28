#!/bin/zsh
# P4-A follow-up: interleaved 0 vs 2 GiB background check (docs/P4A_BGCHECK_PROTOCOL.md). Restores LM Studio on exit.
# Usage: experiments/p4a/run_bgcheck_chain.sh [run|smoke]
set -u
cd "$(dirname "$0")/../.."
TAG=${1:-run}
LOG=results/p4a/chain_bgcheck_${TAG}.log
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
$LMS unload --all >/dev/null 2>&1; sleep 5
$LMS load google/gemma-4-e4b -c 32768 --parallel 1 -y >/dev/null 2>&1
$LMS load text-embedding-nomic-embed-text-v1.5 -y >/dev/null 2>&1
log "LOADED $($LMS ps 2>/dev/null | grep -cE 'gemma|nomic')"
sleep 10
caffeinate -d -i -s $PY experiments/p4a/check_bg.py $TAG > results/p4a/console_bgcheck_${TAG}.log 2>&1
log "END run rc=$? '$(power)'"
$PY experiments/p4a/analyze_bg.py $TAG > results/p4a/console_bgcheck_${TAG}_analysis.log 2>&1
log "END analysis rc=$?"
log "CHAIN DONE"
