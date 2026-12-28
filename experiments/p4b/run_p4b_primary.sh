#!/bin/zsh
# P4-B primary: the three approved sessions in order. Each session runs through run_p4b_chain.sh (load, run,
# restore qwen, session integrity check). Stops at the first session that does not pass its integrity check;
# never reruns a session (the runner refuses an existing output directory).
# Usage: P4B_PRIMARY_APPROVED=1 experiments/p4b/run_p4b_primary.sh [first_session]
set -u
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
LOG=results/p4b/chain_primary.log
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
[ "${P4B_PRIMARY_APPROVED:-}" = 1 ] || { log "REFUSED: P4B_PRIMARY_APPROVED not set"; exit 2; }
for K in $(seq ${1:-1} 3); do
  log "SESSION $K start"
  experiments/p4b/run_p4b_chain.sh primary primary_s$K $K
  if ! $PY -c "import json,sys;d=json.load(open('results/p4b/primary_s$K/session_check.json'));sys.exit(0 if d['pass'] else 1)" 2>/dev/null; then
    log "SESSION $K FAILED integrity check: stopping"; exit 1
  fi
  log "SESSION $K passed"
done
$PY experiments/p4b/analyze.py primary > results/p4b/console_primary_analysis.log 2>&1
log "PRIMARY ANALYSIS rc=$?"
log "PRIMARY DONE"
