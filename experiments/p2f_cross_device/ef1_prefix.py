"""E-F1: prefix-reuse generalization. Reuses scripts/p2c_prefix.py unchanged in its inputs (same seeds, same
16K prompts, same scenarios) with two P2-F settings:
  * measured requests use max_tokens=1, so TTFT is holdback-free (P2-C report §5) and comparable across devices;
  * a cache-eviction scenario (k = 0,1,2,4,8 intervening 8K contexts) and held-out sweeps at 4K and 8K
    (ratios 0/50/90 %) used only to validate the TTFT cost model fitted on the 16K sweep.
Writes results/p2f/<device>/ef1/raw_{sweep,heldout_4k,heldout_8k,scenarios,eviction}.jsonl.
Prefix reuse remains inferred from TTFT: LM Studio exposes no cache-hit counter.

python experiments/p2f_cross_device/ef1_prefix.py --device macbook_air_m5 [--phase smoke|full] [--parts ...]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_config, load_script, mon, out_dir, preflight  # noqa: E402

REPS = {"smoke": {"sweep": 2, "heldout": 1, "scenarios": 1, "eviction": 1},
        "full": {"sweep": 10, "heldout": 5, "scenarios": 10, "eviction": 3}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", required=True, choices=["macbook_air_m5", "mac_mini"])
    ap.add_argument("--phase", default="smoke", choices=["smoke", "full"])
    ap.add_argument("--parts", default="sweep,heldout,scenarios,eviction")
    a = ap.parse_args()
    cfg = load_config("runtime.yaml")
    pf = preflight(a.device, "ef1", cfg["models"]["primary"])
    print("preflight", {k: v for k, v in pf.items() if k.startswith("ok")})
    if not pf["ok"]:
        sys.exit("PREFLIGHT FAILED; see preflight_*.json")
    p2c = load_script("p2c_prefix")
    p2c.OUT = out_dir(a.device, "ef1")
    p2c.MEASURE_TOKENS = 1
    p2c.ADAPTER_W = mon.adapter_watts()
    tag = "" if a.phase == "full" else "smoke"
    r = REPS[a.phase]
    parts = a.parts.split(",")
    if "sweep" in parts:
        p2c.sweep(r["sweep"], tag)
    if "heldout" in parts:
        for total in (4096, 8192):
            p2c.sweep(r["heldout"], tag, total=total, ratios=(0.0, 0.5, 0.9), phase=f"heldout_{total // 1024}k")
    if "scenarios" in parts:
        p2c.scenarios(r["scenarios"], tag)
    if "eviction" in parts:
        p2c.eviction(r["eviction"], tag)


if __name__ == "__main__":
    main()
