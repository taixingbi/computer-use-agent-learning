"""Paired comparisons on one P2-A run: python scripts/p2a_paired.py results/p2a/test_final"""
import json, random, sys
from math import comb
from pathlib import Path
run = Path(sys.argv[1])
qa = {}
for l in open(run / "raw.jsonl"):
    r = json.loads(l)
    if r["type"] == "qa":
        qa[(r["method"], r["dialogue"], r["qi"])] = r["correct"]
keys = sorted({(d, q) for (_, d, q) in qa})
dialogues = sorted({d for d, _ in keys})


def exact_mcnemar(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


out = {}
PAIRS = [("M5", "M0"), ("M5", "M4"), ("M5", "M3"), ("M2", "M0"), ("M3", "M0"), ("M4", "M0"), ("M1", "M0"),
         ("M5u", "M5"), ("M2u", "M3"), ("M5u", "M0"), ("M2u", "M0"), ("M5u", "M2u")]
for a, bm in PAIRS:
    if not all((m, *keys[0]) in qa for m in (a, bm)):
        continue
    b = sum(qa[(a, *k)] and not qa[(bm, *k)] for k in keys)
    c = sum(qa[(bm, *k)] and not qa[(a, *k)] for k in keys)
    rng = random.Random(0)
    diffs = []
    for _ in range(5000):
        ds = [rng.choice(dialogues) for _ in dialogues]
        ks = [k for d in ds for k in keys if k[0] == d]
        diffs.append(sum(qa[(a, *k)] - qa[(bm, *k)] for k in ks) / len(ks))
    diffs.sort()
    out[f"{a}-{bm}"] = {"diff": (sum(qa[(a, *k)] for k in keys) - sum(qa[(bm, *k)] for k in keys)) / len(keys),
                        "ci95_dialogue_bootstrap": [diffs[125], diffs[4874]], "a_only": b, "b_only": c,
                        "mcnemar_exact_p": exact_mcnemar(b, c), "n": len(keys)}
(run / "paired.json").write_text(json.dumps(out, indent=1))
for k, v in out.items():
    print(f"{k}: diff={v['diff']:+.3f} CI=[{v['ci95_dialogue_bootstrap'][0]:+.3f},{v['ci95_dialogue_bootstrap'][1]:+.3f}] "
          f"discordant {v['a_only']}/{v['b_only']} p={v['mcnemar_exact_p']:.3f}")
