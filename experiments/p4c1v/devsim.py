"""P4-C1-V development simulation check of the selected gate (protocol section 3.3, step 3). Dev seeds 1-20 only.

  python experiments/p4c1v/devsim.py HL256
"""
import importlib.util
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
spec = importlib.util.spec_from_file_location("p4c1v_design_ds", HERE / "design.py")
D = importlib.util.module_from_spec(spec); sys.modules["p4c1v_design_ds"] = D; spec.loader.exec_module(D)


def run(gate):
    res = {}
    for wl in D.WORKLOADS:
        rows = {"FIFO": [], "CA": [], "CG": [], "HG": []}
        for seed in range(1, 21):
            tr = D.make_trace(wl, seed)
            for p in rows:
                rows[p].append(D.summary(D.simulate(tr, p, tok_seed=seed, gate=gate if p == "HG" else None)))
        r = {p: [b["p95_a2ft"] / a["p95_a2ft"] for a, b in zip(rows["FIFO"], rows[p])] for p in ("CA", "CG", "HG")}
        res[wl] = {p: {"gm": math.exp(sum(map(math.log, v)) / len(v)), "worst": max(v)} for p, v in r.items()}
        for p in ("CG", "HG"):
            res[wl][p]["gate_share"] = sum(x["gate_share"] for x in rows[p]) / len(rows[p])
    keep = math.log(res["HS"]["HG"]["gm"]) / math.log(res["HS"]["CA"]["gm"])
    worst = max(res[w]["HG"]["worst"] for w in ("LS", "LN", "NZ", "MN"))
    out = {"gate": gate, "per_workload": res, "HS_retention_of_CA": keep, "worst_low_near_trace_ratio": worst,
           "pass": keep >= 0.95 and worst <= 1.02}
    p = ROOT / "results/p4c1v/dev/sim_dev.json"; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1))
    for wl, v in res.items():
        print(wl, {p: {k: round(x, 3) for k, x in d.items()} for p, d in v.items()})
    print("retention", round(keep, 3), "worst", round(worst, 3), "pass", out["pass"])


if __name__ == "__main__":
    run(sys.argv[1])
