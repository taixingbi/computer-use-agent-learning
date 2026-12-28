#!/bin/zsh
# P4-D5 Phase C primary chain (docs/P4D5_PROTOCOL.md section 6.4): seeds 81, 82, 83, one engine session each, WA,
# frozen gap from results/p4d5/frozen.json; policy order rotated per seed for thermal balance.
cd "$(dirname "$0")/../.."
GAP=$(.venv/bin/python -c "import json;print(json.load(open('results/p4d5/frozen.json'))['gap'])")
mkdir -p results/p4d5/primary
for S in 81 82 83; do
  case $S in 81) RUNS=UNB,CAP6,LRU512,OFF512;; 82) RUNS=OFF512,UNB,CAP6,LRU512;; 83) RUNS=LRU512,OFF512,UNB,CAP6;; esac
  echo "seed $S gap $GAP runs $RUNS"
  P4D5_PHASE=C experiments/p4d5/run_p4d5.sh pol_s$S 30 experiments/p4d5/pol5.py results/p4d5/primary/pol_s$S.json --seed $S --workload WA --gap $GAP --runs $RUNS
  RC=$?; echo "seed $S rc=$RC"
  if [ $RC -ne 0 ]; then echo "STOP: rc $RC"; break; fi
  if grep -q "SESSION STOP" results/p4d5/primary/console_pol_s$S.log; then echo "STOP: session stop in seed $S"; break; fi
done
