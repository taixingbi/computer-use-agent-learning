#!/bin/zsh
# P4-D4 run wrapper (docs/P4D4_PROTOCOL.md section 9). Same chain as P4-D3 (p4d0/run_mlx.sh: AC check, every LM Studio
# model unloaded, cool, run under caffeinate, restore qwen/qwen3-vl-8b 8192 x4), plus:
#   * per-phase and cumulative device-write budgets (IOKit, all processes; every run counted, failed ones too):
#     refuse a new run if the cumulative ledger >= STOP_GB (7) or the phase's ledger >= its phase stop;
#   * refuse if swap used is > SWAP_STOP_MB (768) above the P4-D4 reference (swap at P4-D4 start);
#   * refuse if a thermal limit is reported;
#   * one ledger record per run (device / process / store bytes).
# usage: P4D4_PHASE=<A|B|C|D|E|F> run_p4d4.sh <tag> <cool_s> <script.py> <out.json> [args...]
set -u
cd "$(dirname "$0")/../.."
TAG=$1; OUTJ=$4
PHASE=${P4D4_PHASE:?set P4D4_PHASE}
LEDGER=results/p4d4/write_ledger.jsonl
STOP_GB=7
case $PHASE in A) PSTOP=1.0;; B) PSTOP=2.0;; C) PSTOP=1.5;; D) PSTOP=1.0;; E) PSTOP=2.5;; F) PSTOP=1.0;; *) echo "bad phase"; exit 7;; esac
SWAP_STOP_MB=768
SREF=$(cat results/p4d4/swap_ref_mb.txt)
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
if [ "$(pmset -g therm | grep -c 'CPU_Speed_Limit')" != "0" ] && pmset -g therm | grep -q 'CPU_Speed_Limit *= *[0-9]' && ! pmset -g therm | grep -q 'CPU_Speed_Limit *= *100'; then echo "REFUSE: thermal limit"; exit 8; fi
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
