#!/bin/zsh
# P4-C1-V: six holdout sessions, then the frozen analysis. Stops at the first session that fails its integrity check
# or exceeds the SSD write budget; never reruns a session (the runner refuses an existing directory).
set -u
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
LOG=results/p4c1v/chain_all.log
mkdir -p results/p4c1v
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
ok() { $PY -c "import json,sys;d=json.load(open('results/p4c1v/$1/session_check.json'));sys.exit(0 if d['pass'] else 1)" 2>/dev/null; }
for K in 1 2 3 4 5 6; do
  OUT=eval_s$K
  if [ -d results/p4c1v/$OUT ]; then log "SKIP $OUT (exists; not rerun)"; ok $OUT || { log "$OUT exists and did not pass: stopping"; exit 1; }; continue; fi
  [ -f results/p4c1v/WRITE_BUDGET_EXCEEDED ] && { log "WRITE BUDGET EXCEEDED: stopping before $OUT"; exit 1; }
  log "SESSION $OUT start"
  experiments/p4c1v/run_chain.sh eval $OUT $K
  ok $OUT || { log "SESSION $OUT FAILED integrity check: stopping"; exit 1; }
  [ -f results/p4c1v/WRITE_BUDGET_EXCEEDED ] && { log "SESSION $OUT exceeded the write budget: stopping"; exit 1; }
  log "SESSION $OUT passed"
  [ $K -lt 6 ] && sleep 180
done
$PY experiments/p4c1v/analyze.py primary > results/p4c1v/console_primary.log 2>&1; log "PRIMARY rc=$?"
log "ALL DONE"
