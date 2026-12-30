"""The single agent and every arm of the study. An arm changes only what the agent is told or which tools it has."""
from __future__ import annotations

import json
import re
import sqlite3

from .env import Env, TOOLS, WRITES, grade, schemas
from .tasks import facts, gold_writes

MAX_STEPS = 28
REPLY = 1500                                                            # longest reply; Gemma reasons at length
CTX = 7900                                                              # server context 8192
FINISH = {"type": "function", "function": {"name": "finish", "description": "End the task. Call it only when nothing is left to do.",
          "parameters": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}}}
SQL = {"type": "function", "function": {"name": "table_query", "description": "Run one read-only SQLite SELECT over the records you have already read. Tables: contacts, mail, files, events, ledger, products, options, todos. Columns are the field names shown in the results. "
       "Text comparison is exact. Useful to filter, sort, count and add up.", "parameters": {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"]}}}

BASE = ("You operate the user's applications through tools. Complete the user's request, then call finish. "
        "Before each tool call, write one or two sentences of reasoning. The user cannot answer questions.")
B1 = """
Work carefully:
- First find every record the request depends on. Read emails and files in full. If a search returns nothing, use fewer or other keywords.
- Never assume or invent a value. If you need a time, an address, a limit or an amount that you have not seen, look it up first (calendar, contacts, files, mail).
- A later message or a correction replaces an earlier one. Skip what is already done or recorded.
- Before you change anything, compare all candidates against every condition in the request, one by one, and do the arithmetic explicitly. Drop a candidate as soon as one condition fails. Only then choose the best of the remaining ones.
- For times, check each existing event's start and end against the candidate.
- If a tool returns an error, read it, then fix the call or take the next best candidate.
- Copy names, ids, dates, times and amounts exactly. Do each action once.
- Before finish, go through the request again and check that every part has been done."""
B2 = """
These are the conditions of the request, listed for you in advance:
{cons}
Before every action that changes something, name the relevant conditions and check your choice against each of them."""
B2_ASK = ("List every condition the final result must satisfy to fulfil this request, including implicit ones (what to select, limits, order of preference, times, recipients, amounts, what must not be changed). "
          "One short condition per line, no solution, no commentary.\n\nToday is {today}.\nRequest: {request}")
B3 = """
Begin every reply with a state block, then your reasoning, then the tool call:
STATE
facts: what you have learned that matters for the decision (exact ids, values, times)
candidates: what is still possible, and what is ruled out and why
done: actions already completed
todo: what remains"""
B4 = """
Here are completed tasks from the past, for other requests. Work in the same way.
{demos}"""
B5 = """
Lessons from earlier failed attempts at other tasks:
{lessons}"""
O1 = "\n\nEverything you need to know has already been looked up for you:\n{facts}"
O2 = "\n\nThe correct actions have already been decided. Carry out exactly these:\n{gold}"
DEC = ("You decide which actions fulfil the user's request. All relevant records are given. Think step by step, then end with one JSON object: "
       '{{"calls": [{{"name": "...", "args": {{...}}}}]}} listing every action that changes something, in order. Available actions:\n{sigs}')


def estimate(msgs, tools):
    return (len(json.dumps(msgs, ensure_ascii=False)) + len(json.dumps(tools))) // 3.6


def parse(text):
    """Tool calls that the model wrote as text instead of using the tool interface."""
    out = []
    for m in re.finditer(r"<tool_call>\s*(\{.*?\})\s*(?:</tool_call>|$)", text, re.S):
        try:
            d = json.loads(m.group(1))
            out.append({"name": d["name"], "args": json.dumps(d.get("arguments", d.get("args", {})))})
        except (ValueError, KeyError, TypeError):
            pass
    if not out:                                                         # "finish\n{...}" or "tool_name {...}" at the end of the reply
        m = re.search(r"(?:^|\n)\W*(" + "|".join([*TOOLS, "finish", "table_query"]) + r")\W*\s*(\{.*\})\W*$", text, re.S)
        if m:
            try:
                out.append({"name": m[1], "args": json.dumps(json.loads(m[2]))})
            except ValueError:
                pass
        elif re.search(r"(?:^|\n)\W*finish\W*$", text):
            out.append({"name": "finish", "args": "{}"})
    return out


def query(env, sql):
    db = sqlite3.connect(":memory:")
    by = {}
    for c, k in env.seen:
        if k in env.s[c]:
            by.setdefault(c, []).append({"id": k, **env.s[c][k]})
    for c, rs in by.items():
        cols = list(dict.fromkeys(x for r in rs for x in r))
        db.execute(f"CREATE TABLE {c} ({', '.join(chr(34) + x + chr(34) for x in cols)})")
        db.executemany(f"INSERT INTO {c} VALUES ({','.join('?' * len(cols))})", [[r.get(x) for x in cols] for r in rs])
    db.commit()
    ok = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, 33}        # 33 = recursive select
    db.set_authorizer(lambda op, *a: sqlite3.SQLITE_OK if op in ok else sqlite3.SQLITE_DENY)
    steps = [0]
    db.set_progress_handler(lambda: steps.__setitem__(0, steps[0] + 1) or steps[0] > 500, 10000)
    try:
        cur = db.execute(sql)
        return [dict(zip([d[0] for d in cur.description or []], r)) for r in cur.fetchmany(30)]
    except sqlite3.Error as e:
        return {"ok": False, "error": f"{e}; tables read so far: {', '.join(by) or 'none'}"}


def system(arm, task, llm, extra, cost):
    s = BASE
    parts = arm.split("+")
    if "B1" in parts:
        s += B1
    if "B2" in parts:
        r = llm.chat([{"role": "user", "content": B2_ASK.format(today=task.today, request=task.request)}], max_tokens=400)
        cost.append(r)
        s += B2.format(cons=r["text"].strip())
    if "B3" in parts:
        s += B3
    if "B4" in parts:
        s += B4.format(demos=extra["demos"])
    if "B5" in parts:
        s += B5.format(lessons=extra["lessons"])
    if "B6" in parts:
        s += "\nUse table_query to filter, compare, count and add up records instead of doing it in your head."
    return s


def run(llm, task, arm="B0", extra=None, temperature=0.0, seed=0, feedback=None):
    """One episode. Returns outcome, per-constraint grades, trace and cost."""
    env, cost, trace = Env(task), [], []
    if arm.startswith("DEC"):
        return decide(llm, task, temperature, seed)
    tools = schemas(task.tags.get("tools")) + ([SQL] if "B6" in arm else []) + [FINISH]
    user = f"Today is {task.today}. {task.request}" + (O1.format(facts="\n".join(facts(task))) if "O1" in arm else "") + (O2.format(gold="\n".join(f"- {n} {json.dumps(a)}" for n, a in gold_writes(task))) if "O2" in arm else "")
    if feedback:
        user += "\n\n" + feedback
    msgs = [{"role": "system", "content": system(arm, task, llm, extra, cost)}, {"role": "user", "content": user}]
    end, nudges = "step_limit", 0
    for step in range(MAX_STEPS):
        if estimate(msgs, tools) > CTX - REPLY:
            end = "context_full"
            break
        r = llm.chat(msgs, tools=tools, temperature=temperature, seed=seed, max_tokens=REPLY)
        cost.append(r)
        calls = r["calls"] or parse(r["text"])
        text = r["text"].split("<tool_call>")[0].strip()
        trace.append({"say": text, "calls": []})
        if not calls:
            nudges += 1
            if nudges > 2:
                end = "no_tool_call"
                break
            msgs += [{"role": "assistant", "content": r["text"] or "(empty)"}, {"role": "user", "content": "Your reply contained no tool call. Continue with a tool call, or call finish if everything is done."}]
            continue
        msgs.append({"role": "assistant", "content": text, "tool_calls": [{"id": f"c{step}_{i}", "type": "function", "function": {"name": c["name"], "arguments": c["args"]}} for i, c in enumerate(calls)]})
        stop = False
        for i, c in enumerate(calls):
            try:
                a = json.loads(c["args"] or "{}")
                a = a if isinstance(a, dict) else {}
                if c["name"] == "finish":
                    stop, res = True, {"ok": True}
                elif c["name"] == "table_query" and "B6" in arm:
                    res = query(env, str(a.get("sql", "")))
                else:
                    res = env.call(c["name"], a)
            except ValueError:
                a, res = {"raw": c["args"]}, {"ok": False, "error": "arguments are not valid JSON"}
            trace[-1]["calls"].append({"name": c["name"], "args": a, "res": res})
            msgs.append({"role": "tool", "tool_call_id": f"c{step}_{i}", "content": json.dumps(res, ensure_ascii=False)[:5000] if res != [] else "No results."})
        if stop:
            end = "finish"
            break
    return result(task, arm, env, cost, trace, end)


def retry_note(r):
    """Feedback for a second attempt at the same task: what was done and which conditions failed, never the right answer."""
    from .learn import failed
    w = [f"- {c['name']} {json.dumps(c['args'], ensure_ascii=False)}" for t in r["trace"] for c in t["calls"] if c["name"] in WRITES and c["res"].get("ok")]
    return "An earlier attempt at this same task failed; everything it did was undone. It did:\n" + ("\n".join(w) or "- nothing") + "\nConditions that were not met afterwards:\n" + failed(r)


def result(task, arm, env, cost, trace, end):
    g = grade(env)
    return {"task": task.id, "family": task.family, "arm": arm, "ok": all(g.values()), "grades": g, "end": end, "steps": sum(len(t["calls"]) for t in trace), "turns": len(trace), "pt": sum(r["pt"] for r in cost), "ct": sum(r["ct"] for r in cost),
            "s": round(sum(r["s"] for r in cost), 1), "unseen": sorted(f"{c}/{k}" for c, k in set(task.needs) - env.seen), "errors": env.errors, "writes": env.writes, "trace": trace}


def decide(llm, task, temperature=0.0, seed=0, max_tokens=2500):
    """No environment: all records are given and the model lists the changes. Graded by executing them in a fresh environment."""
    sigs = "\n".join(f"- {n}({', '.join(k + ('?' if k in o else '') for k in p)}): {d}" for n, (d, p, o, _) in TOOLS.items() if n in WRITES)
    r = llm.chat([{"role": "system", "content": DEC.format(sigs=sigs)}, {"role": "user", "content": f"Today is {task.today}. Request: {task.request}\n\nRecords:\n" + "\n".join(facts(task))}], temperature=temperature, seed=seed, max_tokens=max_tokens)
    env, end, calls = Env(task), "finish", []
    try:
        i = r["text"].rindex('{"calls"') if '{"calls"' in r["text"] else re.search(r'\{\s*"calls"', r["text"]).start()
        for c in json.JSONDecoder().raw_decode(r["text"][i:])[0]["calls"]:
            calls.append({"name": c["name"], "args": c.get("args", {}), "res": env.call(c["name"], c.get("args", {}))})
    except (ValueError, KeyError, TypeError, AttributeError):
        end = "unparsed"
    return result(task, "DEC", env, [r], [{"say": r["text"], "calls": calls}], end)
