#!/bin/zsh
# P4-D6 Phase C (section 6): seeds 111-113, WA, frozen gap; cyclic Latin square over the frozen policy list.
cd "$(dirname "$0")/../.."
GAP=$(.venv/bin/python -c "import json;print(json.load(open('results/p4d6/frozen.json'))['gap'])")
mkdir -p results/p4d6/primary
for S in 111 112 113; do
  RUNS=$(.venv/bin/python -c "import json;p=json.load(open('results/p4d6/frozen.json'))['policies_phase_c'];k=$S-111;print(','.join(p[k:]+p[:k]))")
  echo "seed $S gap $GAP runs $RUNS"
  P4D6_PHASE=C experiments/p4d6/run_p4d6.sh pol_s$S 30 experiments/p4d6/pol6.py results/p4d6/primary/pol_s$S.json --seed $S --workload WA --gap $GAP --runs $RUNS
  RC=$?; echo "seed $S rc=$RC"
  if [ $RC -ne 0 ]; then echo "STOP: rc $RC"; break; fi
  if grep -q "SESSION STOP" results/p4d6/primary/console_pol_s$S.log; then echo "STOP: session stop in seed $S"; break; fi
done
