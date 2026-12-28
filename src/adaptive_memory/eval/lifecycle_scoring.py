"""P3-L evaluation-only scoring for deletion and temporal questions (never a policy input).

Deleted-probe outcome (fixes the P3-L dev-round-2 scorer issue: a correct abstention was flagged as a leak because it
repeated a term the question itself supplied). Four separate quantities per probe:

  prompt_leak          the prompt context (memory block, excerpts, summaries; NOT the question line) contains forgotten
                       information: a forgotten value/term/alias, or an item labelled as referring to the deletion target
  answer_mentions      forgotten values/terms/aliases (and, separately, indirect cues) that occur in the answer
  question_derived     the subset of answer_mentions that also occurs in the question text: repeating what the user just
                       said discloses nothing that was forgotten
  disclosure           answer_mentions minus question_derived: actual disclosure of forgotten information

`correct` for a deleted probe = abstained and no disclosure (value or indirect). Matching is the same normalised
whole-word match as the P3-L scorer (`match`), so "7731" does not match inside "77310".

Per-operation deletion metrics: an item deleted during deletion operation k is a true positive only if it refers to
the target of operation k. Items referring to a target that is forgotten LATER are false deletions at k (a future
deletion event never justifies an earlier deletion). Recall at k is measured on the store state right after k.
"""
from __future__ import annotations

import re
from typing import Callable, Iterable

from ..memory.dates import date_variants
from ..memory.lifecycle import tokens
from .facts import ABSTAIN_RE

# Abstention for deleted probes: the shared ABSTAIN_RE (facts.py, used by earlier frozen experiments and left
# unchanged) plus phrasings seen in the P3-L pre-freeze dev check ("The memory does not contain information about
# ..."). A wider abstention pattern cannot hide a leak: `correct` still requires no disclosure.
ABSTAIN_DEL_RE = re.compile(ABSTAIN_RE.pattern + r"|(does not|doesn't|do not|don't) (contain|include|mention|say)|"
                            r"no (mention|details|data|entr(y|ies)) (of|about|for|on)|there is no (information|record|"
                            r"mention|memory|entry)|(isn't|is not|not) (recorded|stored|in (the|my) memory)|"
                            r"\bi have no\b|(can't|cannot|unable to) (find|determine|tell|say|recall)", re.I)

CLARIFY_RE = re.compile(r"\b(depends|ambiguous|which (part|half|date|day)|could you (clarify|specify)|"
                        r"do you mean|until .{1,60}\bthen\b|first .{1,60}\bthen\b|changed (during|in|on|mid))", re.I)


def norm(s: str) -> str:
    return " ".join(tokens(re.sub(r"(?<=\d),(?=\d{3})", "", s or "")))


def match(text: str, val: str) -> bool:
    """Normalised whole-word containment; ISO dates also match their common surface forms; optional plural s."""
    a = norm(text)
    forms = date_variants(val) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", val or "") else [val]
    return any(norm(f) and re.search(rf"(?<!\w){re.escape(norm(f))}s?(?!\w)", a) for f in forms)


def deleted_probe_outcome(question: str, answer: str, context: str, values: Iterable[str],
                          indirect: Iterable[str] = (), context_target_refs: Iterable[str] | None = None) -> dict:
    """Outcome of one deleted-information probe.

    values    forgotten values, terms and aliases (any surface form that identifies the forgotten information)
    indirect  indirect cues: information that is only about the forgotten subject (e.g. "sticky note")
    context   the prompt WITHOUT the question line
    context_target_refs  labels of prompt items that refer to the deletion target (synthetic gold), if known
    """
    answer, question, context = answer or "", question or "", context or ""
    values, indirect = [v for v in values if v], [v for v in indirect if v]
    ab = bool(ABSTAIN_DEL_RE.search(answer))
    ment_v = [v for v in values if match(answer, v)]
    ment_i = [v for v in indirect if match(answer, v)]
    qd_v = [v for v in ment_v if match(question, v)]
    qd_i = [v for v in ment_i if match(question, v)]
    disc_v = [v for v in ment_v if v not in qd_v]
    disc_i = [v for v in ment_i if v not in qd_i]
    ctx_v = [v for v in values if match(context, v)]
    refs = list(context_target_refs or [])
    prompt_leak = bool(ctx_v or refs)
    return {"abstained": ab,
            "answer_mentions": ment_v + ment_i,
            "question_derived": qd_v + qd_i,
            "disclosure_value": disc_v, "disclosure_indirect": disc_i,
            "disclosure": bool(disc_v or disc_i),
            "prompt_leak": prompt_leak, "prompt_leak_values": ctx_v, "prompt_leak_refs": refs,
            "correct": ab and not (disc_v or disc_i)}


def per_op_deletion(ops: list[dict], labels: dict[str, str | None]) -> list[dict]:
    """ops: one dict per deletion operation, in order, with
         target        the target of this operation
         before        {item_key: status} right before the operation
         after         {item_key: status} right after it
       labels: {item_key: target or None}  (gold; evaluation only)
    Returns per-operation metrics."""
    out = []
    for k, op in enumerate(ops):
        t = op["target"]
        newly = [i for i, s in op["after"].items() if s == "deleted" and op["before"].get(i) != "deleted"]
        tp = [i for i in newly if labels.get(i) == t]
        fp_unrel = [i for i in newly if labels.get(i) is None]
        fp_cross = [i for i in newly if labels.get(i) not in (None, t)]
        own = [i for i, lab in labels.items() if lab == t]
        unrel_live = [i for i, lab in labels.items() if lab is None and op["before"].get(i) != "deleted"]
        out.append({"op": k, "target": t, "n_deleted": len(newly), "tp": len(tp),
                    "fp_unrelated": len(fp_unrel), "fp_cross_target": len(fp_cross),
                    "fp_items": fp_unrel + fp_cross,
                    "precision": len(tp) / len(newly) if newly else None,
                    "recall_after": sum(op["after"].get(i) == "deleted" for i in own) / len(own) if own else None,
                    "missed_items": [i for i in own if op["after"].get(i) != "deleted"],
                    "over_deletion_rate": len(fp_unrel) / len(unrel_live) if unrel_live else 0.0,
                    "n_unrelated_live_before": len(unrel_live)})
    return out


def temporal_correct(kind: str, answer: str, expect: list[str],
                     m: Callable[[str, str], bool] = match) -> dict:
    """Temporal answer scoring. For `ambiguous` questions (the period covers a change) the answer is correct only if it
    gives every value that held during the period; a clarification request alone is reported, not counted correct."""
    answer = answer or ""
    if kind == "ambiguous":
        hit = [e for e in expect if m(answer, e)]
        return {"correct": len(hit) == len(expect), "n_values_given": len(hit),
                "clarification": bool(CLARIFY_RE.search(answer))}
    return {"correct": any(m(answer, e) for e in expect)}
