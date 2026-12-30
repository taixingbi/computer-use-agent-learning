"""Is the reward reliable? No model. python -m dm.reward RUNS SAMPLES OUT_JSON
1 every decision made by a model is carried out in the environment; its grade there must equal the direct grade
2 how often blind strategies are rewarded: a random candidate, a random candidate that meets all constraints but not the goal, each shortcut"""
import collections
import json
import os
import random
import sys

from cual.env import Env, grade

from . import families as F

load = lambda p: [json.loads(x) for x in open(p)] if os.path.exists(p) else []


def main(runs, samples, out):
    agree = n = 0
    for r in load(runs) + load(samples):
        if r["arm"] in ("B0", "O1", "O2") or r["decision"] is None:
            continue
        f, s = r["task"].split(":")
        d = F.make(f, int(s))
        v = frozenset(r["decision"]) if isinstance(r["decision"], list) else r["decision"]
        e = Env(d.task())
        try:
            for name, a in d.act(v):
                e.call(name, a)
        except KeyError:                                                # an id that does not exist cannot be carried out
            pass
        n += 1
        agree += all(grade(e).values()) == r["ok"]
    rnd, blind = random.Random(1), {}
    for f in F.FAMILIES:
        c = collections.Counter()
        for s in range(100):
            d = F.make(f, s)
            g = d.solve()
            if len(d.cands) > 1:
                c["random"] += rnd.choice(d.cands) == g
                ok = [x for x in d.cands if d.feasible(x)]
                c["random_among_allowed"] += rnd.choice(ok) == g
            for k, v in d.shortcuts.items():
                c[k] += v == g
        blind[f] = {k: f"{v}%" for k, v in c.items()}
    res = {"decisions_executed": n, "grades_agree": agree, "blind_strategies_rewarded": blind}
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
