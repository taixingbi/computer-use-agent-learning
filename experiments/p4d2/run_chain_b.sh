#!/bin/zsh
# P4-D2 Phase B holdout chain: three probe traces (frozen seeds 11, 12, 13), cooling between runs.
cd "$(dirname "$0")/../.."
for s in 11 12 13; do
  experiments/p4d2/run_p4d2.sh probe_h$s 30 experiments/p4d2/probe.py results/p4d2/holdout/probe_h$s.json --plan holdout --seed $s
  rc=$?; echo "seed $s rc=$rc"; [ $rc -eq 5 ] && exit 5
  tail -1 results/p4d2/holdout/console_probe_h$s.log | cut -c1-300
  sleep 30
done
