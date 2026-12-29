"""Frozen analysis: python -m cual.analyze RUNS OUT_JSON [GUI_RUNS]. Differences are in percentage points, paired by task."""
from __future__ import annotations

import collections
import json
import math
import random
import sys

from .attribute import CAUSES, LABELS, cause, label, task_of

INTERVENTIONS = ["B1", "B2", "B3", "B4", "B5", "B6"]


def by(R, m, arm):
    return {r["task"]: r for r in R if r["model"] == m and r["arm"] == arm and r["sample"] == 0}


def boot(pairs, n=4000):
    """95% interval of the mean difference; resamples families, then tasks within a family. pairs: (family, diff)"""
    f, rng = collections.defaultdict(list), random.Random(0)
    for k, d in pairs:
        f[k].append(d)
    ks, out = list(f), []
    for _ in range(n):
        x = [d for k in rng.choices(ks, k=len(ks)) for d in rng.choices(f[k], k=len(f[k]))]
        out.append(sum(x) / len(x))
    out.sort()
    return [round(100 * out[int(n * q)], 1) for q in (.025, .975)]


def paired(R, m, a, b):
    ms = m if isinstance(m, list) else [m]
    P = [(k.split(":")[0], int(A[k]["ok"]) - int(B[k]["ok"])) for x in ms for A, B in [(by(R, x, a), by(R, x, b))] for k in A if k in B]
    if not P:
        return None
    w, l = sum(d > 0 for _, d in P), sum(d < 0 for _, d in P)
    p = min(1.0, 2 * sum(math.comb(w + l, i) for i in range(min(w, l) + 1)) / 2 ** (w + l)) if w + l else 1.0
    return {"n": len(P), "wins": w, "losses": l, "diff": round(100 * sum(d for _, d in P) / len(P), 1), "ci": boot(P), "sign_p": round(p, 4)}


def rates(rs):
    g = [ok for r in rs for ok in r["grades"].values()]
    kind = collections.defaultdict(list)
    for r in rs:
        k = {c.id: c.kind for c in task_of(r).cons}
        for c, ok in r["grades"].items():
            kind[k[c]].append(ok)
    calls = [c for r in rs for t in r["trace"] for c in t["calls"]]
    return {"n": len(rs), "ok": sum(r["ok"] for r in rs), "constraints_met": round(100 * sum(g) / len(g), 1), "by_kind": {k: f"{sum(v)}/{len(v)}" for k, v in kind.items()},
            "call_errors": f"{sum(isinstance(c['res'], dict) and c['res'].get('ok') is False for c in calls)}/{len(calls)}", "turns": round(sum(r["turns"] for r in rs) / len(rs), 1), "calls": round(len(calls) / len(rs), 1),
            "prompt_tokens": round(sum(r["pt"] for r in rs) / len(rs)), "completion_tokens": round(sum(r["ct"] for r in rs) / len(rs)), "claimed_done_but_wrong": sum(r["end"] == "finish" and not r["ok"] for r in rs), "labels": dict(collections.Counter(label(r) for r in rs if not r["ok"]))}


def main(runs, out, gui=None):
    R = [json.loads(x) for x in open(runs)]
    models, arms = sorted({r["model"] for r in R}), list(dict.fromkeys(r["arm"] for r in R))
    S = {"arms": {}, "families": {}, "vs_B0": {}, "causes": {}, "gaps": {}, "tags": {}}
    for m in models:
        S["arms"][m] = {a: rates(list(by(R, m, a).values())) for a in arms if by(R, m, a)}
        S["families"][m] = {f: {a: sum(r["ok"] for r in by(R, m, a).values() if r["family"] == f) for a in arms if by(R, m, a)} for f in sorted({r["family"] for r in R})}
        S["vs_B0"][m] = {a: paired(R, m, a, "B0") for a in arms if a != "B0"}
        S["gaps"][m] = {"facts (O1 - B0)": paired(R, m, "O1", "B0"), "acting (DEC - O1)": paired(R, m, "DEC", "O1"), "decision (O2 - DEC)": paired(R, m, "O2", "DEC"), "decision while acting (O2 - O1)": paired(R, m, "O2", "O1")}
        O = {a: by(R, m, a) for a in ("B0", "O1", "O2", "DEC")}
        cs = [(k.split(":")[0], label(r), cause(*(O[a][k]["ok"] for a in ("O1", "O2", "DEC")))) for k, r in O["B0"].items() if not r["ok"] and all(k in O[a] for a in ("O1", "O2", "DEC"))]
        S["causes"][m] = {"all": {c: sum(x[2] == c for x in cs) for c in CAUSES}, "by_label": {l: {c: sum(x[1:] == (l, c) for x in cs) for c in CAUSES} for l in LABELS if any(x[1] == l for x in cs)}, "by_family": {f: {c: sum((x[0], x[2]) == (f, c) for x in cs) for c in CAUSES} for f in sorted({x[0] for x in cs})}}
        S["tags"][m] = {f"{t}={v}": "%d/%d" % (sum(r["ok"] for r in x), len(x)) for t in ("apps", "horizon", "feedback") for v in sorted({task_of(r).tags.get(t, False) for r in O["B0"].values()}, key=str) for x in [[r for r in O["B0"].values() if task_of(r).tags.get(t, False) == v]]}
    S["pooled_vs_B0"] = {a: paired(R, models, a, "B0") for a in arms if a != "B0"}
    S["pooled_gaps"] = {k: paired(R, models, *v) for k, v in {"facts (O1 - B0)": ("O1", "B0"), "acting (DEC - O1)": ("DEC", "O1"), "decision (O2 - DEC)": ("O2", "DEC"), "decision while acting (O2 - O1)": ("O2", "O1")}.items()}
    if gui:
        G = [json.loads(x) for x in open(gui)]
        S["gui"] = {m: {"gui": rates([r for r in G if r["model"] == m]), "tools_same_tasks": rates([by(R, m, "B0")[r["task"]] for r in G if r["model"] == m]), "paired": paired(R + G, m, "GUI", "B0")} for m in sorted({r["model"] for r in G})}
    json.dump(S, open(out, "w"), indent=1)
    return S


if __name__ == "__main__":
    S = main(*sys.argv[1:])
    print(json.dumps({k: S[k] for k in ("vs_B0", "pooled_vs_B0", "pooled_gaps", "causes", "tags", "families")}, indent=None).replace('}, "', '},\n "'))
