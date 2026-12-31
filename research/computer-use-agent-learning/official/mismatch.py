"""How often does a reply announce one action and send another? Only actions whose name is unmistakable in the text are counted.
usage: mismatch.py RUNDIR...   (traj.jsonl from the official runner). No model, no judge."""
import json, re, sys
from pathlib import Path

# announced in the text -> actions that carry it out
SAY = {"scroll": (r"\bscroll(s|ing)?\b(?! ?bar)", {"scroll", "hscroll"}), "drag": (r"\bdrag\b", {"left_click_drag"}),
       "triple-click": (r"\btriple[- ]click", {"triple_click"}), "double-click": (r"\bdouble[- ]click", {"double_click"}),
       "type": (r"^action: type\b", {"type"})}


def check(reply):
    """[(announced, sent actions, carried out?)]"""
    head = " ".join(reply.split("<tool_call>")[0].lower().split()); sent = re.findall(r"<parameter=action>\s*(\w+)", reply)
    return [(k, sent, bool(set(sent) & ok)) for k, (pat, ok) in SAY.items() if re.search(pat, head)]


def run(d):
    R = [json.loads(x)["response"] for x in (Path(d) / "traj.jsonl").read_text().splitlines()]; out = {}
    for i, r in enumerate(R, 1):
        for k, sent, ok in check(r):
            x = out.setdefault(k, {"announced": 0, "not_sent": 0, "steps": []}); x["announced"] += 1
            if not ok: x["not_sent"] += 1; x["steps"].append(i)
    return {"run": f"{Path(d).parent.name}/{Path(d).name}", "steps": len(R), "bash_calls": sum("<function=bash>" in r for r in R), **out}


if __name__ == "__main__":
    for d in sys.argv[1:]: print(json.dumps(run(d)))
