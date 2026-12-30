"""Prints one task per family for repeated samples (lowest seed that arm F failed, else seed 0) and, on stderr, every task F failed: python -m dm.pick RUNS MODEL"""
import json
import sys

from .families import FAMILIES

bad = {r["task"] for r in map(json.loads, open(sys.argv[1])) if r["arm"] == "F" and r["model"] == sys.argv[2] and not r["ok"]}
for f in FAMILIES:
    print(min((t for t in bad if t.startswith(f + ":")), default=f"{f}:0"))
print(*sorted(bad), sep="\n", file=sys.stderr)
