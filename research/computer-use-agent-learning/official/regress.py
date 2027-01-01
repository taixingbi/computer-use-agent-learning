"""D49 addendum: does the revised intervention still send scrolls, and in the right direction? Recorded states, Qwen 3.5 9B, no VM.
  N revised: clean_history.py (narrower removal, example E, one sentence on the sign)     PX as in D49 (no such sentence)
  first (D50 part 3): first announced scrolls of a run, used before in D48, with the text of N and the history as recorded
usage: HARNESS=...: regress.py CACHE START.png OUT.jsonl STOP_HHMM [first]       regress.py --count OUT.jsonl"""
import json, os, sys, time
from pathlib import Path
from clean_history import TEXT, removable
from context_replay import ADD, FIRST, Replay, WORKS, good
from format_replay import safe

UP = [("c", "pref", 13), ("c", "pref", 20), ("c", "pref", 25), ("f", "pref", 11), ("f", "pref", 18), ("f", "pref", 22), ("c", "retr", 7)]
DOWN = [("c", "aggr", 20), ("c", "hard", 8), ("c", "long", 6), ("c", "long", 8), ("c", "long", 12), ("f", "aggr", 12), ("f", "aggr", 21), ("f", "hard", 3), ("f", "hard", 16), ("f", "long", 13)]
PLAIN = [("c", "cont", 5), ("c", "cont", 20), ("c", "retr", 3), ("c", "retr", 20), ("c", "cua", 3), ("c", "cua", 10), ("c", "hard", 10), ("c", "hard", 20)]


def plan(first=False):
    if first: yield from (("first", s, "T") for s in FIRST); return
    for n, S in (("up", UP), ("down", DOWN), ("used", WORKS), ("plain", PLAIN)):
        for s in S:
            yield n, s, "N"
            if n == "up": yield n, s, "PX"


def main(cache, start, out, stop, *first):
    R, out = Replay(cache, start), Path(out).resolve(); os.chdir(out.parent)
    rows = [json.loads(x) for x in out.read_text().splitlines()] if out.exists() else []; have = {(r["set"], (r["run"], r["task"], r["step"]), r["arm"]) for r in rows}
    for where, s, arm in plan(bool(first)):
        if (where, s, arm) in have: continue
        ok, h, m = safe()
        if h == 2: time.sleep(15); ok, h, m = safe()
        if not ok or time.strftime("%H%M") >= stop: print("STOP heat", h, "mem", m, time.strftime("%T"), flush=True); return
        row = {"set": where, "arm": arm, "heat": h, "mem": m, **R.ask(*s, add=ADD["E"] if arm == "PX" else TEXT, drop=(lambda R: ()) if arm == "T" else removable, show_notes=False)}
        with open(out, "a") as f: f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(time.strftime("%T"), where, *s, arm, row["label"], row["sent"], row["amounts"], row["direction_ok"], "recorded", row["recorded_sent"], "left out", len(row["dropped_steps"]), row["usage"]["s"], "s |", " ".join(row["reply"].split("<tool_call>")[0].split())[-110:], flush=True)
    print("DONE", flush=True)


def decide(rows):
    """Rule fixed in docs/D50_PROTOCOL.md, part 1, before any reply was seen."""
    N = [r for r in rows if r["arm"] == "N"]; new = [r for r in N if r["set"] in ("up", "down")]; plain = [r for r in N if r["set"] == "plain"]
    sent = [r for r in N if r["label"] == "scroll"]; wrong = [r for r in sent if r["direction_ok"] is False]
    harm = [r for r in plain if r["label"] in ("cut_off", "invalid", "invalid_scroll", "dropped_by_parser") or removable({1: r["reply"]}) or r["direction_ok"] is False]
    out = {"new_states": len(new), "good": sum(map(good, new)), "scrolls_sent": len(sent), "wrong_direction": len(wrong), "same_failure": sum(bool(removable({1: r["reply"]})) for r in new),
           "plain": len(plain), "plain_harmed": len(harm), "plain_action_changed": sum(r["sent"] != r["recorded_sent"] for r in plain),
           "PX_up": [sum(good(r) for r in rows if r["arm"] == "PX"), sum(r["direction_ok"] is False for r in rows if r["arm"] == "PX"), sum(r["arm"] == "PX" for r in rows)]}
    full = len(new) == len(UP + DOWN) and len(plain) == len(PLAIN)
    out["deploy"] = "INCOMPLETE" if not full else bool(out["good"] >= .7 * len(new) and len(wrong) <= 1 and len(harm) <= 1)
    return out


if __name__ == "__main__":
    if sys.argv[1] == "--count": print(json.dumps(decide([json.loads(x) for x in Path(sys.argv[2]).read_text().splitlines()]), indent=1))
    else: main(*sys.argv[1:])
