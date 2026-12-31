"""Model compatibility on recorded official screenshots (no VM needed). Asks through the official agent class.
usage: probe.py MODEL xml|json think|nothink SHOTS_DIR OUT.json [click,read,loop]    HARNESS=agent-harness dir
xml = the official agent, unmodified. json = the adapter in alias_run.py."""
import base64, json, logging, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).parent


def clicked(actions):
    """Position of the first click that would be executed, or None."""
    for a in actions:
        m = re.search(r"[cC]lick\(\s*(?:x=)?([\d.]+)\s*,\s*(?:y=)?([\d.]+)", str(a))
        if m: return float(m[1]), float(m[2])


def inside(p, box): return bool(p) and box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def same(a, b):
    p, q = clicked(a), clicked(b)
    return abs(p[0] - q[0]) < 15 and abs(p[1] - q[1]) < 15 if p and q else a == b


def main(model, fmt, think, shots, out, parts="click,read,loop"):
    os.environ.update(MYPCBENCH_QWEN_MAX_TOKENS=os.environ.get("MAXTOK", "2048"), MYPCBENCH_QWEN_IMAGE_MAX="8",
                      MYPCBENCH_QWEN_FOLD_SIZE="4", MYPCBENCH_QWEN_ENABLE_THINKING="1" if think == "think" else "0", OSWORLD_OPENAI_TIMEOUT="180")
    sys.path[:0] = [os.environ["HARNESS"], str(HERE)]
    import alias_run
    from agents import qwen_cua
    from openai import OpenAI
    log = alias_run.log_usage(None)
    A = qwen_cua._Qwen35VLPatched
    replay, real = [], A.call_llm
    A.call_llm = lambda self, p, m: replay.pop(0) if replay else real(self, p, m)
    if fmt == "json": alias_run.use_json(qwen_cua.Qwen35VLAgent)
    P = json.loads((HERE / "probes.json").read_text()); shots = Path(shots); rows = []

    def new(temp="0"):
        os.environ["MYPCBENCH_QWEN_TEMPERATURE"] = temp
        a = qwen_cua.QwenOSWorldAgent(model=model, enable_bash=True, env=None); a.reset(logging.getLogger("x")); return a

    def ask(a, text, png):
        t = time.time(); n = len(log)
        r, act = a.predict(text, {"screenshot": png})
        return {"reply": r, "actions": act, "s": round(time.time() - t, 1), "usage": log[n:]}

    def add(**r):
        rows.append(r); Path(out).write_text(json.dumps(rows, indent=1))
        print({k: v for k, v in r.items() if k not in ("reply", "usage")}, [u.get("completion_tokens") for u in r["usage"]], flush=True)

    if "click" in parts:
        for c in P["click"]:
            r = ask(new(), c["ask"], (shots / c["shot"]).read_bytes()); p = clicked(r["actions"])
            add(kind="click", ask=c["ask"], at=p, hit=inside(p, c["box"]), **r)
    if "read" in parts:
        cl = OpenAI()
        for c in P["read"]:
            url = "data:image/png;base64," + base64.b64encode((shots / c["shot"]).read_bytes()).decode(); t = time.time(); n = len(log)
            m = cl.chat.completions.create(model=model, temperature=0, max_tokens=1024, extra_body={"chat_template_kwargs": {"enable_thinking": think == "think"}},
                messages=[{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": c["ask"] + " Answer briefly."}]}])
            text = m.choices[0].message.content or ""
            add(kind="read", ask=c["ask"], hit=c["answer"].lower() in text.lower().replace(",", ""), reply=text, s=round(time.time() - t, 1), usage=log[n:])
    if "loop" in parts:   # does the model leave a recorded repetition, greedy and with sampling?
        for c in P["loop"]:
            d = shots / c["run"]; R = [json.loads(x) for x in (d / "traj.jsonl").read_text().splitlines()]
            task = json.loads((d / "rubric_bundle.json").read_text())["task"]["instruction"]; k = c["step"]
            for temp in ("0", "0.7", "0.7", "0.7"):
                a = new(temp); replay[:] = [x["response"] for x in R[:k - 1]]
                for n in range(k):
                    r = ask(a, task, (d / R[max(n - 1, 0)]["screenshot_file"]).read_bytes()); last = prev if n else []; prev = r["actions"]
                add(kind="loop", run=c["run"], temp=temp, repeats=same(last, r["actions"]), **r)


if __name__ == "__main__": main(*sys.argv[1:])
