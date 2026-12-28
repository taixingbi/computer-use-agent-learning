#!/bin/bash
# P3-R chain for one split: R3 (context length), then R4 (workloads). Use under caffeinate -i -s.
# Re-running resumes R4 from completed trials; R3 restarts (its partial rows are kept).
cd "$(dirname "$0")/../.."
SPLIT=${1:?split}
LOG=results/p3r/chain_${SPLIT}.log; mkdir -p results/p3r
echo "$(date '+%F %T') START r3 $SPLIT" >> $LOG
if [ ! -f results/p3r/r3_${SPLIT}/status.json ] || ! grep -q '"state": "complete"' results/p3r/r3_${SPLIT}/status.json; then
  .venv/bin/python experiments/p3r/run.py r3 --split $SPLIT > results/p3r/console_r3_${SPLIT}.log 2>&1
  echo "$(date '+%F %T') END r3 rc=$?" >> $LOG
fi
sleep 20
echo "$(date '+%F %T') START r4 $SPLIT" >> $LOG
.venv/bin/python experiments/p3r/run.py r4 --split $SPLIT > results/p3r/console_r4_${SPLIT}.log 2>&1
echo "$(date '+%F %T') END r4 rc=$?" >> $LOG
