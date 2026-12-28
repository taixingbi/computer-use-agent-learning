#!/bin/zsh
# Paper B R3 session wrapper (pattern of experiments/p4d0/run_mlx.sh, which stays unchanged): AC check, refuse on
# swap > 768 MB above the R3 reference or a reported thermal limit, unload every LM Studio model (isolation: the R3
# agent loads Qwen3-VL-8B itself in the engine Python, as in R2), cool, run one plan of experiments/r3/r3_run.py under
# caffeinate -i -s with the repo venv, then ALWAYS restore LM Studio (qwen/qwen3-vl-8b, context 8192, parallel 4) and
# record the restored state. One device-write ledger record per session.
# usage: run_r3.sh <plan> <cool_s>        plan = preflight | pilot | confirm
set -u
cd "$(dirname "$0")/../.."
PLAN=$1; COOL=$2
LMS=~/.lmstudio/bin/lms
OUT=results/r3/$PLAN; mkdir -p $OUT
LOG=$OUT/chain.log
LEDGER=results/r3/write_ledger.jsonl
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
dev_w() { ioreg -c IOBlockStorageDriver -r -k Statistics -d 1 | grep -o '"Bytes (Write)"=[0-9]*' | awk -F= '{s+=$2} END {printf "%d", s}'; }
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  $LMS ps --json > $OUT/restore.raw.json 2>/dev/null
  .venv/bin/python -c "import json;d=json.load(open('$OUT/restore.raw.json'));json.dump([{k:x.get(k) for k in ('identifier','modelKey','type','contextLength','parallel')} for x in d],open('$OUT/restore.json','w'),indent=1)"
  rm -f $OUT/restore.raw.json
  log "RESTORED $(cat $OUT/restore.json | tr -d '\n ') swap=$(sysctl -n vm.swapusage | awk '{print $6}') pressure=$(sysctl -n kern.memorystatus_vm_pressure_level)"
}
SRC=$(pmset -g batt | head -1 | sed -E "s/.*'(.*)'.*/\1/")
if [ "$SRC" != "AC Power" ]; then log "ABORT not on AC ($SRC)"; exit 2; fi
[ -f results/r3/swap_ref_mb.txt ] || sysctl -n vm.swapusage | awk '{print $6}' | tr -d M > results/r3/swap_ref_mb.txt
SREF=$(cat results/r3/swap_ref_mb.txt); SNOW=$(sysctl -n vm.swapusage | awk '{print $6}' | tr -d M)
if .venv/bin/python -c "import sys; sys.exit(0 if $SNOW - $SREF > 768 else 1)"; then log "REFUSE swap ${SNOW} MB > 768 above ${SREF}"; exit 6; fi
if pmset -g therm | grep -q 'CPU_Speed_Limit *= *[0-9]' && ! pmset -g therm | grep -q 'CPU_Speed_Limit *= *100'; then log "REFUSE thermal limit"; exit 8; fi
trap restore EXIT
log "START plan=$PLAN power='$SRC' swap=$(sysctl -n vm.swapusage | awk '{print $6}') pressure=$(sysctl -n kern.memorystatus_vm_pressure_level) thermal=$(notifyutil -g com.apple.system.thermalpressurelevel | awk '{print $2}')"
$LMS unload --all >/dev/null 2>&1
log "UNLOADED models_loaded=$($LMS ps --json 2>/dev/null | .venv/bin/python -c 'import json,sys; print(len(json.load(sys.stdin)))')"
sleep $COOL
D0=$(dev_w); T0=$(date +%s)
caffeinate -i -s .venv/bin/python experiments/r3/r3_run.py --plan $PLAN > $OUT/console.log 2>&1; RC=$?
D1=$(dev_w); T1=$(date +%s)
sed -i '' "s#$HOME#~#g" $OUT/console.log
.venv/bin/python -c "import json; open('$LEDGER','a').write(json.dumps({'plan':'$PLAN','t0':$T0,'t1':$T1,'rc':$RC,'device_bytes':$D1-$D0})+'\n')"
log "RUN rc=$RC device_gb=$(( (D1 - D0) / 1000000000 )) power='$(pmset -g batt | head -1 | sed -E "s/.*'(.*)'.*/\1/")' swap=$(sysctl -n vm.swapusage | awk '{print $6}') pressure=$(sysctl -n kern.memorystatus_vm_pressure_level)"
exit $RC
