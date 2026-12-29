"""Workflow execution, fault injection, recovery by causal replay, and scoring."""
from __future__ import annotations

import copy
import json
import random
import re

from .tasks import hm, mins
from .world import EFFECT_COLLECTIONS, IRREVERSIBLE, READ_COLL, READS, WRITES, World, do_read, do_write, norm, tool_schema

SYSTEM = ("You are the {role} in a team of agents. Do only your own step. Use the tools when needed, one step at a time. "
          "Never invent data. When the step is finished, call submit exactly once with the requested fields.")
SYSTEM_SINGLE = ("You are an assistant that completes a multi-step task alone. Do the steps in order with the tools. "
                 "Never invent data. When every step is finished, call submit once.")
MAX_TURNS = 8
FAULTS = ("wrong_value", "handoff_missing", "handoff_wrong", "stale_state", "tool_wrong_read", "tool_silent_noop", "incomplete")
TOOL_FAULTS = ("tool_wrong_read", "tool_silent_noop", "stale_state")


def submit_schema(out):
    def typ(d):
        if d.startswith("number"):
            return {"type": "number"}
        if d.startswith("list"):
            return {"type": "array", "items": {"type": "string"}, "description": d}
        return {"type": "string", "description": d}
    return {"type": "function", "function": {"name": "submit", "description": "Finish the step and hand over the result.",
            "parameters": {"type": "object", "properties": {k: typ(d) for k, d in out.items()}, "required": list(out)}}}


def with_thought(sch):
    """Room to reason before acting: a first argument that is never executed, recorded as data or handed over."""
    p = sch["function"]["parameters"]
    p["properties"] = {"thought": {"type": "string", "description": "first work out the values step by step, at most 80 words"}, **p["properties"]}
    p["required"] = ["thought"] + list(p.get("required", []))
    return sch


# ---- value kinds and perturbation (fault injection) ------------------------------------------------------------------
def kind(v):
    if isinstance(v, bool) or v is None or isinstance(v, (list, dict)):
        return None
    if isinstance(norm(v), float):
        return "num"
    s = str(v).strip()
    for k, p in (("date", r"\d{4}-\d\d-\d\d"), ("time", r"\d\d:\d\d"), ("email", r"\S+@\S+")):
        if re.fullmatch(p, s):
            return k
    return "text"


def perturb(v, r):
    k = kind(v)
    if k == "num":
        x = norm(v)
        y = x + r.choice([-1, 1]) * max(1, round(abs(x) * r.choice([0.1, 0.2, 0.3])))
        y = y if y > 0 else x + 2
        return int(y) if y == int(y) else y
    if k == "date":
        d = int(v[-2:])
        return f"{v[:-2]}{(d + r.randint(1, 6) - 1) % 28 + 1:02d}"
    if k == "time":
        return hm((mins(v) + r.choice([60, 120, -60])) % 1440)
    if k == "email":
        a, b = v.split("@")
        return f"{a}2@{b}"
    return None


def seen_values(x, out=None):
    out = [] if out is None else out
    if isinstance(x, dict):
        for a, v in x.items():
            seen_values(v, out)
    elif isinstance(x, list):
        for v in x:
            seen_values(v, out)
    elif x is not None:
        out.append(x)
        if isinstance(x, str):
            out += re.findall(r"\d{4}-\d\d-\d\d|\b\d\d:\d\d\b|[\w.]+@[\w.]+\w|\d+\.\d+|\d+", x)
    return out


# ---- one agent -------------------------------------------------------------------------------------------------------
class Injector:
    """Tool-level faults, addressed by record/field or by write ordinal, so they hit a single agent identically."""

    def __init__(self, fault):
        self.f, self.fired, self.count = fault or {}, False, {}

    def on_read(self, result, node_id="single"):
        if self.f.get("kind") == "tool_wrong_read" and not self.fired and node_id in ("single", self.f["node"]):
            for r in result:
                if r["id"] == self.f["rid"] and self.f["field"] in r:
                    old = r[self.f["field"]]
                    r[self.f["field"]] = old.replace(self.f["old"], self.f["new"]) if isinstance(old, str) else self.f["new"]
                    self.fired = True
        return result

    def drop_write(self, tool):
        self.count[tool] = self.count.get(tool, 0) + 1
        hit = self.f.get("kind") == "tool_silent_noop" and self.f["tool"] == tool and self.count[tool] == self.f["ordinal"] and not self.fired
        self.fired |= hit
        return hit


def text_calls(text, names):
    """Tool calls the model wrote as plain text ('submit\\n{...}'): a known tool name followed by one valid JSON object."""
    out, pos = [], 0
    for m in re.finditer(r"(?<![\w.])(" + "|".join(map(re.escape, names)) + r")\s*\(?\s*(?=\{)", text):
        if m.start() < pos:
            continue
        try:
            a, pos = json.JSONDecoder().raw_decode(text, m.end())
        except ValueError:
            continue
        out.append({"name": m.group(1), "args": json.dumps(a)})
    return out


def agent_loop(llm, world, node_id, system, user, tools, out, inj, temperature=0.0, seed=0, ghosts=None, max_turns=MAX_TURNS):
    rec = {"node": node_id, "reads": [], "writes": [], "handoff": None, "calls": 0, "pt": 0, "ct": 0, "s": 0.0, "status": "turn_limit",
           "deduped": 0, "superseded": 0, "text_calls": 0}
    n0 = len(world.log)
    schema = [with_thought(copy.deepcopy(tool_schema(t))) if t in WRITES else tool_schema(t) for t in tools] + [with_thought(submit_schema(out))]
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    for turn in range(max_turns):
        r = llm.chat(msgs, schema, temperature, seed)
        rec["calls"] += 1
        for k in ("pt", "ct", "s"):
            rec[k] += r[k]
        if not r["calls"]:
            r = {**r, "calls": text_calls(r["text"], list(tools) + ["submit"])}
            rec["text_calls"] += len(r["calls"])
        if not r["calls"]:
            msgs += [{"role": "assistant", "content": r["text"] or "(empty)"}, {"role": "user", "content": "Continue with a tool call; call submit when the step is finished."}]
            continue
        msgs.append({"role": "assistant", "content": r["text"], "tool_calls": [{"id": f"c{turn}_{i}", "type": "function", "function": {"name": c["name"], "arguments": c["args"]}} for i, c in enumerate(r["calls"])]})
        done = False
        for i, c in enumerate(r["calls"]):
            try:
                a = json.loads(c["args"] or "{}")
                a.pop("thought", None)
                if c["name"] == "submit":
                    rec["handoff"], rec["status"], done, res = a, "ok", True, {"ok": True}
                elif c["name"] not in tools:
                    res = {"error": f"unknown tool {c['name']}"}
                elif c["name"] in READS:
                    true = do_read(world, c["name"], a)
                    res = inj.on_read(copy.deepcopy(true), node_id)
                    rec["reads"].append({"tool": c["name"], "args": a, "seen": res, "recheck": true, "own_writes": len(rec["writes"])})
                else:
                    res = _do_write(world, node_id, c["name"], a, inj, rec, ghosts)
            except (KeyError, ValueError, TypeError, AttributeError) as e:
                res = {"error": f"bad arguments: {type(e).__name__} {e}"}
            msgs.append({"role": "tool", "tool_call_id": f"c{turn}_{i}", "content": json.dumps(res)})
        if done:
            break
    rec["effects"] = [copy.deepcopy(e) for e in world.log[n0:]]
    rec["s"] = round(rec["s"], 3)
    return rec


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def canon_text(t):
    """Append the ISO form of dates ('March 19, 2027', '19 Mar') and the 24-hour form of times ('1:00 PM') to a message."""
    mon, add = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?", []
    for p, mi, di, yi in ((rf"\b{mon}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s*(\d{{4}}))?", 1, 2, 3), (rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{mon}(?:,?\s*(\d{{4}}))?", 2, 1, 3)):
        add += [f"{m[yi] or 2027}-{MONTHS.index(m[mi].lower()) + 1:02d}-{int(m[di]):02d}" for m in re.finditer(p, t, re.I)]
    add += [f"{int(m[1]) % 12 + (12 if m[3].lower() == 'p' else 0):02d}:{m[2] or '00'}" for m in re.finditer(r"\b(\d{1,2})(?::(\d\d))?\s*([ap])\.?m\b", t, re.I)]
    return " ".join([t, *add])


def crit(coll, rec):
    """What makes two released effects 'the same effect': target plus every number, date, time and address in the text."""
    if coll == "orders":
        return (rec["product_id"], rec["quantity"])
    txt = canon_text(f"{rec.get('subject', '')} {rec.get('body', '')} {rec.get('text', '')}")
    return (norm(rec.get("to") or rec.get("channel")), tuple(sorted(set(re.findall(r"\d[\d.,:-]*\d|\d", txt)))))


def _do_write(world, node_id, tool, a, inj, rec, ghosts):
    coll = WRITES[tool][0]
    if inj.drop_write(tool):
        WRITES[tool][3](a)
        rid = f"{coll[:2]}-{node_id}-x"
        rec["writes"].append({"tool": tool, "args": a, "coll": coll, "id": rid, "after": WRITES[tool][3](a)})
        return {"ok": True, "id": rid}
    rid, res = do_write(world, node_id, tool, a)
    if rid is None:
        return res
    after = world.log[-1]["after"]
    if ghosts and coll in IRREVERSIBLE:                     # idempotency: an identical released effect is not repeated
        g = next((g for g in ghosts if g["coll"] == coll and g["node"] == node_id and not g.get("used") and crit(coll, g["after"]) == crit(coll, after)), None)
        if g:
            g["used"] = True
            rec["deduped"] += 1
    rec["writes"].append({"tool": tool, "args": a, "coll": coll, "id": rid, "after": after})
    return res


def node_prompt(node, inputs, feedback=None):
    u = f"Your step: {node.instruction}\nInputs from other agents: {json.dumps(inputs) if inputs else 'none'}\nSubmit fields: {json.dumps(node.out)}"
    if feedback:
        u += f"\nNote: a previous attempt of this step was rejected by a verifier. Reason: {feedback}. Check carefully."
    return u


# ---- faults at node level --------------------------------------------------------------------------------------------
def consumed(task, nid):
    return sorted({f for n in task.nodes for (src, f) in n.deps.values() if src == nid})


def readers(task, coll, after):
    return [n.id for n in task.nodes[after + 1:] if any(READ_COLL.get(t) == coll for t in n.tools)]


def plan_fault(task, clean, kind_, seed=0):
    """Choose one eligible site from the CLEAN run. Returns a fault dict or None. Deterministic in (task, kind, seed)."""
    r = random.Random(f"fault|{task.id}|{kind_}|{seed}")
    c = []
    for i, n in enumerate(task.nodes):
        rec = clean[n.id]
        if kind_ in ("wrong_value", "handoff_missing", "handoff_wrong"):
            for f in consumed(task, n.id):
                v = rec["handoff"].get(f)
                if kind_ == "handoff_missing":
                    c.append({"node": n.id, "field": f})
                elif kind(v) in ("num", "date", "time", "email"):
                    c.append({"node": n.id, "field": f, "old": v})
        elif kind_ == "stale_state":
            for k, e in enumerate(rec["effects"]):
                if e["coll"] not in IRREVERSIBLE:
                    c.append({"node": n.id, "effect": k, "read_later": bool(readers(task, e["coll"], i))})
        elif kind_ == "incomplete" and rec["effects"]:
            c.append({"node": n.id})
        elif kind_ == "tool_silent_noop":
            for k, w in enumerate(rec["writes"]):
                before = sum(1 for m in task.nodes[:i] for x in clean[m.id]["writes"] if x["tool"] == w["tool"])
                c.append({"node": n.id, "tool": w["tool"], "ordinal": before + sum(1 for x in rec["writes"][:k + 1] if x["tool"] == w["tool"])})
        elif kind_ == "tool_wrong_read":
            for rd in rec["reads"]:
                for row in rd["seen"]:
                    for f in consumed(task, n.id) or list(rec["handoff"]):
                        v = rec["handoff"].get(f)
                        if kind(v) not in ("num", "date", "time", "email"):
                            continue
                        for rf, rv in row.items():
                            if rf == "id":
                                continue
                            if isinstance(rv, str) and kind(v) != "num" and str(v) in rv:
                                c.append({"node": n.id, "rid": row["id"], "field": rf, "old": str(v)})
                            elif isinstance(rv, str) and kind(v) == "num" and re.search(rf"\${norm(v):g}\b", rv):
                                c.append({"node": n.id, "rid": row["id"], "field": rf, "old": f"${norm(v):g}"})
                            elif not isinstance(rv, str) and norm(rv) == norm(v):
                                c.append({"node": n.id, "rid": row["id"], "field": rf, "old": rv})
    if not c:
        return None
    if kind_ == "stale_state" and any(x["read_later"] for x in c):    # prefer state that another agent depends on
        c = [x for x in c if x["read_later"]]
    nodes = sorted({x["node"] for x in c})
    nid = r.choice(nodes)
    f = {"kind": kind_, **r.choice([x for x in c if x["node"] == nid])}
    if kind_ == "wrong_value":                             # plausible: another value of the same kind the agent itself saw
        k = kind(f["old"])
        cand = sorted({str(v) for rd in clean[nid]["reads"] for v in seen_values(rd["seen"]) if kind(v) == k and norm(v) != norm(f["old"]) and (k != "num" or abs(norm(v)) >= 2)})
        f["grounded"] = bool(cand)
        f["new"] = r.choice(cand) if cand else perturb(f["old"], r)
        if k == "num":
            f["new"] = norm(f["new"])
    elif kind_ == "handoff_wrong":
        f["new"] = perturb(f["old"], r)
    elif kind_ == "tool_wrong_read":
        o = f["old"]
        f["new"] = f"${perturb(o[1:], r)}" if isinstance(o, str) and o.startswith("$") else perturb(o, r)
    return f


def apply_node_fault(f, rec, world):
    """Faults on the node's own result. Mutates rec (what everybody downstream and every detector sees)."""
    k = f["kind"]
    if k in ("wrong_value", "handoff_wrong") and rec["handoff"] is not None:
        rec["handoff"][f["field"]] = f["new"]
    elif k == "handoff_missing" and rec["handoff"] is not None:
        rec["handoff"].pop(f["field"], None)
    elif k == "incomplete" and rec["effects"]:
        e = rec["effects"].pop()
        world.s[e["coll"]].pop(e["id"], None)
        if f.get("initial_all", {}).get((e["coll"], e["id"])) is not None:      # an overwrite that never happened
            world.s[e["coll"]][e["id"]] = copy.deepcopy(f["initial_all"][(e["coll"], e["id"])])
        world.log.pop()
        rec["writes"] = [w for w in rec["writes"] if w["id"] != e["id"]]
        rec["dropped"] = e
    elif k == "stale_state" and f["effect"] < len(rec["effects"]):
        e = rec["effects"][f["effect"]]
        e["lost"] = True                                    # acknowledged, then overwritten by a concurrent stale writer
        old = f.get("initial_all", {}).get((e["coll"], e["id"]))
        world.s[e["coll"]].pop(e["id"], None)
        if old is not None:
            world.s[e["coll"]][e["id"]] = copy.deepcopy(old)


# ---- workflow --------------------------------------------------------------------------------------------------------
def node_inputs(node, handoffs):
    return {k: (handoffs.get(s) or {}).get(f) for k, (s, f) in node.deps.items()}


def run_node(llm, task, node, world, handoffs, fault=None, temperature=0.0, seed=0, feedback=None, ghosts=None, inj=None):
    inputs = node_inputs(node, handoffs)
    pre = copy.deepcopy(world.s)
    rec = agent_loop(llm, world, node.id, SYSTEM.format(role=node.role), node_prompt(node, inputs, feedback), node.tools, node.out,
                     inj or Injector(None), temperature, seed, ghosts)
    rec["inputs"] = inputs
    if fault and fault["node"] == node.id and fault["kind"] not in ("tool_wrong_read", "tool_silent_noop"):
        init = {(e["coll"], e["id"]): pre[e["coll"]].get(e["id"]) for e in rec["effects"]}
        fault = {**fault, "initial_all": init}
        apply_node_fault(fault, rec, world)
    rec["local_ok"], rec["local_why"] = local_check(task, node, inputs, pre, rec)
    return rec


def run_workflow(llm, task, fault=None):
    world, handoffs, recs, inj = World(task.state), {}, {}, Injector(fault)
    for n in task.nodes:
        recs[n.id] = run_node(llm, task, n, world, handoffs, fault, inj=inj)
        handoffs[n.id] = recs[n.id]["handoff"]
    return recs, world


def run_single(llm, task, fault=None):
    """One agent, all tools, the same step instructions, one conversation."""
    world, inj = World(task.state), Injector(fault)
    tools = sorted({t for n in task.nodes for t in n.tools})
    names = {n.id: i + 1 for i, n in enumerate(task.nodes)}
    steps = []
    for i, n in enumerate(task.nodes):
        src = "; ".join(f"{k} = the {f} from step {names[s]}" for k, (s, f) in n.deps.items())
        steps.append(f"{i + 1}. {n.instruction}" + (f" (Use: {src}.)" if src else ""))
    rec = agent_loop(llm, world, "single", SYSTEM_SINGLE, f"Task: {task.request}\nSteps:\n" + "\n".join(steps), tools, {"summary": "one sentence"}, inj, max_turns=40)
    rec["fired"] = inj.fired
    return rec, world


# ---- scoring (uses the executable gold; never shown to a detector) -----------------------------------------------------
def match(gold, e):
    if gold["coll"] != e["coll"]:
        return False
    for k, v in gold["fields"].items():
        if norm(e["id"] if k == "_id" else e["after"].get(k)) != norm(v):
            return False
    txt = canon_text(f"{e['after'].get('subject', '')} {e['after'].get('body', '')} {e['after'].get('text', '')}")
    nums, low = {norm(x) for x in re.findall(r"\d[\d,]*\.\d+|\d[\d,]*\d|\d", txt)}, re.sub(r"\s+", " ", txt.lower())
    for c in gold["contains"]:
        n = norm(c)
        if n is None or not (n in nums if isinstance(n, float) else n in low):
            return False
    return True


def match_all(golds, effects):
    left = list(effects)
    missing = 0
    for g in golds:
        e = next((e for e in left if match(g, e)), None)
        if e:
            left.remove(e)
        else:
            missing += 1
    return missing, len(left)


def local_check(task, node, inputs, pre, rec):
    """Is this node correct GIVEN its actual inputs and state? None = not judgeable (inputs make the spec undefined)."""
    class S(dict):
        pass
    if rec["handoff"] is None:
        return False, "no handoff"
    try:
        h, effs = node.spec(inputs, S(pre))
    except Exception:
        return None, "spec undefined for these inputs"
    for f in consumed(task, node.id):
        if f not in rec["handoff"] or norm(rec["handoff"][f]) != norm(h[f]):
            return False, f"field {f}: {rec['handoff'].get(f)!r} != {h[f]!r}"
    miss, extra = match_all(effs, [e for e in rec["effects"] if not e.get("lost")])
    return (miss == 0 and extra == 0), f"effects missing {miss} extra {extra}" if miss or extra else ""


def gold_run(task):
    """Fault-free gold: handoffs, per-node effects, final effects."""
    w, hand, effs = World(task.state), {}, {}
    for n in task.nodes:
        h, es = n.spec(node_inputs(n, hand), w.s)
        hand[n.id], effs[n.id] = h, es
        for j, e in enumerate(es):
            f = dict(e["fields"])
            rid = f.pop("_id", None)
            if e["contains"]:
                f["body"] = " ; ".join(str(c) for c in e["contains"])
                f["text"] = f["body"]
            w.write(n.id, e["coll"], f, rid)
    return hand, effs


def final_effects(task, world):
    """State difference against the initial state (what a user would find in the applications)."""
    init, out = task.state, []
    for c in EFFECT_COLLECTIONS:
        for rid, r in world.s[c].items():
            if init.get(c, {}).get(rid) != r:
                out.append({"coll": c, "id": rid, "after": r})
    return out


def score(task, world, gold_effs):
    golds = [e for es in gold_effs.values() for e in es]
    miss, extra = match_all(golds, final_effects(task, world))
    return {"ok": miss == 0 and extra == 0, "missing": miss, "extra": extra}


def wrong_nodes(task, recs, gold_hand, gold_effs):
    """Nodes whose recorded outcome differs from the fault-free gold (locally faulty or contaminated)."""
    bad = []
    for n in task.nodes:
        r = recs[n.id]
        h = r["handoff"] or {}
        ok = all(f in h and norm(h[f]) == norm(gold_hand[n.id][f]) for f in consumed(task, n.id))
        ok = ok and r["handoff"] is not None and match_all(gold_effs[n.id], [e for e in r["effects"] if not e.get("lost")]) == (0, 0)
        if not ok:
            bad.append(n.id)
    return bad


# ---- recovery --------------------------------------------------------------------------------------------------------
STRATEGIES = ("full", "local", "suffix", "declared", "provenance", "verified")


def descendants(task, recs, roots, observed):
    """Closure over declared handoffs; with `observed`, also over record-level reads of another node's writes."""
    dirty = {roots} if isinstance(roots, str) else set(roots)
    for n in task.nodes:
        if any(s in dirty for s, _ in n.deps.values()):
            dirty.add(n.id)
        elif observed:
            for rd in recs[n.id]["reads"]:
                ids = {(READ_COLL[rd["tool"]], row["id"]) for row in rd["seen"]}
                if any((e["coll"], e["id"]) in ids for m in dirty if m != n.id for e in recs[m]["effects"]):
                    dirty.add(n.id)
    return dirty


def recover(llm, task, recs, root, strategy, temperature=0.7, seed=1, feedback=None, oracle_repair=False, in_place=False):
    """Rebuild the state in causal order: kept nodes re-apply their recorded effects, the others run again.

    verified = re-run a node only if it is the root, a handoff input changed, or replaying one of its reads on the
    rebuilt state gives another answer (verifying trace with early cutoff; also sees missing-record dependencies).
    in_place = re-executed agents see the live state, including effects of LATER kept nodes (no versioned view).
    """
    order = [n.id for n in task.nodes]
    roots = set() if root is None else {root} if isinstance(root, str) else set(root)
    ri = min((order.index(x) for x in roots), default=0)
    if strategy == "full":
        plan = set(order)
    elif strategy == "local":
        plan = set(roots)
    elif strategy == "suffix":
        plan = set(order[ri:])
    elif strategy in ("declared", "provenance"):
        plan = descendants(task, recs, roots, strategy == "provenance")
    else:
        plan = set(roots)
    world, hand, new, rerun = World(task.state), {}, {}, []
    cost = {k: 0 for k in ("calls", "pt", "ct", "s", "deduped", "residue")}
    for i, n in enumerate(task.nodes):
        old = recs[n.id]
        go = n.id in plan
        if strategy == "verified" and not go:
            now = node_inputs(n, hand)
            go = norm(now) != norm(old["inputs"]) or any(
                rd["own_writes"] == 0 and norm(do_read(world, rd["tool"], rd["args"])) != norm(rd["seen"]) for rd in old["reads"])
        if not go:
            world.apply(old["effects"])
            new[n.id], hand[n.id] = old, old["handoff"]
            continue
        rerun.append(n.id)
        ghosts = [dict(e) for e in old["effects"] if e["coll"] in IRREVERSIBLE]
        if oracle_repair and n.id in roots:
            rec = oracle_rec(task, n, world, hand)
        else:
            w = world
            if in_place:
                w = world.fork()
                for m in task.nodes[i + 1:]:
                    w.apply([e for e in recs[m.id]["effects"]])
                w.log = [e for e in w.log if e["node"] != n.id]
            rec = run_node(llm, task, n, w, hand, temperature=temperature, seed=seed, feedback=(feedback or {}).get(n.id), ghosts=ghosts)
            if in_place:
                world.apply(rec["effects"])
        cost["residue"] += sum(1 for g in ghosts if not g.get("used") and not (oracle_repair and n.id in roots))
        for k in ("calls", "pt", "ct", "s", "deduped"):
            cost[k] += rec[k]
        new[n.id], hand[n.id] = rec, rec["handoff"]
    cost["s"] = round(cost["s"], 3)
    return new, world, {"rerun": rerun, **cost}


def changed(task, nid, a, b):
    """Did re-execution give a different outcome? Consumed handoff fields and live effects; free text by its values."""
    def sig(r):
        h = r["handoff"] or {}
        ef = [[e["coll"], e["id"] if e["coll"] == "board" else "", str(crit(e["coll"], e["after"])) if e["coll"] in IRREVERSIBLE else norm(e["after"])]
              for e in r["effects"] if not e.get("lost")]
        return [{f: norm(h.get(f)) for f in consumed(task, nid)}, sorted(json.dumps(x, sort_keys=True) for x in ef)]
    return sig(a) != sig(b)


def probe(llm, task, recs, blamed, temperature=0.7, seed=1, feedback=None):
    """Falsification-driven recovery. A blamed node that reproduces its old outcome refutes the diagnosis, so the next
    suspect is tried: the blamed node, its descendants, its ancestors (nearest first), the rest. Stops at the first
    change and lets verified replay repair what depends on it."""
    ids = [n.id for n in task.nodes]
    down = descendants(task, recs, blamed, True)
    up = [x for x in reversed(ids) if x not in down and blamed in descendants(task, recs, x, True)]
    order = [blamed] + [x for x in ids if x in down and x != blamed] + up
    order += [x for x in ids if x not in order]
    tot, rerun = {k: 0 for k in ("calls", "pt", "ct", "s", "deduped", "residue")}, []
    for x in order:
        new, world, c = recover(llm, task, recs, x, "verified", temperature, seed, feedback=feedback)
        for k in tot:
            tot[k] += c[k]
        rerun += c["rerun"]
        if any(changed(task, y, recs[y], new[y]) for y in c["rerun"]):
            break
    return new, world, {"rerun": rerun, **tot, "probes": order.index(x) + 1}


def fallback(llm, task, recs, blamed, temperature=0.7, seed=1, feedback=None):
    """Simple baseline for probe: verified replay, but if the blamed step reproduces its outcome, replay the suffix.
    The suffix starts with the blamed step, whose re-execution is already paid for, so the cost is one or the other."""
    r = recover(llm, task, recs, blamed, "verified", temperature, seed, feedback=feedback)
    if any(changed(task, y, recs[y], r[0][y]) for y in r[2]["rerun"]):
        return r
    return recover(llm, task, recs, blamed, "suffix", temperature, seed, feedback=feedback)


ADAPTIVE = {"probe": probe, "fallback": fallback}


def oracle_rec(task, n, world, hand):
    inputs = node_inputs(n, hand)
    h, es = n.spec(inputs, world.s)
    k0 = len(world.log)
    for e in es:
        f = dict(e["fields"])
        rid = f.pop("_id", None)
        if e["contains"]:
            f["body"] = f["text"] = " ; ".join(str(c) for c in e["contains"])
        world.write(n.id, e["coll"], f, rid)
    return {"node": n.id, "inputs": inputs, "reads": [], "writes": [], "handoff": h, "effects": copy.deepcopy(world.log[k0:]),
            "calls": 0, "pt": 0, "ct": 0, "s": 0.0, "deduped": 0, "status": "ok", "local_ok": True, "local_why": ""}
