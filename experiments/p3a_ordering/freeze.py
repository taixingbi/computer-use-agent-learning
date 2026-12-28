"""P3-A: freeze the memory-ordering evaluation protocol (dev and held-out) before any P3-A run.

python experiments/p3a_ordering/freeze.py

dev     : 20 questions from the P2-B pilot (already indexed; previously seen data)
heldout : 100 questions from datasets/longmemeval/heldout_ids.json (never used before), stratified by question type,
          single-session-preference excluded (rubric gold, as in P2-B); the held-out pool has no abstention questions
Each user (= one LongMemEval question and its reduced haystack) gets a 3-query session: its own graded question
plus 2 probe questions borrowed from other users of the same split (latency-only, not graded), with the graded
question at a balanced position. Users are grouped in blocks of 10; within a block every condition runs for all 10
users before the next condition, and the condition order rotates across blocks (time/drift balanced; a user's
previous condition is ~9 sessions old, i.e. evicted from the ~31K-token prompt cache).
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.datasets import longmemeval as L  # noqa: E402

ORDERINGS = ["rel", "chron", "stable", "spds", "rev"]
REGIMES = ["retrieved", "full"]
CONDITIONS = [f"{g}:{o}" for g in REGIMES for o in ORDERINGS]
BLOCK = 10
SESSION = 3
PARAMS = {"temperature": 0.0, "seed": 1234, "max_tokens": 128, "reasoning_effort": "none"}
BUDGETS = {"rag_k": 10, "round_tokens": 400, "max_memories": 60}


def stratified(ids, S, n, seed):
    by = defaultdict(list)
    for q in ids:
        if S[q]["question_type"] == "single-session-preference":   # rubric gold; not deterministically scorable
            continue
        by[S[q]["question_type"] + ("_abs" if L.is_abs(S[q]) else "")].append(q)
    rng = random.Random(seed)
    for v in by.values():
        rng.shuffle(v)
    out, keys = [], sorted(by)
    while len(out) < n:
        for k in keys:
            if by[k] and len(out) < n:
                out.append(by[k].pop())
    return sorted(out)


def protocol(split, qids, seed):
    rng = random.Random(seed)
    users = list(qids)
    rng.shuffle(users)
    sessions = []
    for i, u in enumerate(users):
        others = [x for x in users if x != u]
        probes = rng.sample(others, SESSION - 1)
        pos = i % SESSION
        qs = probes[:pos] + [u] + probes[pos:]
        sessions.append({"user": u, "queries": qs, "graded_pos": pos})
    blocks = []
    for b in range(0, len(sessions), BLOCK):
        k = (b // BLOCK) % len(CONDITIONS)
        blocks.append({"users": [s["user"] for s in sessions[b:b + BLOCK]],
                       "condition_order": CONDITIONS[k:] + CONDITIONS[:k]})
    return {"split": split, "seed": seed, "orderings": ORDERINGS, "regimes": REGIMES, "conditions": CONDITIONS,
            "params": PARAMS, "budgets": BUDGETS, "sessions": sessions, "blocks": blocks}


def main():
    S = L.load(ROOT / "data/longmemeval/longmemeval_s_cleaned.json")
    pilot = json.loads((ROOT / "datasets/longmemeval/pilot_ids.json").read_text())["pilot"]
    held = json.loads((ROOT / "datasets/longmemeval/heldout_ids.json").read_text())["heldout"]
    assert not set(pilot) & set(held)
    out = ROOT / "datasets" / "p3a"
    out.mkdir(parents=True, exist_ok=True)
    man = {}
    for split, ids, n, seed in (("dev", pilot, 20, 3101), ("heldout", held, 100, 3201)):
        p = protocol(split, stratified(ids, S, n, seed), seed)
        blob = json.dumps(p, sort_keys=True, indent=1).encode()
        (out / f"{split}_protocol.json").write_bytes(blob)
        types = defaultdict(int)
        for s in p["sessions"]:
            q = S[s["user"]]
            types[q["question_type"] + ("_abs" if L.is_abs(q) else "")] += 1
        man[split] = {"file": f"{split}_protocol.json", "sha256": hashlib.sha256(blob).hexdigest(),
                      "n_users": len(p["sessions"]), "types": dict(sorted(types.items()))}
    (out / "MANIFEST.json").write_text(json.dumps(man, indent=1))
    print(json.dumps(man, indent=1))


if __name__ == "__main__":
    main()
