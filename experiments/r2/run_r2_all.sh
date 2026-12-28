#!/bin/zsh
# Paper B R2: run the sessions in order; stop at the first refusal, guard stop or error (never bypass a refusal).
# Interleaves memory sessions among kill sessions to spread thermal drift. 120 s cool-down per session (run_mlx.sh).
set -u
cd "$(dirname "$0")/../.."
for S in "$@"; do
  experiments/r2/run_r2.sh $S 120 results/r2/session_$S.json --session $S 2>&1 | grep -E "REFUSE|LEDGER|RUN rc|RESTORED|R2 ledger|START|ABORT"
  RC=${pipestatus[1]}
  echo "SESSION $S rc=$RC $(date '+%H:%M:%S')"
  if [ $RC -ne 0 ]; then echo "STOPPING at session $S (rc=$RC)"; exit $RC; fi
done
echo "ALL DONE"
