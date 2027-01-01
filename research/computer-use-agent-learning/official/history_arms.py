"""D49: is the effect of the action history special to scrolls? Recorded states asked again, no VM. Two models, three failures.
  O as recorded      X worked example in the prompt      S oracle: the earlier failed calls completed (diagnosis only, they never ran that way)
  F earlier failed steps followed by a line that says so      P earlier failed steps left out with their screens
  PX = P + X         L control for PX: as many other earlier steps left out, failed ones kept, + X
F, P, PX need no ground truth: a failed step is found in the reply itself (announced but not sent, or argument missing).
usage: HARNESS=...: history_arms.py CACHE START.png OUT.jsonl STOP_HHMM qwen35|qwen3vl       history_arms.py --count OUT.jsonl"""
import json, os, re, sys, time
from pathlib import Path
from audit import faults
from context_replay import ADD, CONTROL, WORKS, Replay, call, good
from format_replay import safe
from history_replay import corrected
from mismatch import check

EX = {"scroll": ADD["E"], "drag": ADD["E"],
      "args": "\n\nExample of a step that types:\nAction: Type 'hello' into the field.\n\n" + call("type", "text", "hello") + "\n\nExample of a step that presses a key:\nAction: Press 'Enter'.\n\n" + call("key", "keys", '["enter"]')}
SCROLL = [("b", "aggr", 10), ("b", "aggr", 19), ("b", "aggr", 23), ("b", "hard", 5), ("c", "long", 13), ("c", "long", 18), ("c", "pref", 11), ("c", "pref", 17), ("c", "aggr", 19), ("c", "hard", 25)]
DRAG = [("b", "cua", 12), ("b", "cua", 15), ("b", "cua", 17)]
ARGS_FIRST = [("x", "r009", 7), ("y", "s012", 4)]
ARGS = [("x", "r009", s) for s in (9, 10, 12, 13, 16, 17, 20, 21)] + [("y", "s012", s) for s in (5, 6, 8)]
CROSS_FIRST = [("c", "aggr", 6), ("c", "hard", 2), ("c", "long", 4)]; CROSS = [("b", "aggr", 13), ("c", "pref", 15), ("c", "long", 23)]
KIND = {"scroll": {"scroll_not_sent"}, "drag": {"drag_or_multiclick_not_sent"}, "args": {"type_without_text", "key_without_keys"}}
LINES = {"type_without_text": "Note: Your type call had no text. Nothing was typed.", "key_without_keys": "Note: Your key call had no keys. No key was pressed."}


def failed(kind, replies): return [k for k, v in replies.items() if KIND[kind] & set(faults(v))]


def complete(kind, reply):
    """Oracle: the failed call as it was announced."""
    if not KIND[kind] & set(faults(reply)): return reply
    if kind == "scroll": return corrected(reply, "S")
    if kind == "drag":       # a dragged selection to the end of the line; the end point is set by hand, a triple-click stays as it is
        return reply.rstrip() + "\n" + call("left_click_drag", "coordinate", "[690, 417]") if re.search(r"\bdrag\b", reply.lower()) else reply
    m = re.search(r"(?:Type|Press)\s+(['\"])(.+?)\1", reply); name, v = ("text", m[2]) if "type_without_text" in faults(reply) else ("keys", json.dumps([m[2].lower()]))
    return reply.replace("</parameter>\n</function>", f"</parameter>\n<parameter={name}>\n{v}\n</parameter>\n</function>")


def told(kind, replies):
    out = {}
    for k in failed(kind, replies):
        v = replies[k]
        if kind == "args": out[k] = next(LINES[f] for f in faults(v) if f in LINES)
        else:
            w = " and a ".join(a for a, _, ok in check(v) if not ok); sent = ", ".join(re.findall(r"<parameter=action>\s*(\w+)", v)) or "none"
            out[k] = f"Note: You announced a {w}, but the action you sent was {sent}. The {w} was not carried out."
    return out


def others(kind, replies):
    """As many steps as failed ones, but ones that did what they said: the latest first."""
    bad = failed(kind, replies); return [k for k in reversed(list(replies)) if k not in bad][:len(bad)]


def options(kind, arm):
    o = {}
    if arm in ("X", "PX", "L"): o["add"] = EX[kind]
    if arm == "S": o["history"] = lambda r: complete(kind, r)
    if arm == "F": o["lines"] = lambda R: told(kind, R)
    if arm in ("P", "PX"): o["drop"] = lambda R: failed(kind, R)
    if arm == "L": o["drop"] = lambda R: others(kind, R)
    return o


def plan(model):
    if model == "qwen35":
        for s in SCROLL: yield from (("scroll", s, a) for a in ("O", "F", "P", "PX", "L"))
        for s in CONTROL + WORKS: yield "check", s, "X"
        for s in DRAG: yield from (("drag", s, a) for a in ("O", "S", "PX"))
    else:
        for s in ARGS_FIRST: yield from (("args_first", s, a) for a in ("O", "X"))
        for s in ARGS: yield from (("args", s, a) for a in ("O", "X", "S", "F", "P", "PX", "L"))
        for s in CROSS_FIRST: yield "cross_first", s, "O"
        for s in CROSS: yield from (("cross", s, a) for a in ("O", "S"))


def outcome(where, r):
    """good: the announced action is sent completely; fail: the failure under study again; other: something else"""
    f = set(faults(r["reply"]))
    if r["label"] == "cut_off" or not r["code"]: return "invalid"
    if where.startswith("args"):
        return "fail" if f & KIND["args"] else "good" if {"type", "key"} & set(r["sent"]) else "other"
    if where == "drag": return "fail" if f & KIND["drag"] else "good" if {"left_click_drag", "triple_click"} & set(r["sent"]) else "other"
    return "good" if good(r) else "wrong_direction" if r["label"] == "scroll" else "fail" if "scroll_not_sent" in f else "other"


def main(cache, start, out, stop, model):
    from alias_run import fix
    R = Replay(cache, start, "qwen/qwen3.5-9b") if model == "qwen35" else Replay(cache, start, "qwen/qwen3-vl-8b", "2026-12-30", fix)
    out = Path(out).resolve(); os.chdir(out.parent); rows = [json.loads(x) for x in out.read_text().splitlines()] if out.exists() else []
    have = {(r["model"], r["set"], (r["run"], r["task"], r["step"]), r["arm"]): r for r in rows}
    for where, s, arm in plan(model):
        if (model, where, s, arm) in have: continue
        base = have.get((model, where, s, "O"))
        if arm != "O" and base and base["outcome"] != "fail" and where != "cross": continue       # the state does not show the failure
        ok, h, m = safe()
        if h == 2: time.sleep(15); ok, h, m = safe()
        if not ok or time.strftime("%H%M") >= stop: print("STOP heat", h, "mem", m, time.strftime("%T"), flush=True); return
        kind = where.split("_")[0]; kind = {"check": "scroll", "cross": "scroll"}.get(kind, kind)
        row = {"model": model, "set": where, "arm": arm, "heat": h, "mem": m, **R.ask(*s, **options(kind, arm))}; row["outcome"] = outcome(where, row); have[model, where, s, arm] = row
        with open(out, "a") as f: f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(time.strftime("%T"), where, *s, arm, row["outcome"], row["sent"], row["amounts"], "dropped", row["dropped_steps"], row["usage"]["s"], "s prompt", row["usage"]["prompt_tokens"], row["recorded_prompt_tokens"], row["same_as_recorded"] if arm == "O" else "", flush=True)
    print("DONE", flush=True)


def table(rows):
    T = {}
    bad = {(r["model"], r["set"], r["run"], r["task"], r["step"]) for r in rows if r["arm"] == "O" and r["outcome"] == "fail"}
    for r in rows:
        if r["set"] not in ("check", "cross", "cross_first") and (r["model"], r["set"], r["run"], r["task"], r["step"]) not in bad: continue
        t = T.setdefault((r["model"], r["set"], r["arm"]), {}); t[r["outcome"]] = t.get(r["outcome"], 0) + 1
    return T


def decide(T):
    """Rule fixed in docs/D49_PROTOCOL.md before any reply was seen."""
    share = lambda m, w, a: (T.get((m, w, a), {}).get("good", 0) / n if (n := sum(T.get((m, w, a), {}).values())) >= 8 else None)
    out = {}
    s = share("qwen3vl", "args", "S"); out["history effect beyond scrolls"] = "INCONCLUSIVE" if s is None else "SUPPORTED" if s >= .7 else "NOT SUPPORTED" if s < .3 else "INCONCLUSIVE"
    for m, w in (("qwen35", "scroll"), ("qwen3vl", "args")):
        for a in ("F", "P", "PX"):
            x, l = share(m, w, a), share(m, w, "L")
            out[f"{m} {w} {a}"] = "INCONCLUSIVE" if x is None or l is None else "FIX CANDIDATE" if x >= .7 and x - l >= .5 else "NO-GO" if x < .3 else "INCONCLUSIVE"
    return out


if __name__ == "__main__":
    if sys.argv[1] == "--count":
        T = table([json.loads(x) for x in Path(sys.argv[2]).read_text().splitlines()])
        for k, v in T.items(): print(*k, json.dumps(v))
        print(json.dumps(decide(T), indent=1))
    else: main(*sys.argv[1:])
