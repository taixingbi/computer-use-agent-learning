"""D46: does the first announced scroll of a run decide the later ones? One string per run, in order: S = sent, m = announced only.
usage: history.py TRAJ.jsonl...   No model."""
import json, sys
from pathlib import Path
from mismatch import check


def pattern(rows):
    first = {}
    for r in rows: first.setdefault(r["step_num"], r["response"])
    return "".join("S" if ok else "m" for _, v in sorted(first.items()) for k, _, ok in check(v) if k == "scroll")


def totals(patterns):
    P = [p for p in patterns if p]; right, wrong = ([p[1:] for p in P if p[0] == c] for c in "Sm")
    return {"runs_with_scroll": len(P), "first_sent": len(right), "later_after_first_sent": [sum(p.count("S") for p in right), sum(map(len, right))],
            "first_not_sent": len(wrong), "later_after_first_not_sent": [sum(p.count("S") for p in wrong), sum(map(len, wrong))]}


if __name__ == "__main__":
    P = []
    for f in map(Path, sys.argv[1:]):
        P.append(pattern(map(json.loads, f.read_text().splitlines()))); print(f.parent.parent.name, f.parent.name, P[-1] or "-")
    print(json.dumps(totals(P)))
