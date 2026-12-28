#!/bin/zsh
# Paper B R1 engine-session wrapper (docs/AGENT_RECOVERY_R1_PROTOCOL.md section 8). Reuses the Paper A chain
# (experiments/p4d0/run_mlx.sh: AC check, every LM Studio model unloaded, cool, caffeinate -i -s, restore
# qwen/qwen3-vl-8b 8192 x4) with the R1 budgets:
#   * refuse a new session if the R1 write ledger >= STOP_GB (8); hard limit HARD_GB (10): the session receives
#     R1_WRITE_ALLOW_BYTES = HARD_GB - MARGIN_GB - ledger and stops itself between episodes when it is reached;
#   * refuse if swap used is > 768 MB above the R1 reference, or a thermal limit is reported (Paper A rules);
#   * refuse if the R1 time budget (6 h from R1_T0 in results/r1/t0.txt) would be exceeded;
#   * one ledger record per session (IOKit device bytes, all processes, including unload / reload).
# usage: run_r1.sh <tag> <cool_s> <out.json> --plan <PLAN>
set -u
cd "$(dirname "$0")/../.."
TAG=$1; COOL=$2; OUTJ=$3; shift 3
LEDGER=results/r1/write_ledger.jsonl
STOP_GB=8; HARD_GB=10; MARGIN_GB=1.0; SWAP_STOP_MB=768; BUDGET_S=21600
mkdir -p results/r1
[ -f results/r1/swap_ref_mb.txt ] || sysctl -n vm.swapusage | awk '{print $6}' | tr -d M > results/r1/swap_ref_mb.txt
[ -f results/r1/t0.txt ] || echo "R1_T0 unset"
SREF=$(cat results/r1/swap_ref_mb.txt); T0R1=$(cat results/r1/t0.txt)
dev_w() { ioreg -c IOBlockStorageDriver -r -k Statistics -d 1 | grep -o '"Bytes (Write)"=[0-9]*' | awk -F= '{s+=$2} END {printf "%d", s}'; }
USED=$(.venv/bin/python -c "
import json,os
p='$LEDGER'; t=0
if os.path.exists(p):
    for l in open(p): t+=json.loads(l)['device_bytes']
print(t/1e9)")
NOW=$(date +%s); LEFT=$(( T0R1 + BUDGET_S - NOW ))
if .venv/bin/python -c "import sys; sys.exit(0 if $USED >= $STOP_GB else 1)"; then echo "REFUSE: R1 ledger ${USED} GB >= stop ${STOP_GB} GB"; exit 5; fi
SNOW=$(sysctl -n vm.swapusage | awk '{print $6}' | tr -d M)
if .venv/bin/python -c "import sys; sys.exit(0 if $SNOW - $SREF > $SWAP_STOP_MB else 1)"; then echo "REFUSE: swap ${SNOW} MB is > ${SWAP_STOP_MB} MB above reference ${SREF} MB"; exit 6; fi
if pmset -g therm | grep -q 'CPU_Speed_Limit *= *[0-9]' && ! pmset -g therm | grep -q 'CPU_Speed_Limit *= *100'; then echo "REFUSE: thermal limit"; exit 8; fi
if [ $LEFT -lt 600 ]; then echo "REFUSE: R1 time budget left ${LEFT} s < 600 s"; exit 9; fi
export R1_WRITE_ALLOW_BYTES=$(.venv/bin/python -c "print(int(($HARD_GB - $MARGIN_GB - $USED) * 1e9))")
export R1_TIME_ALLOW_S=$(( LEFT - 300 ))
echo "R1 ledger ${USED} GB; session allowance ${R1_WRITE_ALLOW_BYTES} B; time left ${LEFT} s"
D0=$(dev_w); T0=$(date +%s)
experiments/p4d0/run_mlx.sh "$TAG" "$COOL" experiments/r1/r1_run.py "$OUTJ" "$@"; RC=$?
D1=$(dev_w); T1=$(date +%s)
.venv/bin/python - <<PY
import json
rec={"tag":"$TAG","t0":$T0,"t1":$T1,"rc":$RC,"device_bytes":$D1-$D0,"swap_before_mb":$SNOW,"swap_after_mb":None}
import subprocess
rec["swap_after_mb"]=float(subprocess.run(["sysctl","-n","vm.swapusage"],capture_output=True,text=True).stdout.split()[5].rstrip("M"))
open('$LEDGER','a').write(json.dumps(rec)+"\n"); print("LEDGER", rec)
PY
exit $RC
