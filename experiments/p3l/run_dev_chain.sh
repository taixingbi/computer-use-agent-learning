#!/bin/bash
# P3-L2/L3 dev chain (dev only). Run under: caffeinate -i -s bash experiments/p3l/run_dev_chain.sh
cd "$(dirname "$0")/../.."
LOG=results/p3l/chain_dev.log
echo "$(date '+%F %T') START l2" >> $LOG
.venv/bin/python experiments/p3l/dev.py l2 --users 8 > results/p3l/console_dev_l2.log 2>&1; echo "$(date '+%F %T') END l2 rc=$?" >> $LOG
sleep 20
echo "$(date '+%F %T') START l3" >> $LOG
.venv/bin/python experiments/p3l/dev.py l3 --users 8 --sizes 100,300,600 > results/p3l/console_dev_l3.log 2>&1; echo "$(date '+%F %T') END l3 rc=$?" >> $LOG
sleep 20
echo "$(date '+%F %T') START extract" >> $LOG
.venv/bin/python experiments/p3l/dev.py extract --users 4 > results/p3l/console_dev_extract.log 2>&1; echo "$(date '+%F %T') END extract rc=$?" >> $LOG
