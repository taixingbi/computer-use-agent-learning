#!/bin/sh
# last.sh: final block of 2026-12-30 (deviation D2). Arguments HHMM: Gemma's end, Qwen's end, last start of a Gemma sample.
O=../../results/dm; P=../../.venv/bin/python; SW=$1; STOP=$2; c() { echo "$1" | sed 's/../&:/'; }
part() { # model, hard stop, file with commands
  ./swap.sh "$1" | tail -1; export MAFR_MODEL=$1; sh "$3" & J=$!
  while kill -0 $J 2>/dev/null && [ "$(date +%H%M)" -lt "$2" ]; do sleep 1; done
  C=$(pgrep -P $J); kill $J $C 2>/dev/null; sleep 1; }                 # the shell first, so that it starts nothing new
R="$P -u -m dm.run --out"
cat > $O/cache/g.sh <<X
$R $O/runs.jsonl --effort on --cap 4500 --arms F --seeds 0:3
$R $O/runs.jsonl --effort on --cap 4500 --arms O2,R --seeds 0:1
$P -m dm.pick $O/runs.jsonl google/gemma-4-e4b 2>&1 >/dev/null | awk -F: '!s[\$1]++' > $O/cache/pickg.txt
$R $O/samples.jsonl --effort on --cap 4500 --arms F --seeds 0:3 --tasks $O/cache/pickg.txt --samples 4 --temperature 0.7 --until $(c $3)
X
cat > $O/cache/q.sh <<X
$P -m dm.pick $O/runs.jsonl qwen/qwen3-vl-8b > $O/cache/pickq.txt 2>/dev/null
$R $O/samples.jsonl --cap 3000 --arms F --seeds 0:3 --tasks $O/cache/pickq.txt --samples 4 --temperature 0.7
$R $O/runs.jsonl --cap 3000 --arms O2,R --seeds 0:1
X
part google/gemma-4-e4b $SW $O/cache/g.sh
part qwen/qwen3-vl-8b $STOP $O/cache/q.sh
./swap.sh qwen/qwen3-vl-8b | tail -2; date
