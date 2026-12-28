#!/bin/zsh
# P4-C1-V backend proof of concept: LM Studio models unloaded, the bundled llama-server run as a temporary process,
# then LM Studio restored to qwen/qwen3-vl-8b (8192, parallel 4). Usage: KV_MODEL=<gguf> KV_WORK=<scratch dir> run_backend.sh
set -u
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
LMS=~/.lmstudio/bin/lms
OUT=results/p4c1v/backend
mkdir -p $OUT
LOG=$OUT/chain_backend.log
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" | tee -a $LOG; }
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  $LMS ps --json > $OUT/restore_check.raw.json 2>/dev/null
  $PY -c "import json;d=json.load(open('$OUT/restore_check.raw.json'));json.dump([{k:x.get(k) for k in ('identifier','modelKey','type','contextLength','parallel')} for x in d],open('$OUT/restore_check.json','w'),indent=1)"
  rm -f $OUT/restore_check.raw.json
  log "RESTORED qwen=$($LMS ps 2>/dev/null | grep -c qwen/qwen3-vl-8b)"
}
trap restore EXIT
log "START '$(pmset -g batt | head -1 | sed -E "s/.*'(.*)'.*/\1/")'"
$LMS unload --all >/dev/null 2>&1; sleep 10
log "UNLOADED models=$($LMS ps 2>/dev/null | grep -cE 'qwen|gemma|nomic')"
for step in audit poc pool; do
  caffeinate -i -s $PY experiments/p4c1v/kv_backend.py $step > $OUT/console_$step.log 2>&1; log "$step rc=$?"
done
log "WORK bytes $(du -sk ${KV_WORK:-/nonexistent} 2>/dev/null | cut -f1) KiB"
rm -rf ${KV_WORK:?}
log "DONE"
