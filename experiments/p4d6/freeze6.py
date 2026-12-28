"""P4-D6 freeze record (docs/P4D6_PROTOCOL.md section 10): the calibrated gap (sim6 on the Phase B data) and SHA-256 of
every P4-D6 module and every reused module. Written once, before the first section 5 / Phase C run.

  .venv/bin/python experiments/p4d6/freeze6.py
"""
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import env6  # noqa: E402
import sim6  # noqa: E402

FILES = ["experiments/p4d6/" + f for f in ("env6.py", "audit6.py", "params6.py", "scale6.py", "sim6.py", "pol6.py",
                                           "limit6.py", "fault6.py", "analyze6.py", "run_p4d6.sh", "freeze6.py")] + \
        ["experiments/p4d5/" + f for f in ("pol5.py", "wl5.py", "sim5.py", "analyze5.py", "common5.py", "fault5.py",
                                           "scale5.py")] + \
        ["experiments/p4d4/limit.py", "experiments/p4d4/wl4.py", "experiments/p4d4/analyze_limit.py",
         "experiments/p4d4/common4.py", "experiments/p4d3/analyze_alloc.py", "experiments/p4d1/kvdelta.py",
         "experiments/p4d2/detect.py", "results/p4d6/model_params.json", "results/p4d2/frozen.json"]
out_p = os.path.join(env6.ROOT, "results/p4d6/frozen.json")
if os.path.exists(out_p):
    sys.exit("frozen.json exists; refusing to overwrite")
g, table, pols = sim6.main()
rec = {"frozen_at": time.strftime("%Y-%m-%d %H:%M %Z"), "gap": g, "policies_phase_c": pols,
       "calibration": {str(k): {p: {kk: vv for kk, vv in v.items()} for p, v in row.items()} for k, row in table.items()},
       "sha256": {f: hashlib.sha256(open(os.path.join(env6.ROOT, f), "rb").read()).hexdigest() for f in FILES}}
json.dump(rec, open(out_p, "w"), indent=1)
print("frozen gap", g, "policies", pols)
