#!/bin/bash
# Official judge code with a LOCAL model. These are not official scores: label them "local judge".
# usage: judge_local.sh MODEL RESULT_DIR      (MPB, PY as in run.sh)
set -euo pipefail
source "$(cd "$(dirname "$0")" && pwd)/env.sh"
export MYPCBENCH_RUBRIC_JUDGE_MODEL=$1 MYPCBENCH_OSWORLD_JUDGE_CONCURRENCY=1
export MYPCBENCH_OSWORLD_JUDGE_MAX_IMAGES=${IMGS:-8}      # official: 200; a 16k context holds about 10
R=$(cd "$2" && pwd); cd "$MPB"; export PATH=$(dirname "$PY"):$PATH
"$PY" agent-harness/judge_results.py --result_dir "$R" --force --timeout 900
# the official grader counts a judge error as a failed item, so look for errors explicitly
if grep -l "Error judging\|Empty judge response" "$R"/*/osworld_full_traj_result.json; then echo "INVALID: judge errors above"; exit 1; fi
