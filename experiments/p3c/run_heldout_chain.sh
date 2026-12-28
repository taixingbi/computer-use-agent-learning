#!/bin/bash
# P3-C held-out chain: load Gemma 32K + Nomic, index the held-out users, then the single held-out run.
set -u
cd "$(dirname "$0")/../.."
LOG=results/p3c/chain_heldout.log
echo "$(date '+%F %T') START load+index" >> $LOG
.venv/bin/python -c "
import importlib.util,sys; sys.path.insert(0,'src')
s=importlib.util.spec_from_file_location('r','experiments/p3c/run.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
print(m.load_models())" > results/p3c/console_index_heldout.log 2>&1
.venv/bin/python experiments/p3c/prepare.py index --split heldout >> results/p3c/console_index_heldout.log 2>&1
rc=$?; echo "$(date '+%F %T') END index rc=$rc" >> $LOG
[ $rc -ne 0 ] && exit $rc
sleep 20
echo "$(date '+%F %T') START run heldout" >> $LOG
.venv/bin/python experiments/p3c/run.py --split heldout > results/p3c/console_heldout.log 2>&1
rc=$?; echo "$(date '+%F %T') END run rc=$rc" >> $LOG
exit $rc
