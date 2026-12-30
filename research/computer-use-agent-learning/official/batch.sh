#!/bin/bash
# batch.sh MODEL OUT TASK.json... : one task at a time from the clean snapshot, plus the files each run changed.
# Env: UNTIL=HHMM (start no task later), STEPS, LIMIT (seconds per task)
D=$(cd "$(dirname "$0")" && pwd); model=$1 out=$2; shift 2
for t in "$@"; do
  id=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))[0]['id'])" "$t")
  [ "$(date +%H%M)" -gt "${UNTIL:-2359}" ] && { echo "$id not started: out of time"; continue; }
  "$D/boot.sh" load >/dev/null || exit 1; sleep 3; mkdir -p "$out/$id"; s=$(date +%s)
  "$D/boot.sh" ssh 'touch /tmp/t0'
  "$D/run.sh" "${AGENT:-qwen_cuabash}" "$model" "$t" "${STEPS:-30}" "$out" "${LIMIT:-900}" > "$out/$id.log" 2>&1
  "$D/boot.sh" ssh 'cd /; find data home/user/Desktop home/user/Documents home/user/Downloads home/user/Maildir -newer /tmp/t0 -type f 2>/dev/null | grep -v -e data/worlds -e data/vms | tar czf - -T -' > "$out/$id/changed.tgz"
  echo "$id $(cat "$out/$id/result.txt" 2>/dev/null) steps=$(wc -l < "$out/$id/traj.jsonl") $(( $(date +%s)-s ))s"
done
