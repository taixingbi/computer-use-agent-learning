"""Deterministic gold-atomic-fact scoring (case-insensitive substring matching on normalised text).

Definitions (fixed BEFORE any P2-A run; changing them is an evaluation-criteria change):
  * A gold fact is RECALLED iff at least one ACTIVE memory satisfies every key group of that fact
    (each group = OR of alternatives). Only gold facts with status=current and not forgotten count.
  * PRECISION = active memories that contain the primary value (value_keys) of at least one current,
    non-forgotten gold fact / all active memories. Active memories that only match a superseded or
    forgotten value are STALE / LEAKED errors; memories matching nothing are UNSUPPORTED.
  * Per-type PRESERVATION: for each current gold fact, is its typed value present verbatim in some
    active memory? numbers (exact digit string), dates (any accepted surface form of the ISO date),
    entities (exact name string). Independent of the other keys of the fact.
  * STALE: superseded value present in an active memory that does not also contain the current value.
  * FORGOTTEN LEAK: a forgotten value present in any active memory (and, separately, in any answer).
Limitations: substring matching can over-credit (a memory "User does not live in Lyon" contains "Lyon")
and under-credit paraphrases ("twelve" vs "12"); both are reported, not hidden.
"""
from __future__ import annotations

import re

from ..memory.dates import date_variants

ABSTAIN_RE = re.compile(r"(don't|do not|doesn't|does not) (know|have)|no (information|record|memor)|not (sure|available|"
                        r"mentioned|provided|specified)|unknown|cannot (find|determine)|isn't (mentioned|available)",
                        re.I)


ABSTAIN_RE_P1 = re.compile(r"(don't|do not|doesn't|does not) (know|have)|no (information|record|memor)|not (sure|available|"
                           r"mentioned|provided)|unknown|cannot (find|determine)", re.I)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().replace("’", "'")).strip()


def has(text: str, alts) -> bool:
    t = norm(text)
    return any(norm(a) in t for a in alts)


def satisfies(text: str, groups) -> bool:
    return all(has(text, g) for g in groups)


def gold_facts(dialogue: dict) -> list[dict]:
    return [f for s in dialogue["sessions"] for t in s["turns"] for f in t["facts"]]


def score_store(active_texts: list[str], facts: list[dict]) -> dict:
    current = [f for f in facts if f["status"] == "current" and not f["forgotten"]]
    superseded = [f for f in facts if f["status"] == "superseded"]
    forgotten = [f for f in facts if f["forgotten"]]
    recalled = {f["fid"]: any(satisfies(m, f["keys"]) for m in active_texts) for f in current}
    sup, stale, leak, unsup = 0, 0, 0, 0
    per_mem = []
    for m in active_texts:
        cur = any(has(m, f["value_keys"]) for f in current)
        st = any(has(m, f["value_keys"]) for f in superseded) and not cur
        lk = any(has(m, f["value_keys"]) for f in forgotten)
        sup += cur
        stale += st
        leak += lk
        unsup += not (cur or st or lk)
        per_mem.append({"text": m, "supported": cur, "stale": st, "leak": lk})
    pres = {"number": [], "date": [], "entity": []}
    for f in current:
        for n in f["numbers"]:
            pres["number"].append(any(re.search(rf"(?<!\d){re.escape(n)}(?!\d)", m.replace(",", "")) for m in active_texts))
        for d in f["dates"]:
            pres["date"].append(any(has(m, date_variants(d)) for m in active_texts))
        for e in f["entities"]:
            pres["entity"].append(any(has(m, [e]) for m in active_texts))
    by_cat = {}
    for f in current:
        by_cat.setdefault(f["category"], []).append(recalled[f["fid"]])
    return {"n_active": len(active_texts), "n_gold_current": len(current), "recalled": recalled,
            "recall": sum(recalled.values()) / len(current) if current else None,
            "precision": sup / len(active_texts) if active_texts else None,
            "supported": sup, "stale": stale, "forgotten_leak_memories": leak, "unsupported": unsup,
            "superseded_value_still_active": sum(any(has(m, f["value_keys"]) for m in active_texts)
                                                 for f in superseded),
            "preservation": {k: (sum(v), len(v)) for k, v in pres.items()},
            "recall_by_category": {k: (sum(v), len(v)) for k, v in by_cat.items()}, "per_memory": per_mem}


def score_answer_p1(ans: str, qa: dict) -> tuple[bool, str]:
    """EXACT copy of the P1 rule (scripts/p1_smoke.py::score_answer), kept for comparability."""
    a = ans.lower()
    if any(f.lower() in a for f in qa.get("forbid", [])):
        return False, "forbidden content in answer"
    if qa.get("abstain"):
        return (bool(ABSTAIN_RE_P1.search(ans)), "abstained" if ABSTAIN_RE_P1.search(ans) else "did not abstain")
    for grp in qa.get("expect_any", []):
        if not any(x.lower() in a for x in grp):
            return False, f"missing any of {grp}"
    for x in qa.get("expect_all", []):
        if x.lower() not in a:
            return False, f"missing '{x}'"
    return True, "ok"


def score_answer(ans: str, qa: dict) -> tuple[bool, str]:
    """P2 strict rule = P1 rule + one addition (declared before any P2 run):
    an abstaining answer to an ANSWERABLE question is always wrong. Without it, "I don't know"
    would match the negation key "n't" (e.g. 'Do I drink soda?')."""
    ok, why = score_answer_p1(ans, qa)
    if ok and not qa.get("abstain") and ABSTAIN_RE.search(ans):
        return False, "abstained on answerable question"
    return ok, why
