#!/bin/zsh
# P4-B-V: 5 validation sessions, then 2 drift sessions, then the pre-registered analyses. Stops at the first session
# that fails its integrity check; never reruns a session (the runner refuses an existing directory).
set -u
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
LOG=results/p4bv/chain_all.log
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
ok() { $PY -c "import json,sys;d=json.load(open('results/p4bv/$1/session_check.json'));sys.exit(0 if d['pass'] else 1)" 2>/dev/null; }
for S in val:1 val:2 val:3 val:4 val:5 drift:1 drift:2; do
  M=${S%%:*}; K=${S##*:}; OUT=${M}_s$K
  if [ -d results/p4bv/$OUT ]; then log "SKIP $OUT (exists; not rerun)"; ok $OUT || { log "$OUT exists and did not pass: stopping"; exit 1; }; continue; fi
  log "SESSION $OUT start"
  experiments/p4bv/run_chain.sh $M $OUT $K
  ok $OUT || { log "SESSION $OUT FAILED integrity check: stopping"; exit 1; }
  log "SESSION $OUT passed"
  sleep 120
done
$PY experiments/p4bv/analyze.py phase1 > results/p4bv/console_phase1.log 2>&1; log "PHASE1 rc=$?"
$PY experiments/p4bv/analyze.py phase2 > results/p4bv/console_phase2.log 2>&1; log "PHASE2 rc=$?"
log "ALL DONE"
