#!/bin/zsh
# P4-D3 Phases C/D primary chain: seeds 41, 42, 43 (frozen), each one engine session through run_p4d3.sh.
cd "$(dirname "$0")/../.."
for S in 41 42 43; do
  experiments/p4d3/run_p4d3.sh alloc_s$S 30 experiments/p4d3/alloc.py results/p4d3/primary/alloc_s$S.json --plan primary --seed $S
  RC=$?; echo "seed $S rc=$RC"
  if [ $RC -eq 5 ] || [ $RC -eq 6 ]; then echo "STOP: budget refusal"; break; fi
  grep -vE "Warning|warn" results/p4d3/primary/console_alloc_s$S.log | grep -E "SESSION STOP" && { echo "STOP: session stop in seed $S"; break; }
done
