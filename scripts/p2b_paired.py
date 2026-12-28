"""Paired comparisons on the P2-B pilot (answerable questions): python scripts/p2b_paired.py results/p2b/pilot"""
import json, sys
from math import comb
from pathlib import Path
run = Path(sys.argv[1])
A = {}
for l in open(run / "answers.jsonl"):
    r = json.loads(l)
    A[(r["cond"], r["qid"])] = r
qids = sorted({q for (_, q) in A})
ans = [q for q in qids if not A[("rag", q)]["abs"]]
absq = [q for q in qids if A[("rag", q)]["abs"]]


def fb(q, key):   # struct_fb composed exactly as in p2b_analyze: struct unless it abstained, then rag
    s = A[("struct", q)]
    return A[("rag", q)][key] if s["abstained"] else s[key]


def get(c, q, key):
    return fb(q, key) if c == "struct_fb" else A[(c, q)][key]


def mcnemar(b, c):
    n = b + c
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


out = {}
for key in ("strict", "lenient"):
    for a, b in [("struct_fb", "rag"), ("struct_fb", "struct"), ("rag", "struct"), ("oracle", "rag"),
                 ("rag", "rag_full"), ("rag", "recent"), ("struct_fb", "oracle")]:
        x = sum(get(a, q, key) and not get(b, q, key) for q in ans)
        y = sum(get(b, q, key) and not get(a, q, key) for q in ans)
        out[f"{key}:{a}-{b}"] = {"diff": (x - y) / len(ans), "a_only": x, "b_only": y, "p": mcnemar(x, y), "n": len(ans)}
(run / "paired.json").write_text(json.dumps(out, indent=1))
for k, v in out.items():
    print(f"{k:28s} diff={v['diff']:+.3f} discordant {v['a_only']}/{v['b_only']} p={v['p']:.3f}")
