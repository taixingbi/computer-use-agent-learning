"""E-F4: device-calibrated TTFT cost model + 2x2 transfer evaluation.

Per device (only holdback-free TTFTs, i.e. max_tokens=1 requests):
  calibration : E-F1 16K sweep (primes + measures; U = prompt - LCP with previous request)
                + E-F0 ttft_probe rows (unique_prefix: U = prompt; warm_prefix: U = 0)
  held-out    : E-F1 heldout_4k / heldout_8k sweeps, E-F1 scenarios (except the short competitor request),
                E-F1 eviction k = 0 (k > 0 excluded: cache state after k intervening contexts is what is being
                measured, so U is unknown a priori; reported separately)
  recalibration (lightweight): the first-rep E-F0 unique-prefix probe at each of the 6 lengths (6 points)
Variants: static, and recent-TTFT drift adjustment (previous request in run order).
Matrix: for src, dst in devices: zero-shot (src model on dst held-out) vs recalibrated (src shape + 6 dst points)
vs native (dst full calibration).

python experiments/p2f_cross_device/ef4_costmodel.py [--devices macbook_air_m5,mac_mini] | --p2c-dev
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, DEVICE_DIRS  # noqa: E402
from adaptive_memory.runtime.cost_model import CostModel, errors  # noqa: E402


def rows(p):
    return [json.loads(l) for l in open(p)] if p.exists() else []


def ok(r):
    return r.get("error") is None and r.get("ttft_s") and r.get("prompt_tokens")


def u_of(r):
    return r["prompt_tokens"] - (r.get("common_prefix_tokens") or 0)


def device_sets(dev):
    d = ROOT / "results/p2f" / DEVICE_DIRS[dev]
    sweep = [r for r in rows(d / "ef1/raw_sweep.jsonl") if ok(r)]
    probes = [r for r in rows(d / "ef0/raw_full.jsonl") if ok(r) and r.get("kind") == "ttft_probe"]
    cal = [(u_of(r), r["ttft_s"], r) for r in sweep] + \
          [((r["prompt_tokens"] if r["condition"] == "unique_prefix" else 0), r["ttft_s"], r) for r in probes]
    held = []
    for name in ("heldout_4k", "heldout_8k", "scenarios", "eviction"):
        for r in rows(d / f"ef1/raw_{name}.jsonl"):
            if not ok(r) or r.get("kind") == "competitor":
                continue
            if name == "eviction" and r.get("kind") == "measure" and r.get("k_intervening", 0) > 0:
                continue
            held.append((u_of(r), r["ttft_s"], {**r, "_set": name}))
    seen, recal = set(), []
    for r in probes:
        if r["condition"] == "unique_prefix" and r["target_tokens"] not in seen:
            seen.add(r["target_tokens"]); recal.append((r["prompt_tokens"], r["ttft_s"], r))
    return cal, held, recal


def evaluate(model, held, drift=False):
    pred, obs, prev = [], [], []
    for U, t, r in held:
        dft = model.drift_from(prev) if drift else 1.0
        pred.append(model.predict(U, 0, dft)); obs.append(t)
        prev.append((U, 0, t))
    return errors(pred, obs)


def p2c_dev():
    """Development check of the code path on existing P2-C MacBook data. Not a P2-F result: P2-C measures used
    32 output tokens, so their TTFT includes stream holdback (~0.4 s, absorbed into a)."""
    sw = [r for r in rows(ROOT / "results/p2c/raw_sweep.jsonl") if ok(r)]
    sc = [r for r in rows(ROOT / "results/p2c/raw_scenarios.jsonl") if ok(r) and r["kind"].startswith("prime")]
    m = CostModel.fit("macbook_p2c_dev", [u_of(r) for r in sw], [r["ttft_s"] for r in sw])
    held = [(u_of(r), r["ttft_s"], r) for r in sc]
    print("fit", m, "\nheld static", evaluate(m, held), "\nheld drift", evaluate(m, held, True))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--devices", default="macbook_air_m5,mac_mini")
    ap.add_argument("--p2c-dev", action="store_true")
    a = ap.parse_args()
    if a.p2c_dev:
        return p2c_dev()
    devs = a.devices.split(",")
    sets = {d: device_sets(d) for d in devs}
    missing = [d for d in devs if not sets[d][0] or not sets[d][1]]
    if missing:
        sys.exit(f"no E-F0/E-F1 data for {missing}")
    models = {d: CostModel.fit(d, [u for u, _, _ in sets[d][0]], [t for _, t, _ in sets[d][0]]) for d in devs}
    res = {"models": {d: json.loads(m.to_json()) for d, m in models.items()}, "matrix": {}}
    for src in devs:
        for dst in devs:
            held, recal = sets[dst][1], sets[dst][2]
            rec = models[src].recalibrate(dst, [u for u, _, _ in recal], [t for _, t, _ in recal])
            res["matrix"][f"{src}->{dst}"] = {
                "zero_shot_static": evaluate(models[src], held), "zero_shot_drift": evaluate(models[src], held, True),
                "recalibrated_static": evaluate(rec, held), "recalibrated_drift": evaluate(rec, held, True),
                "recalibrated_model": json.loads(rec.to_json())}
    for d in devs:  # per held-out subset errors for the native model
        by = {}
        for U, t, r in sets[d][1]:
            by.setdefault(r["_set"], []).append((U, t, r))
        res.setdefault("native_by_set", {})[d] = {k: evaluate(models[d], v) for k, v in by.items()}
    out = ROOT / "results/p2f/comparison"
    out.mkdir(parents=True, exist_ok=True)
    (out / "cost_model.json").write_text(json.dumps(res, indent=1))
    for k, v in res["matrix"].items():
        print(k, {m: round(v[m]["median_ape"], 3) for m in v if m != "recalibrated_model"})


if __name__ == "__main__":
    main()
