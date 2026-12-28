#!/bin/zsh
# P4-D6 run wrapper (docs/P4D6_PROTOCOL.md section 8). The P4-D5 chain (p4d0/run_mlx.sh: AC check, every LM Studio
# model unloaded, cool, run under caffeinate, restore qwen/qwen3-vl-8b 8192 x4), with the P4-D6 budgets:
#   * refuse a new session if the cumulative ledger >= STOP_GB (80; hard limit HARD_GB 90) or the phase's ledger >= its
#     refusal threshold (A 3, B 8, W 3, C 45, F 8, D 15, E 10 GB);
#   * pass P4D6_WRITE_ALLOW_BYTES = HARD_GB - MARGIN_GB - ledger to the session: the engine script stops itself
#     before device writes since its start reach that allowance (env6.WriteCap), so the hard limit is never crossed;
#   * refuse if swap used is > 768 MB above the P4-D6 reference, or a thermal limit is reported;
#   * one ledger record per session (IOKit device bytes, all processes, the whole chain including unload / reload).
# usage: P4D6_PHASE=<A|B|W|C|F|D|E> run_p4d6.sh <tag> <cool_s> <script.py> <out.json> [args...]
set -u
cd "$(dirname "$0")/../.."
TAG=$1; OUTJ=$4
PHASE=${P4D6_PHASE:?set P4D6_PHASE}
LEDGER=results/p4d6/write_ledger.jsonl
STOP_GB=80; HARD_GB=90; MARGIN_GB=1.5
case $PHASE in A) PSTOP=3.0;; B) PSTOP=8.0;; W) PSTOP=3.0;; C) PSTOP=45.0;; F) PSTOP=8.0;; D) PSTOP=15.0;; E) PSTOP=10.0;; *) echo "bad phase"; exit 7;; esac
SWAP_STOP_MB=768
mkdir -p results/p4d6
[ -f results/p4d6/swap_ref_mb.txt ] || sysctl -n vm.swapusage | awk '{print $6}' | tr -d M > results/p4d6/swap_ref_mb.txt
SREF=$(cat results/p4d6/swap_ref_mb.txt)
dev_w() { ioreg -c IOBlockStorageDriver -r -k Statistics -d 1 | grep -o '"Bytes (Write)"=[0-9]*' | awk -F= '{s+=$2} END {printf "%d", s}'; }
read USED PUSED <<< $(.venv/bin/python -c "
import json,os
p='$LEDGER'; t=0; q=0
if os.path.exists(p):
    for l in open(p):
        r=json.loads(l); t+=r['device_bytes']; q+=r['device_bytes'] if r.get('phase')=='$PHASE' else 0
print(t/1e9, q/1e9)")
if .venv/bin/python -c "import sys; sys.exit(0 if $USED >= $STOP_GB else 1)"; then echo "REFUSE: ledger ${USED} GB >= stop ${STOP_GB} GB"; exit 5; fi
if .venv/bin/python -c "import sys; sys.exit(0 if $PUSED >= $PSTOP else 1)"; then echo "REFUSE: phase $PHASE ledger ${PUSED} GB >= phase stop ${PSTOP} GB"; exit 5; fi
SNOW=$(sysctl -n vm.swapusage | awk '{print $6}' | tr -d M)
if .venv/bin/python -c "import sys; sys.exit(0 if $SNOW - $SREF > $SWAP_STOP_MB else 1)"; then echo "REFUSE: swap ${SNOW} MB is > ${SWAP_STOP_MB} MB above reference ${SREF} MB"; exit 6; fi
if pmset -g therm | grep -q 'CPU_Speed_Limit *= *[0-9]' && ! pmset -g therm | grep -q 'CPU_Speed_Limit *= *100'; then echo "REFUSE: thermal limit"; exit 8; fi
export P4D6_WRITE_ALLOW_BYTES=$(.venv/bin/python -c "print(int(($HARD_GB - $MARGIN_GB - $USED) * 1e9))")
echo "ledger ${USED} GB; phase $PHASE ${PUSED} GB; session allowance ${P4D6_WRITE_ALLOW_BYTES} B"
D0=$(dev_w); T0=$(date +%s)
experiments/p4d0/run_mlx.sh "$@"; RC=$?
D1=$(dev_w); T1=$(date +%s)
.venv/bin/python - <<PY
import json, os
o='$OUTJ'; pw=None; sb=None
try:
    d=json.load(open(o)); pw=d.get('proc_disk_written_mb'); sb=d.get('store_bytes_written')
except Exception: pass
rec={"tag":"$TAG","phase":"$PHASE","t0":$T0,"t1":$T1,"rc":$RC,"device_bytes":$D1-$D0,"proc_disk_written_mb":pw,
     "store_bytes_written":sb,"swap_before_mb":$SNOW}
open('$LEDGER','a').write(json.dumps(rec)+"\n"); print("LEDGER", rec)
PY
exit $RC
