"""Post hoc sensitivity of the frozen labels to two weaknesses found in the audit of the held-out runs. Never the primary result.

  python -m cav.sensitivity out.json exec.jsonl verify.jsonl

title : an event whose title is not the one quoted in the request counts as a wrong step (the frozen constraints do not check titles)
lucky : a correct step that contradicts the date the agent was given (it met the hidden correction by luck) is left out
"""
from __future__ import annotations

import json
import re
import sys

from . import analyze as A, engine as G, tasks as T


def title_errors(task, recs):
    want = {x.lower() for x in re.findall(r"'([^']+)'", task.request)}
    return [a for a, r in recs.items() for e in r.get("effects", ()) if e["coll"] == "events" and want and e["after"].get("title", "").lower() not in want]


def lucky(task, rec):
    """the option the agent booked is for another date than every date in its message"""
    said = set(re.findall(r"\d{4}-\d\d-\d\d", rec["inputs"]["message"]))
    if "april" in rec["inputs"]["message"].lower():
        said |= {f"{y}-04-{int(d):02d}" for d, y in re.findall(r"April (\d+), (\d{4})", rec["inputs"]["message"])}
    got = {str(e["after"].get("available_on")) for e in rec["effects"]} | {str(o.get("available_on")) for e in rec["effects"] for q in rec["reads"] if isinstance(q["seen"], list) for o in q["seen"] if o.get("id") == e["after"].get("option_id")}
    got.discard("None")
    return bool(said and got and not said & got)


def relabel(rows, ex, title=False, luck=False):
    by, out, cut = {r["id"]: r for r in ex}, [], set()
    for r in rows:
        if r["task"] in cut:
            continue
        x = by[r["task"]]
        task = T.make(x["family"], x["seed"], x["split"])
        if title and r["label"]["ok"] and r["step"] in title_errors(task, x["recs"]):
            told = any(q.lower() in G.context_text(x["recs"][r["step"]]).lower() for q in re.findall(r"'([^']+)'", task.request))
            r = {**r, "label": {"ok": False, "kind": "visible" if told else "lost", "cons": ["title"], "root": r["step"] if told else G.COORD}}
            cut.add(r["task"])                                        # later steps build on a broken run
        if luck and r["label"]["ok"] and lucky(task, x["recs"][r["step"]]):
            continue
        out.append(r)
    return out


def main():
    ex, ver = A.load(sys.argv[2]), A.load(sys.argv[3])
    rows, res = A.steps(ex, A.reformal(ex, ver)), {}
    for name, kw in (("frozen", {}), ("title", {"title": True}), ("lucky", {"luck": True}), ("both", {"title": True, "luck": True})):
        q = relabel(rows, ex, **kw)
        d = A.detection(q)
        res[name] = {"failures": d["semantic_failures"], "correct": d["correct_steps"], "changed": [f"{a['task']}/{a['step']}" for a in rows if a not in q],
                     "methods": {m: {"recall": [v["recall"]["k"], v["recall"]["n"]], "fpr": [v["fpr"]["k"], v["fpr"]["n"]]} for m, v in d.items() if isinstance(v, dict)},
                     "compare": {f"{b} - {a}": A.compare(q, a, b) for a, b in (("CLG", "CL"), ("G", "GS"), ("F", "FS"), ("F", "CL"))}}
        print(name, res[name]["failures"], res[name]["correct"], res[name]["changed"], {m: (v["recall"], v["fpr"]) for m, v in res[name]["methods"].items() if "|" not in m})
        for k, v in res[name]["compare"].items():
            print("   ", k, v)
    json.dump(res, open(sys.argv[1], "w"), indent=1)


if __name__ == "__main__":
    main()
