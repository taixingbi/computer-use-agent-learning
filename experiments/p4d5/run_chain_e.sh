#!/bin/zsh
# P4-D5 Phase E (docs/P4D5_PROTOCOL.md section 6.4): fresh seeds; UNB and the Phase C best static policy
# (results/p4d5/primary/analysis.json; OFF512 if none passed); order alternates by session. Order by information value for the KV question (Amendment 3): WL (2x gap), WB, WA seed 92, WU, WR.
cd "$(dirname "$0")/../.."
GAP=$(.venv/bin/python -c "import json;print(json.load(open('results/p4d5/frozen.json'))['gap'])")
BEST=$(.venv/bin/python -c "import json;b=json.load(open('results/p4d5/primary/analysis.json'))['gates']['best_static'];print(b or 'OFF512')")
mkdir -p results/p4d5/phasee
K=0
for SPEC in 91:WL 91:WB 92:WA 91:WU 91:WR; do
  K=$((K+1))
  S=${SPEC%%:*}; W=${SPEC##*:}
  G=$GAP; [ $W = WL ] && G=$(.venv/bin/python -c "print(2*$GAP)")
  if [ $((K % 2)) -eq 1 ]; then RUNS=UNB,$BEST; else RUNS=$BEST,UNB; fi
  echo "seed $S workload $W gap $G runs $RUNS"
  P4D5_PHASE=E experiments/p4d5/run_p4d5.sh pol_${W}_s$S 30 experiments/p4d5/pol5.py results/p4d5/phasee/pol_${W}_s$S.json --seed $S --workload $W --gap $G --runs $RUNS
  RC=$?; echo "seed $S $W rc=$RC"
  if [ $RC -ne 0 ]; then echo "STOP: rc $RC"; break; fi
  if grep -q "SESSION STOP" results/p4d5/phasee/console_pol_${W}_s$S.log; then echo "STOP: session stop"; break; fi
done
