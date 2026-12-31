"""Does one sentence in the prompt make the model send the scroll it announces? Replays recorded runs up to a step where the
reply said "scroll" but held no scroll action, and asks again. No VM needed. Same replies in the history for both variants.
usage: scrolltest.py MODEL OUT.json MAX_STATES RUNDIR...      HARNESS=agent-harness dir; settings as in run.sh"""
import json, logging, os, re, sys
from pathlib import Path

HINT = ("\n- Moving the mouse does not scroll. To scroll, send the `scroll` action itself (negative pixels = down). It acts where the "
        "pointer is, so if the pointer is already over the area, do not move it again.")


def says_only(reply):
    """The text announces a scroll and no action in the reply scrolls."""
    head = reply.split("<tool_call>")[0].lower()
    return "scroll" in head and not re.search(r"<parameter=action>\s*h?scroll", reply)


def scrolls(actions): return any(".scroll(" in str(a) for a in actions)


def states(runs, limit):
    """All announced-only scrolls, thinned evenly to the limit."""
    S = [(str(d), i) for d in runs for i, l in enumerate((Path(d) / "traj.jsonl").read_text().splitlines()) if says_only(json.loads(l)["response"])]
    return S if len(S) <= limit else [S[int(k * len(S) / limit)] for k in range(limit)]


def main(model, out, limit, *runs):
    os.environ.update(MYPCBENCH_QWEN_MAX_TOKENS="2048", MYPCBENCH_QWEN_IMAGE_MAX="8", MYPCBENCH_QWEN_FOLD_SIZE="4", OSWORLD_OPENAI_TIMEOUT="300")
    sys.path.insert(0, os.environ["HARNESS"])
    from agents import qwen_cua
    A = qwen_cua._Qwen35VLPatched; real = A.call_llm; replay, hint = [], [False]

    def call(self, p, m):
        if replay: return replay.pop(0)
        if hint[0]:
            part = next(x for x in p["messages"][0]["content"] if x["type"] == "text"); part["text"] += HINT
        return real(self, p, m)
    A.call_llm = call; rows = []
    for d, i in states(runs, int(limit)):
        d = Path(d); R = [json.loads(x) for x in (d / "traj.jsonl").read_text().splitlines()]
        task = json.loads((d / "rubric_bundle.json").read_text())["task"]["instruction"]
        for h in (False, True):
            a = qwen_cua.QwenOSWorldAgent(model=model, enable_bash=True, env=None); a.reset(logging.getLogger("x"))
            replay[:] = [x["response"] for x in R[:i]]; hint[0] = h
            for n in range(i + 1):   # the screen shown at a step is the one saved after the step before
                r, act = a.predict(task, {"screenshot": (d / R[max(n - 1, 0)]["screenshot_file"]).read_bytes()})
            rows.append({"run": d.name, "step": i + 1, "hint": h, "scrolls": scrolls(act), "says_only": says_only(r), "actions": act, "reply": r})
            Path(out).write_text(json.dumps(rows, indent=1)); print(d.name, i + 1, h, rows[-1]["scrolls"], [str(x)[:60] for x in act], flush=True)
    for h in (False, True):
        q = [r for r in rows if r["hint"] == h]; print("hint" if h else "official", sum(r["scrolls"] for r in q), "of", len(q), "scroll")


if __name__ == "__main__": main(*sys.argv[1:])
