#!/bin/zsh
# P4-D4 Phase E primary chain (docs/P4D4_PROTOCOL.md section 6.4): seeds 71, 72, 73, one engine session each.
# W1 order = [default, C256, C512, C1024, C2048] rotated by seed mod 5.
# W2 order (Amendment 1, thermal drift): the same list rotated by k2 = {71: 0, 72: 3, 73: 1}, which puts the default at
# W2 positions 0 / 2 / 4 across the seeds (mean position 2 = the centre).
cd "$(dirname "$0")/../.."
W2=$(.venv/bin/python -c "import json;print(json.load(open('results/p4d4/frozen.json'))['w2_rung'])")
mkdir -p results/p4d4/primary
for S in 71 72 73; do
  RUNS=$(.venv/bin/python -c "
c=['default','C256','C512','C1024','C2048']; k=$S%5; o=c[k:]+c[:k]
k2={71:0,72:3,73:1}[$S]; o2=c[k2:]+c[:k2]
print(','.join(['W1:'+x for x in o]+['$W2:'+x for x in o2]))")
  echo "seed $S runs $RUNS"
  P4D4_PHASE=E experiments/p4d4/run_p4d4.sh limit_s$S 30 experiments/p4d4/limit.py results/p4d4/primary/limit_s$S.json --seed $S --runs $RUNS
  RC=$?; echo "seed $S rc=$RC"
  if [ $RC -ne 0 ]; then echo "STOP: rc $RC"; break; fi
  if grep -q "SESSION STOP" results/p4d4/primary/console_limit_s$S.log; then echo "STOP: session stop in seed $S"; break; fi
done
