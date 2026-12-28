#!/bin/zsh
# P4-B chain: load Gemma 32K parallel 1 + Nomic, run a mode, restore LM Studio, record the restored state, analyse.
# Usage: experiments/p4b/run_p4b_chain.sh smoke|sentinel_dev [out_name]
#        experiments/p4b/run_p4b_chain.sh primary primary_sK K   (needs P4B_PRIMARY_APPROVED=1)
set -u
cd "$(dirname "$0")/../.."
MODE=${1:?mode}
OUT=${2:-$MODE}
SESSION=${3:-1}
OUTD=results/p4b/$OUT
LOG=results/p4b/chain_${OUT}.log
PY=.venv/bin/python
LMS=~/.lmstudio/bin/lms
mkdir -p results/p4b
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  log "RESTORED qwen=$($LMS ps 2>/dev/null | grep -c qwen/qwen3-vl-8b)"
}
trap restore EXIT
power() { pmset -g batt | head -1 | sed -E "s/.*'(.*)'.*/\1/"; }
log "START $MODE '$(power)'"
$LMS unload --all >/dev/null 2>&1; sleep 5
$LMS load google/gemma-4-e4b -c 32768 --parallel 1 -y >/dev/null 2>&1
$LMS load text-embedding-nomic-embed-text-v1.5 -y >/dev/null 2>&1
log "LOADED $($LMS ps 2>/dev/null | grep -cE 'gemma|nomic')"
sleep 10
caffeinate -d -i -s $PY experiments/p4b/run.py $MODE --out $OUT --session $SESSION > results/p4b/console_${OUT}.log 2>&1
RC=$?
log "END run rc=$RC '$(power)'"
restore
$LMS ps --json > $OUTD/restore_check.raw.json 2>/dev/null
$PY -c "import json;d=json.load(open('$OUTD/restore_check.raw.json'));json.dump([{k:x.get(k) for k in ('identifier','modelKey','type','contextLength','parallel')} for x in d],open('$OUTD/restore_check.json','w'),indent=1)"
rm -f $OUTD/restore_check.raw.json
if [ $MODE = primary ] || [ $MODE = sentinel_cb ]; then A=${MODE}_check; else A=$OUT; fi
$PY experiments/p4b/analyze.py $A $OUT > results/p4b/console_${OUT}_analysis.log 2>&1
log "END analysis rc=$?"
log "CHAIN DONE"
