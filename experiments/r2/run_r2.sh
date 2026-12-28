#!/bin/zsh
# Paper B R2 engine-session wrapper (copied from experiments/r1/run_r1.sh; budgets per the R2 Option A approval: refuse >= 220 GB, hard 260 GB) (docs/AGENT_RECOVERY_R1_PROTOCOL.md section 8). Reuses the Paper A chain
# (experiments/p4d0/run_mlx.sh: AC check, every LM Studio model unloaded, cool, caffeinate -i -s, restore
# qwen/qwen3-vl-8b 8192 x4) with the R1 budgets:
#   * refuse a new session if the R2 write ledger >= STOP_GB (220); hard limit HARD_GB (260): the session receives
#     R1_WRITE_ALLOW_BYTES = HARD_GB - MARGIN_GB - ledger and stops itself between episodes when it is reached;
#   * refuse if swap used is > 768 MB above the R1 reference, or a thermal limit is reported (Paper A rules);
#   * each session is limited to 6 h (pre-registration section 9); there is no overall R2 time limit;
#   * one ledger record per session (IOKit device bytes, all processes, including unload / reload).
# usage: run_r2.sh <tag> <cool_s> <out.json> --session <NAME>
set -u
cd "$(dirname "$0")/../.."
TAG=$1; COOL=$2; OUTJ=$3; shift 3
LEDGER=results/r2/write_ledger.jsonl
STOP_GB=220; HARD_GB=260; MARGIN_GB=5.0; SWAP_STOP_MB=768; BUDGET_S=21600
mkdir -p results/r2
[ -f results/r2/swap_ref_mb.txt ] || sysctl -n vm.swapusage | awk '{print $6}' | tr -d M > results/r2/swap_ref_mb.txt
SREF=$(cat results/r2/swap_ref_mb.txt)
dev_w() { ioreg -c IOBlockStorageDriver -r -k Statistics -d 1 | grep -o '"Bytes (Write)"=[0-9]*' | awk -F= '{s+=$2} END {printf "%d", s}'; }
USED=$(.venv/bin/python -c "
import json,os
p='$LEDGER'; t=0
if os.path.exists(p):
    for l in open(p): t+=json.loads(l)['device_bytes']
print(t/1e9)")
LEFT=$BUDGET_S
if .venv/bin/python -c "import sys; sys.exit(0 if $USED >= $STOP_GB else 1)"; then echo "REFUSE: R2 ledger ${USED} GB >= stop ${STOP_GB} GB"; exit 5; fi
SNOW=$(sysctl -n vm.swapusage | awk '{print $6}' | tr -d M)
if .venv/bin/python -c "import sys; sys.exit(0 if $SNOW - $SREF > $SWAP_STOP_MB else 1)"; then echo "REFUSE: swap ${SNOW} MB is > ${SWAP_STOP_MB} MB above reference ${SREF} MB"; exit 6; fi
if pmset -g therm | grep -q 'CPU_Speed_Limit *= *[0-9]' && ! pmset -g therm | grep -q 'CPU_Speed_Limit *= *100'; then echo "REFUSE: thermal limit"; exit 8; fi
if [ $LEFT -lt 600 ]; then echo "REFUSE: session time budget left ${LEFT} s < 600 s"; exit 9; fi
export R1_WRITE_ALLOW_BYTES=$(.venv/bin/python -c "print(int(($HARD_GB - $MARGIN_GB - $USED) * 1e9))")
export R1_TIME_ALLOW_S=$(( LEFT - 300 ))
echo "R2 ledger ${USED} GB; session allowance ${R1_WRITE_ALLOW_BYTES} B; free disk $(df -g / | awk 'NR==2{print $4}') GB; swap ${SNOW} MB"
D0=$(dev_w); T0=$(date +%s)
experiments/p4d0/run_mlx.sh "$TAG" "$COOL" experiments/r2/r2_run.py "$OUTJ" "$@"; RC=$?
D1=$(dev_w); T1=$(date +%s)
.venv/bin/python - <<PY
import json
rec={"tag":"$TAG","t0":$T0,"t1":$T1,"rc":$RC,"device_bytes":$D1-$D0,"swap_before_mb":$SNOW,"swap_after_mb":None}
import subprocess
rec["swap_after_mb"]=float(subprocess.run(["sysctl","-n","vm.swapusage"],capture_output=True,text=True).stdout.split()[5].rstrip("M"))
open('$LEDGER','a').write(json.dumps(rec)+"\n"); print("LEDGER", rec)
PY
exit $RC
