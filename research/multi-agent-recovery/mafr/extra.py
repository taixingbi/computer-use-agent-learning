"""Post-hoc control: a full restart that gets the same detector feedback as the selective arms (`full+fb`).

  python -m mafr.extra out.json runs.jsonl split
Runs are rebuilt from the response cache, so recorded and rebuilt states are identical (asserted).
"""
import json
import sys

from . import detect as D, engine as E, tasks as T
from .llm import LLM, MODEL
from .run import RETRY_T, det_cost, outcome


def main(out, path, split):
    llm = LLM(path.rsplit("/", 1)[0] + f"/cache_{MODEL.split('/')[-1]}.sqlite")
    res = {}
    for line in open(path):
        r = json.loads(line)
        if "recovery" not in r:
            continue
        t, seed = r["task"].rsplit("-", 1)
        task = T.make(t, int(seed), split)
        gold = E.gold_run(task)
        recs, _ = E.run_workflow(llm, task, r["fault"])
        assert {k: v["handoff"] for k, v in recs.items()} == {k: v["handoff"] for k, v in r["recs"].items()}, r["id"]
        o = {}
        for m in ("det", "both"):
            first = r["detect"]["first"][m]
            if first:
                fb = {first: D.reason(r["detect"], m, first)}
                o[m] = {**outcome(task, gold, *E.recover(llm, task, recs, None, "full", RETRY_T, 1, feedback=fb)), "feedback": fb, "detect_cost": det_cost(r["detect"], m)}
        res[r["id"]] = o
        json.dump(res, open(out, "w"), indent=0)
    for m in ("det", "both"):
        print(m, "full+fb ok", sum(v[m]["ok"] for v in res.values() if m in v), "of", len(res), "flagged", sum(m in v for v in res.values()), "new calls", llm.new_calls)


if __name__ == "__main__":
    main(*sys.argv[1:])
