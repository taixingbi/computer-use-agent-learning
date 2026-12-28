"""CPU-only structural study: perfect agent, every fault, every possible diagnosed root, every strategy.

  python -m mafr.structural ../../results/mafr/structural.json
"""
import json
import sys
from collections import defaultdict

from . import detect as D, engine as E, mock, tasks as T


def relation(task, recs, root, x):
    if x == root:
        return "exact"
    if root in E.descendants(task, recs, x, True):
        return "upstream"                                   # an ancestor of the root was blamed
    if x in E.descendants(task, recs, root, True):
        return "downstream"                                 # a victim was blamed
    return "unrelated"


def main(path, seeds=range(1000, 1020)):
    mock.install()
    agg, det, n, masked = defaultdict(lambda: [0, 0, 0, 0]), defaultdict(lambda: [0, 0, 0]), defaultdict(int), defaultdict(int)
    for tpl in T.HELDOUT:                                   # fresh seeds: the held-out model instances are not touched
        for s in seeds:
            t = T.make(tpl, s, "structural")
            gh, ge = E.gold_run(t)
            clean, _ = E.run_workflow(None, t)
            for k in E.FAULTS:
                f = E.plan_fault(t, clean, k)
                if f is None:
                    continue
                recs, w = E.run_workflow(None, t, f)
                if E.score(t, w, ge)["ok"]:
                    masked[k] += 1
                    continue
                n[k] += 1
                first = next((x.id for x in t.nodes if D.det_node(t, x, recs[x.id])), None)
                det[k][0] += first is not None
                det[k][1] += first == f["node"]
                bad = set(E.wrong_nodes(t, recs, gh, ge))
                for x in t.nodes:
                    rel = relation(t, recs, f["node"], x.id)
                    for st in (*E.STRATEGIES, *E.ADAPTIVE):
                        _, w2, c = E.ADAPTIVE[st](None, t, recs, x.id) if st in E.ADAPTIVE else E.recover(None, t, recs, x.id, st)
                        a = agg[(k, rel, st)]
                        a[0] += E.score(t, w2, ge)["ok"]
                        a[1] += 1
                        a[2] += len(c["rerun"])
                        a[3] += len(set(c["rerun"]) - bad)
    rows = [{"fault": k, "relation": r, "strategy": s, "ok": v[0], "n": v[1], "rerun": v[2], "unnecessary": v[3]} for (k, r, s), v in sorted(agg.items())]
    json.dump({"runs": n, "masked": masked, "det_first_flag": {k: {"detected": v[0], "exact": v[1]} for k, v in det.items()}, "rows": rows}, open(path, "w"), indent=1)
    print("runs", dict(n), "masked", dict(masked), "\ndet", {k: v[:2] for k, v in det.items()})
    for rel in ("exact", "upstream", "downstream", "unrelated"):
        for st in (*E.STRATEGIES, *E.ADAPTIVE):
            v = [r for r in rows if r["relation"] == rel and r["strategy"] == st]
            N = sum(r["n"] for r in v)
            print(f"{rel:11s}{st:11s} ok {sum(r['ok'] for r in v)}/{N} = {sum(r['ok'] for r in v) / N:.3f}  rerun {sum(r['rerun'] for r in v) / N:.2f}  unnecessary {sum(r['unnecessary'] for r in v) / N:.2f}")


if __name__ == "__main__":
    main(sys.argv[1])
