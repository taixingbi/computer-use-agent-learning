"""P4-D6: apply the frozen D2 / D3 rules (env6.fit_params) to the Phase A audit and write
results/p4d6/model_params.json. Runs once, after Phase A, before Phase B.

  .venv/bin/python experiments/p4d6/params6.py [results/p4d6/audit/audit.json]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import env6  # noqa: E402

src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(env6.ROOT, "results/p4d6/audit/audit.json")
a = json.load(open(src))
stop = []
if not (a["roundtrip"]["restore_ok"] and a["roundtrip"]["fp_equal"] and a["roundtrip"]["continuation_equal_recompute"]
        and a["roundtrip_delta"]["restore_ok"] and a["roundtrip_delta"]["fp_equal"]):
    stop.append("DeltaStore round trip not bit-exact: OFF arms may not run (protocol 3)")
if not a.get("recompute_bumps_version"):
    stop.append("D7 fix not effective")
p = env6.fit_params(a)
p["stop_flags"] = stop
if os.path.exists(env6.PARAMS_PATH):
    sys.exit(f"refusing to overwrite frozen {env6.PARAMS_PATH}")
json.dump(p, open(env6.PARAMS_PATH, "w"), indent=1)
print(json.dumps(p, indent=1))
