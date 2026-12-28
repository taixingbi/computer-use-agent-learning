#!/bin/bash
# P2-G development chain: run each phase sequentially, stop at the first failure. Use under caffeinate -i -s.
cd "$(dirname "$0")/../.."
LOG=results/p2g/chain_dev.log; mkdir -p results/p2g
for step in "chunk --reps 2" "capacity --reps 2" "lru --reps 3" "grid --reps 3" "traces_dev"; do
  name=${step%% *}
  echo "$(date '+%F %T') START $step" >> $LOG
  .venv/bin/python experiments/p2g_cache/run.py $step > results/p2g/console_$name.log 2>&1
  rc=$?
  echo "$(date '+%F %T') END $name rc=$rc" >> $LOG
  [ $rc -ne 0 ] && { echo "$(date '+%F %T') CHAIN STOPPED" >> $LOG; exit $rc; }
  sleep 20
done
echo "$(date '+%F %T') CHAIN DONE" >> $LOG
