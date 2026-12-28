#!/bin/zsh
# P4-D0: fetch the public Mooncake FAST'25 request traces (Apache-2.0, github.com/kvcache-ai/Mooncake,
# FAST25-release/traces) into data/external/mooncake (gitignored) and verify the SHA-256 recorded in
# docs/P4D0_PROTOCOL.md. Data only: the files are parsed as JSON lines, never executed.
set -eu
cd "$(dirname "$0")/.."
D=data/external/mooncake; mkdir -p $D
U=https://raw.githubusercontent.com/kvcache-ai/Mooncake/main/FAST25-release/traces
for f in conversation_trace.jsonl toolagent_trace.jsonl; do
  [ -f $D/$f ] || curl -sSL --max-time 120 -o $D/$f $U/$f
done
cd $D && shasum -a 256 -c - <<SUMS
b8cbb061a85206d729d91cdc2981f43c9e0d99209dce588d3af5f7934408b9df  conversation_trace.jsonl
48a2db1a13d3bc05e6330140c64f604ba366df20d3c9e128b5c35a01c1fa5f71  toolagent_trace.jsonl
SUMS
