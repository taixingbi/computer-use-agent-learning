#!/bin/zsh
# P4-C: four evaluation sessions, then the frozen analysis. Stops at the first session that fails its integrity
# check; never reruns a session (the runner refuses an existing directory).
set -u
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
LOG=results/p4c/chain_all.log
mkdir -p results/p4c
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
ok() { $PY -c "import json,sys;d=json.load(open('results/p4c/$1/session_check.json'));sys.exit(0 if d['pass'] else 1)" 2>/dev/null; }
for K in 1 2 3 4; do
  OUT=eval_s$K
  if [ -d results/p4c/$OUT ]; then log "SKIP $OUT (exists; not rerun)"; ok $OUT || { log "$OUT exists and did not pass: stopping"; exit 1; }; continue; fi
  log "SESSION $OUT start"
  experiments/p4c/run_chain.sh eval $OUT $K
  ok $OUT || { log "SESSION $OUT FAILED integrity check: stopping"; exit 1; }
  log "SESSION $OUT passed"
  [ $K -lt 4 ] && sleep 120
done
$PY experiments/p4c/analyze.py primary > results/p4c/console_primary.log 2>&1; log "PRIMARY rc=$?"
log "ALL DONE"
