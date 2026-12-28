#!/bin/zsh
# P4-D1 Phase C primary then Phase D primary, each through run_mlx.sh (AC check, unload, cooling, restore).
set -u
cd "$(dirname "$0")/../.."
mkdir -p results/p4d1/persist results/p4d1/resource
experiments/p4d0/run_mlx.sh persist 60 experiments/p4d1/persist_tests.py results/p4d1/persist/persist.json || echo "persist rc=$?" >> results/p4d1/persist/chain.log
experiments/p4d0/run_mlx.sh resource 120 experiments/p4d1/resource_test.py results/p4d1/resource/resource.json || echo "resource rc=$?" >> results/p4d1/resource/chain.log
echo "$(date '+%H:%M:%S') CD_DONE" >> results/p4d1/persist/chain.log
