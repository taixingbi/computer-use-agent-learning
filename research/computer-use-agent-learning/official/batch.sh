#!/bin/bash
# batch.sh MODEL OUT TASK.json... : one task at a time from the clean snapshot, plus the files each run changed.
# Env: UNTIL=HHMM (start no task later), STEPS, LIMIT (seconds per task)
D=$(cd "$(dirname "$0")" && pwd); model=$1 out=$2; shift 2
heat() { notifyutil -g com.apple.system.thermalpressurelevel | awk '{print $2}'; }
cool() { # before a task: VM paused until the heat level is below 2, at most COOL seconds
  local e=$(( $(date +%s) + ${COOL:-180} )); [ "$(heat)" -lt 2 ] && return
  "$D/boot.sh" pause >/dev/null; while [ "$(heat)" -ge 2 ] && [ "$(date +%s)" -lt "$e" ]; do sleep 3; done; "$D/boot.sh" cont >/dev/null; }
guard() { # during a task: log heat and memory; kill the runner at level 3 or critical memory pressure
  while kill -0 "$1" 2>/dev/null; do h=$(heat); m=$(sysctl -n kern.memorystatus_vm_pressure_level)
    echo "$(date +%T) heat $h mem $m swap $(sysctl -n vm.swapusage | awk '{print $6}')" >> "$2"
    if [ "$h" -ge 3 ] || [ "$m" -ge 4 ]; then echo "SAFETY STOP heat $h mem $m" | tee -a "$2"; pkill -TERM -P "$1"; kill "$1"; touch "$2.stopped"; return; fi; sleep 10; done; }
for t in "$@"; do
  id=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))[0]['id'])" "$t")
  [ "$(date +%H%M)" -gt "${UNTIL:-2359}" ] && { echo "$id not started: out of time"; continue; }
  cool; "$D/boot.sh" load >/dev/null || exit 1; sleep 3; mkdir -p "$out/$id"; export USAGE="$(cd "$out" && pwd)/$id.usage"; s=$(date +%s)
  "$D/boot.sh" ssh 'touch /tmp/t0'
  "$D/run.sh" "${AGENT:-qwen_cuabash}" "$model" "$t" "${STEPS:-30}" "$out" "${LIMIT:-900}" > "$out/$id.log" 2>&1 &
  p=$!; [ -n "${WATCH:-}" ] && { python3 "$D/watch.py" "$out/$id.context" "$out/$id.points" $p > "$out/$id.watch" 2>&1 & }   # D52: states at fixed steps
  guard $p "$out/$id.guard"; wait $p
  [ -e "$out/$id.guard.stopped" ] && { echo "$id stopped for safety; batch ends"; exit 1; }
  "$D/boot.sh" ssh 'cd /; find data home/user/Desktop home/user/Documents home/user/Downloads home/user/Maildir -newer /tmp/t0 -type f 2>/dev/null | grep -v -e data/worlds -e data/vms | tar czf - -T -' > "$out/$id/changed.tgz"
  echo "$id $(cat "$out/$id/result.txt" 2>/dev/null) steps=$(wc -l < "$out/$id/traj.jsonl") $(( $(date +%s)-s ))s"
done
