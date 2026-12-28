#!/bin/zsh
# P4-C1-V chain: load Gemma 32K parallel 1 + Nomic, run one experiment session, restore LM Studio, record the restored
# state, run the session check. Usage: experiments/p4c1v/run_chain.sh smoke|eval OUT_NAME [K]
set -u
cd "$(dirname "$0")/../.."
MODE=${1:?mode}; OUT=${2:?out}; K=${3:-1}
OUTD=results/p4c1v/$OUT
LOG=results/p4c1v/chain_${OUT}.log
PY=.venv/bin/python
LMS=~/.lmstudio/bin/lms
mkdir -p results/p4c1v
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  log "RESTORED qwen=$($LMS ps 2>/dev/null | grep -c qwen/qwen3-vl-8b)"
}
trap restore EXIT
power() { pmset -g batt | head -1 | sed -E "s/.*'(.*)'.*/\1/"; }
log "START $MODE $OUT '$(power)'"
$LMS unload --all >/dev/null 2>&1; sleep 5
$LMS load google/gemma-4-e4b -c 32768 --parallel 1 -y >/dev/null 2>&1
$LMS load text-embedding-nomic-embed-text-v1.5 -y >/dev/null 2>&1
log "LOADED $($LMS ps 2>/dev/null | grep -cE 'gemma|nomic')"
sleep 10
caffeinate -d -i -s $PY experiments/p4c1v/run.py $MODE --session $K > results/p4c1v/console_${OUT}.log 2>&1; RC=$?
lsof -nP 2>/dev/null | awk '$9 ~ /^\/private\/tmp\/tmp/ {print $1, $7}' > $OUTD/engine_cache_files.txt  # passive: engine temp-store size (command, bytes)
log "END run rc=$RC '$(power)'"
restore
$LMS ps --json > $OUTD/restore_check.raw.json 2>/dev/null
$PY -c "import json;d=json.load(open('$OUTD/restore_check.raw.json'));json.dump([{k:x.get(k) for k in ('identifier','modelKey','type','contextLength','parallel')} for x in d],open('$OUTD/restore_check.json','w'),indent=1)"
rm -f $OUTD/restore_check.raw.json
$PY experiments/p4c1v/analyze.py check $OUT > results/p4c1v/console_${OUT}_check.log 2>&1
log "END check rc=$?"
$PY experiments/p4c1v/analyze.py writes $OUT > results/p4c1v/console_${OUT}_writes.log 2>&1; WR=$?
log "END writes rc=$WR"
[ $WR -eq 0 ] || touch results/p4c1v/WRITE_BUDGET_EXCEEDED
log "CHAIN DONE"
