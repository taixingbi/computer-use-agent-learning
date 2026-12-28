"""P4-D6 gap calibration (docs/P4D6_PROTOCOL.md D4): the frozen P4-D5 rule (sim5.calibrate) with the D2 estimator,
OFF-H among the policies if it runs (D3), and the widened grid {2, ..., 6, 8, 10, 12} s (fallback 12 s); dev seed 100.

  .venv/bin/python experiments/p4d6/sim6.py [--scale results/p4d6/scale/scale.json]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import env6  # noqa: E402
import sim5  # noqa: E402
import wl5  # noqa: E402

DEV_SEED = 100
GAPS6 = [2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0]


def install(P):
    wl5.kv_mb_est = lambda L: env6.kv_mb_est(L, P)
    sim5.GAPS = list(GAPS6)
    pols = ["UNB", "CAP6", "LRU512", "OFF512"]
    if P["off_h_runs"]:
        sim5.POLS["OFFH"] = (None, float(P["b_h_mb"]), True)
        pols.append("OFFH")
    return pols


def main():
    a = sys.argv
    sp = a[a.index("--scale") + 1] if "--scale" in a else os.path.join(env6.ROOT, "results/p4d6/scale/scale.json")
    P = env6.params()
    pols = install(P)
    g, table = sim5.calibrate(json.load(open(sp)), DEV_SEED, "WA", tuple(pols))
    for gap, row in table.items():
        print(gap, {p: (round(v["util"], 2), v["misses"], v["offloads"]) for p, v in row.items()})
    print("chosen gap", g)
    return g, table, pols


if __name__ == "__main__":
    main()
