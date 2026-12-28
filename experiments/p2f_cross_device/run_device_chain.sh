#!/bin/bash
# Sequential P2-F chain for one device. Stops at the first failing step (safety abort or preflight failure);
# every step keeps its raw output. Run under: caffeinate -i -s bash experiments/p2f_cross_device/run_device_chain.sh <device> [steps]
set -u
DEV=$1
STEPS=${2:-"ef0_full ef1_smoke ef1_full ef2_smoke ef2_full ef3_smoke ef3_full"}
PY=.venv/bin/python; X=experiments/p2f_cross_device
SUB=$([ "$DEV" = mac_mini ] && echo macmini || echo macbook)
LOG=results/p2f/$SUB/chain.log; mkdir -p results/p2f/$SUB
for s in $STEPS; do
  case $s in
    ef0_full)  cmd="$PY $X/ef0_calibration.py --device $DEV --phase full" ;;
    ef1_smoke) cmd="$PY $X/ef1_prefix.py --device $DEV --phase smoke" ;;
    ef1_full)  cmd="$PY $X/ef1_prefix.py --device $DEV --phase full" ;;
    ef2_smoke) cmd="$PY $X/ef2_replay.py --device $DEV --limit 3 --tag smoke" ;;
    ef2_full)  cmd="$PY $X/ef2_replay.py --device $DEV" ;;
    ef3_smoke) cmd="$PY $X/ef3_sustained.py --device $DEV --phase smoke" ;;
    ef3_full)  cmd="$PY $X/ef3_sustained.py --device $DEV --phase full" ;;
    *) echo "unknown step $s"; exit 2 ;;
  esac
  echo "$(date '+%F %T') START $s: $cmd" | tee -a $LOG
  $cmd > results/p2f/$SUB/console_$s.log 2>&1; rc=$?
  echo "$(date '+%F %T') END $s rc=$rc" | tee -a $LOG
  if [ $rc -ne 0 ]; then echo "STOP: $s failed (rc=$rc); see console_$s.log" | tee -a $LOG; exit $rc; fi
  sleep 30   # idle gap between steps
done
echo "$(date '+%F %T') CHAIN DONE" | tee -a $LOG
