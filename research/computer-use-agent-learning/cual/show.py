"""Quick table: python -m cual.show RUNS [-v]"""
import collections
import json
import sys

from .attribute import label

R = [json.loads(x) for x in open(sys.argv[1])]
for m in sorted({r["model"] for r in R}):
    fam, arms = sorted({r["family"] for r in R}), list(dict.fromkeys(r["arm"] for r in R))
    print(m); print(f"{'':16}" + "".join(f"{a:>9}" for a in arms))
    for f in [*fam, None]:
        c = [[r["ok"] for r in R if r["model"] == m and r["arm"] == a and f in (None, r["family"])] for a in arms]
        print(f"{f or 'all':16}" + "".join(f"{sum(x)}/{len(x)}".rjust(9) for x in c))
    for a in arms:
        x = [r for r in R if r["model"] == m and r["arm"] == a]
        if not x:
            continue
        print(a, "turns %.1f prompt %.0f completion %.0f model-s %.0f" % tuple(sum(r[k] for r in x) / len(x) for k in ("turns", "pt", "ct", "s")), dict(collections.Counter(label(r) for r in x if not r["ok"])))
if "-v" in sys.argv:
    for r in R:
        if not r["ok"]:
            print(r["task"], r["arm"], label(r), r["end"], [k for k, v in r["grades"].items() if not v], r["unseen"][:3], r["errors"][:2])
