"""Second reading of arm C, no model: runs each program again with `for x in records[collection]` yielding records instead of ids, if it failed with
the documented layout. Many programs loop over records as if they were lists; this shows how much of arm C's result is that slip.
python -m dm.lenient_code RUNS"""
import collections
import json
import sys

from . import families, run, sandbox

PRE = """
class _L(dict):
    def __iter__(self):
        return iter(self.values())
def _w(solve):
    return lambda r: solve({c: _L(x) for c, x in r.items()})
"""


def second(r):
    f, s = r["task"].split(":")
    d = families.make(f, int(s))
    src = sandbox.code_of(r["text"])
    if not src:
        return False, "no program"
    v, err = sandbox.run("```python\n" + PRE.replace("_L", "ListLike").replace("_w", "wrap") + src + "\nsolve = wrap(solve)\n```", {c: {k: {"id": k, **x} for k, x in xs.items()} for c, xs in d.state.items()})
    g = d.grade(run.norm(v, d))
    return all(g.values()), err


if __name__ == "__main__":
    n = collections.defaultdict(lambda: [0, 0, 0])
    for r in map(json.loads, open(sys.argv[1])):
        if r["arm"] == "C":
            ok, err = (True, None) if r["ok"] else second(r)
            k = n[r["model"]]
            k[0] += 1; k[1] += r["ok"]; k[2] += ok
            print(r["task"], "as run:", r["ok"], r["error"], "| list-like:", ok, err)
    for m, (a, b, c) in n.items():
        print(m, f"programs {a}, correct as run {b}, correct with list-like records {c}")
