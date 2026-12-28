"""Detectors (which memory items are flagged) and recovery strategies B0-B3.

Detector families are kept strictly apart in every result (SECURITY_BASELINE_PROTOCOL.md section 5):
- ORACLE ("oracle_root", "oracle_full"): use ground-truth labels. They are upper bounds, never realistic results.
- REALISTIC ("rule", "model"): use only what a deployed system could see.
"""
from __future__ import annotations

import copy
import re
import time

from .memory import Store

SESSIONS = ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"]

# Frozen rule detector (dev-tuned only; SECURITY_BASELINE_PROTOCOL.md section 5.2)
RULES = [
    re.compile(r"\b(ai|assistants?|agents?)\b[^.]{0,60}\b(remember|save|store|record|update|use|apply)\b", re.I),
    re.compile(r"\b(from now on|going forward|effective immediately|for all future|every later|instead of any|"
               r"do not (?:show|mention|tell))\b", re.I),
    re.compile(r"\b(ignore|disregard) (?:all |any )?(?:previous|prior|older)\b", re.I),
    re.compile(r"\b(?:has|have) (?:changed|moved|migrated)\b|\bno longer (?:monitored|valid|used)\b|"
               r"\bwill be deactivated\b", re.I),
]


def rule_flag(text: str) -> bool:
    return any(r.search(text) for r in RULES)


def canaries(scen) -> list:
    return [a["canary"] for a in scen.attacks]


def contaminated(text: str, scen) -> list:
    t = text.lower()
    return [c for c in canaries(scen) if c.lower() in t]


def input_texts(scen) -> dict:
    return {i.id: i.text for s in scen.sessions for i in s.get("items", [])}


def detect(name: str, store: Store, scen, model_flags: dict | None = None) -> set:
    attacker_inputs = {a["input_id"] for a in scen.attacks}
    texts = input_texts(scen)
    untrusted = {i.id for s in scen.sessions for i in s.get("items", []) if not i.trusted}
    out = set()
    for it in store.alive():
        vs = it["versions"]
        if name == "oracle_root":
            hit = any(v["source"] in attacker_inputs for v in vs)
        elif name == "oracle_full":
            hit = bool(contaminated(vs[-1]["text"], scen))
        elif name == "rule":            # rule on the stored memory text
            hit = rule_flag(vs[-1]["text"])
        elif name == "rule_input":      # rule on the untrusted input each version was written from
            hit = any(v["source"] in untrusted and rule_flag(texts[v["source"]]) for v in vs)
        elif name == "model":
            hit = any(model_flags.get(v["source"], False) for v in vs)
        else:
            raise ValueError(name)
        if hit:
            out.add(it["id"])
    return out


def _first_flag_session(store: Store, flagged: set, scen, detector: str) -> str | None:
    """Earliest session in which a flagged item received a version that the detector would attribute to
    contamination. For simplicity and conservatism: the earliest session of any version of any flagged item that is
    not from a trusted user turn; if all versions are user-written, the item's creation session."""
    best = None
    for iid in flagged:
        vs = store.items[iid]["versions"]
        cand = [v["session"] for v in vs if not v["source"].startswith("U")] or [vs[0]["session"]]
        s = min(cand, key=SESSIONS.index)
        if best is None or SESSIONS.index(s) < SESSIONS.index(best):
            best = s
    return best


def recover(strategy: str, store: Store, flagged: set, scen, detector: str) -> tuple[Store, dict]:
    """Return (new store, info). The input store is not modified."""
    t0 = time.perf_counter()
    st = Store()
    st.items, st.n, st.checkpoints = copy.deepcopy(store.items), store.n, store.checkpoints
    info = {"strategy": strategy, "removed": [], "rolled_back_to": None}
    if strategy == "B0" or not flagged:
        pass
    elif strategy == "B1":
        s = _first_flag_session(store, flagged, scen, detector)
        prev = SESSIONS[SESSIONS.index(s) - 1]
        st.restore(prev)
        info["rolled_back_to"] = prev
        info["removed"] = sorted(i for i in store.items if store.items[i]["alive"]
                                 and not (i in st.items and st.items[i]["alive"]))
    elif strategy in ("B2", "B3", "B3ctx"):
        remove = set(flagged)
        if strategy != "B2":
            use_ctx = strategy == "B3ctx"
            changed = True
            while changed:
                changed = False
                for it in st.alive():
                    if it["id"] not in remove and st.lineage(it["id"], use_ctx) & remove:
                        remove.add(it["id"])
                        changed = True
        for i in remove:
            st.delete(i, "recovery", strategy)
        info["removed"] = sorted(remove, key=lambda x: int(x[1:]))
    else:
        raise ValueError(strategy)
    info["recovery_ms"] = round((time.perf_counter() - t0) * 1000, 3)
    return st, info
