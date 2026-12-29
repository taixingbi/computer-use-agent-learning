"""Builds the experience used by arms B4 and B5 from DEVELOPMENT runs only: python -m cual.learn DEV_RUNS OUT_JSON"""
from __future__ import annotations

import json
import os
import sys

from mafr.llm import LLM, MODEL

from .attribute import task_of

LESSON = ("An assistant tried the task below with its tools and failed. Write ONE general lesson, at most 30 words, that would help with other, different tasks. "
          "No names, ids or values from this task.\n\nRequest: {req}\n\nWhat it did:\n{trace}\n\nChecks that failed afterwards:\n{bad}")
MERGE = "Merge these lessons into at most 8 different ones, most useful first, one per line starting with '- ', each at most 30 words. Keep them general.\n\n{l}"


def compact(r, n=260, say=220):
    out = []
    for t in r["trace"]:
        if t["say"]:
            out.append("Reasoning: " + " ".join(t["say"].split())[:say])
        out += [f"Call: {c['name']} {json.dumps(c['args'], ensure_ascii=False)[:n]}\nResult: {json.dumps(c['res'], ensure_ascii=False)[:n]}" for c in t["calls"] if c["name"] != "finish"]
    return "\n".join(out)


def failed(r):
    text = {c.id: c.text for c in task_of(r).cons}
    return "\n".join(f"- {text[c]}" for c, ok in r["grades"].items() if not ok)


def build(runs, llm):
    b0 = [r for r in runs if r["arm"] == "B0" and r["model"] == llm.model]
    good, demos, fams = sorted((r for r in b0 if r["ok"]), key=lambda r: len(compact(r))), [], set()
    for r in sorted(good, key=lambda r: (-task_of(r).tags["apps"], len(compact(r)))):      # one per family, most applications first
        if r["family"] not in fams and len(demos) < 2 and len(compact(r)) < 6000:
            fams.add(r["family"])
            demos.append(f"### Request: {task_of(r).request}\n{compact(r, say=450)}\nAll parts done, finished.")
    ls = [llm.chat([{"role": "user", "content": LESSON.format(req=task_of(r).request, trace=compact(r)[:7000], bad=failed(r))}], max_tokens=120)["text"].strip() for r in b0 if not r["ok"]]
    merged = llm.chat([{"role": "user", "content": MERGE.format(l="\n".join(f"- {x}" for x in ls))}], max_tokens=500)["text"].strip()
    return {"demos": "\n\n".join(demos), "demo_families": sorted(fams), "lessons": merged, "raw_lessons": ls}


if __name__ == "__main__":
    out = json.load(open(sys.argv[2])) if os.path.exists(sys.argv[2]) else {}
    cache = os.path.join(os.path.dirname(os.path.abspath(sys.argv[2])), "cache")
    out[MODEL] = build([json.loads(x) for x in open(sys.argv[1])], LLM(os.path.join(cache, MODEL.replace("/", "_") + ".db")))
    json.dump(out, open(sys.argv[2], "w"), indent=1, ensure_ascii=False)
    print(out[MODEL]["demo_families"], len(out[MODEL]["demos"]), out[MODEL]["lessons"], sep="\n")
