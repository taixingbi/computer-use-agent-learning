#!/bin/sh
# swap.sh MODEL: make MODEL the only loaded chat model, once, under its own name (context 8192, parallel 4)
L=~/.lmstudio/bin/lms
for i in $($L ps | awk 'NR>1 && NF {print $1}' | grep -E '^(qwen|google)/' | grep -vx "$1"); do $L unload "$i"; done
$L ps | awk '{print $1}' | grep -qx "$1" || $L load "$1" --identifier "$1" --context-length 8192 --parallel 4 -y
$L ps
