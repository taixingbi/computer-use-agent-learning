"""D45: what does the agent do right after a step without effect? Compares runs with and without the feedback line.
usage: reaction.py RUNS_DIR...   (TASK.effect and TASK/traj.jsonl). No model, no judge."""
import json, re, sys
from pathlib import Path


def react(effects, sent):
    """effects: rows of a .effect file; sent: {step: the tool call as sent}. Only steps whose next step was checked too."""
    E = {e["step"]: e for e in effects}; r = dict.fromkeys(("no_effect", "next_no_effect", "next_same_call", "scroll_not_sent", "then_scroll_sent", "then_announced_again"), 0)
    for n, e in E.items():
        if not e["no_effect"] or n + 1 not in E: continue
        x = E[n + 1]; r["no_effect"] += 1; r["next_no_effect"] += x["no_effect"]; r["next_same_call"] += sent[n] == sent[n + 1]
        if "scroll" in e["announced_not_sent"]:
            r["scroll_not_sent"] += 1; r["then_scroll_sent"] += bool({"scroll", "hscroll"} & set(x["sent"])); r["then_announced_again"] += "scroll" in x["announced_not_sent"]
    return r


def calls(d): return {r["step_num"]: re.sub(r"\s+", "", "".join(re.findall(r"<tool_call>.*?</tool_call>", r["response"], re.S))) for r in map(json.loads, (d / "traj.jsonl").read_text().splitlines())}


if __name__ == "__main__":
    for d in map(Path, sys.argv[1:]):
        T = {}
        for f in sorted(d.glob("*.effect")):
            r = react([json.loads(x) for x in f.read_text().splitlines()], calls(d / f.stem)); T = {k: T.get(k, 0) + v for k, v in r.items()}
        print(d.name, json.dumps(T))
