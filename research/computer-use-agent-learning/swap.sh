#!/bin/sh
# swap.sh MODEL: make MODEL the only loaded chat model (context 8192, parallel 4)
L=~/.lmstudio/bin/lms
for m in qwen/qwen3-vl-8b google/gemma-4-e4b; do [ "$m" != "$1" ] && $L ps | grep -q "$m" && $L unload "$m"; done
$L ps | grep -q "$1" || $L load "$1" --context-length 8192 --parallel 4 -y
$L ps
