#!/bin/zsh
# P4-D1 Phase E primary: 3 chains x 2 holdout devices, each through run_mlx.sh (AC check, unload, cooling, restore).
# Stops if the cumulative P4-D1 file-write total exceeds 60 GB (protocol section 1).
set -u
cd "$(dirname "$0")/../.."
OUT=results/p4d1/ablation/primary
mkdir -p $OUT
cum() { .venv/bin/python -c "
import glob,json
b=sum(json.loads(l)['bytes_written'] for f in glob.glob('results/p4d1/ablation/**/runs_*.jsonl',recursive=True) for l in open(f))
for f in ['results/p4d1/persist/persist.json','results/p4d1/persist_smoke/smoke.json']:
    try: b+=json.load(open(f))['written_total']
    except Exception: pass
for f in ['results/p4d1/resource/resource.json']+glob.glob('results/p4d1/resource_smoke/smoke*.json'):
    try: b+=json.load(open(f))['file_bytes_written']
    except Exception: pass
print(round(b/1e9,2))"; }
check() { c=$(cum); echo "$(date '+%H:%M:%S') cumulative_file_gb=$c" >> $OUT/run_all.log
  if [ $(echo "$c > 60" | bc) -eq 1 ]; then echo "WRITE_BUDGET_EXCEEDED" >> $OUT/run_all.log; exit 3; fi; }
check
for p in 1 2 3; do
  experiments/p4d0/run_mlx.sh abl_p$p 90 experiments/p4d1/ablation.py $OUT primary --part $p/3
  rc=$?
  echo "$(date '+%H:%M:%S') part $p rc=$rc" >> $OUT/run_all.log
  check
  if [ $rc -ne 0 ]; then exit 4; fi
done
echo "$(date '+%H:%M:%S') ALL_DONE" >> $OUT/run_all.log
