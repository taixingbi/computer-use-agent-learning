#!/bin/bash
# P3-L dev chain, second part (L3 rerun + extraction arm) after the invalid first L3 attempt (clamshell sleep).
# Keep the lid OPEN and AC connected: caffeinate cannot prevent clamshell sleep.
cd "$(dirname "$0")/../.."
LOG=results/p3l/chain_dev.log
echo "$(date '+%F %T') START l3 (rerun)" >> $LOG
.venv/bin/python experiments/p3l/dev.py l3 --users 8 --sizes 100,300,600 > results/p3l/console_dev_l3.log 2>&1; echo "$(date '+%F %T') END l3 rc=$?" >> $LOG
sleep 20
echo "$(date '+%F %T') START extract" >> $LOG
.venv/bin/python experiments/p3l/dev.py extract --users 4 > results/p3l/console_dev_extract.log 2>&1; echo "$(date '+%F %T') END extract rc=$?" >> $LOG
