"""Learning signal and arm compliance: python -m cual.mixed SAMPLES HELDOUT RETRY OUT_JSON

mixed: share of task groups (8 samples, same task) in which some samples succeed and some fail; with dense = partial reward (share of
conditions met) it is the share of groups whose reward varies. best_of_8 is an upper bound for picking the best sample, not a result.
"""
from __future__ import annotations

import collections
import json
import os
import sys


def load(p):
    return [json.loads(x) for x in open(p)] if os.path.exists(p) else []


def signal(S, m):
    g = collections.defaultdict(list)
    for r in S:
        if r["model"] == m:
            g[r["task"]].append(r)
    g = {k: v for k, v in g.items() if len(v) == 8}
    if not g:
        return None
    dense = lambda r: sum(r["grades"].values()) / len(r["grades"])
    mix = lambda v: 0 < sum(r["ok"] for r in v) < len(v)
    fam = collections.defaultdict(list)
    for k, v in g.items():
        fam[k.split(":")[0]].append(f"{sum(r['ok'] for r in v)}/8")
    return {"groups": len(g), "mixed": sum(map(mix, g.values())), "never": sum(not any(r["ok"] for r in v) for v in g.values()), "always": sum(all(r["ok"] for r in v) for v in g.values()),
            "dense_varies": sum(len({dense(r) for r in v}) > 1 for v in g.values()), "mean_success": round(100 * sum(r["ok"] for v in g.values() for r in v) / (8 * len(g)), 1), "best_of_8": sum(any(r["ok"] for r in v) for v in g.values()), "by_family": dict(fam)}


def compliance(H, m):
    out = {}
    for arm, test in (("B0", lambda t: bool(t["say"].strip())), ("B3", lambda t: "todo:" in t["say"].lower() or t["say"].lstrip("*# ").upper().startswith("STATE")), ("B6", lambda t: any(c["name"] == "table_query" for c in t["calls"]))):
        rs = [r for r in H if r["model"] == m and r["arm"] == arm]
        if rs:
            out[{"B0": "turns with written reasoning (B0)", "B3": "turns with a state block (B3)", "B6": "runs that used the SQL tool (B6)"}[arm]] = (
                f"{sum(any(map(test, r['trace'])) for r in rs)}/{len(rs)}" if arm == "B6" else f"{sum(test(t) for r in rs for t in r['trace'])}/{sum(len(r['trace']) for r in rs)}")
    return out


def main(samples, heldout, retry, out):
    S, H, R = load(samples), load(heldout), load(retry)
    ms = sorted({r["model"] for r in H})
    d = {m: {"signal": signal(S, m), "compliance": compliance(H, m), "retry_same_task": {"solved": sum(r["ok"] for r in R if r["model"] == m), "of_failed": sum(r["model"] == m for r in R)}} for m in ms}
    json.dump(d, open(out, "w"), indent=1)
    print(json.dumps(d, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
