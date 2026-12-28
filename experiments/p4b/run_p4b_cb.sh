#!/bin/zsh
# P4-B Amendment 3 counterbalanced sentinel check: two experiment sessions (cb1, cb2), then the pre-registered analysis.
# Stops at the first session that does not pass its integrity check. Never reruns a session.
set -u
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
LOG=results/p4b/chain_sentinel_cb.log
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
for K in 1 2; do
  log "SESSION cb$K start"
  experiments/p4b/run_p4b_chain.sh sentinel_cb sentinel_cb$K $K
  if ! $PY -c "import json,sys;d=json.load(open('results/p4b/sentinel_cb$K/session_check.json'));sys.exit(0 if d['pass'] else 1)" 2>/dev/null; then
    log "SESSION cb$K FAILED integrity check: stopping"; exit 1
  fi
  log "SESSION cb$K passed"
  [ $K = 1 ] && sleep 120                       # cool-down between experiment sessions (each also has its own cool start)
done
$PY experiments/p4b/analyze.py sentinel_cb > results/p4b/console_sentinel_cb_analysis.log 2>&1
log "CB ANALYSIS rc=$?"
log "CB DONE"
