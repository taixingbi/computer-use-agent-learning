#!/bin/bash
# Run the unmodified official runner against the VM from boot.sh.
# usage: run.sh AGENT MODEL TASKS_JSON MAX_STEPS OUT [timeout s]     MPB=clone of MyPCBench, PY=python with openai, requests, pillow
# RUNNER=.../alias_run.py uses the adapted action names (reported separately).
# One VM boot per call: the runner's own reset would start a VM with settings that do not fit this host,
# so give it a file with ONE task and restart the VM (boot.sh stop; boot.sh start) between tasks.
set -euo pipefail
D=$(cd "$(dirname "$0")" && pwd); source "$D/env.sh"
[ "$1" = dummy ] && export OPENAI_API_KEY=
# Changes from the official Qwen defaults (32768 output tokens, 20 screenshots), forced by memory:
export MYPCBENCH_QWEN_MAX_TOKENS=${MAXTOK:-2048} MYPCBENCH_QWEN_IMAGE_MAX=${IMGS:-8} MYPCBENCH_QWEN_FOLD_SIZE=${FOLD:-4}
export OSWORLD_OPENAI_TIMEOUT=300
out=$(mkdir -p "$5" && cd "$5" && pwd); tasks=$(cd "$(dirname "$3")" && pwd)/$(basename "$3")
# stale data must stop the run, not lower the score
bad=$("$D/boot.sh" ssh 'systemctl list-units "mypcbench*" --all --plain --no-legend --state=failed,activating | cut -c1-90')
[ -z "$bad" ] || { echo "VM services not ready or failed: $bad"; exit 1; }
cd "$MPB"; PATH=$(dirname "$PY"):$PATH HARNESS=$MPB/agent-harness "$PY" "${RUNNER:-agent-harness/run_mypcbench.py}" --backend qemu --container_name tcg \
  --qcow2_path "$MYPCBENCH_QCOW2" --agent_type "$1" --model "$2" --tasks_dir "$tasks" --max_steps "$4" \
  --sleep_after "${SLEEP:-3}" --timeout "${6:-1200}" --result_dir "$out"
