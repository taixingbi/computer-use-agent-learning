#!/bin/zsh
# P4-D2 Phases C/E primary chain (frozen seeds 21, 22, 23; all four policies per seed, order rotated in rtc.py),
# then Phase F (5 repetitions). Cooling between runs. run_p4d2.sh refuses to start past the ledger stop threshold.
cd "$(dirname "$0")/../.."
for s in 21 22 23; do
  experiments/p4d2/run_p4d2.sh rtc_s$s 30 experiments/p4d2/rtc.py results/p4d2/primary/rtc_s$s.json --plan primary --seed $s
  rc=$?; echo "seed $s rc=$rc"; [ $rc -eq 5 ] && exit 5
  grep -E "^(LRU|FIXED|D1|D2|SAFETY|RUN WRITE)" results/p4d2/primary/console_rtc_s$s.log
  sleep 45
done
experiments/p4d2/run_p4d2.sh faults 30 experiments/p4d2/faults.py results/p4d2/faults/faults.json --reps 5
echo "faults rc=$?"
