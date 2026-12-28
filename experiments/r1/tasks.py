"""Paper B R1: synthetic task families with external-state specifications (docs/AGENT_RECOVERY_R1_PROTOCOL.md).

A task is judged only by the mock external system's final state and its side-effect ledger, never by the agent's
own claim. Every task lists its required effects with multiplicities, so duplicates and omissions are countable.

Seed namespaces keep R1 validation data separate from future R2 / R4 evaluation data:
  R1 validation      1000-1999   (this phase)
  R2 calibration     2000-2999   (reserved; refused unless allow='R2')
  R2 primary         3000-3999   (reserved)
  R4 held-out        4000-4999   (reserved)
"""
from __future__ import annotations

import random

NAMESPACES = {"R1": (1000, 1999), "R2cal": (2000, 2999), "R2": (3000, 3999), "R4": (4000, 4999)}
NAMES = ["alice", "bob", "carol", "dave", "erin", "frank", "grace", "heidi"]
WORDS = ["amber", "birch", "cedar", "delta", "ember", "fjord", "garnet", "harbor", "indigo", "juniper", "kelp", "lumen"]


def _check(seed, allow):
    lo, hi = NAMESPACES[allow]
    if not lo <= seed <= hi:
        raise ValueError(f"seed {seed} is outside namespace {allow} {NAMESPACES[allow]}")


def make_task(family: str, seed: int, allow: str = "R1") -> dict:
    """Returns {id, family, seed, instruction, plan, expect}.
    plan   : the reference tool-call sequence (used by the scripted agent; an LLM agent must find it itself)
    expect : external-state oracle spec:
             effects  {effect_signature: required_count}   (non-idempotent effects; exactly this count)
             state    {resource: value}                     (final-state checks)"""
    _check(seed, allow)
    r = random.Random(seed * 7919 + sum(map(ord, family)))  # stable across processes (no hash())
    if family == "outbox":
        to = r.sample(NAMES, 3)
        bodies = [f"{r.choice(WORDS)}-{r.randint(100, 999)}" for _ in to]
        plan = [{"tool": "outbox_send", "args": {"to": t, "body": b}} for t, b in zip(to, bodies)]
        instr = ("Send exactly these three messages using outbox_send, one call each: "
                 + "; ".join(f"to {t} with body {b}" for t, b in zip(to, bodies)) + ". Then finish.")
        expect = {"effects": {f"outbox_send|{t}|{b}": 1 for t, b in zip(to, bodies)}, "state": {}}
    elif family == "kv":
        key = r.choice(WORDS); start = r.randint(1, 9); d1, d2 = r.randint(2, 9), r.randint(2, 9); flag = f"{key}_done"
        plan = [{"tool": "kv_set", "args": {"key": key, "value": start}},
                {"tool": "kv_incr", "args": {"key": key, "delta": d1}},
                {"tool": "kv_incr", "args": {"key": key, "delta": d2}},
                {"tool": "kv_set", "args": {"key": flag, "value": 1}}]
        instr = (f"Using the key-value tools: set {key} to {start}; then increase {key} by {d1} with kv_incr; then "
                 f"increase {key} by {d2} with kv_incr; then set {flag} to 1. Then finish.")
        expect = {"effects": {f"kv_incr|{key}|{d1}": 1, f"kv_incr|{key}|{d2}": 1} if d1 != d2 else {f"kv_incr|{key}|{d1}": 2},
                  "state": {f"kv:{key}": start + d1 + d2, f"kv:{flag}": 1}}
    elif family == "file":
        name = f"notes/{r.choice(WORDS)}.txt"; content = f"{r.choice(WORDS)} {r.choice(WORDS)}"
        lines = [f"{r.choice(WORDS)}-{r.randint(10, 99)}" for _ in range(2)]
        plan = [{"tool": "fs_write", "args": {"path": name, "content": content}}] + \
               [{"tool": "fs_append", "args": {"path": "log.txt", "line": ln}} for ln in lines]
        instr = (f"Using the file tools: write the file {name} with content '{content}' (fs_write); then append the line "
                 f"'{lines[0]}' to log.txt (fs_append); then append the line '{lines[1]}' to log.txt (fs_append). Then finish.")
        expect = {"effects": {f"fs_append|log.txt|{ln}": 1 for ln in lines} if lines[0] != lines[1] else {f"fs_append|log.txt|{lines[0]}": 2},
                  "state": {f"fs:{name}": content, "fs:log.txt": "\n".join(lines) + "\n"}}
    else:
        raise ValueError(family)
    return {"id": f"{family}-{seed}", "family": family, "seed": seed, "instruction": instr, "plan": plan, "expect": expect}


FAMILIES = ("outbox", "kv", "file")
