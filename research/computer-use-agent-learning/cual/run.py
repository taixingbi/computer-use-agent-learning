"""Runner: python -m cual.run --split dev --seeds 0:4 --arms B0,O1 --out FILE [--extra FILE] [--samples N --temperature T]. Finished runs in FILE are skipped."""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import agent, tasks
from .client import LLM, MODEL, THINK


def share(llm, other, turn=40, rest=35):
    """Take turns on the model server with another project's runner (module name `other`). Gates every model call, not whole episodes."""
    import tempfile
    from cav import turns
    turns.OTHER, turns.TURN, turns.REST, turns.CLEAR = tuple(other.split(",")), turn * 60, rest * 60, 20
    turns.STATE = os.path.join(tempfile.gettempdir(), "cual_turns.json")
    gate, chat = turns.Turns(*turns.swap(llm.model)), llm.chat

    def gated(*a, **k):
        with gate:
            return chat(*a, **k)
    llm.chat = gated
    return gate


def parser():
    p = argparse.ArgumentParser()
    p.add_argument("--split", default="dev"); p.add_argument("--seeds", default="0:4"); p.add_argument("--arms", default="B0"); p.add_argument("--out")
    p.add_argument("--extra"); p.add_argument("--samples", type=int, default=1); p.add_argument("--temperature", type=float, default=0.0); p.add_argument("--workers", type=int, default=4)
    p.add_argument("--families"); p.add_argument("--only-failed", help="run only tasks that arm B0 failed in this file"); p.add_argument("--until", help="HH:MM after which no run starts")
    p.add_argument("--learn", help="build the experience file for this model from these development runs, then stop")
    p.add_argument("--plan", help="JSON list of argument strings, run one after another in this process"); p.add_argument("--share-with", help="module names of another project's runner; alternate turns with it")
    return p


def late(until, t0):
    """True once local time passes HH:MM (the next one after the start t0)."""
    if not until:
        return False
    x = time.localtime(t0)
    end = time.mktime((x.tm_year, x.tm_mon, x.tm_mday, *map(int, until.split(":")), 0, 0, 0, -1))
    return time.time() > (end if end > t0 else end + 86400)


def job(a, llm):
    if a.learn:
        from . import learn
        d = json.load(open(a.extra)) if os.path.exists(a.extra) else {}
        d[MODEL] = learn.build([json.loads(x) for x in open(a.learn)], llm)
        json.dump(d, open(a.extra, "w"), indent=1, ensure_ascii=False)
        return print("experience built from", len(d[MODEL]["raw_lessons"]), "failures; demonstrations:", d[MODEL]["demo_families"], flush=True)
    lo, hi = map(int, a.seeds.split(":"))
    ts, prev = [t for t in tasks.suite(a.split, range(lo, hi)) if not a.families or t.family in a.families.split(",")], {}
    if a.only_failed:
        prev = {r["task"]: r for r in map(json.loads, open(a.only_failed)) if r["arm"] == "B0" and r["model"] == MODEL and not r["ok"]}
        ts = [t for t in ts if t.id in prev]
    extra = json.load(open(a.extra))[MODEL] if a.extra else {}
    have = {(r["task"], r["arm"], r["sample"], r["model"]) for r in map(json.loads, open(a.out))} if os.path.exists(a.out) else set()
    jobs = [(t, arm, k) for arm in a.arms.split(",") for t in ts for k in range(a.samples) if (t.id, arm, k, MODEL) not in have]
    lock, t0, n = threading.Lock(), time.time(), [0, 0]

    def one(j):
        t, arm, k = j
        if late(a.until, START):
            return
        r = agent.run(llm, t, arm, extra, a.temperature, k, agent.retry_note(prev[t.id]) if arm == "RETRY" else None)
        r.update(sample=k, model=MODEL)
        with lock, open(a.out, "a") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n[0] += 1; n[1] += r["ok"]
            if n[0] % 20 == 0:
                print(f"{time.strftime('%H:%M')} {n[0]}/{len(jobs)} ok {n[1]} {time.time() - t0:.0f}s", flush=True)

    with ThreadPoolExecutor(a.workers) as ex:
        for f in [ex.submit(one, j) for j in jobs]:
            f.result()
    print(f"{time.strftime('%H:%M')} done {a.arms} {a.split} {a.seeds}: {n[0]}/{len(jobs)} ok {n[1]} {time.time() - t0:.0f}s calls {llm.new_calls}", flush=True)


START = time.time()


def main():
    a = parser().parse_args()
    assert THINK == (a.arms == "THINK"), "arm THINK needs CUAL_THINK=1, and only that arm"
    todo = [parser().parse_args(x.split()) for x in json.load(open(a.plan))] if a.plan else [a]
    cache = os.path.join(os.path.dirname(os.path.abspath(todo[-1].out)), "cache"); os.makedirs(cache, exist_ok=True)
    llm = LLM(os.path.join(cache, MODEL.replace("/", "_") + ("_think" if THINK else "") + ".db"))
    gate = share(llm, a.share_with) if a.share_with else None
    try:
        for x in todo:
            job(x, llm)
    finally:
        if gate:
            gate.close()


if __name__ == "__main__":
    main()
