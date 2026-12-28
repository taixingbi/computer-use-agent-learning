#!/bin/zsh
# P4-D2 Amendment 3: seed 23 second engine session (FIXED, D1 on the identical seeded trace), with a swap watchdog
# that terminates the run if swap exceeds the session stop line (2,939 MB).
cd "$(dirname "$0")/../.."
experiments/p4d2/run_p4d2.sh rtc_s23b 30 experiments/p4d2/rtc.py results/p4d2/primary/rtc_s23b.json --plan primary --seed 23 --policies FIXED,D1 &
CH=$!
while kill -0 $CH 2>/dev/null; do
  SW=$(sysctl -n vm.swapusage | awk '{print $6}' | tr -d 'M')
  if .venv/bin/python -c "import sys; sys.exit(0 if float('$SW') > 2939 else 1)"; then
    P=$(pgrep -f "rtc.py results/p4d2/primary/rtc_s23b.json" | head -1)
    echo "$(date '+%H:%M:%S') SWAP STOP swap=${SW}M -> SIGTERM $P"; [ -n "$P" ] && kill -TERM $P; break
  fi
  sleep 1
done
wait $CH; echo "rc=$?"
grep -E "^(LRU|FIXED|D1|D2|SAFETY|RUN WRITE)" results/p4d2/primary/console_rtc_s23b.log
echo CHAIN_DONE
