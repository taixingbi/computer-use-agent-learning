#!/bin/zsh
# P4-D6 section 5 (gate A1): W1 default vs C512, seeds 101-103, one engine session each, order alternated by seed.
cd "$(dirname "$0")/../.."
mkdir -p results/p4d6/w1
for S in 101 102 103; do
  case $S in 102) RUNS=W1:C512,W1:default;; *) RUNS=W1:default,W1:C512;; esac
  P4D6_PHASE=W experiments/p4d6/run_p4d6.sh limit_s$S 30 experiments/p4d6/limit6.py results/p4d6/w1/limit_s$S.json --seed $S --runs $RUNS
  RC=$?; echo "seed $S rc=$RC"
  if [ $RC -ne 0 ]; then echo "STOP: rc $RC"; break; fi
  if grep -q "SESSION STOP" results/p4d6/w1/console_limit_s$S.log; then echo "STOP: session stop in seed $S"; break; fi
done
