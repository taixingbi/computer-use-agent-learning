#!/bin/zsh
# P4-D6 Phase D (section 6; only if the unchanged N1 and N2 rule holds): seeds 114-116, D2R vs BEST, order alternated.
# usage: run_chain_d.sh <BEST>
cd "$(dirname "$0")/../.."
BEST=$1
GAP=$(.venv/bin/python -c "import json;print(json.load(open('results/p4d6/frozen.json'))['gap'])")
mkdir -p results/p4d6/phased
for S in 114 115 116; do
  case $S in 115) RUNS=$BEST,D2R;; *) RUNS=D2R,$BEST;; esac
  P4D6_PHASE=D experiments/p4d6/run_p4d6.sh pol_s$S 30 experiments/p4d6/pol6.py results/p4d6/phased/pol_s$S.json --seed $S --workload WA --gap $GAP --runs $RUNS
  RC=$?; echo "seed $S rc=$RC"
  if [ $RC -ne 0 ]; then echo "STOP: rc $RC"; break; fi
  if grep -q "SESSION STOP" results/p4d6/phased/console_pol_s$S.log; then echo "STOP: session stop in seed $S"; break; fi
done
