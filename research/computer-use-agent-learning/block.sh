#!/bin/sh
# block.sh MODEL EFFORT LAST_START HARD_STOP: every arm of the decision study in the protocol's order of priority. Finished runs are skipped.
# EFFORT: on (Gemma) or default (no switch). LAST_START, HARD_STOP: HHMM. Loads Qwen again at the end.
M=$1; E=$2; U=$(echo $3 | sed 's/../&:/'); O=../../results/dm; P=../../.venv/bin/python
[ "$E" = default ] && EF="" || EF="--effort $E"
./swap.sh "$M" | tail -1
export MAFR_MODEL=$M
R="$P -u -m dm.run $EF --cap ${CAP:-4500} --until $U"
(
$R --arms F --seeds 0:3 --out $O/runs.jsonl
$R --arms P,C --seeds 0:2 --out $O/runs.jsonl
$P -m dm.pick $O/runs.jsonl "$M" > $O/cache/pick.txt 2> $O/cache/failed.txt
$R --arms F --seeds 0:3 --tasks $O/cache/pick.txt --samples 4 --temperature 0.7 --out $O/samples.jsonl
$R --arms FB,AG --seeds 0:3 --tasks $O/cache/failed.txt --out $O/runs.jsonl
$R --arms R,O2,O1,B0 --seeds 0:2 --out $O/runs.jsonl
$R --arms P,C --seeds 2:3 --out $O/runs.jsonl
$R --arms F --seeds 0:3 --tasks $O/cache/pick.txt --samples 8 --temperature 0.7 --out $O/samples.jsonl
) & J=$!
while kill -0 $J 2>/dev/null && [ "$(date +%H%M)" -lt "$4" ]; do sleep 2; done
pkill -P $J; kill $J 2>/dev/null; sleep 2
./swap.sh qwen/qwen3-vl-8b | tail -2; date
