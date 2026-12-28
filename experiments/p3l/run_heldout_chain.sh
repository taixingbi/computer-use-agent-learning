#!/bin/zsh
# P3-L HELD-OUT chain: every experiment once, in the frozen order (docs/P3L_PROTOCOL.md section 8).
# Each step refuses to run unless the freeze hashes match. Stops at the first failing step.
cd "$(dirname "$0")/../.."
LOG=results/p3l/chain_heldout.log
.venv/bin/python experiments/p3l/freeze.py check || exit 2
step() {
  name=$1; shift
  echo "$(date '+%F %T') START $name $(pmset -g batt | grep -o "'.*'" | head -1)" >> $LOG
  "$@" > results/p3l/console_heldout_$name.log 2>&1
  rc=$?
  echo "$(date '+%F %T') END $name rc=$rc" >> $LOG
  [ $rc -ne 0 ] && exit $rc
}
step del .venv/bin/python experiments/p3l/heldout.py del --split heldout
step temporal .venv/bin/python experiments/p3l/heldout.py temporal --split heldout
step l2 .venv/bin/python experiments/p3l/heldout.py l2 --split heldout
step l3e .venv/bin/python experiments/p3l/heldout.py l3e --split heldout
step lme_build .venv/bin/python experiments/p3l/lme.py build --split heldout
step lme_run .venv/bin/python experiments/p3l/lme.py run --split heldout
echo "$(date '+%F %T') CHAIN DONE" >> $LOG
