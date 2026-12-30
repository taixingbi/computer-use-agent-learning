"""Checks beside the frozen analysis; they decide nothing. python -m cual.sensitivity RUNS OUT_JSON

1. Re-grades one-reply plans (arm DEC) the strict parser could not read, accepting {"tool": {args}} as a call. No model calls.
2. Counts runs that repeat one rejected call three times or more.
"""
from __future__ import annotations

import collections
import json
import re
import sys

from .attribute import cause, task_of
from .env import Env, WRITES, grade


def tolerant(text):
    """Calls in a plan, also when the tool name is used as the key. [] if the JSON itself is broken."""
    m = re.search(r'\{\s*"calls"', text)
    try:
        items = json.JSONDecoder().raw_decode(text[m.start():])[0]["calls"] if m else []
    except (ValueError, KeyError):
        return []
    out = []
    for c in items:
        k = c.get("name") or next((x for x in c if x in WRITES), None)
        if k:
            out.append((k, c.get("args", {}) if "name" in c else c[k]))
    return out


def regrade(r):
    t = task_of(r)
    env = Env(t)
    for n, a in tolerant(r["trace"][0]["say"]):
        env.call(n, a)
    g = grade(env)
    return all(g.values()), g


def stuck(r, k=3):
    c = collections.Counter(json.dumps([x["name"], x["args"]], sort_keys=True) for t in r["trace"] for x in t["calls"] if isinstance(x["res"], dict) and x["res"].get("ok") is False)
    return bool(c) and max(c.values()) >= k


def main(runs, out):
    R, S = [json.loads(x) for x in open(runs)], {}
    for m in sorted({r["model"] for r in R}):
        D = {(r["arm"], r["task"]): r for r in R if r["model"] == m}
        bad = {t: regrade(r) for (a, t), r in D.items() if a == "DEC" and r["end"] == "unparsed"}
        c = {False: collections.Counter(), True: collections.Counter()}
        fam = {False: collections.defaultdict(set), True: collections.defaultdict(set)}
        for (a, t), r in D.items():
            if a == "B0" and not r["ok"] and all((x, t) in D for x in ("O1", "O2", "DEC")):
                for tol in (False, True):
                    d = bad[t][0] if tol and t in bad else D["DEC", t]["ok"]
                    x = cause(D["O1", t]["ok"], D["O2", t]["ok"], d)
                    c[tol][x] += 1; fam[tol][x].add(r["family"])
        n = collections.Counter(a for a, _ in D)
        S[m] = {"dec_unparsed": {t: {"ok_after_tolerant_parse": ok, "still_failed": [k for k, v in g.items() if not v]} for t, (ok, g) in bad.items()},
                "causes_strict": {k: [v, len(fam[False][k])] for k, v in c[False].items()}, "causes_tolerant": {k: [v, len(fam[True][k])] for k, v in c[True].items()},
                "repeats_rejected_call": {a: f"{sum(stuck(r) for (b, _), r in D.items() if b == a)}/{n[a]}" for a in n}}
    json.dump(S, open(out, "w"), indent=1)
    return S


if __name__ == "__main__":
    print(json.dumps(main(*sys.argv[1:]), indent=1))
