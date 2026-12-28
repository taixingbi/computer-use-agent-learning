"""P2-G interleaved multi-session workload traces (synthetic, deterministic).

A trace is a sequence of requests from several concurrent assistant sessions sharing one server:
  prompt(session) = SYSTEM (shared by all sessions of the trace) + MEMORY items (per session) + TURNS (per
                    session, appended) + QUERY (new every request)
Events per step: pick a session (stay with p_stay, else another), then with p_edit a memory item is replaced
(prefix breaks at that item), otherwise the previous query + a synthetic answer are appended as a turn. If the
prompt exceeds p_max the oldest turns are dropped (sliding window: prefix breaks after MEMORY). With p_oneoff the
step is instead a one-off request (a unique long document + question, no session).
Segments are (seed, n_tokens) of synthetic filler text; the runner renders them. All content is synthetic.

python experiments/p2g_cache/traces.py --set dev|heldout   -> datasets/p2g/<set>_traces.json (+ manifest sha)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DEV = [
    dict(id="d1", seed=1101, S=2, Ls=1024, mem=(12, 200), turn=(300, 600), p_max=10000, p_stay=.6, p_edit=.10, p_oneoff=.05, Lo=4096, steps=50),
    dict(id="d2", seed=1102, S=3, Ls=1024, mem=(10, 256), turn=(200, 700), p_max=12000, p_stay=.5, p_edit=.10, p_oneoff=.10, Lo=6000, steps=50),
    dict(id="d3", seed=1103, S=4, Ls=768, mem=(16, 160), turn=(300, 800), p_max=12000, p_stay=.5, p_edit=.15, p_oneoff=.08, Lo=8000, steps=50),
]
# Held-out: different seeds AND different parameters (session count, lengths, switching, edit and one-off rates).
HELDOUT = [
    dict(id="h1", seed=9201, S=3, Ls=512, mem=(8, 300), turn=(250, 900), p_max=14000, p_stay=.4, p_edit=.15, p_oneoff=.10, Lo=5000, steps=55),
    dict(id="h2", seed=9202, S=5, Ls=2048, mem=(12, 220), turn=(150, 500), p_max=9000, p_stay=.35, p_edit=.10, p_oneoff=.05, Lo=3000, steps=55),
    dict(id="h3", seed=9203, S=6, Ls=1536, mem=(20, 128), turn=(400, 800), p_max=14000, p_stay=.3, p_edit=.20, p_oneoff=.12, Lo=7000, steps=55),
    dict(id="h4", seed=9204, S=2, Ls=0, mem=(24, 180), turn=(300, 1200), p_max=16000, p_stay=.7, p_edit=.05, p_oneoff=.15, Lo=10000, steps=50),
]
QUERY = (32, 128)


def generate(p: dict) -> list[dict]:
    rng = random.Random(p["seed"])
    nxt = [p["seed"] * 100_000]

    def seg(n):
        nxt[0] += 1
        return [nxt[0], int(n)]

    system = [seg(p["Ls"])] if p["Ls"] else []
    sess = {}
    cur, steps, last_q = None, [], {}
    for i in range(p["steps"]):
        if rng.random() < p["p_oneoff"]:
            steps.append({"trace": p["id"], "step": i, "kind": "oneoff", "session": None, "event": "oneoff",
                          "segs": [seg(p["Lo"]), seg(rng.randint(*QUERY))]})
            continue
        if cur is None or rng.random() >= p["p_stay"]:
            others = [s for s in range(p["S"]) if s != cur]
            cur = rng.choice(others)
        st = sess.get(cur)
        if st is None:
            st = sess[cur] = {"mem": [seg(p["mem"][1] + rng.randint(-32, 32)) for _ in range(p["mem"][0])], "turns": []}
            event = "first"
        elif rng.random() < p["p_edit"]:
            j = rng.randrange(len(st["mem"]))
            st["mem"][j] = seg(p["mem"][1] + rng.randint(-32, 32))
            event = f"edit@{j}"
            if last_q.get(cur):
                st["turns"].append(last_q[cur])
        else:
            event = "append"
            if last_q.get(cur):
                st["turns"].append(last_q[cur])
        q = seg(rng.randint(*QUERY))

        def size():
            return sum(n for _, n in system) + sum(n for _, n in st["mem"]) + sum(t[0][1] + t[1][1] for t in st["turns"]) + q[1]
        dropped = 0
        while st["turns"] and size() > p["p_max"]:
            st["turns"].pop(0); dropped += 1
        if dropped:
            event += f"+trunc{dropped}"
        segs = system + st["mem"] + [s for t in st["turns"] for s in t] + [q]
        steps.append({"trace": p["id"], "step": i, "kind": "session", "session": cur, "event": event, "segs": segs})
        last_q[cur] = (q, seg(rng.randint(*p["turn"])))   # this query + a synthetic answer become the next turn
    return steps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True, choices=["dev", "heldout"])
    a = ap.parse_args()
    params = DEV if a.set == "dev" else HELDOUT
    out = {"set": a.set, "params": params, "traces": {p["id"]: generate(p) for p in params}}
    d = ROOT / "datasets" / "p2g"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{a.set}_traces.json"
    blob = json.dumps(out, sort_keys=True).encode()
    path.write_bytes(blob)
    sha = hashlib.sha256(blob).hexdigest()
    (d / f"{a.set}_MANIFEST.json").write_text(json.dumps({"file": path.name, "sha256": sha,
                                                          "n_requests": sum(len(v) for v in out["traces"].values())}, indent=1))
    for k, v in out["traces"].items():
        ev = {}
        for s in v:
            e = s["event"].split("@")[0].split("+")[0]
            ev[e] = ev.get(e, 0) + 1
        print(k, len(v), ev, "max_seg_tokens", max(sum(n for _, n in s["segs"]) for s in v))
    print(path, sha)


if __name__ == "__main__":
    main()
