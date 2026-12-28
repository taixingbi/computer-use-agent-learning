#!/bin/zsh
# P4-D3 run wrapper (docs/P4D3_PROTOCOL.md section 9). Same chain as P4-D2 (p4d0/run_mlx.sh: AC check, every LM Studio
# model unloaded, cool, run under caffeinate, restore qwen/qwen3-vl-8b 8192 x4), plus:
#   * refuses to start if the P4-D3 write ledger (device bytes, all processes) >= STOP_GB (default 9; 18 if Phase E);
#   * refuses to start if swap used has grown > SWAP_STOP_MB (default 1024) above the P4-D3 reference;
#   * appends one ledger record per run (device / process / store bytes), failed runs included.
# usage: run_p4d3.sh <tag> <cool_s> <script.py> <out.json> [args...]
set -u
cd "$(dirname "$0")/../.."
TAG=$1; OUTJ=$4
LEDGER=results/p4d3/write_ledger.jsonl
STOP_GB=${P4D3_STOP_GB:-9}
SWAP_STOP_MB=${P4D3_SWAP_STOP_MB:-1024}
SREF=$(cat results/p4d3/swap_ref_mb.txt)
dev_w() { ioreg -c IOBlockStorageDriver -r -k Statistics -d 1 | grep -o '"Bytes (Write)"=[0-9]*' | awk -F= '{s+=$2} END {printf "%d", s}'; }
USED=$(.venv/bin/python -c "
import json,os
p='$LEDGER'; t=0
if os.path.exists(p):
    for l in open(p): t+=json.loads(l)['device_bytes']
print(t/1e9)")
if .venv/bin/python -c "import sys; sys.exit(0 if $USED >= $STOP_GB else 1)"; then echo "REFUSE: ledger ${USED} GB >= stop ${STOP_GB} GB"; exit 5; fi
SNOW=$(sysctl -n vm.swapusage | awk '{print $6}' | tr -d M)
if .venv/bin/python -c "import sys; sys.exit(0 if $SNOW - $SREF > $SWAP_STOP_MB else 1)"; then echo "REFUSE: swap ${SNOW} MB is > ${SWAP_STOP_MB} MB above reference ${SREF} MB"; exit 6; fi
D0=$(dev_w); T0=$(date +%s)
experiments/p4d0/run_mlx.sh "$@"; RC=$?
D1=$(dev_w); T1=$(date +%s)
.venv/bin/python - <<PY
import json, os
o='$OUTJ'; pw=None; sb=None
try:
    d=json.load(open(o)); pw=d.get('proc_disk_written_mb'); sb=d.get('store_bytes_written')
except Exception: pass
rec={"tag":"$TAG","t0":$T0,"t1":$T1,"rc":$RC,"device_bytes":$D1-$D0,"proc_disk_written_mb":pw,"store_bytes_written":sb,
     "swap_before_mb":$SNOW}
open('$LEDGER','a').write(json.dumps(rec)+"\n"); print("LEDGER", rec)
PY
exit $RC
