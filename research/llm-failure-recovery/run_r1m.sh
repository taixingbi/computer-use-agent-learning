#!/bin/bash
# Tier M R1 (R1_PROTOCOL.md section 13). CPU-only, loopback mock; never touches LM Studio.
# usage: research/llm-failure-recovery/run_r1m.sh cal|test [blocks]
set -euo pipefail
cd "$(dirname "$0")"
REPO="$(cd ../.. && pwd)"
PY="$REPO/.venv/bin/python"
pmset -g batt | grep -q "AC Power" || { echo "refusing: not on AC power"; exit 2; }
FREE_GB=$(df -g "$REPO" | awk 'NR==2{print $4}')
[ "$FREE_GB" -ge 20 ] || { echo "refusing: less than 20 GB free"; exit 2; }
mkdir -p "$REPO/results/lfr/r1m"
if [ "$1" = "cal" ]; then
  exec caffeinate -i -s "$PY" -m lfr.calibrate
else
  exec caffeinate -i -s "$PY" -m lfr.r1m --phase test --blocks "${2:-P,S1,S2}" --workers 3 --out "$REPO/results/lfr/r1m"
fi
