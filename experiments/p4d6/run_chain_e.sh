#!/bin/zsh
# P4-D6 Phase E (D10): WR seed 121 and WA seed 122, UNB and the best static policy, frozen gap.
# usage: run_chain_e.sh <BEST>
cd "$(dirname "$0")/../.."
BEST=$1
GAP=$(.venv/bin/python -c "import json;print(json.load(open('results/p4d6/frozen.json'))['gap'])")
mkdir -p results/p4d6/phasee
for X in WR:121 WA:122; do
  W=${X%%:*}; S=${X##*:}
  P4D6_PHASE=E experiments/p4d6/run_p4d6.sh pol_${W}_s$S 30 experiments/p4d6/pol6.py results/p4d6/phasee/pol_${W}_s$S.json --seed $S --workload $W --gap $GAP --runs UNB,$BEST
  RC=$?; echo "$W $S rc=$RC"
  if [ $RC -ne 0 ]; then echo "STOP: rc $RC"; break; fi
done
