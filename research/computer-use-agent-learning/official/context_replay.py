"""D48: recorded states asked again with different context. No VM. Every state is rebuilt from a saved run; the official agent builds
the request and the official parser reads the reply. Arms:
  A original prompt and history     B plus one worked scroll example     C plus a scroll instruction without example
  D corrected history (S of D47)    E plus a worked example of the same length that does not scroll
usage: HARNESS=...: context_replay.py CACHE START.png OUT.jsonl STOP_HHMM PART...     PART: confirm control dev vary
       context_replay.py --count OUT.jsonl [D47.jsonl]"""
import json, os, re, sys, time
from pathlib import Path
from format_replay import STATES, classify, q_image, safe
from history_replay import corrected

RUNS = {"c": "mypcbench-d45/runs/control", "f": "mypcbench-d45/runs/feedback", "b": "mypcbench-d44/runs/base25", "x": "mypcbench-d44/d43/alias-xml", "y": "mypcbench-d44/d43/alias-120s-typing"}
T = {"aggr": "aggregation-f004", "hard": "hard_app-f007", "long": "long_horizon-f006", "pref": "preference_inference-f023", "retr": "retrieval-f032", "cont": "contradiction-f024", "cua": "cua_only-f011", "r009": "retrieval-f009", "s012": "situated_action-f012"}
# never used in the prompt tests of D44, D46 or D47. First announced scroll of a run, nothing to imitate:
FIRST = [("c", "aggr", 6), ("c", "hard", 2), ("c", "long", 4), ("c", "pref", 6), ("f", "aggr", 9), ("b", "aggr", 3), ("b", "pref", 15)]
LATER = [("b", "aggr", 8), ("b", "aggr", 13), ("b", "aggr", 17), ("b", "hard", 18), ("b", "long", 18), ("f", "pref", 13), ("f", "hard", 12)]
CONTROL = [("c", "cont", 10), ("c", "cont", 15), ("c", "retr", 13), ("c", "retr", 16), ("c", "cua", 20), ("c", "cua", 23), ("c", "aggr", 9), ("c", "long", 10), ("c", "pref", 12), ("f", "retr", 14)]
WORKS = [("c", "retr", 6), ("f", "cont", 21), ("f", "long", 12)]                 # a scroll was announced and sent
SHORT = {v: k for k, v in T.items()}
DEV = [("c", SHORT[t], s) for t, s in STATES]


def call(action, name, value): return f"<tool_call>\n<function=computer_use>\n<parameter=action>\n{action}\n</parameter>\n<parameter={name}>\n{value}\n</parameter>\n</function>\n</tool_call>"


ADD = {"B": "\n\nExample of a step that scrolls:\nAction: Move the mouse to the middle of the page and scroll down.\n\n" + call("mouse_move", "coordinate", "[500, 500]") + "\n" + call("scroll", "pixels", "-4"),
       "C": "\n\nTo scroll a part of the screen, send two tool calls in the same response: first mouse_move to the middle of that part, then scroll with pixels. Negative pixels scroll down, positive pixels scroll up. A mouse_move alone does not scroll.",
       "E": "\n\nExample of a step that selects text:\nAction: Click on the middle of the text field and select its text.\n\n" + call("left_click", "coordinate", "[500, 500]") + "\n" + call("key", "keys", '["ctrl", "a"]')}


def notes(run_dir):
    """The feedback lines the model saw in a D45 feedback run."""
    f = run_dir.with_suffix(".effect")
    return {e["step"]: e["shown"] for e in map(json.loads, f.read_text().splitlines()) if e["shown"]} if f.is_file() else {}


class Replay:
    def __init__(self, cache, start, model="qwen/qwen3.5-9b", day="2026-12-31", repair=lambda reply: reply):
        from alias_run import log_usage, pin_date
        sys.path.insert(0, os.environ["HARNESS"]); self.usage = log_usage(None); pin_date(day)
        from agents import qwen_cua as q
        from feedback import add_notes
        self.q, self.cache, self.start = q, Path(cache), Path(start).read_bytes()
        self.agent = q.QwenOSWorldAgent(model=model, enable_bash=True, env=object())._inner; inner = self.agent.call_llm
        def request(payload, m):
            part = payload["messages"][0]["content"][0]; part["text"] += self.add; add_notes(payload["messages"], self.notes)
            payload["temperature"] = self.temperature; r = repair(inner(payload, m)); self.reasoning = self.agent._last_reasoning; return r
        self.agent.call_llm = request

    def ask(self, run, task, step, add="", history=lambda reply: reply, temperature=0.0, show_notes=True, drop=lambda replies: (), lines=lambda replies: {}):
        """drop: earlier steps left out of the request together with their screen; lines: {step: line shown next to the screen after it}"""
        d = self.cache / RUNS[run] / T[task]; R, I = {}, self.agent
        for r in map(json.loads, (d / "traj.jsonl").read_text().splitlines()): R[r["step_num"]] = r
        shot = lambda k: (d / R[k]["screenshot_file"]).read_bytes() if k else self.start
        I.reset(); self.add, self.temperature = add, temperature; self.notes = notes(d) if run == "f" and show_notes else {}
        before = {k: R[k]["response"] for k in range(1, step)}; out = set(drop(before)); new = lines(before)
        kept = [k for k in before if k not in out]; self.notes = {**{kept.index(k) + 1: v for k, v in self.notes.items() if k in kept}, **{kept.index(k) + 1: v for k, v in new.items() if k in kept}}
        for k in kept:
            I.screenshots.append(q_image(self.q, shot(k - 1), I)); I._update_folding_state(len(I.screenshots))
            I.responses.append(history(R[k]["response"])); I.actions.append(""); I.reasonings.append("")
        reply, code = I.predict(json.loads((d / "rubric_bundle.json").read_text())["task"]["instruction"], {"screenshot": shot(step - 1)}); u = self.usage[-1]
        f = d.with_suffix(".usage"); old = json.loads(f.read_text().splitlines()[step - 1]) if f.is_file() else {"prompt_tokens": None}
        return {"run": run, "task": task, "step": step, **classify(reply, code, u["finish"]), "code": code, "reply": reply, "reasoning": self.reasoning, "usage": u, "temperature": temperature,
                "dropped_steps": sorted(out), "recorded_prompt_tokens": old["prompt_tokens"], "same_as_recorded": reply == R[step]["response"], "recorded_sent": re.findall(r"<parameter=action>\s*(\w+)", R[step]["response"])}


def plan(parts):
    """(set, state, arm, sample). A comes first: a confirmation state counts only if A announces a scroll and sends the movement only."""
    for s in FIRST + LATER if "confirm" in parts else []:
        for a in "ABCE" + ("D" if s in LATER else ""): yield "first" if s in FIRST else "later", s, a, 0
    for name, S in (("control", CONTROL), ("works", WORKS)) if "control" in parts else []:
        for s in S:
            for a in "AB": yield name, s, a, 0
    for s in DEV if "dev" in parts else []:
        for a in "BCE": yield "dev", s, a, 0
    for n in (1, 2, 3) if "vary" in parts else []:
        for s in (FIRST[0], FIRST[2], FIRST[6]):
            for a in "AB": yield "vary", s, a, n


def main(cache, start, out, stop, *parts):
    R, out = Replay(cache, start), Path(out).resolve(); os.chdir(out.parent)
    rows = [json.loads(x) for x in out.read_text().splitlines()] if out.exists() else []
    key = lambda r: (r["set"], (r["run"], r["task"], r["step"]), r["arm"], r["sample"]); have = {key(r): r for r in rows}
    for where, s, arm, n in plan(parts):
        if (where, s, arm, n) in have: continue
        base = have.get((where, s, "A", n))
        if where in ("first", "later") and arm != "A" and base["label"] != "mouse_move_only": continue
        ok, h, m = safe()
        if h == 2: time.sleep(15); ok, h, m = safe()          # warm: a short pause before each call
        if not ok or time.strftime("%H%M") >= stop: print("STOP heat", h, "mem", m, time.strftime("%T"), flush=True); return
        row = {"set": where, "arm": arm, "sample": n, "heat": h, "mem": m, **R.ask(*s, add=ADD.get(arm, ""), history=(lambda x: corrected(x, "S")) if arm == "D" else (lambda x: x), temperature=0.7 if n else 0.0)}
        have[where, s, arm, n] = row
        with open(out, "a") as f: f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(time.strftime("%T"), where, *s, arm, n, row["label"], row["sent"], row["amounts"], row["usage"]["s"], "s", "prompt", row["usage"]["prompt_tokens"], row["recorded_prompt_tokens"], row["same_as_recorded"] if arm == "A" else "", flush=True)
    print("DONE", flush=True)


def good(r): return r["label"] == "scroll" and r["direction_ok"] is not False


def rate(rows, sets, arm, keep=None):
    x = [r for r in rows if r["set"] in sets and r["arm"] == arm and (keep is None or (r["run"], r["task"], r["step"]) in keep)]
    return sum(map(good, x)), len(x)


def decide(rows):
    """Rule fixed in docs/D48_PROTOCOL.md before any reply was seen."""
    valid = {(r["run"], r["task"], r["step"]) for r in rows if r["set"] in ("first", "later") and r["arm"] == "A" and r["label"] == "mouse_move_only"}
    b, n = rate(rows, ("first", "later"), "B", valid); f, nf = rate(rows, ("first",), "B", valid); dev, nd = rate(rows, ("dev",), "B")
    pair = {}
    for r in rows:
        if r["set"] in ("control", "works"): pair.setdefault((r["set"], r["run"], r["task"], r["step"]), {})[r["arm"]] = r
    P = {k: p for k, p in pair.items() if len(p) == 2}
    harm = sum((p["B"]["sent"] != p["A"]["sent"] or not p["B"]["code"]) if k[0] == "control" else good(p["A"]) and not good(p["B"]) for k, p in P.items())
    out = {"valid_states": n, "B": b, "first": [f, nf], "dev": [dev, nd], "control_pairs": len(P), "control_changed": harm}
    if n < 8 or nf < 4 or len(P) < 10: v = "INCONCLUSIVE"
    elif b >= .7 * n and f >= .6 * nf: v = "FIX CANDIDATE" if harm <= 2 else "INCONCLUSIVE"
    elif b < .3 * n: v = "DEVELOPMENT-SET EVIDENCE" if nd and dev >= .7 * nd else "NO-GO"
    else: v = "INCONCLUSIVE"
    return {"verdict": v, **out}


def table(rows):
    valid = {(r["run"], r["task"], r["step"]) for r in rows if r["set"] in ("first", "later") and r["arm"] == "A" and r["label"] == "mouse_move_only"}
    for where in ("first", "later", "dev", "control", "works", "vary"):
        for a in "ABCDE":
            x = [r for r in rows if r["set"] == where and r["arm"] == a and (where not in ("first", "later") or (r["run"], r["task"], r["step"]) in valid)]
            if x: yield {"set": where, "arm": a, "n": len(x), "announced": sum(r["announced_scroll"] for r in x), "good_scroll": sum(map(good, x)), "wrong_direction": sum(r["direction_ok"] is False for r in x),
                         "parser_lost": sum(r["label"] == "dropped_by_parser" for r in x), "move_only": sum(r["label"] == "mouse_move_only" for r in x), "other": sum(r["label"] == "other_action" for r in x),
                         "invalid": sum(r["label"] in ("invalid", "invalid_scroll", "cut_off") for r in x), "amounts": [v for r in x for v in r["amounts"]]}


if __name__ == "__main__":
    if sys.argv[1] == "--count":
        rows = [json.loads(x) for x in Path(sys.argv[2]).read_text().splitlines()]
        for t in table(rows): print(json.dumps(t))
        print(json.dumps(decide(rows)))
    else: main(*sys.argv[1:])
