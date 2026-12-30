"""Re-reads one-reply plans (arm DEC of the earlier study) in any JSON layout, the same way for reasoning on and off: python -m dm.lenient RUNS_OFF RUNS_ON
Collects every {"name", "args"} object after the last ``` json fence (or in the whole reply), executes them, grades the final state."""
import json
import re
import sys

from cual.env import Env, WRITES, grade
from cual.tasks import make


def calls(text):
    blocks = re.findall(r"```(?:json)?\s*(.*?)```", text, re.S)
    src, out = (blocks[-1] if blocks else text), []
    def walk(v):
        if isinstance(v, dict):
            if v.get("name") in WRITES:
                out.append((v["name"], v.get("args") or v.get("arguments") or {}))
            else:
                for x in v.values():
                    walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    i, dec = 0, json.JSONDecoder()
    while (m := re.compile(r"[\[{]").search(src, i)):
        try:
            v, i = dec.raw_decode(src, m.start())
            walk(v)
        except ValueError:
            i = m.start() + 1
    return out


def ok(r):
    f, s = r["task"].split(":")
    e = Env(make(f, int(s)))
    for n, a in calls(r["trace"][0]["say"]):
        e.call(n, a)
    return all(grade(e).values())


def main(off, on):
    A = {r["task"]: r for r in map(json.loads, open(off)) if r["arm"] == "DEC" and "gemma" in r["model"]}
    B = {r["task"]: r for r in map(json.loads, open(on)) if r["arm"] == "DEC" and "gemma" in r["model"]}
    ts = sorted(set(A) & set(B))
    row = lambda X: {"strict": sum(X[t]["ok"] for t in ts), "lenient": sum(X[t]["ok"] or ok(X[t]) for t in ts), "tokens": round(sum(X[t]["ct"] for t in ts) / len(ts))}
    d = {"tasks": len(ts), "off": row(A), "on": row(B), "on_only": [t for t in ts if ok(B[t]) and not (A[t]["ok"] or ok(A[t]))], "off_only": [t for t in ts if (A[t]["ok"] or ok(A[t])) and not (B[t]["ok"] or ok(B[t]))]}
    print(json.dumps(d))
    return d


if __name__ == "__main__":
    main(*sys.argv[1:])
