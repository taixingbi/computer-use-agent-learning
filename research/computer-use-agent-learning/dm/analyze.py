"""Tables from run files, no model: python -m dm.analyze RUNS SAMPLES REASONING OUT_JSON"""
from __future__ import annotations

import collections
import json
import os
import random
import sys

from . import families

ARMS = ["B0", "O1", "O2", "F", "P", "R", "C", "FB", "AG"]


def load(p):
    return [json.loads(x) for x in open(p)] if os.path.exists(p) else []


def pct(rs):
    return f"{sum(r['ok'] for r in rs)}/{len(rs)}"


def boot(diffs, n=4000):
    """diffs: family -> list of paired differences. Resamples families, then tasks."""
    r, f, out = random.Random(0), sorted(diffs), []
    for _ in range(n):
        v = [r.choice(diffs[k]) for k in (r.choice(f) for _ in f) for _ in diffs[k]]
        out.append(sum(v) / len(v))
    out.sort()
    return [round(100 * out[int(n * q)]) for q in (0.025, 0.975)]


def paired(by, a, b):
    ts = sorted(set(by[a]) & set(by[b]))
    if not ts:
        return None
    d = collections.defaultdict(list)
    for t in ts:
        d[t.split(":")[0]].append(by[b][t]["ok"] - by[a][t]["ok"])
    x = [v for l in d.values() for v in l]
    A, B = sum(by[a][t]["ok"] for t in ts), sum(by[b][t]["ok"] for t in ts)
    return {"tasks": len(ts), a: A, b: B, "gained": x.count(1), "lost": x.count(-1), "diff_points": round(100 * sum(x) / len(x)), "ci95": boot(d), "gap_closed": round((B - A) / (len(ts) - A), 2) if A < len(ts) else None}


def shortcut(r):
    """Name of the shortcut that a wrong decision equals, if any."""
    f, s = r["task"].split(":")
    d = families.make(f, int(s))
    v = r.get("decision")
    v = frozenset(v) if isinstance(v, list) else v
    return next((k for k, x in d.shortcuts.items() if x == v), None)


def model(rs):
    by = collections.defaultdict(dict)
    for r in rs:
        by[r["arm"]][r["task"]] = r
    out = {"arms": {}, "families": {}, "paired_with_F": {}, "where": {}}
    for a in ARMS:
        v = list(by[a].values())
        if not v:
            continue
        g = [x for r in v for k, x in r["grades"].items() if k not in ("best", "no_extra")]
        out["arms"][a] = {"correct": pct(v), "constraints_met_%": round(100 * sum(g) / len(g)), "all_constraints_but_not_best": sum(all(x for k, x in r["grades"].items() if k != "best") and not r["ok"] for r in v),
                          "cut_off": sum(r["end"] in ("length", "context_full", "step_limit") for r in v), "no_answer": sum(r.get("parsed") is False for r in v), "tokens": round(sum(r["ct"] for r in v) / len(v)), "seconds": round(sum(r["s"] for r in v) / len(v))}
        if a in "FPR":
            out["arms"][a]["wrong_equals_shortcut"] = dict(collections.Counter(x for r in v if not r["ok"] for x in [shortcut(r)] if x))
        for f in families.FAMILIES:
            w = [r for r in v if r["family"] == f]
            if w:
                out["families"].setdefault(f, {})[a] = pct(w)
    for a in ARMS:
        if a != "F" and by[a] and by["F"]:
            out["paired_with_F"][a] = paired(by, "F", a)
    c = collections.Counter()
    for t in set(by["B0"]) & set(by["O1"]) & set(by["O2"]) & set(by["F"]):
        if not by["B0"][t]["ok"]:
            c["execution" if not by["O2"][t]["ok"] else "information" if by["O1"][t]["ok"] else "acting" if by["F"][t]["ok"] else "decision"] += 1
    out["where"] = dict(c)
    return out


def signal(S):
    g = collections.defaultdict(list)
    for r in S:
        if r["arm"] == "F":
            g[r["task"]].append(r)
    if not g:
        return None
    n = {k: (sum(r["ok"] for r in v), len(v)) for k, v in g.items()}
    dense = lambda r: sum(r["grades"].values()) / len(r["grades"])
    return {"groups": len(n), "mixed": sum(0 < a < b for a, b in n.values()), "never": sum(a == 0 for a, _ in n.values()), "always": sum(a == b for a, b in n.values()), "correct_samples": f"{sum(a for a, _ in n.values())}/{sum(b for _, b in n.values())}",
            "partial_score_varies": sum(len({dense(r) for r in v}) > 1 for v in g.values()), "by_task": {k: f"{a}/{b}" for k, (a, b) in sorted(n.items())}}


def main(runs, samples, reasoning, out):
    R, S, T = load(runs), load(samples), load(reasoning)
    d = {"main": {}, "signal": {}, "reasoning": {}}
    for m, e in sorted({(r["model"], r["effort"]) for r in R}):
        d["main"][f"{m} {e}".strip()] = model([r for r in R if (r["model"], r["effort"]) == (m, e)])
    for m, e in sorted({(r["model"], r["effort"]) for r in S}):
        d["signal"][f"{m} {e}".strip()] = signal([r for r in S if (r["model"], r["effort"]) == (m, e)])
    for k in sorted({(r["model"], r["effort"], r["arm"]) for r in T}):
        v = [r for r in T if (r["model"], r["effort"], r["arm"]) == k]
        d["reasoning"][" ".join(k)] = {"correct": pct(v), "tasks": sorted(r["task"] for r in v if r["ok"]), "cut_off": sum(r["end"] in ("length", "context_full", "unparsed", "step_limit") for r in v), "tokens": round(sum(r["ct"] for r in v) / len(v))}
    json.dump(d, open(out, "w"), indent=1)
    print(json.dumps(d, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
