#!/bin/zsh
# P4-D0 MLX chain: guard (AC, swap), unload every LM Studio model (isolation, one model at a time), cool, run one
# engine-Python script, restore LM Studio (qwen/qwen3-vl-8b, 8192, parallel 4) and record the restored state.
# usage: run_mlx.sh <tag> <cool_s> <script.py> <out.json> [args...]
set -u
cd "$(dirname "$0")/../.."
TAG=$1; COOL=$2; SCRIPT=$3; OUTJ=$4; shift 4
LMS=~/.lmstudio/bin/lms
EPY=~/.lmstudio/extensions/backends/vendor/_amphibian/app-mlx-generate-mac26-arm64@45/bin/python
OUT=$(dirname $OUTJ); mkdir -p $OUT
LOG=$OUT/chain_$TAG.log
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  $LMS ps --json > $OUT/restore_$TAG.raw.json 2>/dev/null
  .venv/bin/python -c "import json;d=json.load(open('$OUT/restore_$TAG.raw.json'));json.dump([{k:x.get(k) for k in ('identifier','modelKey','type','contextLength','parallel')} for x in d],open('$OUT/restore_$TAG.json','w'),indent=1)"
  rm -f $OUT/restore_$TAG.raw.json
  log "RESTORED qwen=$($LMS ps 2>/dev/null | grep -c qwen/qwen3-vl-8b) swap=$(sysctl -n vm.swapusage | awk '{print $6}') pressure=$(sysctl -n kern.memorystatus_vm_pressure_level)"
}
SRC=$(pmset -g batt | head -1 | sed -E "s/.*'(.*)'.*/\1/")
if [ "$SRC" != "AC Power" ]; then log "ABORT not on AC ($SRC)"; exit 2; fi
trap restore EXIT
log "START tag=$TAG power='$SRC' swap=$(sysctl -n vm.swapusage | awk '{print $6}') pressure=$(sysctl -n kern.memorystatus_vm_pressure_level) thermal=$(pmset -g therm | grep -c 'CPU_Speed_Limit')"
$LMS unload --all >/dev/null 2>&1
log "UNLOADED models_loaded=$($LMS ps 2>/dev/null | grep -cE 'qwen|gemma|nomic')"
sleep $COOL
caffeinate -i -s $EPY $SCRIPT $OUTJ "$@" > $OUT/console_$TAG.log 2>&1; RC=$?
sed -i '' "s#$HOME#~#g" $OUT/console_$TAG.log
log "RUN rc=$RC power='$(pmset -g batt | head -1 | sed -E "s/.*'(.*)'.*/\1/")' swap=$(sysctl -n vm.swapusage | awk '{print $6}') pressure=$(sysctl -n kern.memorystatus_vm_pressure_level)"
exit $RC
