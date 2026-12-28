#!/bin/zsh
# P4-C1 offloading-cost validation chain: unload every LM Studio model (isolation), cool, run the cost script in the
# installed MLX engine's own Python (smoke, then full), restore LM Studio and record the restored state.
set -u
cd "$(dirname "$0")/../.."
LMS=~/.lmstudio/bin/lms
EPY=~/.lmstudio/extensions/backends/vendor/_amphibian/app-mlx-generate-mac26-arm64@45/bin/python
OUT=results/p4c1/offload
LOG=$OUT/chain_offload.log
mkdir -p $OUT
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  $LMS ps --json > $OUT/restore_check.raw.json 2>/dev/null
  .venv/bin/python -c "import json;d=json.load(open('$OUT/restore_check.raw.json'));json.dump([{k:x.get(k) for k in ('identifier','modelKey','type','contextLength','parallel')} for x in d],open('$OUT/restore_check.json','w'),indent=1)"
  rm -f $OUT/restore_check.raw.json
  log "RESTORED qwen=$($LMS ps 2>/dev/null | grep -c qwen/qwen3-vl-8b)"
}
trap restore EXIT
log "START '$(pmset -g batt | head -1 | sed -E "s/.*'(.*)'.*/\1/")' swap=$(sysctl -n vm.swapusage | awk '{print $6}')"
$LMS unload --all >/dev/null 2>&1
log "UNLOADED models_loaded=$($LMS ps 2>/dev/null | grep -cE 'qwen|gemma|nomic')"
sleep 180
caffeinate -i -s $EPY experiments/p4c1/offload_cost.py $OUT/cost_smoke.json --smoke > $OUT/console_smoke.log 2>&1; log "SMOKE rc=$?"
caffeinate -i -s $EPY experiments/p4c1/offload_cost.py $OUT/cost.json > $OUT/console_full.log 2>&1; log "FULL rc=$?"
log "END swap=$(sysctl -n vm.swapusage | awk '{print $6}') thermal_note=see_console"
