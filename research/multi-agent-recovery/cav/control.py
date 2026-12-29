"""Post hoc control for the formal checks, no model. Found in the audit: a check that cannot be evaluated (for example "title" instead of
"todo.title") is skipped by F but counts as violated in the solver of FS, which then flags the step whatever the agent did.

  python -m cav.control out.json exec.jsonl verify_qwen.jsonl verify_gemma.jsonl

1. correct : F and FS on known-correct steps (the solver's own solution) of every task. Every flag is a false alarm.
2. FS_skip : FS with unevaluable checks skipped, as F does. The frozen FS is not changed.
"""
from __future__ import annotations

import json
import re
import sys

from . import analyze as A, tasks as T, verify as V


def eff(node, coll, after):
    return {"node": node, "coll": coll, "id": after.get("id", f"{coll}-{node}"), "before": None, "after": after}


def correct_recs(t):
    """records of a run without mistakes"""
    v, recs = T.solve(t), {}
    people = [p["email"] for p in t.state.get("contacts", {}).values()]
    due = re.search(r"by (\d{4}-\d\d-\d\d)", t.request)
    title = re.findall(r"'([^']+)'", t.request)
    for a in t.agents:
        own = []
        for s in [x for x in t.slots if x.owner == a.id]:
            if s.coll == "bookings":
                own.append(eff(a.id, "bookings", {"option_id": v[s.name]["id"], "kind": s.kind}))
            elif s.coll == "events":
                own.append(eff(a.id, "events", {"title": s.kind, **v[s.name]}))
            else:
                facts = t.request + " " + "; ".join(str(x) for o in v.values() for x in o.values())
                mk = (lambda e: {"title": title[0] if title else "x", "assignee": e, "due": due[1] if due else ""}) if s.coll == "todos" else (lambda e: {"to": e, "subject": t.request, "body": facts})
                good = [mk(e) for e in people if all(T.holds(t, c, {**v, s.name: mk(e)}) is not False for c in t.cons)]
                v[s.name] = good[0]
                own.append(eff(a.id, s.coll, good[0]))
        recs[a.id] = {"effects": own}
    return recs


def skipping(ft):
    """the same constraints, but one that cannot be evaluated is ignored"""
    def safe(f):
        def g(vals, task):
            try:
                return f(vals, task)
            except Exception:
                return True
        return g
    return T.Task(ft.id, ft.family, ft.split, ft.request, ft.state, ft.agents, ft.slots, [T.Con(c.id, c.text, c.slots, safe(c.fn), type=c.type) for c in ft.cons])


def main():
    ex, res = A.load(sys.argv[2]), {}
    by, pooled = {r["id"]: r for r in ex}, []
    for name, path in (("qwen", sys.argv[3]), ("gemma", sys.argv[4])):
        ver = A.reformal(ex, A.load(path))
        fa, n, bad = {"F": 0, "FS": 0, "FS_skip": 0}, 0, 0
        for v in ver:
            r = by[v["id"]]
            t = T.make(r["family"], r["seed"], r["split"])
            ft, recs = V.formal_task(t, v["extract"]), correct_recs(t)
            assert all(x["ok"] for x in A.G.label_run(t, {**{k: {**x, "inputs": {}, "reads": []} for k, x in recs.items()}, "coordinator": {"reads": []}}).values()), t.id
            for k in range(len(t.agents)):
                n += 1
                a, b = V.formal_step(ft, t, recs, k), V.formal_step(skipping(ft), t, recs, k)
                fa["F"] += bool(a["F"])
                fa["FS"] += bool(a["FS"])
                fa["FS_skip"] += bool(b["FS"])
        rows, vb = A.steps(ex, ver), {v["id"]: v for v in ver}
        for q in rows:
            r = by[q["task"]]
            t = T.make(r["family"], r["seed"], r["split"])
            s = V.formal_step(skipping(V.formal_task(t, vb[q["task"]]["extract"])), t, r["recs"], [a.id for a in t.agents].index(q["step"]))
            q["flags"]["FS_skip"] = (bool(s["FS"]), q["step"], 0)
            q["flags"] = {m: q["flags"][m] for m in ("G", "GS", "CLG", "CL", "F", "FS", "FS_skip")}
        pooled += rows
        d = A.detection(rows)
        res[name] = {"known_correct_steps": n, "false_alarms": fa, "heldout": {m: [d[m]["recall"]["k"], d[m]["recall"]["n"], d[m]["fpr"]["k"], d[m]["fpr"]["n"]] for m in ("G", "CLG", "CL", "F", "FS", "FS_skip")},
                     "FS_skip - F": A.compare(rows, "F", "FS_skip")}
    d = A.detection(pooled)
    res["pooled"] = {"heldout": {m: [d[m]["recall"]["k"], d[m]["recall"]["n"], d[m]["fpr"]["k"], d[m]["fpr"]["n"]] for m in ("G", "GS", "CLG", "CL", "F", "FS", "FS_skip")},
                     **{f"{b} - {a}": A.compare(pooled, a, b) for a, b in (("CLG", "CL"), ("G", "GS"), ("F", "FS"), ("F", "FS_skip"), ("G", "FS_skip"), ("CLG", "FS_skip"))}}
    fam = {}
    for q in pooled:
        if not q["label"]["ok"]:
            f = fam.setdefault(q["family"], {"n": 0, "F": 0, "FS": 0, "FS_skip": 0})
            f["n"] += 1
            for m in ("F", "FS", "FS_skip"):
                f[m] += q["flags"][m][0]
    res["pooled"]["by_family"] = fam
    json.dump(res, open(sys.argv[1], "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
