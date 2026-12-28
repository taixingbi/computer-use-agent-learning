#!/bin/zsh
# Safety watchdog for seed 23: SIGINT our rtc.py if swap > 2939 MB (P4-D2 session stop line), and SIGINT it right
# after the D2 policy finishes (Amendment 3: LRU excluded from seed 23).
cd "$(dirname "$0")/../.."   # committed copy for the record; the session ran it from scratch space
PID=12164
LOG=results/p4d2/primary/watch23.log
while kill -0 $PID 2>/dev/null; do
  SW=$(sysctl -n vm.swapusage | awk '{print $6}' | tr -d 'M')
  if .venv/bin/python -c "import sys; sys.exit(0 if float('$SW') > 2939 else 1)"; then
    echo "$(date '+%H:%M:%S') SWAP STOP swap=${SW}M -> SIGINT $PID" >> $LOG; kill -INT $PID; break
  fi
  if grep -q "^D2 reqs" results/p4d2/primary/console_rtc_s23.log 2>/dev/null; then
    echo "$(date '+%H:%M:%S') D2 done -> SIGINT $PID (Amendment 3) swap=${SW}M" >> $LOG; kill -INT $PID; break
  fi
  sleep 1
done
echo "$(date '+%H:%M:%S') watchdog exit" >> $LOG
