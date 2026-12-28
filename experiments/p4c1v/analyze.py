"""P4-C1-V analysis (docs/P4C1V_PROTOCOL.md).

  python experiments/p4c1v/analyze.py check <session>    integrity of one session (P4-C1 check + HG gate logged)
  python experiments/p4c1v/analyze.py writes <session>   engine SSD writes of one session and the cumulative budget
  python experiments/p4c1v/analyze.py smoke              development smoke gates K1-K7
  python experiments/p4c1v/analyze.py primary            frozen holdout gates, decisions, figures

Reuses the frozen P4-C1 analysis functions (metrics, pooled ratios with the two bootstraps, Spearman, integrity check)
by loading experiments/p4c1/analyze.py and pointing it at results/p4c1v with the P4C1V tag. Nothing is fitted.
"""
from __future__ import annotations

import gzip
import importlib.util
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


D = _load("p4c1v_design_an", HERE / "design.py")
PV = _load("p4c1v_predict_eval_an", HERE / "predict_eval.py")
A1 = _load("p4c1_analyze_for_v", ROOT / "experiments/p4c1/analyze.py")
RES = ROOT / "results" / "p4c1v"
FIG = ROOT / "reports" / "figures" / "p4c1v"
TAG = "P4C1V"
EVAL_SESSIONS = tuple(f"eval_s{k}" for k in D.SESSIONS)
HIGH, LOW = ("HS", "HO"), ("LS", "LN")
mean, med, gm, p95, pooled_ratio, spearman, run_metrics = A1.mean, A1.med, A1.gm, A1.p95, A1.pooled_ratio, A1.spearman, A1.run_metrics

_scored1 = A1.scored


def scored(rows):
    """The P4-C1 scoring with the P4-C1-V tag (the frozen function filters on its own tag, so rows are re-tagged)."""
    return _scored1([dict(r, wl="P4C1") if r.get("wl") == TAG else dict(r, wl="_other") for r in rows])


A1.RES, A1.scored = RES, scored          # point the frozen helpers (load, check) at this phase's data


def check(name):
    c = A1.check(name)
    _, rows, _, _, _ = A1.load(name)
    xs = scored(rows)
    c["hg_gate_logged"] = all(isinstance(x.get("gate"), dict) and "flag" in x["gate"] for x in xs if x["policy"] == "HG")
    c["code_hash"] = next((p.get("code_hash") for p in A1.jl(RES / name / "phases.jsonl") if p["phase"] == "RUN"), None)
    c["code_hash_ok"] = c["code_hash"] == D.code_hash()
    c["pass"] = bool(c["pass"] and c["hg_gate_logged"] and c["code_hash_ok"])
    (RES / name / "session_check.json").write_text(json.dumps(c, indent=1, default=str))
    print(json.dumps({"session": name, "pass": c["pass"], "hg_gate_logged": c["hg_gate_logged"], "code_hash_ok": c["code_hash_ok"]}))
    return c


def _samples(name):
    d = RES / name
    p = d / f"samples_{name}.jsonl"
    if p.exists():
        return [json.loads(l) for l in open(p)]
    pz = d / f"samples_{name}.jsonl.gz"
    return [json.loads(l) for l in gzip.open(pz, "rt")] if pz.exists() else []


def _growth(F, k, per_pid=False):
    v = [(s.get("llm_pid"), s[k]) for s in F if s.get(k) is not None]
    if not v:
        return None
    if not per_pid:
        return v[-1][1] - v[0][1]
    seg = {}
    for pid, x in v:
        lo, hi = seg.get(pid, (x, x))
        seg[pid] = (min(lo, x), max(hi, x))
    return sum(hi - lo for lo, hi in seg.values())


def writes(name):
    """Engine (LLM worker) and system SSD writes of a session, and the cumulative live total, against the frozen
    write budget (protocol section 10). Exit status 1 when the budget is exceeded (the chain then stops)."""
    F = [s for s in _samples(name) if "pressure" in s]
    w = {"session": name, "llm_written_gb": (_growth(F, "llm_disk_written_mb", per_pid=True) or 0) / 1024,
         "system_written_gb": (_growth(F, "disk_written_mb") or 0) / 1024}
    p = RES / "ssd_writes.json"
    led = json.loads(p.read_text()) if p.exists() else {}
    led[name] = w
    live = sum(v["llm_written_gb"] for k, v in led.items() if k.startswith("eval_s") or k == "smoke")
    out = {"ledger": led, "cumulative_live_llm_gb": live, "budget": D.WRITE_BUDGET_GB,
           "session_ok": w["llm_written_gb"] <= D.WRITE_BUDGET_GB["session"],
           "cumulative_ok": live <= D.WRITE_BUDGET_GB["cumulative_live"]}
    led_out = dict(led)
    p.write_text(json.dumps(led_out, indent=1))
    print(json.dumps(out, indent=1))
    return out["session_ok"] and out["cumulative_ok"]


def by_run(xs):
    g = defaultdict(list)
    for x in xs:
        g[(x["workload"], x["seed"], x["policy"])].append(x)
    return g


def invariants(xs):
    bad = defaultdict(int)
    for (w, s, p), rr in by_run(xs).items():
        rr = sorted(rr, key=lambda x: x["wall_start"])
        last_turn = {}
        for x in rr:
            if x["turn"] <= last_turn.get(x["lsess"], -1):
                bad["session_order"] += 1
            last_turn[x["lsess"]] = x["turn"]
            if p in ("CG", "HG"):
                if (x.get("bypass_of_pick") or 0) > D.B_MAX:
                    bad[f"{p}_bypass_bound"] += 1
                if x["reason"] in ("gate_on_ca", "gate_on_same") and not x["gate"]["flag"]:
                    bad[f"{p}_gate_reason"] += 1
                if x["reason"] == "gate_off_fifo" and x["differs_from_fifo"]:
                    bad[f"{p}_fifo_when_off"] += 1
                if p == "HG" and x["gate"].get("kind") != D.HG_GATE:
                    bad["HG_wrong_gate"] += 1
                if p == "CG" and x["gate"].get("kind") != "queue":
                    bad["CG_wrong_gate"] += 1
            if p == "FIFO" and x["differs_from_fifo"]:
                bad["fifo"] += 1
    return dict(bad)


def smoke():
    c = check("smoke")
    _, rows, _, _, _ = A1.load("smoke")
    xs = scored(rows)
    inv = invariants(xs)
    ag = [x["agree"] for x in xs if x["agree"] is not None]
    hs = [x for x in xs if x["workload"] == "HS" and x["policy"] == "HG"]
    ls = [x for x in xs if x["workload"] == "LS" and x["policy"] == "HG"]
    gates = {"K1_aligned_verified": c["integrity"] == 1.0 and c["n_runs_unverified"] == 0 and c["n_runs_verified"] == c["policy_runs"],
             "K2_arrivals": c["dispatch_before_arrival"] == 0,
             "K3_decision_log": c["decision_fields_complete"] and c["hg_gate_logged"] and not inv,
             "K4_streamed_multitoken": c["streamed_all"] and (mean([x.get("completion_tokens") for x in xs]) or 0) > 8,
             "K5_modelB_streamed": bool(ag) and sum(map(bool, ag)) / len(ag) >= 0.95,
             "K6_gate_behaviour": any(x["gate_on"] for x in hs) and not any(x["gate_on"] for x in ls),
             "K7_guards_sentinel_restore": c["guards_every_request"] and c["sentinels"] >= c["policy_runs"] and c["restore_ok"]}
    runs = by_run(xs)
    timing = {}
    for (w, s, p), v in runs.items():
        tr = D.make_trace(w, s); tr["requests"] = tr["requests"][:len(v)]
        timing[f"{w}-{s}-{p}"] = {"obs_makespan": run_metrics(v)["makespan_s"],
                                  "sim_makespan": D.summary(D.simulate(tr, p, tok_seed=s))["makespan"]}
    out = {"gates": gates, "pass": all(gates.values()), "invariant_violations": inv, "timing": timing,
           "agree": sum(map(bool, ag)) / len(ag) if ag else None, "n_agree": len(ag),
           "hg_gate_share_HS": mean([float(x["gate_on"]) for x in hs]), "hg_gate_share_LS": mean([float(x["gate_on"]) for x in ls]),
           "check": {k: c[k] for k in ("n_requests", "n_aligned", "policy_runs", "n_runs_verified", "swap_growth_mb", "pressure_max", "thermal_max")}}
    (RES / "smoke" / "smoke_gates.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))
    return out


# ------------------------------------------------------------------ holdout analysis
def sched_gates(pol, runs, met, complete, T, key):
    """Gates S1-S6 (protocol section 8) for gated policy `pol` (HG primary; CG replication)."""
    hs, ls = T("HS"), T("LS")
    grp = lambda ts, a, b, f="a2ft": [({x["rid"]: x[f] for x in runs[(w, s, a)]}, {x["rid"]: x[f] for x in runs[(w, s, b)]}) for w, s in ts]
    r = lambda t, p, q="FIFO", k="p95_a2ft": met[key(t, p)][k] / met[key(t, q)][k]
    g = {}
    s1 = {"vs_FIFO": pooled_ratio(grp(hs, pol, "FIFO")), "CA_vs_FIFO": pooled_ratio(grp(hs, "CA", "FIFO")),
          "vs_CA": pooled_ratio(grp(hs, pol, "CA"))}
    a, b = s1["vs_FIFO"]["ratio"], s1["CA_vs_FIFO"]["ratio"]
    s1["retention"] = math.log(a) / math.log(b) if b <= 0.95 and a > 0 else None
    s1["part_a"] = bool(a <= 0.90 and s1["vs_FIFO"]["upper"] < 1.00)
    s1["part_b"] = True if s1["retention"] is None else s1["retention"] >= 0.70
    s1["pass"] = s1["part_a"] and s1["part_b"]
    s1["a2c"] = pooled_ratio(grp(hs, pol, "FIFO", "a2c"))
    s1["p50_a2ft"] = pooled_ratio(grp(hs, pol, "FIFO"), med)
    s1["mean_a2ft"] = pooled_ratio(grp(hs, pol, "FIFO"), mean)
    g["S1"] = s1
    s2 = {"LS_pooled": pooled_ratio(grp(ls, pol, "FIFO")),
          "per_trace": {f"{w}-{s}": r((w, s), pol) for w, s in ls + T("LN")},
          "gate_share_low_live": mean([met[key(t, pol)]["gate_share"] for t in ls + T("LN")])}
    s2["pass"] = bool(s2["LS_pooled"]["ratio"] <= 1.05 and s2["LS_pooled"]["upper"] <= 1.10 and all(v <= 1.10 for v in s2["per_trace"].values()))
    g["S2"] = s2
    mw = {}
    for t in hs + T("NZ") + T("MN"):
        cw, fw = met[key(t, pol)]["max_wait"], met[key(t, "FIFO")]["max_wait"]
        mw[f"{t[0]}-{t[1]}"] = {"max_wait": cw, "fifo_max_wait": fw, "pass": cw <= max(1.10 * fw, D.W_MAX_S + 15)}
    starv = {}
    for t in complete:
        fw = {x["rid"]: x["wait"] for x in runs[(t[0], t[1], "FIFO")]}
        starv[f"{t[0]}-{t[1]}"] = sum(1 for x in runs[(t[0], t[1], pol)] if x["wait"] - fw.get(x["rid"], x["wait"]) > D.W_MAX_S)
    ws = gm([r(t, pol, k="worst_session_mean_a2ft") for t in hs])
    nonover = sum(v for k, v in starv.items() if not k.startswith("HO"))
    g["S3"] = {"max_wait": mw, "worst_session_gm_HS": ws, "starvation_events": starv, "starvation_nonoverloaded": nonover,
               "jain_vs_fifo_HS": gm([r(t, pol, k="jain_session_mean") for t in hs]),
               "pass": bool(all(v["pass"] for v in mw.values()) and ws is not None and ws <= 1.10 and nonover == 0)}
    s4 = {f"{w}-{s}": r((w, s), pol) for w, s in T("NZ") + T("MN")}
    g["S4"] = {"per_trace": s4, "pass": bool(s4) and all(v <= 1.10 for v in s4.values())}
    per = {f"{w}-{s}": r((w, s), pol) for w, s in hs}
    loo = {f"{w}-{s}": pooled_ratio(grp([t for t in hs if t != (w, s)], pol, "FIFO"))["ratio"] for w, s in hs}
    need = math.ceil(2 * len(hs) / 3)
    g["S5"] = {"per_trace": per, "n_le_1": sum(v <= 1.00 for v in per.values()), "need": need, "leave_one_out": loo,
               "gm_per_trace": gm(list(per.values())),
               "pass": bool(sum(v <= 1.00 for v in per.values()) >= need and all(v <= 0.95 for v in loo.values()))}
    if pol == "HG":
        s6 = {"HS_vs_CG": pooled_ratio(grp(hs, "HG", "CG")), "LS_vs_CG": pooled_ratio(grp(ls, "HG", "CG"))}
        s6["pass"] = bool(all(v["ratio"] <= 1.05 and v["upper"] <= 1.10 for v in s6.values()))
        g["S6"] = s6
    return g


def sched_decision(g, V, OPP, E_ok, pol):
    extra = ["S4", "S5"] + (["S6"] if pol == "HG" else [])
    if not V or not OPP or not E_ok:
        return "INCONCLUSIVE"
    if all(g[k]["pass"] for k in ("S1", "S2", "S3", *extra)):
        return "GO"
    if g["S1"]["part_a"] and g["S2"]["pass"] and g["S3"]["pass"] and \
            sum(not x for x in [g["S1"]["part_b"]] + [g[k]["pass"] for k in extra]) == 1:
        return "CONDITIONAL GO"
    return "NO-GO"


def prediction(all_rows, E_agree, live_low_share):
    runs = PV.runs_from_rows(all_rows, TAG)
    recs = PV.records(runs, "FIFO")
    k = D.HG_GATE
    summ = PV.summarize(recs)
    dev = json.loads((RES / "dev" / "predictor_dev.json").read_text())
    tabs = dev["calibration_tables"]
    c = summ[k]
    ci = PV.cluster_ci(recs, k, "Yq")
    stab = PV.stability(runs, (k, "queue", "history"))
    low = c["low_false_activation"]
    n_ok = (c["Yq"]["n"] or 0) >= 100 and c["Yq"]["base_rate"] is not None and 0.05 <= c["Yq"]["base_rate"] <= 0.95
    crit = {"precision_ge_0.95": (c["Yq"]["precision"] or 0) >= 0.95, "recall_ge_0.80": (c["Yq"]["recall"] or 0) >= 0.80,
            "precision_lb_ge_0.90": bool(ci["precision_ci"]) and ci["precision_ci"][0] >= 0.90,
            "recall_lb_ge_0.70": bool(ci["recall_ci"]) and ci["recall_ci"][0] >= 0.70,
            "fpr_le_0.05": (c["Yq"]["fpr"] if c["Yq"]["fpr"] is not None else 1) <= 0.05,
            "low_false_activation_le_0.05": (low["share"] if low["share"] is not None else 1) <= 0.05 and (live_low_share if live_low_share is not None else 1) <= 0.05,
            "Y4_precision_ge_0.80": (c["Y4"]["precision"] or 0) >= 0.80, "Y4_recall_ge_0.70": (c["Y4"]["recall"] or 0) >= 0.70,
            "budget_stability_ge_0.90": all((v or {}).get(k, 0) >= 0.90 for v in stab.values())}
    if not n_ok or (E_agree or 0) < 0.95:
        dec = "INCONCLUSIVE"
    elif all(crit.values()):
        dec = "GO"
    elif (c["Yq"]["precision"] or 0) >= 0.90 and (c["Yq"]["recall"] or 0) >= 0.70 and crit["low_false_activation_le_0.05"]:
        dec = "CONDITIONAL GO"
    else:
        dec = "NO-GO"
    by_wl = {w: PV.summarize([x for x in recs if x["workload"] == w], (k, "queue", "history")) for w in sorted({x["workload"] for x in recs})}
    other = {p: PV.summarize(PV.records(runs, p), (k, "queue", "history")) for p in ("CA", "CG", "HG")}
    return {"selected": k, "summary": summ, "ci_selected_Yq": ci, "ci_queue_Yq": PV.cluster_ci(recs, "queue", "Yq"),
            "ci_selected_Y4": PV.cluster_ci(recs, k, "Y4"),
            "calibration": {p: PV.calibration(recs, p, tabs[p]) for p in (k, "queue", "history", "static")},
            "budget_stability": stab, "low_false_activation_live_HG": live_low_share, "criteria": crit, "decision": dec,
            "by_workload": by_wl, "other_policies": other, "n_fifo_runs": sum(1 for x in runs if x[2] == "FIFO")}


def primary(sessions=EVAL_SESSIONS, out_name="primary"):
    checks = {n: check(n) for n in sessions if (RES / n).exists()}
    xs, all_rows = [], []
    for n in checks:
        _, rows, _, _, _ = A1.load(n)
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
           "planned_traces": sum(len(v) for v in D.SESSIONS.values()), "runs": met, "invariant_violations": invariants(xs),
           "code_hash": D.code_hash(), "hg_gate": D.HG_GATE}
    ag = [x["agree"] for x in xs if x["agree"] is not None]
    out["E"] = {"agree": mean([float(a) for a in ag]), "n": len(ag),
                "by_policy": {p: mean([float(x["agree"]) for x in xs if x["agree"] is not None and x["policy"] == p]) for p in D.POLICIES}}
    out["V"] = bool(len(checks) == len(sessions) and all(c["pass"] for c in checks.values()) and len(T("HS")) >= 4
                    and len(T("LS")) >= 2 and not out["invariant_violations"])
    out["OPP"] = {"multi_head_share_fifo_HS": mean([met[key(t, "FIFO")]["multi_head_share"] for t in T("HS")])}
    out["OPP"]["pass"] = bool((out["OPP"]["multi_head_share_fifo_HS"] or 0) >= 0.30)
    E_ok = (out["E"]["agree"] or 0) >= 0.90
    for pol in ("HG", "CG"):
        g = sched_gates(pol, runs, met, complete, T, key)
        out[f"gates_{pol}"] = g
        out[f"decision_scheduling_{pol}"] = sched_decision(g, out["V"], out["OPP"]["pass"], E_ok, pol)
    # CA vs FIFO (reported), HO stress (reported)
    grp = lambda ts, a, b: [({x["rid"]: x["a2ft"] for x in runs[(w, s, a)]}, {x["rid"]: x["a2ft"] for x in runs[(w, s, b)]}) for w, s in ts]
    out["CA_reported"] = {"HS_pooled": pooled_ratio(grp(T("HS"), "CA", "FIFO")), "LS_pooled": pooled_ratio(grp(T("LS"), "CA", "FIFO")),
                          "per_trace": {f"{w}-{s}": met[key((w, s), "CA")]["p95_a2ft"] / met[key((w, s), "FIFO")]["p95_a2ft"] for w, s in complete}}
    out["HO_stress"] = {f"{w}-{s}": {p: met[key((w, s), p)]["p95_a2ft"] / met[key((w, s), "FIFO")]["p95_a2ft"] for p in ("CA", "CG", "HG")} for w, s in T("HO")}
    # gate validity across traces (reported for both gates)
    gv = {}
    for pol in ("CG", "HG"):
        gs = [met[key(t, pol)]["gate_share"] for t in complete]
        es = [met[key(t, "FIFO")]["event_share"] for t in complete]
        hi = [met[key(t, pol)]["gate_share"] for t in complete if t[0] in HIGH]
        lo = [met[key(t, pol)]["gate_share"] for t in complete if t[0] in LOW]
        gv[pol] = {"spearman": spearman(gs, es) if len(complete) >= 4 else None, "separation": bool(hi and lo and min(hi) > max(lo)),
                   "gate_share": {f"{t[0]}-{t[1]}": v for t, v in zip(complete, gs)}}
    gv["fifo_event_share"] = {f"{t[0]}-{t[1]}": met[key(t, "FIFO")]["event_share"] for t in complete}
    out["gate_validity"] = gv
    live_low = mean([met[key(t, "HG")]["gate_share"] for t in T("LS") + T("LN")])
    out["prediction"] = prediction(all_rows, out["E"]["agree"], live_low)
    out["decision_prediction"] = out["prediction"]["decision"]
    pw = {}
    for wl in D.WORKLOADS:
        ts = T(wl)
        if not ts:
            continue
        pw[wl] = {"n_traces": len(ts)}
        for p in D.POLICIES:
            for k in ("p50_a2ft", "p95_a2ft", "mean_a2ft", "p95_a2c", "p50_wait", "p95_wait", "max_wait", "hit_share", "residency_share",
                      "event_share", "recompute_tokens", "overrides", "multi_head_share", "differs_share", "gate_share",
                      "throughput_per_min", "goodput_per_min", "makespan_s", "jain_session_mean", "worst_session_mean_a2ft",
                      "agree", "sched_us_p50", "sched_us_max", "n_out_mean"):
                pw[wl][f"{p}_{k}"] = mean([met[key(t, p)][k] for t in ts])
            if p != "FIFO":
                pw[wl][f"{p}_p95_ratio_gm"] = gm([met[key(t, p)]["p95_a2ft"] / met[key(t, "FIFO")]["p95_a2ft"] for t in ts])
                pw[wl][f"{p}_p95c_ratio_gm"] = gm([met[key(t, p)]["p95_a2c"] / met[key(t, "FIFO")]["p95_a2c"] for t in ts])
    out["per_workload"] = pw
    reasons = defaultdict(lambda: defaultdict(int))
    for x in xs:
        if x["policy"] in ("CG", "HG"):
            reasons[x["policy"]][x["reason"]] += 1
    out["reasons"] = {k: dict(v) for k, v in reasons.items()}
    out["resources"] = {n: {k: c.get(k) for k in ("swap_start_mb", "swap_growth_mb", "pressure_max", "thermal_max", "gpu_in_use_mb_max",
                                                  "sentinel_ratio_max", "sentinel_flags", "power", "skipped_traces")} for n, c in checks.items()}
    wp = RES / "ssd_writes.json"
    out["ssd_writes"] = json.loads(wp.read_text()) if wp.exists() else None
    (RES / f"{out_name}.json").write_text(json.dumps(out, indent=1, default=str))
    figures(met, complete)
    show = {k: out[k] for k in ("sessions", "traces_complete", "V", "OPP", "decision_scheduling_HG", "decision_scheduling_CG", "decision_prediction")}
    print(json.dumps(show, indent=1, default=str))
    for pol in ("HG", "CG"):
        g = out[f"gates_{pol}"]
        print(pol, {k: v["pass"] for k, v in g.items()}, "S1", round(g["S1"]["vs_FIFO"]["ratio"], 3), [round(x, 3) for x in g["S1"]["vs_FIFO"]["ci"]],
              "S2", round(g["S2"]["LS_pooled"]["ratio"], 3), "per-trace HS", {k: round(v, 2) for k, v in g["S5"]["per_trace"].items()})
    print("prediction", out["prediction"]["criteria"])
    return out


COL = {"FIFO": "#7a7a7a", "CA": "#d9822b", "CG": "#1a9e77", "HG": "#2f6fdb"}


def figures(met, complete):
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
                ax.scatter(j + (i - len(ts) / 2) * 0.07, met[f"{w}-{s}-{p}"]["p95_a2ft"], color=COL[p], s=20, zorder=3)
            ax.hlines(gm([met[f"{w}-{s}-{p}"]["p95_a2ft"] for w, s in ts]), j - 0.3, j + 0.3, color=COL[p], lw=2)
        ax.set_xticks(range(len(D.POLICIES))); ax.set_xticklabels(D.POLICIES)
        ax.set_title(f"{wl} ({D.WORKLOADS[wl]['contention']}, {D.WORKLOADS[wl]['load']}), n={len(ts)}", fontsize=8)
        ax.grid(axis="y", color="#e5e5e5"); ax.set_axisbelow(True); ax.set_ylim(bottom=0)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    axs[0].set_ylabel("P95 arrival-to-first-token (s), per trace")
    fig.tight_layout(); fig.savefig(FIG / "p95_a2ft_by_policy.png", dpi=150); plt.close(fig)
    hs = [t for t in complete if t[0] == "HS"]
    if hs:
        fig, ax = plt.subplots(figsize=(5.2, 3.4))
        for j, p in enumerate(("CA", "CG", "HG")):
            v = [met[f"{w}-{s}-{p}"]["p95_a2ft"] / met[f"{w}-{s}-FIFO"]["p95_a2ft"] for w, s in hs]
            ax.scatter([j] * len(v), v, color=COL[p], s=24, zorder=3)
            for (w, s), y in zip(hs, v):
                ax.annotate(str(s), (j, y), fontsize=6, xytext=(4, -2), textcoords="offset points", color="#555555")
        ax.axhline(1.0, color="#999999", lw=1, ls="--")
        ax.set_xticks(range(3)); ax.set_xticklabels(["CA / FIFO", "CG / FIFO", "HG / FIFO"])
        ax.set_ylabel("HS per-trace P95 A2FT ratio"); ax.set_xlim(-0.5, 2.7)
        ax.grid(axis="y", color="#eeeeee")
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        fig.tight_layout(); fig.savefig(FIG / "hs_per_trace_ratios.png", dpi=150); plt.close(fig)


def main():
    a = sys.argv[1:]
    if a[0] == "check":
        check(a[1])
    elif a[0] == "writes":
        sys.exit(0 if writes(a[1]) else 1)
    elif a[0] == "smoke":
        smoke()
    elif a[0] == "primary":
        primary()


if __name__ == "__main__":
    main()
