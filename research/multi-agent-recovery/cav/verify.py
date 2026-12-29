"""Verifiers. None of them sees a label, the solver's truth, a task id or a family name.

Step verifiers judge one specialist step right after it ends, in one model call. They differ ONLY in the context they get:
  L     the agent's role, the coordinator's message, earlier notes, its tool log and note        (local; B1)
  G     L + the user's request                                                                    (global task; B5)
  GS    G + shared state: coordinator's tool results and messages, earlier agents' full records
  GSD   GS + responsibilities, order, and what later agents still have to do
  GSDC  GSD + an itemised constraint list extracted from the request by the same model
Same context, other algorithm:  CL = GSDC context, one verdict per constraint.   CLG = the same procedure with only the request and the
  constraint list (no shared state, no dependencies).   G3 = G, majority of three samples.
Deterministic, on constraints formalised by the model (one call per task):  F = violated now (B4),  FS = no completion left (solver).
Whole run:  FINAL = request + final state (B2),  TRACE = request + all steps, names the first faulty step (B3).
"""
from __future__ import annotations

import json
import re

from mafr import engine as E
from mafr.world import World, norm

from . import tasks as T
from .engine import COORD, filled

STEP = ("L", "G", "GS", "GSD", "GSDC", "CLG", "CL")
OUT_L = 'Answer with JSON only: {"analysis": "<work through the values step by step, at most 70 words>", "ok": true or false}'
OUT_G = 'Answer with JSON only: {"analysis": "<work through the values step by step, at most 70 words>", "ok": true or false, "cause": "<if not ok: id of the step that made the first mistake: this step, coordinator, or an earlier step>"}'
BASE = "You verify one step of a multi-agent workflow right after it finished. {what} Mistakes are common and look plausible: compare every requirement with the actual values, and recompute times, sums and rankings yourself from the tool results. Later steps have not run yet; do not reject the step because their work is missing. "
WHAT_L = "Decide whether the step correctly does what its message asks, given the notes and tool results."
WHAT_G = "Decide whether the step is correct with respect to the user's request: everything in the request that concerns this step must be met, even if the coordinator's message left it out."
WHAT_D = " Also reject the step if its choice makes it impossible for later agents to satisfy the request."


def _log(rec):
    a = [f"- {r['tool']}({json.dumps(r['args'])}) -> {json.dumps(r['seen'])}" for r in rec["reads"]]
    a += [f"- {w['tool']}({json.dumps(w['args'])}) -> ok" for w in rec["writes"]]
    return "\n".join(a) or "(no tool calls)"


def _step(task, a, rec):
    n = "\n".join(f"- {k}: {v}" for k, v in rec["inputs"]["notes"].items()) or "(none)"
    return f"STEP TO VERIFY: {a.id} ({a.role})\nMessage from the coordinator: {rec['inputs']['message']}\nNotes from earlier agents:\n{n}\nTool calls and results:\n{_log(rec)}\nNote handed on: {json.dumps((rec['handoff'] or {}).get('note'))}"


def _records(task, rec):
    out = []
    for e in rec["effects"]:
        v = {"id": e["after"]["option_id"], **task.state["travel"][e["after"]["option_id"]]} if e["coll"] == "bookings" else e["after"]
        out.append(f"{e['coll']}: {json.dumps(v)}")
    return "; ".join(out) or "(nothing)"


def _state(task, recs, k):
    c = recs[COORD]
    s = ["SHARED STATE BEFORE THIS STEP", "Coordinator's tool results:\n" + _log(c), "Coordinator's messages: " + json.dumps(c["handoff"])]
    s += [f"Written by {a.id}: {_records(task, recs[a.id])}" for a in task.agents[:k]]
    return "\n".join(s)


def _deps(task, k):
    return "TEAM, IN ORDER\n" + "\n".join(f"- {a.id} ({'done' if i < k else 'this step' if i == k else 'still to come'}): {a.job}" for i, a in enumerate(task.agents))


def prompt(task, recs, k, mode, clist=None):
    a = task.agents[k]
    parts = [_step(task, a, recs[a.id])]
    if mode == "L":
        return BASE.format(what=WHAT_L) + OUT_L, parts[0]
    what = WHAT_G + (WHAT_D if mode in ("GSD", "GSDC", "CL") else "")
    pre = [f"USER REQUEST: {task.request}"]
    if mode not in ("G", "CLG"):
        pre.append(_state(task, recs, k))
    if mode in ("GSD", "GSDC", "CL"):
        pre.append(_deps(task, k))
    if mode in ("GSDC", "CLG", "CL"):
        pre.append("CONSTRAINTS TAKEN FROM THE REQUEST\n" + ("\n".join(f"{i + 1}. {c['text']} [{', '.join(c['slots'])}]" for i, c in enumerate(clist)) or "(none)"))
    out = OUT_G
    if mode in ("CLG", "CL"):
        out = ('Go through every constraint in the list. Answer with JSON only: {"checks": [{"n": <number>, "evidence": "<actual value against required value, at most 12 words>", "status": "met" or "violated" or "later"}, ...], '
               '"ok": true or false, "cause": "<if not ok: id of the step that made the first mistake>"}. Use "later" when the constraint concerns steps still to come and can still be met.')
    return BASE.format(what=what) + out, "\n\n".join(pre + parts)


def parse(r, ids):
    t = r["text"]
    m = re.findall(r'"ok"\s*:\s*(true|false)', t, re.I)
    ok = None if not m else m[-1].lower() == "true"
    c = re.search(r'"cause"\s*:\s*"([^"]*)"', t)
    a = re.search(r'"analysis"\s*:\s*"((?:[^"\\]|\\.)*)', t)
    why = a.group(1) if a else ""
    if '"checks"' in t:
        v = re.findall(r'"n"\s*:\s*(\d+)[^{}]*?"evidence"\s*:\s*"((?:[^"\\]|\\.)*)"[^{}]*?"status"\s*:\s*"violated"', t)
        ok, why = (False, "; ".join(f"constraint {n}: {e}" for n, e in v)) if v else (True if '"status"' in t else ok, "")
    cause = next((i for i in ids if c and i.lower() in c.group(1).lower()), None)
    return {"ok": ok, "cause": cause, "why": why[:400], **{k: r[k] for k in ("calls_", "pt", "ct", "s") if k in r}, "calls": 1}


def step_llm(llm, task, recs, k, mode, clist=None, temperature=0.0, seed=0):
    s, u = prompt(task, recs, k, mode, clist)
    r = llm.chat([{"role": "system", "content": s}, {"role": "user", "content": u}], temperature=temperature, seed=seed, max_tokens=700 if mode in ("CL", "CLG") else 450)
    v = parse(r, [COORD] + [a.id for a in task.agents[:k + 1]])
    if mode in ("CL", "CLG") and v["ok"] is False and clist:
        v["why"] = re.sub(r"constraint (\d+)", lambda m: clist[int(m[1]) - 1]["text"] if 0 < int(m[1]) <= len(clist) else m[0], v["why"])[:500]
    if v["ok"] is False and v["cause"] is None:
        v["cause"] = task.agents[k].id
    return v


def vote3(llm, task, recs, k):
    vs = [step_llm(llm, task, recs, k, "G", temperature=0.7, seed=s) for s in (1, 2, 3)]
    no = [v for v in vs if v["ok"] is False]
    return {"ok": len(no) < 2, "cause": no[0]["cause"] if no else None, "why": no[0]["why"] if no else "", **{x: round(sum(v[x] for v in vs), 3) for x in ("calls", "pt", "ct", "s")}}


# ---- whole-run judges ---------------------------------------------------------------------------------------------------
def final(llm, task, recs):
    eff = "\n".join(f"- {_records(task, recs[a.id])}" for a in task.agents)
    s = "You verify the final result of an office workflow. Decide whether everything the workflow did fulfils the user's request completely. Recompute comparisons, times and sums yourself. " + OUT_L
    return parse(llm.chat([{"role": "system", "content": s}, {"role": "user", "content": f"USER REQUEST: {task.request}\n\nEVERYTHING THE WORKFLOW DID\n{eff}"}], max_tokens=450), [])


def trace(llm, task, recs):
    s = ("You audit the full trace of a multi-agent workflow. Decide whether the result fulfils the user's request. If not, name the step that made the FIRST mistake, not a later step that only received wrong information. "
         "Recompute comparisons, times and sums yourself. " + OUT_L.replace('"ok": true or false}', '"ok": true or false, "cause": "<step id or null>"}'))
    u = f"USER REQUEST: {task.request}\n\nSTEP coordinator\nTool calls and results:\n{_log(recs[COORD])}\nMessages: {json.dumps(recs[COORD]['handoff'])}\n\n" + "\n\n".join(_step(task, a, recs[a.id]).replace("STEP TO VERIFY:", "STEP") for a in task.agents)
    return parse(llm.chat([{"role": "system", "content": s}, {"role": "user", "content": u}], max_tokens=450), [COORD] + [a.id for a in task.agents])


# ---- constraints formalised by the model ----------------------------------------------------------------------------------
EX_SYS = """You turn a user request into a list of checkable constraints. Each constraint names the results it concerns and, if possible, a formal check.
A check is {"left": [fields], "op": op, "right": value or field, "plus_minutes": number (optional)}.
Fields are written result.field, for example "car.price". Several fields in "left" are added up. "right" is a number, a text, a date YYYY-MM-DD, a time HH:MM, a field of another result, or a list of fields that are added up (for a total); "plus_minutes" is added to a time on the right.
ops: "<=", ">=", "<", ">", "==", "!=", "contains" (left text contains right), "lowest" (left is the lowest among suitable options; no right; use it for words like cheapest), "no_overlap" (left is ["event-result"]; overlaps nothing on the calendar; no right), "is_contact" (left is an email address, right is "Full Name, team"; use it for every recipient or assignee, never guess an address).
Events also have the field duration (minutes).
Answer with JSON only: {"constraints": [{"text": "<short sentence with the exact value>", "results": ["<result>"], "check": {...} or null}]}. List every requirement of the request separately, at most 14. Do not add requirements that are not there, for example about an email subject. If an email must state several values, write one "contains" check per value, with the field of the result that holds the value on the right."""


def fix_total(task, c):
    """"a.price + b.price" on the right means the total; a check concerns every result it mentions."""
    ck = c["check"]
    if ck:
        if isinstance(ck.get("right"), str) and re.fullmatch(r"\s*[a-z_]+\.[a-z_]+(\s*\+\s*[a-z_]+\.[a-z_]+)+\s*", ck["right"]):
            ck["right"] = [x.strip() for x in ck["right"].split("+")]
        refs = [str(x).split(".")[0] for x in [*ck["left"], *(ck["right"] if isinstance(ck.get("right"), list) else [ck.get("right")])]]
        c["slots"] = [s.name for s in task.slots if s.name in refs] or c["slots"]
    return c


def extract(llm, task, recs):
    slots = "\n".join(f"- {s.name} ({'calendar event' if s.coll == 'events' else 'email' if s.coll == 'outbox' else 'to-do' if s.coll == 'todos' else 'chosen option'}): {s.fields}" for s in task.slots)
    c = recs[COORD]
    u = f"USER REQUEST: {task.request}\n\nINFORMATION ALREADY LOOKED UP\n{_log(c)}\n\nRESULTS THE WORKFLOW WILL PRODUCE\n{slots}"
    r = llm.chat([{"role": "system", "content": EX_SYS}, {"role": "user", "content": u}], max_tokens=1600)
    names, out = [s.name for s in task.slots], []
    for m in re.finditer(r'\{\s*"text"', r["text"]):                  # tolerate a truncated list
        try:
            o, _ = json.JSONDecoder().raw_decode(r["text"], m.start())
        except ValueError:
            continue
        ck = o.get("check") if isinstance(o.get("check"), dict) else None
        used = [x for x in names if x in (o.get("results") or [])]
        if ck:
            ck["left"] = ck.get("left") if isinstance(ck.get("left"), list) else [ck.get("left")]
        out.append(fix_total(task, {"text": str(o["text"])[:200], "slots": used, "check": ck}))
    return out, {"calls": 1, "pt": r["pt"], "ct": r["ct"], "s": r["s"]}


def _get(vals, ref):
    s, f = ref.split(".", 1)
    v = vals[s]
    return T.mins(v["end"]) - T.mins(v["start"]) if f == "duration" else v[f]


def _val(x):
    x = x.strip() if isinstance(x, str) else x
    if isinstance(x, str) and re.fullmatch(r"\d\d?:\d\d", x):
        return float(T.mins(x.zfill(5)))
    return norm(x)


def _fn(ck, siblings, slot0):
    op0, left, right, off = ck.get("op"), ck["left"], ck.get("right"), ck.get("plus_minutes") or 0
    isref = lambda x, vals: isinstance(x, str) and re.fullmatch(r"[a-z_]+\.[a-z_]+", x) and x.split(".")[0] in vals
    def f(vals, task):
        op = op0
        if left[0].split(".")[-1] in ("to", "assignee") and op in ("==", "contains") and "@" not in str(right):
            op = "is_contact"                                         # a person's name compared with an address
        if op == "no_overlap":
            v = vals[left[0].split(".")[0]]
            others = [x for n, x in vals.items() if x is not v and "start" in x and "date" in x]
            return not T.clash(v, [*task.state.get("events", {}).values(), *others])
        lv = [_get(vals, x) for x in left]
        if op == "lowest":
            k = left[0].split(".")[1]
            pool = [o for o in T.domain(task, task.slot(slot0)) if all(g({slot0: o}, task) for g in siblings())]
            return not pool or _val(lv[0]) <= min(o[k] for o in pool)
        if isinstance(right, list):
            rv = sum(_val(_get(vals, x)) for x in right) if len(right) > 1 else _get(vals, right[0])
        else:
            rv = _get(vals, right) if isref(right, vals) else right
        if op == "is_contact":
            q = [re.sub(r"\b(team|the|from|in|of)\b", "", t, flags=re.I) for t in re.split(r"[,(]| from | in | of ", str(right).replace(")", "")) if t.strip()]
            c = [p for p in task.state.get("contacts", {}).values() if all(norm(t) in norm(json.dumps(p)) for t in q)]
            return norm(lv[0]) in [norm(p["email"]) for p in c]
        if op == "contains":
            facts = [_get(vals, x) for x in str(right).split() if isref(x, vals)] or [rv]
            text = f"{vals['mail'].get('subject', '')} {vals['mail'].get('body', '')}" if left[0].startswith("mail.") else " ".join(map(str, lv))
            return T.mail_has({"body": text}, facts)
        a = sum(_val(x) for x in lv) if len(lv) > 1 else _val(lv[0])
        b = _val(rv)
        if isinstance(b, float):
            b += off
        return {"<=": lambda: a <= b, ">=": lambda: a >= b, "<": lambda: a < b, ">": lambda: a > b, "==": lambda: a == b, "!=": lambda: a != b}[op]()
    return f


def usable(task, ck):
    """Drops checks that cannot mean what they say: a literal the request never quotes, or an address nobody has."""
    r = str(ck.get("right"))
    if ck.get("op") == "contains" and not re.search(r"[a-z_]+\.[a-z_]+|\d", r):
        return f"'{r.lower()}'" in task.request.lower()
    if "@" in r:
        return r.lower() in {p["email"].lower() for p in task.state.get("contacts", {}).values()}
    return True


def formal_task(task, clist):
    """A copy of the task whose constraints are the model's formal checks. Checks that cannot be evaluated or that no option can meet are dropped."""
    cons = []
    for i, c in enumerate(clist):
        if not c["check"] or not c["slots"] or not c["check"]["left"] or not usable(task, c["check"]):
            continue
        s0 = c["slots"][0]
        sib = lambda s0=s0, i=i: [x.fn for x in cons if x.slots == (s0,) and x.id != f"x{i}" and x.type != "lowest"]
        cons.append(T.Con(f"x{i}", c["text"], tuple(c["slots"]), _fn(c["check"], sib, s0), type=str(c["check"].get("op"))))
    ft = T.Task(task.id, task.family, task.split, task.request, task.state, task.agents, task.slots, [])
    keep = []
    for c in cons:
        dom = T.domain(task, task.slot(c.slots[0]))
        if len(c.slots) == 1 and dom is not None and c.type != "lowest":
            good = 0
            for v in dom:
                try:
                    good += bool(c.fn({c.slots[0]: v}, task))
                except Exception:
                    pass
            if not good:
                continue
        keep.append(c)
    cons[:] = keep
    for c in keep:                                                   # greedy: never keep a set that is unsatisfiable from the start
        ft.cons.append(c)
        if not T.reachable(ft, {}):
            ft.cons.pop()
    return ft




def formal_step(ft, task, recs, k):
    """{'F': reason or None, 'FS': reason or None}"""
    a = task.agents[k]
    effs = [e for x in task.agents[:k + 1] for e in recs[x.id]["effects"]]
    b, _, vals = filled(task, effs)
    own = [s.name for s in task.slots if s.owner == a.id]
    miss = [s for s in own if len(b[s]) != 1]
    base = f"expected exactly one result for {miss[0]}, found {len(b[miss[0]])}" if miss else None
    bad = []
    for c in ft.cons:
        if any(s in own for s in c.slots) and all(s in vals for s in c.slots):
            try:
                if not c.fn(vals, task):
                    bad.append(c.text)
            except Exception:
                pass
    f = base or ("violated: " + " | ".join(bad) if bad else None)
    fs = f
    if not f and not T.reachable(ft, vals):
        rel = [c.text for c in ft.cons if T.reachable(ft, vals, (c.id,))]
        fs = "with this choice no later choice can satisfy: " + " | ".join(rel or [c.text for c in ft.cons][:3])
    return {"F": f, "FS": fs, "structural": base}
