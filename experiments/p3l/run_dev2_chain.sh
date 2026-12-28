#!/bin/zsh
# P3-L dev round 2 chain (dev only). Stops at the first failing step; each step has its own guards.
cd "$(dirname "$0")/../.."
LOG=results/p3l/chain_dev2.log
for step in "del" "temporal" "l3e" "xreg"; do
  echo "$(date '+%F %T') START $step $(pmset -g batt | grep -o "'.*'" | head -1)" >> $LOG
  .venv/bin/python experiments/p3l/dev2.py $step > results/p3l/console_dev2_$step.log 2>&1
  rc=$?
  echo "$(date '+%F %T') END $step rc=$rc" >> $LOG
  [ $rc -ne 0 ] && exit $rc
done
echo "$(date '+%F %T') CHAIN DONE" >> $LOG
