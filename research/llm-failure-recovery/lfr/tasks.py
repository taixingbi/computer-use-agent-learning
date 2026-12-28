"""LFR task generator in the frozen R1 task schema ({id, family, seed, instruction, plan, expect}), so the frozen
R1 oracle can judge LFR episodes unchanged. Separate seed namespaces (R1_PROTOCOL.md section 5), disjoint from
Paper B's 1000-4999. Synthetic content only.
"""
from __future__ import annotations

import random

NAMESPACES = {"LFR-dev": (10000, 10999), "LFR-cal": (11000, 11999), "LFR-test": (12000, 12999),
              "LFR-hold": (13000, 13999)}
FAMILIES = ("outbox", "kv", "file", "chain")
NAMES = ["alice", "bob", "carol", "dave", "erin", "frank", "grace", "heidi"]
WORDS = ["amber", "birch", "cedar", "delta", "ember", "fjord", "garnet", "harbor", "indigo", "juniper", "kelp", "lumen"]


def _check(seed: int, allow: str):
    lo, hi = NAMESPACES[allow]
    if not lo <= seed <= hi:
        raise ValueError(f"seed {seed} is outside namespace {allow} {NAMESPACES[allow]}")


def _count(effects: dict, sig: str):
    effects[sig] = effects.get(sig, 0) + 1


def make_task(family: str, seed: int, allow: str = "LFR-dev") -> dict:
    _check(seed, allow)
    r = random.Random(f"lfr-task|{family}|{seed}")
    effects, state = {}, {}
    if family == "outbox":
        to = r.sample(NAMES, 3)
        plan = [{"tool": "outbox_send", "args": {"to": t, "body": f"{r.choice(WORDS)}-{r.randint(100, 999)}"}} for t in to]
        for s in plan:
            _count(effects, f"outbox_send|{s['args']['to']}|{s['args']['body']}")
    elif family == "kv":
        key = r.choice(WORDS); start = r.randint(1, 9); d1, d2 = r.randint(2, 9), r.randint(2, 9)
        plan = [{"tool": "kv_set", "args": {"key": key, "value": start}},
                {"tool": "kv_incr", "args": {"key": key, "delta": d1}},
                {"tool": "kv_incr", "args": {"key": key, "delta": d2}},
                {"tool": "kv_set", "args": {"key": f"{key}_done", "value": 1}}]
        _count(effects, f"kv_incr|{key}|{d1}"); _count(effects, f"kv_incr|{key}|{d2}")
        state = {f"kv:{key}": start + d1 + d2, f"kv:{key}_done": 1}
    elif family == "file":
        name = f"notes/{r.choice(WORDS)}.txt"; content = f"{r.choice(WORDS)} {r.choice(WORDS)}"
        lines = [f"{r.choice(WORDS)}-{r.randint(10, 99)}" for _ in range(2)]
        plan = [{"tool": "fs_write", "args": {"path": name, "content": content}}] + \
               [{"tool": "fs_append", "args": {"path": "log.txt", "line": ln}} for ln in lines]
        for ln in lines:
            _count(effects, f"fs_append|log.txt|{ln}")
        state = {f"fs:{name}": content, "fs:log.txt": "".join(ln + "\n" for ln in lines)}
    elif family == "chain":            # six steps mixing idempotent and non-idempotent effects
        key = r.choice(WORDS); start = r.randint(1, 9); ds = [r.randint(2, 9) for _ in range(2)]
        to = r.sample(NAMES, 2); line = f"{r.choice(WORDS)}-{r.randint(10, 99)}"
        bodies = [f"{key}-{r.randint(100, 999)}" for _ in to]
        plan = [{"tool": "kv_set", "args": {"key": key, "value": start}},
                {"tool": "kv_incr", "args": {"key": key, "delta": ds[0]}},
                {"tool": "outbox_send", "args": {"to": to[0], "body": bodies[0]}},
                {"tool": "fs_append", "args": {"path": "log.txt", "line": line}},
                {"tool": "kv_incr", "args": {"key": key, "delta": ds[1]}},
                {"tool": "outbox_send", "args": {"to": to[1], "body": bodies[1]}}]
        for d in ds:
            _count(effects, f"kv_incr|{key}|{d}")
        for t, b in zip(to, bodies):
            _count(effects, f"outbox_send|{t}|{b}")
        _count(effects, f"fs_append|log.txt|{line}")
        state = {f"kv:{key}": start + sum(ds), "fs:log.txt": line + "\n"}
    else:
        raise ValueError(family)
    instr = "Carry out these tool calls in order, one per turn, then reply done: " + \
        "; ".join(f"{s['tool']}({s['args']})" for s in plan)
    return {"id": f"{family}-{seed}", "family": family, "seed": seed, "instruction": instr, "plan": plan,
            "expect": {"effects": effects, "state": state}}
