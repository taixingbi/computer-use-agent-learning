"""P4-C1 analysis (docs/P4C1_PROTOCOL.md).

  python experiments/p4c1/analyze.py check <session>     integrity of one experiment session
  python experiments/p4c1/analyze.py smoke               smoke gates K1-K7
  python experiments/p4c1/analyze.py primary             frozen gates G1-G5, decisions, figures

Measured: server-reported cached tokens (aligned server log), client wall clocks (arrival offsets, dispatch, first
streamed token, stream end), sampler resources. Estimated: model B predictions and gate outputs logged at decision
time. Nothing is fitted.
"""
from __future__ import annotations

import importlib.util
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


D = _load("p4c1_design_an", HERE / "design.py")
PE = _load("p4c1_predict_eval_an", HERE / "predict_eval.py")
RES = ROOT / "results" / "p4c1"
FIG = ROOT / "reports" / "figures" / "p4c1"
EVAL_SESSIONS = tuple(f"eval_s{k}" for k in D.SESSIONS)
NB, SEED, SLO_S, IDLE_FLAG_S = 5000, 1, 10.0, 2.0
DECISION_FIELDS = ("rid", "lsess", "arr_s", "arrival_wall", "decision_wall", "pred_cached_B", "est_store_mib_before",
                   "n_queue", "n_heads", "override", "reason", "differs_from_fifo", "policy", "workload", "seed", "sched_us", "ck")
HIGH, LOW = ("HS", "HO"), ("LS", "LN")


def jl(p):
    p = Path(p)
    return [json.loads(l) for l in open(p)] if p.exists() else []


def gm(v):
    v = [x for x in v if x is not None and x > 0]
    return math.exp(sum(math.log(x) for x in v) / len(v)) if v else None


def p95(v):
    return D.p95(v)


def med(v):
    v = sorted(v)
    return v[len(v) // 2] if v else None


def mean(v):
    v = [x for x in v if x is not None]
    return sum(v) / len(v) if v else None


def load(name):
    d = RES / name
    rows = sorted(jl(d / f"annotated_{name}.jsonl"), key=lambda r: r.get("wall_start", 0))
    raw = jl(d / f"raw_{name}.jsonl")
    S = [s for s in jl(d / f"samples_{name}.jsonl") if "pressure" in s]
    ph = jl(d / "phases.jsonl")
    return d, rows, raw, S, ph


def scored(rows):
    out = []
    for r in rows:
        if r.get("kind") != "session" or r.get("wl") != "P4C1" or "wall_start" not in r:
            continue
        x = dict(r)
        x["wait"] = r["wall_start"] - r["arrival_wall"]
        x["dttft"] = r.get("ttft_s")
        x["a2ft"] = x["wait"] + (x["dttft"] or 0)
        x["a2c"] = r["wall_end"] - r["arrival_wall"]
        rc = r.get("rt_cached")
        x["obs_chunks"] = None if rc is None else (rc // 256) * 256
        x["agree"] = None if rc is None or r.get("pred_cached_B") is None else x["obs_chunks"] == r["pred_cached_B"]
        x["hit"] = None if rc is None else rc >= 256
        x["event"] = PE.is_event(r)
        x["cliff"] = bool(x["event"])
        x["uncached"] = None if rc is None else (r.get("prompt_tokens") or r.get("local_prompt_tokens") or 0) - rc
        x["gate_on"] = bool((r.get("gate") or {}).get("flag"))
        x["first_after_idle"] = (r.get("idle_before_s") or 0) >= IDLE_FLAG_S
        out.append(x)
    return out


def jain(v):
    v = list(v)
    return (sum(v) ** 2) / (len(v) * sum(x * x for x in v)) if v and sum(x * x for x in v) else None


def run_metrics(xs):
    a = [x["a2ft"] for x in xs]
    by_s = defaultdict(list)
    for x in xs:
        by_s[x["lsess"]].append(x)
    sess_mean = {s: mean([y["a2ft"] for y in v]) for s, v in by_s.items()}
    t0 = min(x["arrival_wall"] for x in xs)
    span = max(x["wall_end"] for x in xs) - t0
    rv = [x for x in xs if x.get("revisit")]
    return {"n": len(xs), "p50_a2ft": med(a), "p95_a2ft": p95(a), "mean_a2ft": mean(a),
            "p50_a2c": med([x["a2c"] for x in xs]), "p95_a2c": p95([x["a2c"] for x in xs]),
            "p50_dttft": med([x["dttft"] for x in xs]), "p95_dttft": p95([x["dttft"] for x in xs]),
            "p50_wait": med([x["wait"] for x in xs]), "p95_wait": p95([x["wait"] for x in xs]), "max_wait": max(x["wait"] for x in xs),
            "max_session_mean_wait": max(mean([y["wait"] for y in v]) for v in by_s.values()),
            "hit_share": sum(bool(x["hit"]) for x in xs) / len(xs),
            "residency_share": (sum((x["obs_chunks"] or 0) for x in rv) / max(1, sum(x.get("expected_reusable") or 0 for x in rv))),
            "event_share": sum(x["cliff"] for x in xs) / len(xs), "cliff_requests": sum(x["cliff"] for x in xs),
            "recompute_tokens": sum(x["uncached"] or 0 for x in xs),
            "overrides": sum(bool(x.get("override")) for x in xs),
            "multi_head_share": sum((x.get("n_heads") or 0) >= 2 for x in xs) / len(xs),
            "differs_share": sum(bool(x.get("differs_from_fifo")) for x in xs) / len(xs),
            "gate_share": sum(x["gate_on"] for x in xs) / len(xs),
            "throughput_per_min": len(xs) / span * 60, "goodput_per_min": sum(v <= SLO_S for v in a) / span * 60,
            "makespan_s": span, "worst_session_mean_a2ft": max(sess_mean.values()), "jain_session_mean": jain(sess_mean.values()),
            "sched_us_p50": med([x.get("sched_us") or 0 for x in xs]), "sched_us_max": max(x.get("sched_us") or 0 for x in xs),
            "agree": (sum(bool(x["agree"]) for x in xs if x["agree"] is not None) / max(1, sum(x["agree"] is not None for x in xs))),
            "n_out_mean": mean([x.get("completion_tokens") for x in xs]),
            "first_after_idle_n": sum(x["first_after_idle"] for x in xs)}


# ------------------------------------------------------------------ session integrity
def check(name):
    d, rows, raw, S, ph = load(name)
    req = [r for r in raw if "wall_start" in r]
    ck = json.loads((d / "checkpoint.json").read_text()) if (d / "checkpoint.json").exists() else []
    gc = json.loads((d / "guard_checks.json").read_text()) if (d / "guard_checks.json").exists() else {}
    restore = json.loads((d / "restore_check.json").read_text()) if (d / "restore_check.json").exists() else []
    rb = _load("p4b_run_check_c1", ROOT / "experiments/p4b/run.py")
    resets = [p for p in ph if p["phase"] == "RESET" and p["kind"] == "end"]
    xs = scored(rows)
    G = [g for g in jl(d / f"samples_{name}.jsonl") if "gpu_in_use_mb" in g]
    c = {"session": name, "completed": any(p["phase"] == "RUN_OK" for p in ph),
         "stops": [p for p in ph if p["phase"] == "STOP"], "skipped_traces": [p for p in ph if p["phase"] == "SKIP_TRACE"],
         "n_requests": len(req), "n_aligned": sum(r.get("rt_cached") is not None for r in rows),
         "n_errors": sum(1 for r in rows if r.get("error")), "n_skipped": sum(1 for r in raw if r.get("skipped")),
         "inflight_max_at_dispatch": max((r.get("inflight_at_dispatch") or 0 for r in rows), default=None),
         "power": sorted({r.get("power_source") for r in rows if r.get("power_source")}),
         "pressure_max": max((x["pressure"] for x in S), default=None),
         "swap_start_mb": S[0]["swap_used_mb"] if S else None,
         "swap_growth_mb": (max(x["swap_used_mb"] for x in S) - S[0]["swap_used_mb"]) if S else None,
         "thermal_max": max([p.get("thermal") or 0 for p in ph if "thermal" in p]
                            + [((r.get("res3") or {}).get("during") or {}).get("thermal_max") or 0 for r in rows], default=None),
         "gpu_in_use_mb_max": max((g["gpu_in_use_mb"] or 0 for g in G), default=None),
         "sentinel_ratio_max": max((p.get("ratio") or 0 for p in ph if p["phase"] == "SENTINEL"), default=None),
         "sentinel_flags": sum(bool(p.get("flag")) for p in ph if p["phase"] == "SENTINEL"),
         "n_runs_verified": sum(bool(v.get("verified")) for v in ck), "n_runs_unverified": sum(not v.get("verified") for v in ck),
         "resets": len(resets), "resets_runtime_ok": all(rb.runtime_ok(p.get("runtime")) for p in resets),
         "guard_invocation": gc, "restore_ok": any(x.get("modelKey") == "qwen/qwen3-vl-8b" and x.get("contextLength") == 8192
                                                   and x.get("parallel") == 4 for x in restore),
         "dispatch_before_arrival": sum(x["wait"] < -0.01 for x in xs),
         "decision_fields_complete": all(all(f in x for f in DECISION_FIELDS) for x in xs),
         "cg_gate_logged": all(isinstance(x.get("gate"), dict) and "flag" in x["gate"] for x in xs if x["policy"] == "CG"),
         "streamed_all": all(x.get("streamed") for x in xs),
         "sentinels": sum(1 for p in ph if p["phase"] == "SENTINEL" and p.get("pos") == "end"),
         "policy_runs": sum(1 for p in ph if p["phase"] == "PRUN" and p["kind"] == "start")}
    c["integrity"] = c["n_aligned"] / c["n_requests"] if c["n_requests"] else 0.0
    c["guards_every_request"] = gc.get("n_runner_checks") == gc.get("n_requests") == c["n_requests"] + c["n_skipped"]
    c["pass"] = bool(c["completed"] and not c["stops"] and c["integrity"] >= 0.99 and c["n_runs_unverified"] == 0
                     and c["n_runs_verified"] == c["policy_runs"] and c["resets_runtime_ok"] and c["restore_ok"]
                     and c["guards_every_request"] and c["dispatch_before_arrival"] == 0 and c["cg_gate_logged"])
    (d / "session_check.json").write_text(json.dumps(c, indent=1, default=str))
    print(json.dumps({k: v for k, v in c.items() if k != "stops"}, indent=1, default=str))
    return c


def by_run(xs):
    g = defaultdict(list)
    for x in xs:
        g[(x["workload"], x["seed"], x["policy"])].append(x)
    return g


def invariants(xs):
    """Scheduler invariants from the decision log: per-session FIFO, override when due, bypass bound (CG)."""
    bad = defaultdict(int)
    for (w, s, p), rr in by_run(xs).items():
        rr = sorted(rr, key=lambda x: x["wall_start"])
        last_turn = {}
        for x in rr:
            if x["turn"] <= last_turn.get(x["lsess"], -1):
                bad["session_order"] += 1
            last_turn[x["lsess"]] = x["turn"]
            if p == "CG":
                if (x.get("bypass_of_pick") or 0) > D.B_MAX:
                    bad["bypass_bound"] += 1
                if x["reason"] in ("gate_on_ca", "gate_on_same") and not x["gate"]["flag"]:
                    bad["gate_reason"] += 1
                if x["reason"] == "gate_off_fifo" and x["differs_from_fifo"]:
                    bad["fifo_when_off"] += 1
            if p == "FIFO" and x["differs_from_fifo"]:
                bad["fifo"] += 1
    return dict(bad)


def smoke():
    c = check("smoke")
    _, rows, _, _, ph = load("smoke")
    xs = scored(rows)
    runs = by_run(xs)
    m = {f"{k[0]}-{k[1]}-{k[2]}": run_metrics(v) for k, v in runs.items()}
    inv = invariants(xs)
    ag = [x["agree"] for x in xs if x["agree"] is not None]
    hs_cg = [x for x in xs if x["workload"] == "HS" and x["policy"] == "CG"]
    ls_cg = [x for x in xs if x["workload"] == "LS" and x["policy"] == "CG"]
    gates = {"K1_aligned_verified": c["integrity"] == 1.0 and c["n_runs_unverified"] == 0 and c["n_runs_verified"] == c["policy_runs"],
             "K2_arrivals": c["dispatch_before_arrival"] == 0,
             "K3_decision_log": c["decision_fields_complete"] and c["cg_gate_logged"] and not inv,
             "K4_streamed_multitoken": c["streamed_all"] and (mean([x.get("completion_tokens") for x in xs]) or 0) > 8,
             "K5_modelB_streamed": bool(ag) and sum(map(bool, ag)) / len(ag) >= 0.95,
             "K6_gate_behaviour": any(x["gate_on"] for x in hs_cg) and not any(x["gate_on"] for x in ls_cg),
             "K7_guards_sentinel_restore": c["guards_every_request"] and c["sentinels"] >= c["policy_runs"] and c["restore_ok"]}
    # timing calibration for session planning only (simulated vs observed makespan of the smoke runs)
    cal = {}
    for (w, s, p), v in runs.items():
        tr = D.make_trace(w, s); n = len(v); tr["requests"] = tr["requests"][:n]
        cal[f"{w}-{s}-{p}"] = {"obs_makespan": m[f"{w}-{s}-{p}"]["makespan_s"], "sim_makespan": D.summary(D.simulate(tr, p, tok_seed=s))["makespan"]}
    out = {"gates": gates, "pass": all(gates.values()), "invariant_violations": inv, "runs": m, "timing": cal,
           "agree": sum(map(bool, ag)) / len(ag) if ag else None, "n_agree": len(ag),
           "check": {k: c[k] for k in ("n_requests", "n_aligned", "policy_runs", "n_runs_verified", "swap_growth_mb", "pressure_max", "thermal_max")}}
    (RES / "smoke" / "smoke_gates.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


# ------------------------------------------------------------------ primary analysis
def pooled_ratio(groups, stat=p95):
    """groups: per trace (a, b), each a dict request id -> value (same ids under both policies). Pooled stat(a)/stat(b),
    a trace-cluster bootstrap CI and a paired request-level (stratified by trace) bootstrap CI; 'upper' is the larger
    upper bound (the one the gates use)."""
    def ratio(gs):
        a = [v for g in gs for v in g[0]]; b = [v for g in gs for v in g[1]]
        return stat(a) / stat(b) if a and b and stat(b) else None
    vals = [([g[0][k] for k in sorted(g[0])], [g[1][k] for k in sorted(g[0]) if k in g[1]]) for g in groups]
    ids = [[k for k in sorted(g[0]) if k in g[1]] for g in groups]
    rng = random.Random(SEED)
    bc = sorted(x for x in (ratio([vals[rng.randrange(len(vals))] for _ in vals]) for _ in range(NB)) if x is not None)
    rng = random.Random(SEED + 1)
    bp = []
    for _ in range(NB):
        gs = []
        for g, ks in zip(groups, ids):
            pick = [ks[rng.randrange(len(ks))] for _ in ks]
            gs.append(([g[0][k] for k in pick], [g[1][k] for k in pick]))
        bp.append(ratio(gs))
    bp = sorted(x for x in bp if x is not None)
    ci = lambda bs: [bs[int(0.025 * len(bs))], bs[int(0.975 * len(bs)) - 1]] if bs else None
    out = {"ratio": ratio(vals), "ci_cluster": ci(bc), "ci_paired": ci(bp), "n_traces": len(groups)}
    out["ci"] = [min(out["ci_cluster"][0], out["ci_paired"][0]), max(out["ci_cluster"][1], out["ci_paired"][1])] if bc and bp else None
    out["upper"] = out["ci"][1] if out["ci"] else None
    return out


def spearman(a, b):
    def rank(v):
        o = sorted(range(len(v)), key=lambda i: v[i]); r = [0.0] * len(v); i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[o[j + 1]] == v[o[i]]:
                j += 1
            for k in range(i, j + 1):
                r[o[k]] = (i + j) / 2
            i = j + 1
        return r
    ra, rb = rank(a), rank(b)
    ma, mb = mean(ra), mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else None


def primary(sessions=EVAL_SESSIONS, out_name="primary"):
    checks = {n: check(n) for n in sessions if (RES / n).exists()}
    xs, all_rows = [], []
    for n in checks:
        _, rows, _, _, _ = load(n)
        all_rows += rows
        for x in scored(rows):
            x["sess"] = n
            xs.append(x)
    runs = by_run(xs)
    traces = sorted({(k[0], k[1]) for k in runs})
    complete = [t for t in traces if all((t[0], t[1], p) in runs for p in D.POLICIES)]
    met = {f"{w}-{s}-{p}": run_metrics(runs[(w, s, p)]) for (w, s, p) in runs}
    T = lambda wl: [t for t in complete if t[0] == wl]
    key = lambda t, p: f"{t[0]}-{t[1]}-{p}"
    out = {"sessions": {n: c["pass"] for n, c in checks.items()}, "traces_complete": [f"{w}-{s}" for w, s in complete],
           "runs": met, "invariant_violations": invariants(xs)}
    hs, ls = T("HS"), T("LS")
    ag = [x["agree"] for x in xs if x["agree"] is not None]
    out["E"] = {"agree": mean([float(a) for a in ag]), "n": len(ag),
                "by_policy": {p: mean([float(x["agree"]) for x in xs if x["agree"] is not None and x["policy"] == p]) for p in D.POLICIES},
                "disagreements": [{k: x.get(k) for k in ("workload", "seed", "policy", "rid", "pred_cached_B", "rt_cached")}
                                  for x in xs if x["agree"] is False][:50]}
    out["V"] = bool(len(checks) == len(sessions) and all(c["pass"] for c in checks.values()) and len(hs) >= 2 and len(ls) >= 2
                    and not out["invariant_violations"])
    out["OPP"] = {"multi_head_share_fifo_HS": mean([met[key(t, "FIFO")]["multi_head_share"] for t in hs])}
    out["OPP"]["pass"] = bool((out["OPP"]["multi_head_share_fifo_HS"] or 0) >= 0.30)
    grp = lambda ts, a, b, f="a2ft": [({x["rid"]: x[f] for x in runs[(w, s, a)]}, {x["rid"]: x[f] for x in runs[(w, s, b)]}) for w, s in ts]
    # G1: preserve the high-contention improvement
    g1 = {"CG_vs_FIFO": pooled_ratio(grp(hs, "CG", "FIFO")), "CA_vs_FIFO": pooled_ratio(grp(hs, "CA", "FIFO")),
          "CG_vs_CA": pooled_ratio(grp(hs, "CG", "CA")), "RR_vs_FIFO": pooled_ratio(grp(hs, "RR", "FIFO"))} if hs else None
    if g1:
        a, b = g1["CG_vs_FIFO"]["ratio"], g1["CA_vs_FIFO"]["ratio"]
        g1["retention"] = math.log(a) / math.log(b) if b <= 0.95 and a > 0 else None
        g1["part_a"] = bool(a <= 0.90 and g1["CG_vs_FIFO"]["ci"][1] < 1.00)
        g1["part_b"] = True if g1["retention"] is None else g1["retention"] >= 0.70
        g1["pass"] = g1["part_a"] and g1["part_b"]
        g1["a2c"] = {"CG_vs_FIFO": pooled_ratio(grp(hs, "CG", "FIFO", "a2c")), "CA_vs_FIFO": pooled_ratio(grp(hs, "CA", "FIFO", "a2c"))}
        g1["mean_a2ft"] = {"CG_vs_FIFO": pooled_ratio(grp(hs, "CG", "FIFO"), mean), "CA_vs_FIFO": pooled_ratio(grp(hs, "CA", "FIFO"), mean)}
        g1["p50_a2ft"] = {"CG_vs_FIFO": pooled_ratio(grp(hs, "CG", "FIFO"), med), "CA_vs_FIFO": pooled_ratio(grp(hs, "CA", "FIFO"), med)}
    out["G1"] = g1
    # G2: low contention, no material regression
    g2 = {"LS_pooled": pooled_ratio(grp(ls, "CG", "FIFO")) if ls else None,
          "CA_LS_pooled": pooled_ratio(grp(ls, "CA", "FIFO")) if ls else None,
          "per_trace": {f"{w}-{s}": met[key((w, s), "CG")]["p95_a2ft"] / met[key((w, s), "FIFO")]["p95_a2ft"] for w, s in ls + T("LN")},
          "per_trace_CA": {f"{w}-{s}": met[key((w, s), "CA")]["p95_a2ft"] / met[key((w, s), "FIFO")]["p95_a2ft"] for w, s in ls + T("LN")},
          "gate_share_low": mean([met[key(t, "CG")]["gate_share"] for t in ls + T("LN")])}
    g2["pass"] = bool(g2["LS_pooled"] and g2["LS_pooled"]["ratio"] <= 1.05 and g2["LS_pooled"]["ci"][1] <= 1.10
                      and all(v <= 1.10 for v in g2["per_trace"].values()))
    out["G2"] = g2
    # G3: fairness, maximum wait, starvation
    fair_ts = hs + T("NZ") + T("MN")
    f1 = {}
    for t in fair_ts:
        cw, fw = met[key(t, "CG")]["max_wait"], met[key(t, "FIFO")]["max_wait"]
        f1[f"{t[0]}-{t[1]}"] = {"cg_max_wait": cw, "fifo_max_wait": fw, "limit": max(1.10 * fw, D.W_MAX_S + 15), "pass": cw <= max(1.10 * fw, D.W_MAX_S + 15)}
    starv = {}
    for t in complete:
        fw = {x["rid"]: x["wait"] for x in runs[(t[0], t[1], "FIFO")]}
        for p in ("RR", "CA", "CG"):
            starv[f"{t[0]}-{t[1]}-{p}"] = sum(1 for x in runs[(t[0], t[1], p)] if x["wait"] - fw.get(x["rid"], x["wait"]) > D.W_MAX_S)
    f2 = gm([met[key(t, "CG")]["worst_session_mean_a2ft"] / met[key(t, "FIFO")]["worst_session_mean_a2ft"] for t in hs])
    nonover = [t for t in complete if t[0] != "HO"]
    g3 = {"max_wait": f1, "worst_session_gm_HS": f2, "starvation_events": starv,
          "starvation_CG_nonoverloaded": sum(starv[f"{t[0]}-{t[1]}-CG"] for t in nonover),
          "jain": {p: {wl: mean([met[key(t, p)]["jain_session_mean"] for t in T(wl)]) for wl in D.WORKLOADS if T(wl)} for p in D.POLICIES}}
    g3["pass"] = bool(f1 and all(v["pass"] for v in f1.values()) and f2 is not None and f2 <= 1.10 and g3["starvation_CG_nonoverloaded"] == 0)
    out["G3"] = g3
    # G4: normal and near-saturation workloads
    g4 = {f"{w}-{s}": met[key((w, s), "CG")]["p95_a2ft"] / met[key((w, s), "FIFO")]["p95_a2ft"] for w, s in T("NZ") + T("MN")}
    out["G4"] = {"per_trace": g4, "pass": bool(g4) and all(v <= 1.10 for v in g4.values()),
                 "HO_stress": {f"{w}-{s}": {p: met[key((w, s), p)]["p95_a2ft"] / met[key((w, s), "FIFO")]["p95_a2ft"] for p in ("RR", "CA", "CG")} for w, s in T("HO")}}
    # G5: gate predictions vs observed contention
    gs = [met[key(t, "CG")]["gate_share"] for t in complete]
    es = [met[key(t, "FIFO")]["event_share"] for t in complete]
    rho = spearman(gs, es) if len(complete) >= 4 else None
    hi = [met[key(t, "CG")]["gate_share"] for t in complete if t[0] in HIGH]
    lo = [met[key(t, "CG")]["gate_share"] for t in complete if t[0] in LOW]
    pe = PE.evaluate(PE.runs_from_rows(all_rows, "P4C1"))
    fifo_q = pe["by_policy"].get("FIFO", {}).get("Yq", {}).get(D.GATE, {})
    out["G5"] = {"spearman_gate_vs_fifo_events": rho, "gate_share_by_trace": {f"{t[0]}-{t[1]}": g for t, g in zip(complete, gs)},
                 "fifo_event_share_by_trace": {f"{t[0]}-{t[1]}": e for t, e in zip(complete, es)},
                 "separation": bool(hi and lo and min(hi) > max(lo)), "fifo_precision": fifo_q.get("precision")}
    out["G5"]["pass"] = bool(rho is not None and rho >= 0.60 and out["G5"]["separation"] and (fifo_q.get("precision") or 0) >= 0.85)
    out["prediction"] = pe
    # contention-prediction decision (protocol section 9.1)
    c = fifo_q
    stab = pe.get("budget_stability") or {}
    n_ok = (c.get("n") or 0) >= 100 and c.get("base_rate") is not None and 0.05 <= c["base_rate"] <= 0.95
    if not n_ok:
        pdec = "INCONCLUSIVE"
    elif ((c.get("precision") or 0) >= 0.85 and (c.get("recall") or 0) >= 0.60 and (c.get("fpr") or 1) <= 0.10
          and all((v or {}).get(D.GATE, 0) >= 0.90 for v in stab.values()) and (out["E"]["agree"] or 0) >= 0.95
          and out["G5"]["separation"] and (rho or 0) >= 0.60):
        pdec = "GO"
    elif (c.get("precision") or 0) >= 0.70 and (c.get("recall") or 0) >= 0.40 and (out["E"]["agree"] or 0) >= 0.95:
        pdec = "CONDITIONAL GO"
    else:
        pdec = "NO-GO"
    out["decision_prediction"] = pdec
    # per-workload descriptive table
    pw = {}
    for wl in D.WORKLOADS:
        ts = T(wl)
        if not ts:
            continue
        pw[wl] = {"n_traces": len(ts)}
        for p in D.POLICIES:
            for k in ("p50_a2ft", "p95_a2ft", "mean_a2ft", "p50_a2c", "p95_a2c", "p95_dttft", "p50_wait", "p95_wait", "max_wait",
                      "max_session_mean_wait", "hit_share", "residency_share", "event_share", "recompute_tokens", "overrides",
                      "multi_head_share", "differs_share", "gate_share", "throughput_per_min", "goodput_per_min", "makespan_s",
                      "jain_session_mean", "agree", "sched_us_p50", "sched_us_max", "n_out_mean", "first_after_idle_n"):
                pw[wl][f"{p}_{k}"] = mean([met[key(t, p)][k] for t in ts])
            if p != "FIFO":
                pw[wl][f"{p}_p95_ratio"] = gm([met[key(t, p)]["p95_a2ft"] / met[key(t, "FIFO")]["p95_a2ft"] for t in ts])
                pw[wl][f"{p}_p95c_ratio"] = gm([met[key(t, p)]["p95_a2c"] / met[key(t, "FIFO")]["p95_a2c"] for t in ts])
    out["per_workload"] = pw
    # scheduling decision (protocol section 9.2)
    E_ok = (out["E"]["agree"] or 0) >= 0.90
    if not out["V"] or not out["OPP"]["pass"] or not E_ok:
        dec = "INCONCLUSIVE"
    elif all(out[g] and out[g]["pass"] for g in ("G1", "G2", "G3", "G4", "G5")):
        dec = "GO"
    elif g1 and g1["part_a"] and out["G2"]["pass"] and out["G3"]["pass"] and \
            sum(not x for x in (g1["part_b"], out["G4"]["pass"], out["G5"]["pass"])) == 1:
        dec = "CONDITIONAL GO"
    else:
        dec = "NO-GO"
    out["decision_scheduling"] = dec
    fi = [x["dttft"] / gm([y["dttft"] for y in xs if y["workload"] == x["workload"] and y["hit"] == x["hit"] and y["L"] == x["L"]])
          for x in xs if x["first_after_idle"]]
    out["first_after_idle"] = {"n": len(fi), "gm_ratio_to_same_class": gm(fi)}
    out["resources"] = {n: {k: c.get(k) for k in ("swap_start_mb", "swap_growth_mb", "pressure_max", "thermal_max", "gpu_in_use_mb_max",
                                                  "sentinel_ratio_max", "sentinel_flags", "power", "skipped_traces")} for n, c in checks.items()}
    (RES / f"{out_name}.json").write_text(json.dumps(out, indent=1, default=str))
    figures(xs, met, complete)
    print(json.dumps({k: out[k] for k in ("sessions", "traces_complete", "V", "OPP", "G1", "G2", "G4", "decision_scheduling", "decision_prediction")}, indent=1, default=str))
    print(json.dumps({"G3": {k: v for k, v in g3.items() if k != "starvation_events"}, "G5": out["G5"], "E": {k: out["E"][k] for k in ("agree", "n", "by_policy")}}, indent=1, default=str))
    return out


COL = {"FIFO": "#7a7a7a", "RR": "#2f6fdb", "CA": "#d9822b", "CG": "#1a9e77"}


def figures(xs, met, complete):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIG.mkdir(parents=True, exist_ok=True)
    wls = [w for w in D.WORKLOADS if any(t[0] == w for t in complete)]
    fig, axs = plt.subplots(1, len(wls), figsize=(2.9 * len(wls), 3.6))
    axs = axs if len(wls) > 1 else [axs]
    for ax, wl in zip(axs, wls):
        ts = [t for t in complete if t[0] == wl]
        for j, p in enumerate(D.POLICIES):
            for i, (w, s) in enumerate(ts):
                ax.scatter(j + (i - len(ts) / 2) * 0.07, met[f"{w}-{s}-{p}"]["p95_a2ft"], color=COL[p], s=22, zorder=3)
            ax.hlines(gm([met[f"{w}-{s}-{p}"]["p95_a2ft"] for w, s in ts]), j - 0.3, j + 0.3, color=COL[p], lw=2)
        ax.set_xticks(range(len(D.POLICIES))); ax.set_xticklabels(D.POLICIES)
        ax.set_title(f"{wl} ({D.WORKLOADS[wl]['contention']}, {D.WORKLOADS[wl]['load']})", fontsize=8)
        ax.grid(axis="y", color="#e5e5e5"); ax.set_axisbelow(True); ax.set_ylim(bottom=0)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    axs[0].set_ylabel("P95 arrival-to-first-token (s), per trace")
    fig.tight_layout(); fig.savefig(FIG / "p95_a2ft_by_policy.png", dpi=150); plt.close(fig)
    # gate activation vs observed contention
    fig, ax = plt.subplots(figsize=(4.6, 4.0))
    for t in complete:
        x, y = met[f"{t[0]}-{t[1]}-FIFO"]["event_share"], met[f"{t[0]}-{t[1]}-CG"]["gate_share"]
        ax.scatter(x, y, color=COL["CG"], s=26, zorder=3); ax.annotate(f"{t[0]}-{t[1]}", (x, y), fontsize=6, xytext=(3, 3), textcoords="offset points")
    ax.set_xlabel("FIFO run: share of requests with residency loss (server-reported)")
    ax.set_ylabel("CG run: share of decisions with the gate on")
    ax.grid(color="#eeeeee")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "gate_vs_observed_contention.png", dpi=150); plt.close(fig)


def main():
    a = sys.argv[1:]
    if a[0] == "check":
        check(a[1])
    elif a[0] == "smoke":
        smoke()
    elif a[0] == "primary":
        primary()


if __name__ == "__main__":
    main()
