# source this: points the unmodified official runner at the VM started by boot.sh
export MYPCBENCH_REUSE_CONTAINER=1 MYPCBENCH_SKIP_QCOW2_REFRESH=1
export MYPCBENCH_HOST_API_PORT=43000 MYPCBENCH_HOST_VNC_PORT=43001 MYPCBENCH_HOST_SSH_PORT=43002
for i in $(seq 0 17); do export MYPCBENCH_HOST_APP_PORT_$((3001+i))=$((43010+i)); done
export MYPCBENCH_QCOW2=${VMDIR:-$HOME/.cache/mypcbench-vm}/mypcbench.qcow2
export MYPCBENCH_VM_READY_TIMEOUT=3600
# never let a real provider key reach the VM, the agent or the judge
unset ANTHROPIC_API_KEY GEMINI_API_KEY GOOGLE_API_KEY
export OPENAI_BASE_URL=${LOCAL_LLM:-http://127.0.0.1:1234/v1} OPENAI_API_KEY=local   # dummy, the client library refuses an empty one
