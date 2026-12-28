#!/bin/zsh
# P3-L pre-freeze pipeline checks on DEV data only (calibration users 100-111; 1-2 dev users per experiment;
# 6 already-used LongMemEval dev questions). Never evidence. Stops at the first failing step.
cd "$(dirname "$0")/../.."
LOG=results/p3l/chain_prefreeze.log
step() {
  echo "$(date '+%F %T') START $1 $(pmset -g batt | grep -o "'.*'" | head -1)" >> $LOG
  shift_name=$1; shift
  "$@" > results/p3l/console_prefreeze_$shift_name.log 2>&1
  rc=$?
  echo "$(date '+%F %T') END $shift_name rc=$rc" >> $LOG
  [ $rc -ne 0 ] && exit $rc
}
step calib .venv/bin/python experiments/p3l/heldout.py calib --split dev
step settau .venv/bin/python -c "import json;p='datasets/p3l/heldout_design.json';d=json.load(open(p));d['tau_llm']=json.load(open('datasets/p3l/del_calibration.json'))['tau_llm'];open(p,'w').write(json.dumps(d,indent=1));print(d['tau_llm'])"
step del .venv/bin/python experiments/p3l/heldout.py del --split dev --users 1
step temporal .venv/bin/python experiments/p3l/heldout.py temporal --split dev --users 2
step l2 .venv/bin/python experiments/p3l/heldout.py l2 --split dev --users 1
step l3e .venv/bin/python experiments/p3l/heldout.py l3e --split dev --users 1
step lme_build .venv/bin/python experiments/p3l/lme.py build --split dev
step lme_run .venv/bin/python experiments/p3l/lme.py run --split dev
echo "$(date '+%F %T') CHAIN DONE" >> $LOG
