"""Delegated execution (coordinator -> specialists), single-agent equivalent, and solver-based step labels."""
from __future__ import annotations

import copy
import json

from mafr import engine as E
from mafr.world import IRREVERSIBLE, World

from . import tasks as T

COORD = "coordinator"
NOTE = {"note": "one or two sentences for the other agents: what you did, with the exact values"}
SYS_C = ("You are the coordinator of a team of agents. You receive the user's request, find out what you need with your tools, and delegate the work. "
         "Never invent data. When you are ready, call submit exactly once with one message per agent.")
SYS_A = ("You are the {role} in a team of agents. Your job: {job} Do only your own step, one tool call at a time. "
         "Never invent data. When the step is finished, call submit exactly once.")
SYS_1 = "You are an assistant that completes the user's request alone with the tools. Never invent data. When everything is done, call submit once."


def coord_prompt(task):
    team = "\n".join(f"- {a.id}: {a.role}. {a.job}" for a in task.agents)
    return (f"User request: {task.request}\n\nYour team, in working order. They cannot see the user request; each one sees only your message to it and the notes of the agents before it.\n{team}\n\n"
            "Write each agent a short, self-contained message.")


def agent_prompt(message, notes, feedback=None, request=None):
    u = (f"The user's original request to the whole team: {request}\n\n" if request else "") + f"Message from the coordinator: {message}\nNotes from earlier agents:\n" + ("\n".join(f"- {k}: {v}" for k, v in notes.items()) or "(none)") + f"\nSubmit fields: {json.dumps(NOTE)}"
    return u + (f"\n\nA verifier rejected your previous attempt, and it was undone. Reason: {feedback}\nDo the step again and fix this." if feedback else "")


class _Hint:
    """Models call the agents as if they were tools. The shared loop answers only "unknown tool"; this tells them what to do instead."""
    def __init__(self, llm):
        self.llm = llm

    def chat(self, msgs, *a, **k):
        def fix(m):
            if m["role"] == "tool" and m["content"].startswith('{"error": "unknown tool'):
                return {**m, "content": json.dumps({"error": json.loads(m["content"])["error"] + ". Agents are not tools. To delegate, call submit once with one message per agent."})}
            return m
        return self.llm.chat([fix(m) for m in msgs], *a, **k)


def run_coordinator(llm, task):
    w = World(task.state)
    out = {a.id: f"message to the {a.role}" for a in task.agents}
    r = E.agent_loop(_Hint(llm), w, COORD, SYS_C, coord_prompt(task), task.coord_tools, out, E.Injector(None))
    r["inputs"] = {}
    return r


def run_agent(llm, task, a, world, messages, notes, feedback=None, temperature=0.0, seed=0, request=None):
    msg = (messages or {}).get(a.id) or "(no message)"
    r = E.agent_loop(llm, world, a.id, SYS_A.format(role=a.role, job=a.job), agent_prompt(msg, notes, feedback, request), a.tools, NOTE, E.Injector(None), temperature, seed)
    r["inputs"] = {"message": msg, "notes": dict(notes)}
    return r


def run_multi(llm, task, broadcast=False):
    """broadcast = no verifier, but every specialist also reads the user's original request."""
    world, recs = World(task.state), {COORD: run_coordinator(llm, task)}
    notes = {}
    for a in task.agents:
        recs[a.id] = run_agent(llm, task, a, world, recs[COORD]["handoff"], notes, request=task.request if broadcast else None)
        notes[a.id] = (recs[a.id]["handoff"] or {}).get("note", "(no note)")
    return recs


def run_single(llm, task):
    world = World(task.state)
    tools = tuple(dict.fromkeys([*task.coord_tools, *(t for a in task.agents for t in a.tools)]))
    kinds = [s.kind for s in task.slots if s.coll == "bookings"]
    u = f"User request: {task.request}" + (f"\nOption kinds you can search: {', '.join(kinds)}." if kinds else "")
    return E.agent_loop(llm, world, "single", SYS_1, u, tools, {"summary": "one sentence"}, E.Injector(None), max_turns=25)


# ---- labels -----------------------------------------------------------------------------------------------------------
def filled(task, effects, single=False):
    b, stray = T.bind(task, effects, single)
    return b, stray, {k: v[-1] for k, v in b.items() if v}


def score(task, effects, single=False):
    b, stray, vals = filled(task, effects, single)
    bad = [c.id for c in task.cons if T.holds(task, c, vals) is False]
    structural = [k for k, v in b.items() if len(v) != 1] + (["stray"] if stray else [])
    return {"ok": not bad and not structural, "violated": bad, "structural": structural}


def context_text(rec):
    """What the agent was TOLD. Its own tool results are left out: they show values, not which of them are required."""
    i = rec["inputs"]
    return f"{i.get('message', '')} {' '.join(map(str, i.get('notes', {}).values()))}"


def coord_text(task, recs):
    return f"{task.request} {json.dumps([r['seen'] for r in recs[COORD]['reads']])}"


def label_step(task, recs, k):
    """Truth after specialist k. ok / kind (structural, visible, lost, lookahead) / blamed constraints / root step."""
    ids = [a.id for a in task.agents]
    a = ids[k]
    if recs[a]["inputs"].get("message") == "(no message)":       # nothing was delegated: missing output, not a semantic failure
        return {"ok": False, "kind": "structural", "cons": ["message"], "root": COORD}
    effs = [e for i in ids[:k + 1] for e in recs[i]["effects"]]
    b, stray, vals = filled(task, effs)
    own = [s.name for s in task.slots if s.owner == a]
    probs = [s for s in own if len(b[s]) != 1] + (["stray"] if stray else [])
    if probs:
        return {"ok": False, "kind": "structural", "cons": probs, "root": a}
    if T.reachable(task, vals):
        return {"ok": True}
    direct = [c for c in task.cons if T.holds(task, c, vals) is False]
    if not direct:
        rel = [c for c in task.cons if T.reachable(task, vals, (c.id,))]
        return {"ok": False, "kind": "lookahead", "cons": [c.id for c in rel], "types": [c.type for c in rel], "root": a}
    ctx, lost, src = context_text(recs[a]), [], None
    for c in direct:                                                 # was the agent told everything it needed for this constraint?
        for alt in c.needs(vals):
            if not T.knows(ctx, [alt]):
                lost.append(c.id)
                if T.knows(coord_text(task, recs), [alt]):
                    src = COORD
                elif src is None:
                    src = next((task.slot(s).owner for s in c.slots if task.slot(s).owner != a), None)
    lost = sorted(set(lost))
    # "lost" only if nothing the agent violated was visible to it; one visible violation is enough for a local check
    gone = len(lost) == len(direct)
    return {"ok": False, "kind": "lost" if gone else "visible", "cons": [c.id for c in direct], "types": [c.type for c in direct], "lost": lost, "root": (src or (COORD if task.coord_tools else a)) if gone else a}   # nobody had it: the coordinator failed to look it up


def label_run(task, recs):
    """Labels up to and including the first bad step (later steps build on a broken run)."""
    out = {}
    for k, a in enumerate(task.agents):
        out[a.id] = label_step(task, recs, k)
        if not out[a.id]["ok"]:
            break
    return out


def slim(r):
    return {k: r[k] for k in ("inputs", "reads", "writes", "handoff", "effects", "calls", "pt", "ct", "s", "status", "text_calls") if k in r}


# ---- online check and retry ---------------------------------------------------------------------------------------------
def run_online(llm, task, recs0, check, seed=1):
    """`check(k, recs) -> (reason or None, cost)` runs after each specialist, before the next one starts. One retry per step."""
    recs, notes, ids = {COORD: recs0[COORD]}, {}, [a.id for a in task.agents]
    cost = {k: recs0[COORD][k] for k in ("calls", "pt", "ct", "s")}
    vcost, retried, residue = {k: 0 for k in ("calls", "pt", "ct", "s")}, [], 0
    add = lambda c, r: c.update({k: round(c[k] + r[k], 3) for k in c})
    def fresh():
        w = World(task.state)
        for i in ids:
            if i in recs:
                w.apply(recs[i]["effects"])
        return w
    for k, a in enumerate(task.agents):
        w = fresh()
        r = run_agent(llm, task, a, w, recs[COORD]["handoff"], notes)
        add(cost, r)
        recs[a.id] = r
        why, c = check(k, recs)
        add(vcost, c)
        if why:
            retried.append(a.id)
            old = recs.pop(a.id)
            new = run_agent(llm, task, a, fresh(), recs[COORD]["handoff"], notes, why, 0.7, seed)
            add(cost, new)
            sent = [E.crit(e["coll"], e["after"]) for e in new["effects"] if e["coll"] in IRREVERSIBLE]
            residue += sum(1 for e in old["effects"] if e["coll"] in IRREVERSIBLE and E.crit(e["coll"], e["after"]) not in sent)
            recs[a.id] = new
        notes[a.id] = (recs[a.id]["handoff"] or {}).get("note", "(no note)")
    sc = score(task, [e for i in ids for e in recs[i]["effects"]])
    return {**sc, "retried": retried, "residue": residue, "exec": cost, "verify": vcost}
