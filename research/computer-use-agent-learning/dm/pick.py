"""Prints one task per family for repeated samples (lowest seed that arm F failed, else seed 0) and, on stderr, every task F failed: python -m dm.pick RUNS MODEL"""
import json
import sys

from .families import FAMILIES


def pick(runs, model):
    bad = {r["task"] for r in runs if r["arm"] == "F" and r["model"] == model and not r["ok"]}
    return [min((t for t in bad if t.startswith(f + ":")), default=f"{f}:0") for f in FAMILIES], sorted(bad)


if __name__ == "__main__":
    one, bad = pick(map(json.loads, open(sys.argv[1])), sys.argv[2])
    print(*one, sep="\n")
    print(*bad, sep="\n", file=sys.stderr)
