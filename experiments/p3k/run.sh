#!/bin/zsh
# P3-K dev runner: run.sh <log-name> <embed|self> <python args...>
#   embed: load only the embedding model here (retrieval-only steps)
#   self:  the Python step loads its own models (generation steps, via the P3-L Runner)
# LM Studio's original configuration is restored on exit, whatever happens.
cd "$(dirname "$0")/../.."
NAME=$1; MODE=$2; shift 2
LMS=~/.lmstudio/bin/lms
LOG=results/p3k/chain_dev.log
mkdir -p results/p3k
restore() {
  $LMS unload --all >/dev/null 2>&1
  $LMS load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y >/dev/null 2>&1
  echo "$(date '+%F %T') RESTORED $NAME qwen=$($LMS ps 2>/dev/null | grep -c qwen)" >> $LOG
}
trap restore EXIT
echo "$(date '+%F %T') START $NAME $(pmset -g batt | grep -o "'.*'" | head -1)" >> $LOG
if [ "$MODE" = embed ]; then
  $LMS unload --all >/dev/null 2>&1
  $LMS load text-embedding-nomic-embed-text-v1.5 -y >/dev/null 2>&1
fi
.venv/bin/python -W ignore "$@" > results/p3k/console_$NAME.log 2>&1
rc=$?
echo "$(date '+%F %T') END $NAME rc=$rc" >> $LOG
exit $rc
