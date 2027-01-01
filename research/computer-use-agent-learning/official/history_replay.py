"""D47: does the model send the scroll it announces once its history holds no announced scroll that was not sent?
Same recorded states, official prompt, builder and parser as version A of D46 (format_replay.py); only earlier replies in the request differ.
  R  recorded history, unchanged
  S  such a reply also holds the scroll call it announced, after the movement
  T  the call stays as sent, the text no longer claims a scroll
usage: HARNESS=...:  history_replay.py RUNS_DIR OUT.jsonl PASSES STOP_HHMM      history_replay.py --count OUT.jsonl"""
import json, re, sys
from pathlib import Path
from format_replay import STATES, replay, table
from mismatch import check

NUM = {"three": 3, "five": 5}


def unsent(reply): return any(k == "scroll" and not ok for k, _, ok in check(reply))


def amount(text):
    """Announced amount, 5 if none is given; negative is down, as in pyautogui."""
    m = re.search(r"scroll \w+ (?:by )?(\d+|three|five)\b", text, re.I); n = int(NUM.get(m[1], m[1])) if m else 5
    return n if re.search(r"scroll up", text, re.I) else -n


def corrected(reply, arm):
    if arm == "R" or not unsent(reply): return reply
    text, call = reply.split("<tool_call>", 1)
    if arm == "S":
        return reply.rstrip() + f"\n<tool_call>\n<function=computer_use>\n<parameter=action>\nscroll\n</parameter>\n<parameter=pixels>\n{amount(text)}\n</parameter>\n</function>\n</tool_call>"
    new = re.sub(r" and scroll\b[^\n]*", ".", text); new = re.sub(r"Action: Scroll \w+ in the (.*?) to reveal[^\n]*", r"Action: Move the mouse to the \1.", new)
    assert "scroll" not in new.lower(), text
    return new + "<tool_call>" + call


def decide(rows):
    """Rule fixed in docs/D47_PROTOCOL.md before any reply was seen. One verdict per corrected history."""
    got = {}
    for r in rows: got.setdefault((r["pass"], r["arm"]), []).append(r["label"] == "scroll")
    full = [p for p in {r["pass"] for r in rows} if all(len(got.get((p, a), [])) == len(STATES) for a in "RST")]
    if not full or any(sum(got[p, "R"]) > 3 for p in full): return {"S": "INCONCLUSIVE", "T": "INCONCLUSIVE"}
    out = {}
    for a in "ST":
        gain, level = min(sum(got[p, a]) - sum(got[p, "R"]) for p in full), min(sum(got[p, a]) for p in full)
        out[a] = "SUPPORTED" if gain >= 5 and level >= 7 else "NOT SUPPORTED" if gain < 3 else "INCONCLUSIVE"
    return out


if __name__ == "__main__":
    if sys.argv[1] == "--count":
        rows = [json.loads(x) for x in Path(sys.argv[2]).read_text().splitlines()]
        for t in table(rows, "RST"): print(json.dumps(t))
        print(json.dumps(decide(rows)))
    else: replay(sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], "RST", corrected)
