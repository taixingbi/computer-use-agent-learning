#!/bin/zsh
# P4-D2 primary chain after Amendment 2 (budget only): wait for the seed-21 run in flight, then seed 22, then
# Phase F (5 repetitions), then seed 23 only if projected cumulative store bytes (ledger + mean store bytes of seeds
# 21-22) <= 25 GB and projected device bytes (ledger + mean device bytes of seeds 21-22) < 32 GB.
cd "$(dirname "$0")/../.."
while pgrep -f "run_p4d2.sh rtc_s21" >/dev/null; do sleep 10; done
grep -E "^(LRU|FIXED|D1|D2|SAFETY|RUN WRITE)" results/p4d2/primary/console_rtc_s21.log
sleep 45
experiments/p4d2/run_p4d2.sh rtc_s22 30 experiments/p4d2/rtc.py results/p4d2/primary/rtc_s22.json --plan primary --seed 22
rc=$?; echo "seed 22 rc=$rc"; [ $rc -eq 5 ] && exit 5
grep -E "^(LRU|FIXED|D1|D2|SAFETY|RUN WRITE)" results/p4d2/primary/console_rtc_s22.log
sleep 45
experiments/p4d2/run_p4d2.sh faults 30 experiments/p4d2/faults.py results/p4d2/faults/faults.json --reps 5
echo "faults rc=$?"
sleep 45
.venv/bin/python - <<'PY'
import json, sys
L=[json.loads(l) for l in open('results/p4d2/write_ledger.jsonl')]
dev=sum(x['device_bytes'] for x in L)/1e9; sto=sum(x['store_bytes_written'] or 0 for x in L)/1e9
s=[x for x in L if x['tag'] in ('rtc_s21','rtc_s22')]
ps=sum(x['store_bytes_written'] or 0 for x in s)/len(s)/1e9; pd=sum(x['device_bytes'] for x in s)/len(s)/1e9
ok = sto+ps <= 25.0 and dev+pd < 32.0
print(f"AMDT2 projection store {sto:.2f}+{ps:.2f} device {dev:.2f}+{pd:.2f} -> {'RUN' if ok else 'SKIP'} seed 23")
open('results/p4d2/primary/amdt2_decision.json','w').write(json.dumps({"store_gb":sto,"proj_store_gb":ps,"device_gb":dev,"proj_device_gb":pd,"run_seed23":ok}))
sys.exit(0 if ok else 7)
PY
if [ $? -eq 0 ]; then
  experiments/p4d2/run_p4d2.sh rtc_s23 30 experiments/p4d2/rtc.py results/p4d2/primary/rtc_s23.json --plan primary --seed 23
  echo "seed 23 rc=$?"
  grep -E "^(LRU|FIXED|D1|D2|SAFETY|RUN WRITE)" results/p4d2/primary/console_rtc_s23.log
fi
echo CHAIN_DONE
