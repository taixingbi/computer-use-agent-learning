"""D49: which failures do the recorded runs hold? Counts from saved replies only, no model.
usage: audit.py RUNSET_DIR...      (each holds TASK/traj.jsonl)"""
import json, re, sys
from pathlib import Path
from mismatch import check

NEEDS = {"type": "text", "answer": "text", "key": "keys", "scroll": "pixels", "hscroll": "pixels", "left_click": "coordinate", "mouse_move": "coordinate", "double_click": "coordinate",
         "triple_click": "coordinate", "right_click": "coordinate", "left_click_drag": "coordinate", "wait": None, "terminate": None}
KINDS = ("scroll_not_sent", "drag_or_multiclick_not_sent", "type_without_text", "key_without_keys", "other_argument_missing", "unknown_action", "no_valid_call", "same_call_again", "ended_with_success")


def faults(reply, before=None):
    """Kinds of failure in one reply. before: the tool calls of the previous reply."""
    out = [("scroll_not_sent" if k == "scroll" else "drag_or_multiclick_not_sent") for k, _, ok in check(reply) if not ok and k != "type"]
    calls = re.findall(r"<tool_call>(.*?)</tool_call>", reply, re.S)
    for c in calls:
        if "<function=bash>" in c: continue
        p = {k: v.strip() for k, v in re.findall(r"<parameter=([^>]+)>\s*(.*?)\s*</parameter>", c, re.S)}; a = p.get("action")
        if a is None: out.append("no_valid_call"); continue
        if a not in NEEDS: out.append("unknown_action"); continue
        n = NEEDS[a]
        if n and p.get(n) in (None, "", "[]"): out.append({"type": "type_without_text", "key": "key_without_keys"}.get(a, "other_argument_missing"))
        if a == "terminate" and p.get("status") != "failure": out.append("ended_with_success")
    if not calls: out.append("no_valid_call")
    if before and norm(reply) == before: out.append("same_call_again")
    return sorted(set(out))


def norm(reply): return re.sub(r"\s+", "", "".join(re.findall(r"<tool_call>.*?</tool_call>", reply, re.S)))


def audit(d):
    n = dict.fromkeys(("runs", "steps") + KINDS, 0); where = {}
    for f in sorted(Path(d).glob("*/traj.jsonl")):
        S = {}
        for r in map(json.loads, f.read_text().splitlines()): S.setdefault(r["step_num"], r["response"])
        if not S: continue
        n["runs"] += 1; last = None
        for k, v in sorted(S.items()):
            n["steps"] += 1
            for x in faults(v, last): n[x] += 1; where.setdefault(x, {}).setdefault(f.parent.name, []).append(k)
            last = norm(v)
    return n, where


if __name__ == "__main__":
    for d in sys.argv[1:]:
        n, w = audit(d); print(f"{Path(d).parent.name}/{Path(d).name}", json.dumps(n)); print("   ", json.dumps({k: {t: len(s) for t, s in v.items()} for k, v in w.items()}))
