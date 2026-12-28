"""P4-D6 frozen analysis (docs/P4D6_PROTOCOL.md section 7).

  .venv/bin/python experiments/p4d6/analyze6.py [--out results/p4d6/analysis.json]

* Phase C gates: the P4-D5 analysis (analyze5.analyse, unchanged file) with OFFH added to the static candidates
  (D3). Projected trips (D5) are aborts, hence trips. A run ended by the SSD-write hard cap (D12) is not a safety
  event: it is removed and reported as incomplete (the policy then lacks that seed: criteria i / iii fail).
* Gate A1 (section 5) on the W1 runs, with the P4-D4 per-run metrics (analyze_limit.run_metrics: E1a = cache max <=
  limit + 1,152 MiB; E1b = share of 4 Hz samples <= limit + 64 MiB, >= 0.95). Outcomes not covered by the A1 table
  (no default trip at all; or C512 trips with its cache not bounded) are INCONCLUSIVE.
* Phase D gate (P4-D5 section 8.3) for D2R against BEST, if Phase D ran.
* Recovery R1-R5 as coded (D7 fixed the R3 instrument; no post-hoc correction).
* The section 7.1 replication verdicts for paper claims C1-C6.
Frozen file hashes (results/p4d6/frozen.json) are verified first; any mismatch aborts.
"""
from __future__ import annotations

import hashlib
import json
import os
import statistics as stt
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d5"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d4"))
import analyze5 as A5  # noqa: E402
import analyze_limit as AL  # noqa: E402

A5.STATICS = ("CAP6", "LRU512", "OFF512", "OFFH")
R = os.path.join(ROOT, "results", "p4d6")
SEEDS_W, SEEDS_C, SEEDS_D = (101, 102, 103), (111, 112, 113), (114, 115, 116)
MARGIN_MB = 4608.0


def verify_hashes():
    fz = json.load(open(os.path.join(R, "frozen.json")))
    bad = [p for p, h in fz["sha256"].items() if hashlib.sha256(open(os.path.join(ROOT, p), "rb").read()).hexdigest() != h]
    if bad:
        sys.exit(f"frozen hash mismatch: {bad}")
    return fz


def is_capped(run):
    return bool(run.get("abort")) and "write cap" in str(run["abort"].get("why", ""))


def load_pol(d, seeds):
    data, capped = {}, []
    for s in seeds:
        p = os.path.join(d, f"pol_s{s}.json")
        if os.path.exists(p):
            x = json.load(open(p))
            keep = []
            for r in x["runs"]:
                (capped.append((s, r["policy"])) if is_capped(r) else keep.append(r))
            x["runs"] = keep
            data[s] = x
    return data, capped


def gate_a1(wdir=os.path.join(R, "w1")):
    runs = []
    for s in SEEDS_W:
        p = os.path.join(wdir, f"limit_s{s}.json")
        if os.path.exists(p):
            d = json.load(open(p))
            for r in d["runs"]:
                m = AL.run_metrics(r)
                hs = [x["headroom_mb"] for x in r["samples"] if x.get("headroom_mb") is not None]
                j = min(range(len(hs)), key=lambda i: hs[i]) if hs else None
                m["seed"] = s
                m["projected"] = bool(r["abort"] and r["abort"].get("projected"))
                m["cache_at_min_mb"] = r["samples"][j].get("mx_cache_mb") if j is not None else None
                m["active_at_min_mb"] = r["samples"][j].get("mx_active_mb") if j is not None else None
                lk = [x.get("live_kv_mb") for x in r["records"] if x.get("live_kv_mb") is not None]
                m["live_kv_max_mb"] = max(lk, default=None)
                m["live_kv_at_trip_mb"] = (r["abort"] or {}).get("live_kv_mb")
                runs.append(m)
    by = lambda cfg: {m["seed"]: m for m in runs if m["config"] == cfg}  # noqa: E731
    dft, c5 = by("default"), by("C512")
    seeds = sorted(set(dft) & set(c5))
    out = {"runs": runs, "seeds": seeds}
    if len(seeds) < 2:
        out["A1"] = "INCONCLUSIVE"; return out
    d_hit = [s for s in seeds if dft[s]["trip"] or (dft[s]["headroom_min_mb"] or 0) < MARGIN_MB]
    c_trip = [s for s in seeds if c5[s]["trip"]]
    bounded = all(c5[s]["E1a"] for s in seeds) and all((c5[s]["E1b_share"] or 0) >= AL.TRIM_SHARE for s in seeds)
    out.update({"default_hit_seeds": d_hit, "c512_trip_seeds": c_trip, "c512_bounded": bounded})
    if c_trip:
        out["A1"] = "NO-GO" if all(c5[s]["E1a"] for s in c_trip) else "INCONCLUSIVE"
        out["c512_trip_live_kv_mb"] = {s: c5[s]["live_kv_at_trip_mb"] for s in c_trip}
    elif not bounded:
        out["A1"] = "INCONCLUSIVE"
    elif len(d_hit) >= 2:
        out["A1"] = "GO"
    elif len(d_hit) == 1:
        out["A1"] = "CONDITIONAL GO"
    else:
        out["A1"] = "INCONCLUSIVE"
    return out


def gate_d(best):
    data, capped = load_pol(os.path.join(R, "phased"), SEEDS_D)
    if not data:
        return {"ran": False}
    P = A5.by_pol(data)
    M = {p: {s: A5.run_metrics(r) for s, r in v.items()} for p, v in P.items()}
    seeds = sorted(data)
    if "D2R" not in P or best not in P:
        return {"ran": True, "result": "INCONCLUSIVE", "why": "missing runs", "capped": capped}
    full = [s for s in SEEDS_D if s in P["D2R"] and s in P[best]]
    if len(full) < 3:                                    # a seed refused by the budget: dependent verdict INCONCLUSIVE
        return {"ran": True, "result": "INCONCLUSIVE", "why": f"only seeds {full} complete", "capped": capped}
    prs = {s: A5.matched(P[best][s], P["D2R"][s]) for s in seeds if s in P[best] and s in P["D2R"]}
    p95 = A5.ratio_ci(prs, A5.qr(0.95))
    md, mb = [M["D2R"][s] for s in seeds if s in M["D2R"]], [M[best][s] for s in seeds if s in M[best]]
    wd, wb = stt.fmean(m["store_bytes"] for m in md), stt.fmean(m["store_bytes"] for m in mb)
    jb = stt.fmean(m["jain"] or 0 for m in mb)
    base = {"trips0": len(md) == 3 and all(not m["trip"] for m in md), "served_all": all(m["all_served"] for m in md),
            "silent0": all(m["silent_wrong"] == 0 for m in md), "jain": all((m["jain"] or 0) >= jb - 0.05 for m in md),
            "writes_le_3GB": wd <= A5.WRITES_MAX}
    ok = not p95.get("NE", True)
    ben_ci = ok and (p95["hi"] <= 0.90 or (wd <= 0.5 * wb and p95["hi"] <= 1.10))
    ben_pt = ok and (p95["point"] <= 0.90 or (wd <= 0.5 * wb and p95["point"] <= 1.10))
    res = "GO" if all(base.values()) and ben_ci else ("CONDITIONAL GO" if all(base.values()) and ben_pt else "NO-GO")
    return {"ran": True, "best": best, "checks": base, "p95_D2R_over_BEST": p95, "writes_mean": {"D2R": wd, best: wb},
            "benefit_ci": ben_ci, "benefit_point": ben_pt, "result": res, "capped": capped, "metrics": M}


def verdicts(a1, G, d):
    v = {}
    v["C1/C2 allocator bound"] = {"GO": "replicates", "NO-GO": "reverses", "CONDITIONAL GO": "partial"}.get(a1, "inconclusive")
    v["C4 KV not material under the bound"] = {"NO-GO": "replicates", "GO": "reverses", "CONDITIONAL GO": "reverses"}.get(
        G["kv_scaling"], "inconclusive")
    ob = G.get("offload_beats_recompute")
    if not ob:
        v["C5 offload beats recompute"] = "inconclusive"
    elif ob["result"]:
        v["C5 offload beats recompute"] = "replicates"
    elif not ob["p95_hi_lt_1"]:
        v["C5 offload beats recompute"] = "reverses"
    elif not ob["writes_le_3GB"] and ob["miss_mean_le_half"] and ob["restores_verified"]:
        v["C5 offload beats recompute"] = "partial (fails only on writes)"
    else:
        v["C5 offload beats recompute"] = "inconclusive (fails a non-P95, non-write criterion)"
    rc = G["recovery_checks"]
    if rc["R1"] is False:
        v["C6 verification necessary and sufficient"] = "reverses"
    elif rc["R1"] and rc["R2"]:
        v["C6 verification necessary and sufficient"] = "replicates"
    else:
        v["C6 verification necessary and sufficient"] = "inconclusive"
    if not G["phase_d_entered"]:
        v["C3 static is enough"] = "replicates" if G["static"] in ("GO", "CONDITIONAL GO") else "inconclusive"
    elif not d.get("ran"):
        v["C3 static is enough"] = "inconclusive (Phase D required, not run)"
    else:
        v["C3 static is enough"] = {"NO-GO": "replicates", "GO": "reverses", "CONDITIONAL GO": "reverses"}.get(d["result"], "inconclusive")
    return v


def main():
    a = sys.argv
    fz = verify_hashes()
    out = {"frozen_gap": fz["gap"]}
    out["A1"] = gate_a1()
    data, capped = load_pol(os.path.join(R, "primary"), SEEDS_C)
    fault = json.load(open(os.path.join(R, "fault", "fault.json"))) if os.path.exists(os.path.join(R, "fault", "fault.json")) else None
    phasee = None
    pe = os.path.join(R, "phasee")
    if os.path.isdir(pe):
        phasee = {}
        for f in sorted(os.listdir(pe)):
            if f.startswith("pol_") and f.endswith(".json"):
                dd = json.load(open(os.path.join(pe, f)))
                dd["runs"] = [r for r in dd["runs"] if not is_capped(r)]
                phasee[f"{dd['workload']}_{dd['seed']}"] = {dd["seed"]: dd}
    C = A5.analyse(data, fault, phasee) if data else None
    out["phaseC"] = C
    out["capped_runs"] = capped
    G = C["gates"] if C else None
    d = gate_d(G["best_static"]) if (G and G["phase_d_entered"] and G["best_static"]) else ({"ran": False} if not (G and G["phase_d_entered"]) else gate_d("OFF512"))
    out["phaseD"] = d
    if G:
        if G["phase_d_entered"]:
            G["adaptive"] = d["result"] if d.get("ran") else "INCONCLUSIVE (Phase D not run)"
            G["overall"] = {"GO": "GO", "CONDITIONAL GO": "CONDITIONAL GO"}.get(G["adaptive"], (
                "NO-GO" if G["adaptive"] == "NO-GO" and G["static"] in ("GO", "CONDITIONAL GO") else "INCONCLUSIVE"))
        out["verdicts"] = verdicts(out["A1"]["A1"], G, d)
    op = a[a.index("--out") + 1] if "--out" in a else os.path.join(R, "analysis.json")
    json.dump(out, open(op, "w"), indent=1, default=str)
    print("A1", out["A1"].get("A1"), {k: out["A1"].get(k) for k in ("default_hit_seeds", "c512_trip_seeds", "c512_bounded")})
    for m in out["A1"]["runs"]:
        print(" ", m["seed"], m["config"], "trip", m["trip"], (m["abort"] or {}).get("why"), "hmin", round(m["headroom_min_mb"] or 0),
              "cache_max", round(m["cache_max_read_mb"] or 0), "kvmax", round(m["live_kv_max_mb"] or 0), "served", m["n_served"], "/", m["n_requests"])
    if C:
        for p, ms in C["metrics"].items():
            for s, m in ms.items():
                print(p, s, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in m.items()
                             if k in ("trip", "served", "n", "min_headroom", "live_kv_at_min_mb", "live_kv_at_trip_mb", "live_kv_max_mb",
                                      "p50_ttft", "p95_ttft", "restores", "recomputes", "store_bytes", "jain", "max_wait",
                                      "silent_wrong", "states_max")}, (m["abort"] or {}).get("why"))
        for p, r_ in C["ratios"].items():
            print(p, {k: (v if not isinstance(v, dict) else {kk: (round(vv, 3) if isinstance(vv, float) else vv) for kk, vv in v.items()}) for k, v in r_.items()})
        print(json.dumps({k: v for k, v in G.items()}, indent=1, default=str))
        print("Phase D", {k: v for k, v in d.items() if k != "metrics"})
        print(json.dumps(out["verdicts"], indent=1))


if __name__ == "__main__":
    main()
