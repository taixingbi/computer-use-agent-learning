#!/bin/zsh
# P4-D0 Phase D primary (3 chains x 2 devices) then Phase E scenarios, each through run_mlx.sh (AC check, unload,
# cooling, restore LM Studio). Stops if the cumulative P4-D0 file-write total exceeds 60 GB (protocol section 10).
set -u
cd "$(dirname "$0")/../.."
cum() { .venv/bin/python -c "
import glob,json
b=sum(json.loads(l)['summary']['file_bytes_written'] for f in glob.glob('results/p4d0/ablation/**/runs_*.jsonl',recursive=True) for l in open(f))
for f in ['results/p4d0/mlx/full.json','results/p4d0/mlx/smoke.json','results/p4d0/mlx/smoke_attempt1.json','results/p4d0/mlx/smoke_attempt2.json']:
    b+=json.load(open(f))['file_bytes_written_mb']*2**20
print(round(b/1e9,2))"; }
check() { c=$(cum); echo "$(date '+%H:%M:%S') cumulative_file_gb=$c" >> results/p4d0/ablation/run_all.log
  if [ $(echo "$c > 60" | bc) -eq 1 ]; then echo "WRITE_BUDGET_EXCEEDED" >> results/p4d0/ablation/run_all.log; exit 3; fi; }
check
for p in 1 2 3; do
  experiments/p4d0/run_mlx.sh abl_p$p 120 experiments/p4d0/ablation.py results/p4d0/ablation/primary primary --part $p/3 || { echo "primary part $p rc=$?" >> results/p4d0/ablation/run_all.log; exit 4; }
  check
done
for e in e1 e2 e3 e4 e5; do
  experiments/p4d0/run_mlx.sh abl_$e 60 experiments/p4d0/ablation.py results/p4d0/ablation/$e $e || echo "$e rc=$?" >> results/p4d0/ablation/run_all.log
  check
done
echo "$(date '+%H:%M:%S') ALL_DONE" >> results/p4d0/ablation/run_all.log
