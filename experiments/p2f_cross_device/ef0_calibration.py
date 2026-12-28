"""E-F0: cross-device runtime calibration = P0 benchmark (scripts/p0_runtime.bench, same frozen prompt builder,
lengths 512..16384, 20 reps, unique_prefix + warm_prefix, 128 output tokens) on AC power, plus
  * a max_tokens=1 TTFT probe before each measured request (holdback-free TTFT, P2-C §5),
  * per-chunk arrival times (decode rate = median non-zero inter-chunk gap),
  * the template overhead measured on this device (not read from results/p0).
Writes results/p2f/<device>/ef0/. Never writes to results/p0.

python experiments/p2f_cross_device/ef0_calibration.py --device macbook_air_m5 [--phase smoke|full]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import client, load_config, load_script, out_dir, preflight  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", required=True, choices=["macbook_air_m5", "mac_mini"])
    ap.add_argument("--phase", default="smoke", choices=["smoke", "full"])
    a = ap.parse_args()
    cfg = load_config("runtime.yaml")
    pf = preflight(a.device, "ef0", cfg["models"]["primary"])
    print("preflight", {k: v for k, v in pf.items() if k.startswith("ok")})
    if not pf["ok"]:
        sys.exit("PREFLIGHT FAILED; see preflight_*.json")
    p0 = load_script("p0_runtime")
    c = client(cfg)
    out = out_dir(a.device, "ef0")
    ov = p0.calibrate_overhead(c, cfg, cfg["models"]["primary_tokenizer_dir"])
    (out / "template_overhead.json").write_text(json.dumps(ov, indent=1))
    if not ov["consistent"]:
        sys.exit("template overhead inconsistent; stop")
    ok = p0.bench(c, cfg, a.phase, out=out, overhead=ov["template_overhead"], ttft_probe=True, record_chunks=True,
                  power_guard=True, meta={"device": a.device, "experiment": "E-F0"})
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
