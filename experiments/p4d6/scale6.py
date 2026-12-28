"""P4-D6 Phase B (docs/P4D6_PROTOCOL.md section 4): P4-D5 scale5.py segments B1-B7 unchanged, on Qwen3-VL-8B, with
the frozen Phase A KV estimator (D2) and transient T2k in the growth projection; B6 skipped if Phase A found the
batched path unsupported (D11).

  EPY experiments/p4d6/scale6.py <out.json> [--smoke]     (only through experiments/p4d6/run_p4d6.sh)
"""
import math
import os
import sys

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import env6  # noqa: E402

env6.patch()
import scale5  # noqa: E402  (sets the 512 MiB limit before any model exists)

P = env6.params()
scale5.kv_mb_est = lambda L: env6.kv_mb_est(L, P)
scale5.TRANSIENT_MB = float(math.ceil(P["t2k_mb"]))
if not P["batched_ok"]:
    scale5.B6 = []

if __name__ == "__main__":
    scale5.main()
