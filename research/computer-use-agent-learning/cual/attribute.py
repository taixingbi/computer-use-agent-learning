"""Failure labels without a model. `label` reads one failed run; `cause` compares the oracle arms of the same task.

label (first match wins; upstream problems first):
  no_progress       ended without finishing (step limit, full context, no usable tool call)                    -> planning
  missing_info      a decision or recipient is wrong and a needed record was never opened                      -> planning (information not gathered)
  feedback          a rejected order or booking was not followed by any successful one
  state_tracking    a condition on current state is wrong (superseded, already done, open/closed, counts)
  constraint        a selection, time or budget condition is wrong although every needed record was read
  premature         a required write is missing and was never tried successfully
  parameter         the right action with a wrong value (amount, time, recipient, text)
  extra_action      something was done that nobody asked for                                                    -> tool selection
cause:
  execution         fails even when the correct actions are given (O2)
  information       solved once all facts are given (O1): finding or keeping the facts was the problem
  acting            fails with facts while acting (O1) but is right when it only has to decide (DEC)
  decision          fails with facts in both forms: the decision itself is wrong
"""
from __future__ import annotations

from . import tasks

LABELS = ["no_progress", "missing_info", "feedback", "state_tracking", "constraint", "premature", "parameter", "extra_action"]
CAUSES = ["execution", "information", "acting", "decision"]
_cache = {}


def task_of(r):
    if r["task"] not in _cache:
        f, s = r["task"].split(":")
        _cache[r["task"]] = tasks.make(f, int(s))
    return _cache[r["task"]]


def kinds(r):
    k = {c.id: c.kind for c in task_of(r).cons}
    return {k[c] for c, ok in r["grades"].items() if not ok}


def label(r):
    bad, t = kinds(r), task_of(r)
    fails = {c for c, ok in r["grades"].items() if not ok}
    if r["end"] != "finish":
        return "no_progress"
    decision = bad & {"select", "temporal", "budget", "state"}
    people = t.family in ("d_workload", "h_handover")                   # the only families where the decision itself depends on contacts
    given = r["arm"] in ("O1", "O2", "DEC")                              # every record was in the prompt
    unseen = [u for u in r["unseen"] if not given and (people or not u.startswith("contacts/"))]
    if unseen and (decision or "done" in bad):
        return "missing_info"
    if t.gone and any("rejected" in m for _, m in r["errors"]) and "done" in bad:
        return "feedback"
    if "done" in bad and not (decision and r["writes"]):
        return "premature"
    if "state" in bad:
        return "state_tracking"
    if decision:
        return "constraint"
    if "done" in bad:
        return "premature"
    if "to" in fails and r["unseen"] and not given:
        return "missing_info"                                           # recipient address guessed, never looked up
    return "parameter" if "param" in bad else "extra_action"


def cause(o1, o2, dec):
    return "execution" if not o2 else "information" if o1 else "acting" if dec else "decision"
