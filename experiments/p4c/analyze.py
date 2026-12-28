"""P4-C analysis (docs/P4C_PROTOCOL.md).

  python experiments/p4c/analyze.py check <session>     integrity of one experiment session
  python experiments/p4c/analyze.py smoke               smoke gates C1-C6
  python experiments/p4c/analyze.py primary             frozen gates and decision, figures

Measured: server-reported cached tokens (aligned log), client wall clocks, sampler resources.
Estimated: model B predictions logged at decision time. Nothing is fitted.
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


D = _load("p4c_design_an", HERE / "design.py")
RES = ROOT / "results" / "p4c"
FIG = ROOT / "reports" / "figures" / "p4c"
EVAL_SESSIONS = ("eval_s1", "eval_s2", "eval_s3", "eval_s4")
NB, SEED, SLO_S, IDLE_FLAG_S = 5000, 1, 10.0, 2.0
DECISION_FIELDS = ("rid", "lsess", "arr_s", "arrival_wall", "decision_wall", "pred_cached_B", "est_store_mib_before",
                   "n_queue", "n_heads", "override", "differs_from_fifo", "policy", "workload", "seed")


def jl(p):
    p = Path(p)
    return [json.loads(l) for l in open(p)] if p.exists() else []


def gm(v):
    v = [x for x in v if x is not None and x > 0]
    return math.exp(sum(math.log(x) for x in v) / len(v)) if v else None


def p95(v):
    return D.p95(v)


def load(name):
    d = RES / name
    rows = sorted(jl(d / f"annotated_{name}.jsonl"), key=lambda r: r.get("wall_start", 0))
    raw = jl(d / f"raw_{name}.jsonl")
    S = [s for s in jl(d / f"samples_{name}.jsonl") if "pressure" in s]
    ph = jl(d / "phases.jsonl")
    return d, rows, raw, S, ph


def scored(rows):
    """Session requests of every policy run, with derived latency fields."""
    out = []
    for r in rows:
        if r.get("kind") != "session" or r.get("wl") != "P4C" or "wall_start" not in r:
            continue
        x = dict(r)
        x["wait"] = r["wall_start"] - r["arrival_wall"]
        x["dttft"] = r.get("ttft_probe_s")
        x["a2ft"] = x["wait"] + (x["dttft"] or 0)
        x["a2c"] = r["wall_end"] - r["arrival_wall"]
        rc = r.get("rt_cached")
        x["obs_chunks"] = None if rc is None else (rc // 256) * 256
        x["agree"] = None if rc is None or r.get("pred_cached_B") is None else x["obs_chunks"] == r["pred_cached_B"]
        x["hit"] = None if rc is None else rc >= 256
        x["cliff"] = bool(r.get("revisit")) and rc is not None and x["obs_chunks"] < r.get("expected_reusable", 0)
        x["first_after_idle"] = (r.get("idle_before_s") or 0) >= IDLE_FLAG_S
        out.append(x)
    return out


def run_metrics(xs):
    a = [x["a2ft"] for x in xs]
    by_s = defaultdict(list)
    for x in xs:
        by_s[x["lsess"]].append(x["a2ft"])
    sess_mean = {s: sum(v) / len(v) for s, v in by_s.items()}
    t0 = min(x["arrival_wall"] for x in xs)
    span = max(x["wall_end"] for x in xs) - t0
    jain = (sum(sess_mean.values()) ** 2) / (len(sess_mean) * sum(v * v for v in sess_mean.values())) if sess_mean else None
    return {"n": len(xs), "p50_a2ft": sorted(a)[len(a) // 2], "p95_a2ft": p95(a), "mean_a2ft": sum(a) / len(a),
            "p50_dttft": sorted(x["dttft"] for x in xs)[len(xs) // 2], "p95_dttft": p95([x["dttft"] for x in xs]),
            "p50_wait": sorted(x["wait"] for x in xs)[len(xs) // 2], "p95_wait": p95([x["wait"] for x in xs]),
            "max_wait": max(x["wait"] for x in xs), "p95_a2c": p95([x["a2c"] for x in xs]),
            "hit_share": sum(bool(x["hit"]) for x in xs) / len(xs),
            "revisit_full_share": (sum(not x["cliff"] for x in xs if x.get("revisit")) / max(1, sum(bool(x.get("revisit")) for x in xs))),
            "cliff_requests": sum(x["cliff"] for x in xs), "overrides": sum(bool(x.get("override")) for x in xs),
            "multi_head_share": sum((x.get("n_heads") or 0) >= 2 for x in xs) / len(xs),
            "differs_share": sum(bool(x.get("differs_from_fifo")) for x in xs) / len(xs),
            "throughput_per_min": len(xs) / span * 60, "goodput_per_min": sum(v <= SLO_S for v in a) / span * 60,
            "makespan_s": span, "worst_session_mean_a2ft": max(sess_mean.values()), "jain_session_mean": jain,
            "agree": (sum(bool(x["agree"]) for x in xs if x["agree"] is not None) / max(1, sum(x["agree"] is not None for x in xs))),
            "first_after_idle_n": sum(x["first_after_idle"] for x in xs)}


# ------------------------------------------------------------------ session integrity
def check(name):
    d, rows, raw, S, ph = load(name)
    req = [r for r in raw if "wall_start" in r]
    ck = json.loads((d / "checkpoint.json").read_text()) if (d / "checkpoint.json").exists() else []
    gc = json.loads((d / "guard_checks.json").read_text()) if (d / "guard_checks.json").exists() else {}
    restore = json.loads((d / "restore_check.json").read_text()) if (d / "restore_check.json").exists() else []
    rb = _load("p4b_run_check_c", ROOT / "experiments/p4b/run.py")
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
         "swap_growth_mb": (max(x["swap_used_mb"] for x in S) - S[0]["swap_used_mb"]) if S else None,
         "thermal_max": max([p.get("thermal") or 0 for p in ph if "thermal" in p]
                            + [((r.get("res3") or {}).get("during") or {}).get("thermal_max") or 0 for r in rows], default=None),
         "gpu_in_use_mb_max": max((g["gpu_in_use_mb"] or 0 for g in G), default=None),
         "gpu_device_util_mean_pct": (sum(g.get("gpu_device_util_pct") or 0 for g in G) / len(G)) if G else None,
         "sentinel_ratio_max": max((p.get("ratio") or 0 for p in ph if p["phase"] == "SENTINEL"), default=None),
         "n_runs_verified": sum(bool(v.get("verified")) for v in ck), "n_runs_unverified": sum(not v.get("verified") for v in ck),
         "resets": len(resets), "resets_runtime_ok": all(rb.runtime_ok(p.get("runtime")) for p in resets),
         "guard_invocation": gc, "restore_ok": any(x.get("modelKey") == "qwen/qwen3-vl-8b" and x.get("contextLength") == 8192
                                                   and x.get("parallel") == 4 for x in restore),
         "dispatch_before_arrival": sum(x["wait"] < -0.01 for x in xs),
         "decision_fields_complete": all(all(f in x for f in DECISION_FIELDS) for x in xs),
         "sentinels": sum(1 for p in ph if p["phase"] == "SENTINEL" and p.get("pos") == "end"),
         "policy_runs": sum(1 for p in ph if p["phase"] == "PRUN" and p["kind"] == "start")}
    c["integrity"] = c["n_aligned"] / c["n_requests"] if c["n_requests"] else 0.0
    c["guards_every_request"] = gc.get("n_runner_checks") == gc.get("n_requests") == c["n_requests"] + c["n_skipped"]
    c["pass"] = bool(c["completed"] and not c["stops"] and c["integrity"] >= 0.99 and c["n_runs_unverified"] == 0
                     and c["n_runs_verified"] == c["policy_runs"] and c["resets_runtime_ok"] and c["restore_ok"]
                     and c["guards_every_request"] and c["dispatch_before_arrival"] == 0)
    (d / "session_check.json").write_text(json.dumps(c, indent=1, default=str))
    print(json.dumps({k: v for k, v in c.items() if k != "stops"}, indent=1, default=str))
    return c


def by_run(xs):
    g = defaultdict(list)
    for x in xs:
        g[(x["workload"], x["seed"], x["policy"])].append(x)
    return g


def smoke():
    c = check("smoke")
    _, rows, _, _, ph = load("smoke")
    xs = scored(rows)
    runs = by_run(xs)
    m = {f"{k[0]}-{k[1]}-{k[2]}": run_metrics(v) for k, v in runs.items()}
    pol_multi = {p: any(v["multi_head_share"] > 0 for k, v in m.items() if k.endswith(p)) for p in D.POLICIES if any(k.endswith(p) for k in m)}
    gates = {"C1_aligned_verified": c["integrity"] == 1.0 and c["n_runs_unverified"] == 0 and c["n_runs_verified"] == c["policy_runs"],
             "C2_arrivals": c["dispatch_before_arrival"] == 0,
             "C3_decision_log": c["decision_fields_complete"],
             "C4_opportunities": all(pol_multi.values()) and any(v["differs_share"] > 0 for k, v in m.items() if k.endswith("CA")),
             "C5_estimator_resets": all(v["agree"] is not None for v in m.values()) and c["resets_runtime_ok"],
             "C6_guards_sentinel_restore": c["guards_every_request"] and c["sentinels"] >= c["policy_runs"] and c["restore_ok"]}
    out = {"gates": gates, "pass": all(gates.values()), "runs": m, "check": {k: c[k] for k in ("n_requests", "n_aligned", "policy_runs",
                                                                                             "n_runs_verified", "swap_growth_mb", "pressure_max")}}
    (RES / "smoke" / "smoke_gates.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


# ------------------------------------------------------------------ primary analysis
def pooled_ratio(groups, key, stat=p95):
    """groups: list of (ca_values, fifo_values) per trace. Pooled stat ratio and paired cluster-bootstrap CI."""
    def ratio(gs):
        a = [v for g in gs for v in g[0]]; b = [v for g in gs for v in g[1]]
        return stat(a) / stat(b) if a and b and stat(b) else None
    rng = random.Random(SEED)
    bs = [ratio([groups[rng.randrange(len(groups))] for _ in groups]) for _ in range(NB)]
    bs = sorted(x for x in bs if x is not None)
    return {"ratio": ratio(groups), "ci": [bs[int(0.025 * len(bs))], bs[int(0.975 * len(bs)) - 1]] if bs else None, "n_traces": len(groups)}


def mean(v):
    return sum(v) / len(v) if v else None


def primary(sessions=EVAL_SESSIONS, out_name="primary"):
    checks = {n: check(n) for n in sessions if (RES / n).exists()}
    xs = []
    for n in checks:
        _, rows, _, S, _ = load(n)
        for x in scored(rows):
            x["sess"] = n
            xs.append(x)
    runs = by_run(xs)
    traces = sorted({(k[0], k[1]) for k in runs})
    complete = [t for t in traces if all((t[0], t[1], p) in runs for p in D.POLICIES)]
    met = {f"{w}-{s}-{p}": run_metrics(runs[(w, s, p)]) for (w, s, p) in runs}
    out = {"sessions": {n: c["pass"] for n, c in checks.items()}, "traces_complete": [f"{w}-{s}" for w, s in complete],
           "runs": met}
    hc = [t for t in complete if t[0] == D.PRIMARY]
    # validity
    out["V"] = bool(len(checks) == len(sessions) and all(c["pass"] for c in checks.values()) and len(hc) >= 5)
    out["OPP"] = {"multi_head_share_fifo": mean([met[f"{w}-{s}-FIFO"]["multi_head_share"] for w, s in hc]),
                  "differs_share_ca": mean([met[f"{w}-{s}-CA"]["differs_share"] for w, s in hc])}
    out["OPP"]["pass"] = bool(out["OPP"]["multi_head_share_fifo"] is not None and out["OPP"]["multi_head_share_fifo"] >= 0.30)
    # H1
    g = [([x["a2ft"] for x in runs[(w, s, "CA")]], [x["a2ft"] for x in runs[(w, s, "FIFO")]]) for w, s in hc]
    out["H1"] = pooled_ratio(g, "a2ft") if g else None
    if out["H1"]:
        out["H1"]["pass"] = bool(out["H1"]["ratio"] <= 0.90 and out["H1"]["ci"][1] < 1.00)
    gr = [([x["a2ft"] for x in runs[(w, s, "RR")]], [x["a2ft"] for x in runs[(w, s, "FIFO")]]) for w, s in hc]
    out["RR_vs_FIFO_HC8C"] = pooled_ratio(gr, "a2ft") if gr else None
    out["secondary_HC8C"] = {k: pooled_ratio([([x[f] for x in runs[(w, s, "CA")]], [x[f] for x in runs[(w, s, "FIFO")]]) for w, s in hc], f, stat)
                             for k, f, stat in (("mean_a2ft", "a2ft", mean), ("p50_a2ft", "a2ft", lambda v: sorted(v)[len(v) // 2]),
                                                ("p95_dttft", "dttft", p95), ("p95_wait", "wait", p95), ("p95_a2c", "a2c", p95))} if hc else None
    # F1, F2
    f1 = {f"{w}-{s}": {"ca_max_wait": met[f"{w}-{s}-CA"]["max_wait"], "fifo_max_wait": met[f"{w}-{s}-FIFO"]["max_wait"],
                       "limit": max(1.10 * met[f"{w}-{s}-FIFO"]["max_wait"], D.W_MAX_S + 15)} for w, s in hc}
    for v in f1.values():
        v["pass"] = v["ca_max_wait"] <= v["limit"]
    out["F1"] = {"traces": f1, "pass": bool(f1) and all(v["pass"] for v in f1.values())}
    f2 = gm([met[f"{w}-{s}-CA"]["worst_session_mean_a2ft"] / met[f"{w}-{s}-FIFO"]["worst_session_mean_a2ft"] for w, s in hc])
    out["F2"] = {"gm_worst_session_ratio": f2, "pass": f2 is not None and f2 <= 1.10,
                 "jain": {p: mean([met[f"{w}-{s}-{p}"]["jain_session_mean"] for w, s in hc]) for p in D.POLICIES}}
    # per-workload and overall
    pw = {}
    for wl in D.WORKLOADS:
        ts = [t for t in complete if t[0] == wl]
        if not ts:
            continue
        pw[wl] = {"n_traces": len(ts)}
        for p in ("CA", "RR"):
            pw[wl][f"{p}_p95_ratio"] = gm([met[f"{w}-{s}-{p}"]["p95_a2ft"] / met[f"{w}-{s}-FIFO"]["p95_a2ft"] for w, s in ts])
            pw[wl][f"{p}_mean_ratio"] = gm([met[f"{w}-{s}-{p}"]["mean_a2ft"] / met[f"{w}-{s}-FIFO"]["mean_a2ft"] for w, s in ts])
        for p in D.POLICIES:
            for k in ("p50_a2ft", "p95_a2ft", "mean_a2ft", "p95_dttft", "p50_dttft", "p95_wait", "max_wait", "hit_share",
                      "revisit_full_share", "cliff_requests", "overrides", "multi_head_share", "differs_share",
                      "throughput_per_min", "goodput_per_min", "agree", "first_after_idle_n"):
                pw[wl][f"{p}_{k}"] = mean([met[f"{w}-{s}-{p}"][k] for w, s in ts])
    out["per_workload"] = pw
    out["G_overall"] = {"p95_ratio": gm([v["CA_p95_ratio"] for v in pw.values()]), "mean_ratio": gm([v["CA_mean_ratio"] for v in pw.values()])}
    out["NR"] = {"worst": max((v["CA_p95_ratio"] for v in pw.values()), default=None)}
    out["NR"]["pass"] = out["NR"]["worst"] is not None and out["NR"]["worst"] <= 1.10
    ag = [x["agree"] for x in xs if x["agree"] is not None]
    out["E"] = {"agree": mean([float(a) for a in ag]), "n": len(ag),
                "by_policy": {p: mean([float(x["agree"]) for x in xs if x["agree"] is not None and x["policy"] == p]) for p in D.POLICIES},
                "disagreements": [{k: x.get(k) for k in ("workload", "seed", "policy", "rid", "pred_cached_B", "rt_cached", "obs_chunks")}
                                  for x in xs if x["agree"] is False][:50]}
    out["E"]["pass"] = out["E"]["agree"] is not None and out["E"]["agree"] >= 0.95
    # first-after-idle (descriptive)
    fi = [x["dttft"] / gm([y["dttft"] for y in xs if y["workload"] == x["workload"] and y["hit"] == x["hit"] and y["L"] == x["L"]])
          for x in xs if x["first_after_idle"]]
    out["first_after_idle"] = {"n": len(fi), "gm_ratio_to_same_class": gm(fi)}
    # decision
    V, OPP = out["V"], out["OPP"]["pass"]
    H1 = bool(out["H1"] and out["H1"]["pass"]); F = out["F1"]["pass"] and out["F2"]["pass"]
    if not V or not OPP:
        dec = "INCONCLUSIVE" + (" (validity)" if not V else " (lacks decision opportunities)")
    elif H1 and F and out["NR"]["pass"] and out["E"]["pass"]:
        dec = "GO"
    elif H1 and F and (out["E"]["agree"] or 0) >= 0.90:
        dec = "CONDITIONAL GO"
    else:
        dec = "NO-GO"
    out["decision"] = dec
    out["resources"] = {n: {k: c.get(k) for k in ("swap_growth_mb", "pressure_max", "thermal_max", "gpu_in_use_mb_max", "sentinel_ratio_max", "power", "sentinels")} for n, c in checks.items()}
    (RES / f"{out_name}.json").write_text(json.dumps(out, indent=1, default=str))
    figures(xs, runs, met, complete)
    print(json.dumps({k: out[k] for k in ("sessions", "V", "OPP", "H1", "RR_vs_FIFO_HC8C", "F1", "F2", "G_overall", "NR", "decision")}, indent=1, default=str))
    print(json.dumps({"E": {k: out["E"][k] for k in ("agree", "n", "by_policy", "pass")}, "per_workload": pw}, indent=1, default=str))
    return out


def figures(xs, runs, met, complete):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIG.mkdir(parents=True, exist_ok=True)
    col = {"FIFO": "#7a7a7a", "RR": "#2f6fdb", "CA": "#d9822b"}
    wls = [w for w in D.WORKLOADS if any(t[0] == w for t in complete)]
    fig, axs = plt.subplots(1, len(wls), figsize=(3.4 * len(wls), 3.6), sharey=False)
    axs = axs if len(wls) > 1 else [axs]
    for ax, wl in zip(axs, wls):
        ts = [t for t in complete if t[0] == wl]
        for j, p in enumerate(D.POLICIES):
            for i, (w, s) in enumerate(ts):
                v = met[f"{w}-{s}-{p}"]["p95_a2ft"]
                ax.scatter(j + (i - len(ts) / 2) * 0.05, v, color=col[p], s=22, zorder=3)
            ax.hlines(gm([met[f"{w}-{s}-{p}"]["p95_a2ft"] for w, s in ts]), j - 0.3, j + 0.3, color=col[p], lw=2)
        ax.set_xticks(range(3)); ax.set_xticklabels(D.POLICIES)
        ax.set_title(wl, fontsize=10); ax.grid(axis="y", color="#e5e5e5"); ax.set_axisbelow(True)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    axs[0].set_ylabel("P95 arrival-to-first-token (s), per trace")
    fig.tight_layout(); fig.savefig(FIG / "p95_a2ft_by_policy.png", dpi=150); plt.close(fig)
    # predicted vs observed cached tokens
    fig, ax = plt.subplots(figsize=(4.6, 4.2))
    for p in D.POLICIES:
        v = [x for x in xs if x["policy"] == p and x["agree"] is not None]
        ax.scatter([x["pred_cached_B"] for x in v], [x["obs_chunks"] for x in v], s=14, color=col[p], alpha=0.6, label=p)
    ax.plot([0, 8000], [0, 8000], color="#bbbbbb", lw=1, zorder=0)
    ax.set_xlabel("model B predicted cached tokens (at decision)"); ax.set_ylabel("server-reported cached tokens (chunks)")
    ax.legend(frameon=False, fontsize=8); ax.grid(color="#eeeeee")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "estimator_pred_vs_obs.png", dpi=150); plt.close(fig)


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
