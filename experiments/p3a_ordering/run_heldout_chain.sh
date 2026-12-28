#!/bin/bash
# P3-A held-out chain: index, then the single frozen held-out run. Use under caffeinate -i -s.
# Re-running resumes: indexing skips completed users; the run resumes from its checkpoint.
cd "$(dirname "$0")/../.."
LOG=results/p3a/chain_heldout.log; mkdir -p results/p3a
echo "$(date '+%F %T') START index" >> $LOG
.venv/bin/python experiments/p3a_ordering/run.py index --split heldout >> results/p3a/console_heldout_index.log 2>&1
rc=$?; echo "$(date '+%F %T') END index rc=$rc" >> $LOG; [ $rc -ne 0 ] && exit $rc
sleep 20
echo "$(date '+%F %T') START run" >> $LOG
.venv/bin/python experiments/p3a_ordering/run.py run --split heldout >> results/p3a/console_heldout.log 2>&1
rc=$?; echo "$(date '+%F %T') END run rc=$rc" >> $LOG; exit $rc
