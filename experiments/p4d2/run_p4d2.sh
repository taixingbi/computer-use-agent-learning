#!/bin/zsh
# P4-D2 run wrapper: records system-wide device bytes written (IOKit, all processes) before and after one P4-D0 MLX
# chain (AC check, all LM Studio models unloaded, cool, run, restore qwen/qwen3-vl-8b 8192 x4), and appends a
# write-ledger record (protocol section 10). It refuses to start if the ledger already exceeds the stop threshold.
# usage: run_p4d2.sh <tag> <cool_s> <script.py> <out.json> [args...]
set -u
cd "$(dirname "$0")/../.."
TAG=$1; OUTJ=$4
LEDGER=results/p4d2/write_ledger.jsonl
STOP_GB=${P4D2_STOP_GB:-32}
dev_w() { ioreg -c IOBlockStorageDriver -r -k Statistics -d 1 | grep -o '"Bytes (Write)"=[0-9]*' | awk -F= '{s+=$2} END {printf "%d", s}'; }
USED=$(.venv/bin/python -c "
import json,os
p='$LEDGER'; t=0
if os.path.exists(p):
    for l in open(p): t+=json.loads(l)['device_bytes']
print(t/1e9)")
if .venv/bin/python -c "import sys; sys.exit(0 if $USED >= $STOP_GB else 1)"; then echo "REFUSE: ledger ${USED} GB >= stop ${STOP_GB} GB"; exit 5; fi
D0=$(dev_w); T0=$(date +%s)
experiments/p4d0/run_mlx.sh "$@"; RC=$?
D1=$(dev_w); T1=$(date +%s)
.venv/bin/python - <<PY
import json, os
o='$OUTJ'; pw=None; sb=None
try:
    d=json.load(open(o)); pw=d.get('proc_disk_written_mb'); sb=d.get('store_bytes_written')
except Exception: pass
rec={"tag":"$TAG","t0":$T0,"t1":$T1,"rc":$RC,"device_bytes":$D1-$D0,"proc_disk_written_mb":pw,"store_bytes_written":sb}
open('$LEDGER','a').write(json.dumps(rec)+"\n"); print("LEDGER", rec)
PY
exit $RC
