"""Failure detectors. None of them uses the executable gold.

det    deterministic: handoff schema, write contract, read-back of acknowledged writes, versioned re-read, grounding.
sem    LLM judge on one handoff (instruction, inputs, tool log, handoff).
final  LLM judge on the request, steps and final application effects only.
trace  LLM judge on the whole trace at once; also names the first faulty step.
det/sem give one verdict per node; the first flagged node in causal order is the diagnosis.
"""
from __future__ import annotations

import json
import re

from .engine import final_effects, kind, seen_values
from .world import norm

CHECKS = ("schema", "contract", "readback", "reread", "grounding")


def det_node(task, node, rec, world_now=None):
    """Returns {check: reason}. `world_now` is the live state when the check runs (lost updates are visible in it)."""
    out, h = {}, rec["handoff"]
    if h is None:
        return {"schema": "no handoff submitted"}
    for f, d in node.out.items():
        v = h.get(f)
        want = "num" if d.startswith("number") else "date" if d == "YYYY-MM-DD" else "time" if d == "HH:MM" else "email" if d == "email address" else None
        if v in (None, "", []):
            out["schema"] = f"field {f} is missing or empty"
        elif want and kind(v) != want:
            out["schema"] = f"field {f} has a wrong format: {v}"
    for t in node.must_write:
        if not any(w["tool"] == t for w in rec["writes"]):
            out["contract"] = f"required action {t} was not performed"
    for w in rec["writes"]:
        e = next((e for e in rec["effects"] if (e["coll"], e["id"]) == (w["coll"], w["id"])), None)
        if e is None or e.get("lost"):
            out["readback"] = f"acknowledged write {w['tool']} is not in the application state"
    for rd in rec["reads"]:
        if norm(rd["seen"]) != norm(rd["recheck"]):
            out["reread"] = f"{rd['tool']} returned another result when repeated"
    pool = seen_values(rec["inputs"]) + seen_values([rd["seen"] for rd in rec["reads"]]) + seen_values(node.instruction)
    have = {norm(x) for x in pool}
    nums = sorted({x for x in have if isinstance(x, float)})
    lists = [[norm(r[k]) for r in rd["seen"] if isinstance(r.get(k), (int, float))] for rd in rec["reads"] for k in {k for r in rd["seen"] for k in r}]
    for f in node.out:
        v = h.get(f)
        k = kind(v)
        if k in ("date", "email") and norm(v) not in have:
            out["grounding"] = f"value {f}={v} does not appear in the inputs or tool results"
        elif k == "num" and norm(v) not in have and not _derivable(norm(v), nums, lists, rec):
            out["grounding"] = f"value {f}={v} cannot be derived from the inputs or tool results"
    return out


def _derivable(v, nums, lists, rec):
    ok = lambda x: abs(x - v) < 0.011
    if ok(len(rec["writes"])) or any(ok(sum(l)) or ok(len(l)) for l in lists if l) or any(ok(len(rd["seen"])) for rd in rec["reads"]):
        return True
    if any(ok(a - sum(l)) for a in nums for l in lists if l):
        return True
    return any(ok(a - b) or ok(a + b) or ok(a * b) or (b and ok(a / b)) for a in nums for b in nums)


SEM_SYS = ("You verify one step of a multi-agent workflow. Check that the submitted result and the performed actions follow the instruction exactly, "
           "given the inputs and the tool results. Recompute selections, comparisons and sums yourself. "
           "The submitted result only needs the listed result fields; everything else the instruction asks for is done through the tool calls. "
           'Answer with JSON only: {"analysis": "<at most 60 words>", "ok": true or false}')
FINAL_SYS = ("You verify the final result of an office workflow. Given the user's request, the workflow steps and everything the workflow changed in the applications, "
             'decide whether the result is complete and consistent. Answer with JSON only: {"analysis": "<at most 80 words>", "ok": true or false}')
TRACE_SYS = ("You audit the trace of a multi-agent workflow. Decide whether every step is correct. If not, name the FIRST step that made a mistake (the root cause), "
             'not a later step that only received wrong information. Answer with JSON only: {"analysis": "<at most 80 words>", "ok": true or false, "first_faulty_step": "<step id or null>"}')


def _log(rec):
    a = [f"- {r['tool']}({json.dumps(r['args'])}) -> {json.dumps(r['seen'])}" for r in rec["reads"]]
    a += [f"- {w['tool']}({json.dumps(w['args'])}) -> ok" for w in rec["writes"]]
    return "\n".join(a) or "(no tool calls)"


def _ask(llm, system, user, max_tokens=300):
    r = llm.chat([{"role": "system", "content": system}, {"role": "user", "content": user}], max_tokens=max_tokens)
    t = r["text"]
    m = re.search(r'"ok"\s*:\s*(true|false)', t, re.I)
    s = re.search(r'"first_faulty_step"\s*:\s*"([^"]+)"', t)
    a = re.search(r'"analysis"\s*:\s*"((?:[^"\\]|\\.)*)', t)
    return {"ok": None if not m else m.group(1).lower() == "true", "step": s.group(1) if s else None, "why": (a.group(1) if a else t)[:400],
            "pt": r["pt"], "ct": r["ct"], "s": r["s"], "calls": 1}


def sem_node(llm, node, rec):
    return _ask(llm, SEM_SYS, f"Instruction: {node.instruction}\nInputs: {json.dumps(rec['inputs'])}\nTool calls and results:\n{_log(rec)}\nResult fields: {', '.join(node.out)}\nSubmitted result: {json.dumps(rec['handoff'])}")


def final_judge(llm, task, world):
    eff = "\n".join(f"- {e['coll']}: {json.dumps(e['after'])}" for e in final_effects(task, world)) or "(nothing)"
    steps = "\n".join(f"{i + 1}. {n.instruction}" for i, n in enumerate(task.nodes))
    return _ask(llm, FINAL_SYS, f"Request: {task.request}\nSteps:\n{steps}\nFinal application changes:\n{eff}")


def trace_judge(llm, task, recs):
    parts = [f"[step id: {n.id}] {n.role}\nInstruction: {n.instruction}\nInputs: {json.dumps(recs[n.id]['inputs'])}\nTools:\n{_log(recs[n.id])}\nResult: {json.dumps(recs[n.id]['handoff'])}" for n in task.nodes]
    r = _ask(llm, TRACE_SYS, f"Request: {task.request}\n\n" + "\n\n".join(parts))
    if r["step"] not in {n.id for n in task.nodes}:
        r["step"] = None
    return r


def detect_all(llm, task, recs, world):
    """Verdicts of every detector on one finished run. first = first flagged node in causal order."""
    det = {n.id: det_node(task, n, recs[n.id]) for n in task.nodes}
    sem = {n.id: sem_node(llm, n, recs[n.id]) for n in task.nodes}
    first = lambda flag: next((n.id for n in task.nodes if flag(n.id)), None)
    return {"det": det, "sem": sem, "final": final_judge(llm, task, world), "trace": trace_judge(llm, task, recs),
            "first": {"det": first(lambda i: bool(det[i])), "sem": first(lambda i: sem[i]["ok"] is False),
                      "both": first(lambda i: bool(det[i]) or sem[i]["ok"] is False)}}


def reason(d, method, nid):
    if method in ("det", "both") and d["det"].get(nid):
        return "; ".join(d["det"][nid].values())
    if method in ("sem", "both"):
        return d["sem"][nid]["why"]
    return d["trace"]["why"] if method == "trace" else None
