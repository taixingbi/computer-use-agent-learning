"""Runner: python -m cual.run --split dev --seeds 0:4 --arms B0,O1 --out FILE [--extra FILE] [--samples N --temperature T]. Finished runs in FILE are skipped."""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import agent, tasks
from mafr.llm import LLM, MODEL


def share(llm, other, turn=40, rest=35):
    """Take turns on the model server with another project's runner (module name `other`). Gates every model call, not whole episodes."""
    import tempfile
    from cav import turns
    turns.OTHER, turns.TURN, turns.REST = tuple(other.split(",")), turn * 60, rest * 60
    turns.STATE = os.path.join(tempfile.gettempdir(), "cual_turns.json")
    gate, chat = turns.Turns(*turns.swap(llm.model)), llm.chat

    def gated(*a, **k):
        with gate:
            return chat(*a, **k)
    llm.chat = gated
    return gate


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--split", default="dev"); p.add_argument("--seeds", default="0:4"); p.add_argument("--arms", default="B0"); p.add_argument("--out", required=True)
    p.add_argument("--extra"); p.add_argument("--samples", type=int, default=1); p.add_argument("--temperature", type=float, default=0.0); p.add_argument("--workers", type=int, default=4)
    p.add_argument("--share-with", help="module names of another project's runner; alternate turns with it"); p.add_argument("--families"); p.add_argument("--only-failed", help="run only tasks that arm B0 failed in this file"); p.add_argument("--until", type=float, default=0, help="stop starting runs after this unix time")
    a = p.parse_args()
    lo, hi = map(int, a.seeds.split(":"))
    ts = [t for t in tasks.suite(a.split, range(lo, hi)) if not a.families or t.family in a.families.split(",")]
    prev = {}
    if a.only_failed:
        bad = {r["task"] for r in map(json.loads, open(a.only_failed)) if r["arm"] == "B0" and not r["ok"] and r["model"] == MODEL}
        ts = [t for t in ts if t.id in bad]
        prev = {r["task"]: r for r in map(json.loads, open(a.only_failed)) if r["arm"] == "B0" and r["model"] == MODEL}
    extra = json.load(open(a.extra))[MODEL] if a.extra else {}
    cache = os.path.join(os.path.dirname(os.path.abspath(a.out)), "cache"); os.makedirs(cache, exist_ok=True)
    llm = LLM(os.path.join(cache, MODEL.replace("/", "_") + ".db"))
    gate = share(llm, a.share_with) if a.share_with else None
    have = {(r["task"], r["arm"], r["sample"], r["model"]) for r in map(json.loads, open(a.out))} if os.path.exists(a.out) else set()
    jobs = [(t, arm, k) for arm in a.arms.split(",") for t in ts for k in range(a.samples) if (t.id, arm, k, MODEL) not in have]
    lock, t0, n = threading.Lock(), time.time(), [0, 0]

    def one(j):
        t, arm, k = j
        if a.until and time.time() > a.until:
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
    if gate:
        gate.close()
    print(f"done {n[0]}/{len(jobs)} ok {n[1]} {time.time() - t0:.0f}s calls {llm.new_calls}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
