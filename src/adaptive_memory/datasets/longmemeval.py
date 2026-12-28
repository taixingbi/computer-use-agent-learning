"""LongMemEval (cleaned, 2025/09 release, MIT) loading, pilot split, reduced haystacks, deterministic scoring.

Pilot split (seed 2026): all 30 abstention questions + 70 answerable questions stratified over the five
deterministically-scorable types (single-session-preference is EXCLUDED: its gold answer is a rubric
that needs a judge). The remaining 400 questions are the held-out set; note it contains 0 abstention
questions because the pilot takes all 30 (as instructed).

Reduced haystack (pilot only; NOT the benchmark setting): the question's evidence sessions plus
N_DISTRACT sessions sampled (seeded) from the same question's LongMemEval_S haystack, kept in
chronological order. Full-S haystacks are used only for the raw-RAG reference condition.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

TYPES_SCORED = ["temporal-reasoning", "multi-session", "knowledge-update", "single-session-user",
                "single-session-assistant"]
N_DISTRACT = 2
NUMWORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
            "twenty": 20, "thirty": 30}
STOP = set("a an the of to in on at for and or is was were be been i my me you your it its that this with from by as "
           "did do does have has had not no but about which what when where who how".split())


def load(path) -> dict:
    return {q["question_id"]: q for q in json.loads(Path(path).read_text())}


def is_abs(q):
    return q["question_id"].endswith("_abs")


def make_pilot(S: dict, n_answerable=70, seed=2026) -> dict:
    rng = random.Random(seed)
    abs_ids = sorted(k for k, q in S.items() if is_abs(q))
    pool = {t: sorted(k for k, q in S.items() if q["question_type"] == t and not is_abs(q)) for t in TYPES_SCORED}
    tot = sum(len(v) for v in pool.values())
    quota = {t: round(n_answerable * len(v) / tot) for t, v in pool.items()}
    while sum(quota.values()) != n_answerable:  # fix rounding
        t = max(pool, key=lambda t: len(pool[t]) / tot * n_answerable - quota[t]) if sum(quota.values()) < n_answerable \
            else min(pool, key=lambda t: len(pool[t]) / tot * n_answerable - quota[t])
        quota[t] += 1 if sum(quota.values()) < n_answerable else -1
    ans = [k for t in TYPES_SCORED for k in rng.sample(pool[t], quota[t])]
    pilot = sorted(abs_ids + ans)
    held = sorted(set(S) - set(pilot))
    return {"seed": seed, "pilot_ids": pilot, "heldout_ids": held, "quota": quota,
            "pilot_by_type": Counter(f"{S[k]['question_type']}{'_abs' if is_abs(S[k]) else ''}" for k in pilot),
            "heldout_by_type": Counter(f"{S[k]['question_type']}{'_abs' if is_abs(S[k]) else ''}" for k in held),
            "excluded_from_pilot_types": ["single-session-preference (rubric answer; needs judge)"],
            "heldout_abstention_count": sum(is_abs(S[k]) for k in held)}


def reduced_haystack(q: dict, seed=2026) -> list[int]:
    """Indices into q['haystack_sessions']: evidence sessions + N_DISTRACT seeded distractors, chronological."""
    ev = {i for i, sid in enumerate(q["haystack_session_ids"]) if sid in set(q["answer_session_ids"])}
    rest = [i for i in range(len(q["haystack_session_ids"])) if i not in ev]
    rng = random.Random(f"{seed}-{q['question_id']}")
    return sorted(ev | set(rng.sample(rest, min(N_DISTRACT, len(rest)))))


def rounds(q: dict, sess_idx: list[int]) -> list[dict]:
    """Retrieval units: a user turn + the following assistant turn (LongMemEval 'round')."""
    out = []
    for si in sess_idx:
        s, sid, d = q["haystack_sessions"][si], q["haystack_session_ids"][si], q["haystack_dates"][si]
        i = 0
        while i < len(s):
            u = s[i]
            a = s[i + 1] if i + 1 < len(s) and s[i + 1]["role"] == "assistant" else None
            text = f"user: {u['content']}" + (f"\nassistant: {a['content']}" if a else "")
            out.append({"session_id": sid, "session_idx": si, "date": d, "round": len(out),
                        "has_answer": bool(u.get("has_answer") or (a and a.get("has_answer"))), "text": text,
                        "user_text": u["content"] if u["role"] == "user" else ""})
            i += 2 if a else 1
    return out


def file_sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------ deterministic answer scoring
def _norm(s: str) -> str:
    s = s.lower().replace("’", "'")
    s = re.sub(r"[^\w\s$%.:/-]", " ", s)
    s = re.sub(r"\b(a|an|the)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _numbers(s: str) -> list[float]:
    s2 = s.lower().replace(",", "")
    out = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s2)]
    out += [float(v) for w, v in NUMWORDS.items() if re.search(rf"\b{w}\b", s2)]
    return out


def _norm_numwords(s: str) -> str:
    s = _norm(re.sub(r"(?<=\d),(?=\d{3})", "", s)).replace("$", " ")
    for w, v in NUMWORDS.items():
        s = re.sub(rf"\b{w}\b", str(int(v)) if float(v).is_integer() else str(v), s)
    s = re.sub(r"(\d)\.0\b", r"\1", s)
    return re.sub(r"\s+", " ", s).strip(" .")


def primary_gold(gold: str) -> str:
    """First answer of a gold string: drop parentheticals and 'X is also acceptable' alternatives."""
    g = re.sub(r"\([^)]*\)", " ", str(gold))
    g = re.split(r"(?<=[a-z0-9%$])\.\s+(?=[A-Z0-9])", g.strip())[0]
    return g.strip(" .")


def score_normalized(pred: str, q: dict, abstain_re) -> bool:
    """P2-D 'normalized' match (declared before any P2-D run): the primary gold answer, with number words
    mapped to digits, punctuation/articles/$/thousands separators removed, is contained in the equally
    normalised prediction. Abstention questions: same as strict."""
    abst = bool(abstain_re.search(pred))
    if is_abs(q):
        return abst
    if abst:
        return False
    g, p = _norm_numwords(primary_gold(q["answer"])), _norm_numwords(pred)
    return bool(g) and re.search(rf"(?<![\w.]){re.escape(g)}(?![\w])", p) is not None


def score_lme(pred: str, q: dict, abstain_re) -> dict:
    """strict: normalised gold contained in prediction. lenient: numeric match (temporal off-by-one
    tolerated, as in the official temporal judge prompt) or >=50% gold content-token recall.
    Abstention: abstain regex. Answerable predictions that abstain are wrong under both."""
    abst = bool(abstain_re.search(pred))
    if is_abs(q):
        return {"abstained": abst, "strict": abst, "lenient": abst}
    gold = str(q["answer"])
    if abst:
        return {"abstained": True, "strict": False, "lenient": False}
    g, p = _norm(gold), _norm(pred)
    strict = bool(g) and g in p
    gn, pn = _numbers(gold.split(".")[0]), _numbers(pred)
    if gn:
        tol = 1 if q["question_type"] == "temporal-reasoning" else 0
        lenient = strict or any(abs(x - gn[0]) <= tol for x in pn)
    else:
        toks = [t for t in g.split() if t not in STOP]
        lenient = strict or (bool(toks) and sum(t in p for t in toks) / len(toks) >= 0.5)
    return {"abstained": False, "strict": strict, "lenient": lenient}
