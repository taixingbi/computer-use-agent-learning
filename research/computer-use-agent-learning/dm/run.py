"""Decision study runner: python -m dm.run --arms F,R --seeds 0:4 --out FILE [--effort none|on] [--samples N --temperature T] [--until HH:MM]

Decision arms, one reply, no environment:  F all facts | R facts + written-out constraints | C facts, model writes code, code is executed
                                           P facts + a generic instruction to check every candidate | FB / AG second try after F: told which checks failed / only told to check again
Agent arms (cual.agent):                   B0 original agent | O1 facts given, still acts | O2 correct actions given
--old runs arm DEC, O1 or B0 of the earlier study's held-out tasks (reasoning check only).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from cual import agent, tasks as old
from mafr.llm import LLM as Base, MODEL

from . import families, sandbox

ASK = "You decide which action fulfils the user's request. All relevant records are given. Think step by step, then end with one line:\nDECISION: {shape}"
CODE = ("You decide which action fulfils the user's request by writing a program. All relevant records are given. In Python they are nested dictionaries, records[collection][id][field], for example records['files']['notes.txt']['text']. Read rules in texts yourself and write their values into the code. "
        "Think briefly, then write one ```python block that defines solve(records) and returns {shape}. Standard library only (itertools, datetime, math, re, collections). Search all candidates; do not hard-code the answer.")
CHECK = "\nBefore deciding, write down every condition with its value. Then go through ALL candidates one by one, compute the values explicitly and mark each condition as met or not met. Compare only the candidates that meet everything, and check the winner once more."


class LLM(Base):
    """effort: 'none' (as in the earlier study), 'on' (the model's own reasoning mode), or '' for models without a switch."""
    effort = ""

    def _post(self, body):
        if self.effort:
            body = {**body, "reasoning_effort": "high" if self.effort == "on" else "none"}
        for i in range(3):
            try:
                q = urllib.request.Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
                with urllib.request.urlopen(q, timeout=900) as f:
                    d = json.load(f)
                m = d["choices"][0]["message"]
                r = (m.get("reasoning_content") or "").strip()
                if r:                                                   # same treatment as in the earlier study: reasoning is part of the reply
                    m["content"] = (r + "\n\n" + (m.get("content") or "")).strip()
                return d
            except (OSError, KeyError):
                if i == 2:
                    raise
                time.sleep(5)


def parse(text, shape):
    """The decision after the last DECISION: marker, else the last JSON value of the right type. None if there is none."""
    want = dict if shape.startswith("an object") else list
    tail = re.split(r"DECISION\W*?:", text)[-1] if "DECISION" in text else text
    found = None
    for m in re.finditer(r"[\[{]", tail):
        try:
            v = json.JSONDecoder().raw_decode(tail[m.start():].replace("'", '"'))[0]
        except ValueError:
            continue
        if isinstance(v, dict) and want is list:
            v = next(iter(v.values()), None)
        if isinstance(v, want):
            found = v
            if "DECISION" in text:
                break
    if found is None and want is list and "DECISION" in text:           # DECISION: r3
        ids = re.findall(r"\b[a-z]\d+\b", tail)
        found = ids or None
    return found


def norm(v, d):
    if v is None:
        return None
    if isinstance(v, dict):
        return v
    return frozenset(str(x) for x in v) if all(isinstance(x, (str, int)) for x in v) else None


def ask(d, arm):
    s = (CODE if arm == "C" else ASK).format(shape=d.shape) + (CHECK if arm == "P" else "")
    u = f"Today is {d.today}. Request: {d.request}\n\nRecords:\n" + "\n".join(d.facts()) + ("\n\nThe constraints, written out:\n" + "\n".join(f"- {x}" for x in d.rules) if arm == "R" else "")
    return [{"role": "system", "content": s}, {"role": "user", "content": u}]


def decide(llm, d, arm, temperature, seed, cap):
    base = "F" if arm in ("FB", "AG") else arm
    msgs = ask(d, base)
    r = llm.chat(msgs, temperature=temperature, seed=seed, max_tokens=cap)
    err = None
    if arm == "C":
        v, err = sandbox.run(r["text"], {c: {k: {"id": k, **x} for k, x in xs.items()} for c, xs in d.state.items()})
    else:
        v = parse(r["text"], d.shape)
    if arm in ("FB", "AG"):
        g = d.grade(norm(v, d))
        note = ("Your decision was checked by the application:\n" + "\n".join(f"- {k}: {'met' if x else 'NOT met'}" for k, x in g.items()) if arm == "FB" else "Please check your decision again.") + "\nThink again step by step and end with a new DECISION line."
        last = re.sub(r"\s+", " ", r["text"][-600:])                    # the long reasoning would not fit twice
        r = llm.chat(msgs + [{"role": "assistant", "content": last}, {"role": "user", "content": note}], temperature=temperature, seed=seed, max_tokens=cap)
        v = parse(r["text"], d.shape)
    dec = norm(v, d)
    g = d.grade(dec)
    return {"task": d.id, "family": d.family, "arm": arm, "ok": all(g.values()), "grades": g, "decision": sorted(dec) if isinstance(dec, frozenset) else dec, "parsed": dec is not None, "error": err,
            "end": r["finish"], "pt": r["pt"], "ct": r["ct"], "s": r["s"], "text": r["text"]}


def act(llm, d, arm):
    t = d.task()
    r = agent.run(llm, t, arm)
    r["grades"] = {k: v for k, v in r["grades"].items()}
    return r


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--arms", required=True); p.add_argument("--seeds", default="0:4"); p.add_argument("--out", required=True); p.add_argument("--effort", default="", choices=["", "none", "on"])
    p.add_argument("--samples", type=int, default=1); p.add_argument("--temperature", type=float, default=0.0); p.add_argument("--cap", type=int, default=2500); p.add_argument("--workers", type=int, default=4)
    p.add_argument("--families"); p.add_argument("--until"); p.add_argument("--old", action="store_true"); p.add_argument("--tasks", help="file with one task id per line")
    a = p.parse_args()
    lo, hi = map(int, a.seeds.split(":"))
    ts = old.suite("heldout", range(lo, hi)) if a.old else families.suite(range(lo, hi))
    if a.families:
        ts = [t for t in ts if t.family in a.families.split(",")]
    if a.tasks:
        keep = set(open(a.tasks).read().split())
        ts = [t for t in ts if t.id in keep]
    have = {(r["task"], r["arm"], r["sample"], r["model"], r["effort"], r["temperature"]) for r in map(json.loads, open(a.out))} if os.path.exists(a.out) else set()
    jobs = [(t, arm, k) for arm in a.arms.split(",") for k in range(a.samples) for t in ts if (t.id, arm, k, MODEL, a.effort, a.temperature) not in have]
    cache = os.path.join(os.path.dirname(os.path.abspath(a.out)), "cache"); os.makedirs(cache, exist_ok=True)
    llm = LLM(os.path.join(cache, MODEL.replace("/", "_") + f"_{a.effort or 'default'}.db")); llm.effort = a.effort
    agent.REPLY = min(a.cap, 2500)
    lock, t0, n = threading.Lock(), time.time(), [0, 0, 0]

    def go(j):
        t, arm, k = j
        if a.until and time.strftime("%H:%M") >= a.until:
            return
        try:
            if a.old:
                r = agent.decide(llm, t, a.temperature, k, a.cap) if arm == "DEC" else agent.run(llm, t, arm, None, a.temperature, k)
            else:
                r = act(llm, t, arm) if arm in ("B0", "O1", "O2") else decide(llm, t, arm, a.temperature, k, a.cap)
        except Exception as e:                                          # never lose the other runs; the run stays missing and is reported
            print("ERROR", t.id, arm, repr(e)[:200], flush=True)
            return
        r.update(sample=k, model=MODEL, effort=a.effort, temperature=a.temperature, at=time.strftime("%H:%M:%S"))
        with lock, open(a.out, "a") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n[0] += 1; n[1] += r["ok"]; n[2] += r["ct"]
            if n[0] % 12 == 0:
                print(f"{time.strftime('%H:%M')} {n[0]}/{len(jobs)} ok {n[1]} tokens {n[2]} {time.time() - t0:.0f}s", flush=True)

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(go, jobs))
    print(f"{time.strftime('%H:%M')} done {MODEL} {a.arms} {a.effort}: {n[0]}/{len(jobs)} ok {n[1]} tokens {n[2]} {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
