"""Analysis of the interleaved 0 vs 2 GiB background check (decision rules: docs/P4A_BGCHECK_PROTOCOL.md section 4).

  python experiments/p4a/analyze_bg.py run|smoke
"""
from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze as A  # noqa: E402

ROOT = A.ROOT
OUTS = {"run": "bgcheck", "smoke": "bgcheck_smoke"}
COL = {"A": "#2a6fdb", "B": "#e07a1f"}


def strat_boot(by_user: dict, seed=1, B=A.B):
    """Geometric-mean ratio; resample pairs within each user (stratified)."""
    rng = random.Random(seed)
    allx = sum(by_user.values(), [])
    est = math.exp(A.mean(allx))
    bs = []
    for _ in range(B):
        xs = []
        for v in by_user.values():
            xs += [rng.choice(v) for _ in v]
        bs.append(math.exp(A.mean(xs)))
    bs.sort()
    return est, [bs[int(0.025 * B)], bs[int(0.975 * B) - 1]]


def paired(rows, key):
    """{(user, qid): {cond: value}} -> per-user log ratios B/A."""
    d = defaultdict(dict)
    for r in rows:
        v = r.get(key)
        if v and not r.get("error") and not r.get("skipped"):
            d[(r["user"], r["qi"])][r["cond"]] = v
    by_user = defaultdict(list)
    for (u, _), c in d.items():
        if "A" in c and "B" in c:
            by_user[u].append(math.log(c["B"] / c["A"]))
    return dict(by_user)


def ratio_block(rows, key):
    bu = paired(rows, key)
    if not bu or sum(len(v) for v in bu.values()) < 2:
        return {"n_pairs": sum(len(v) for v in bu.values())}
    est, ci = strat_boot(bu)
    cest, cci = A.boot_cluster([(u, x) for u, v in bu.items() for x in v])
    return {"n_pairs": sum(len(v) for v in bu.values()), "gm_ratio": est, "ci95_stratified": ci,
            "ci95_cluster_users_descriptive": cci,
            "per_user": {u: {"n": len(v), "gm_ratio": math.exp(A.mean(v))} for u, v in sorted(bu.items())}}


def ols(rows, key):
    """log y ~ cond(B) + block_pos + (user,qid) fixed effects."""
    rr = [r for r in rows if r.get(key) and not r.get("error") and not r.get("skipped")]
    groups = sorted({(r["user"], r["qi"]) for r in rr})
    if len(rr) < len(groups) + 3:
        return None
    gi = {g: i for i, g in enumerate(groups)}
    X = np.zeros((len(rr), 2 + len(groups)))
    y = np.zeros(len(rr))
    for i, r in enumerate(rr):
        X[i, 0] = r["cond"] == "B"
        X[i, 1] = r["block_pos"]
        X[i, 2 + gi[(r["user"], r["qi"])]] = 1
        y[i] = math.log(r[key])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ beta
    dof = len(rr) - np.linalg.matrix_rank(X)
    s2 = float(res @ res) / dof if dof > 0 else float("nan")
    cov = s2 * np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.diag(cov))
    f = lambda j: {"coef": float(beta[j]), "se": float(se[j]), "ratio": math.exp(beta[j]),
                   "ci95_ratio": [math.exp(beta[j] - 1.96 * se[j]), math.exp(beta[j] + 1.96 * se[j])]}
    return {"n": len(rr), "dof": int(dof), "cond_B": f(0), "block_pos_per_step": f(1)}


def decide(rb):
    if "ci95_stratified" not in rb:
        return "insufficient data"
    lo, hi = rb["ci95_stratified"]
    if lo > 1.05 and all(v["gm_ratio"] > 1 for v in rb["per_user"].values()):
        return "effect present (dev)"
    if lo >= 0.95 and hi <= 1.05:
        return "no practical effect"
    return "inconclusive"


def analyze(tag):
    name = OUTS[tag]
    d = ROOT / "results" / "p4a" / name
    rows = sorted(A.jl(d / f"annotated_{name}.jsonl"), key=lambda r: r["wall_start"])
    S = [s for s in A.jl(d / f"samples_{name}.jsonl") if "pressure" in s]
    phases = A.jl(d / "phases.jsonl")
    probes = [r for r in rows if r.get("kind") == "probe"]
    streams = [r for r in rows if r.get("kind") == "stream"]
    for r in rows:                                   # per-request resource deltas from the 4 Hz samples
        ss = [s for s in S if r["wall_start"] <= s["t"] <= r["wall_end"] + 0.25]
        r["_pageins"] = (ss[-1]["pageins"] - ss[0]["pageins"]) if len(ss) > 1 else None
        r["_llm_disk_mb"] = ((ss[-1].get("llm_disk_read_mb") or 0) - (ss[0].get("llm_disk_read_mb") or 0)) if len(ss) > 1 else None
        r["_avail_min"] = min((s["available_mb"] for s in ss), default=None)
        r["_compressed"] = A.mean([s.get("compressed_mb") for s in ss])
        r["_alloc_fp"] = A.mean([s.get("alloc_footprint_mb") for s in ss])
        r["_thermal"] = max((s.get("thermal_state") or 0 for s in ss), default=None)
        r["probe_per_ktok"] = (r["ttft_probe_s"] / r["prompt_tokens"] * 1000) if (r.get("ttft_probe_s") and r.get("prompt_tokens")) else None
    out = {"tag": name, "n_rows": len(rows), "n_probe": len(probes), "n_stream": len(streams),
           "errors": sum(1 for r in rows if r.get("error")), "skipped": sum(1 for r in rows if r.get("skipped")),
           "retries": sum(r.get("retries") or 0 for r in rows)}

    # primary + secondary ratios
    out["primary_probe_ttft"] = rb = ratio_block(probes, "ttft_probe_s")
    out["decision"] = decide(rb)
    out["ols_probe_ttft"] = ols(probes, "ttft_probe_s")
    out["secondary"] = {
        "probe_s_per_ktok": ratio_block(probes, "probe_per_ktok"),
        "stream_e2e": ratio_block(streams, "e2e_s"),
        "stream_ttft": ratio_block(streams, "ttft_stream_s"),
        "stream_tpot": ratio_block(streams, "tpot_s"),
        "ols_stream_e2e": ols(streams, "e2e_s"),
    }
    by = {}
    for c in ("A", "B"):
        p = [r for r in probes if r["cond"] == c and not r.get("error")]
        s = [r for r in streams if r["cond"] == c and not r.get("error")]
        by[c] = {"n_probe": len(p), "probe_ttft_p50": A.q([r.get("ttft_probe_s") for r in p], 0.5),
                 "prompt_tokens_mean": A.mean([r.get("prompt_tokens") for r in p]),
                 "stream_e2e_p50": A.q([r.get("e2e_s") for r in s], 0.5),
                 "accuracy": A.mean([bool(r.get("correct")) for r in s]),
                 "pageins_per_req_mean": A.mean([r["_pageins"] for r in p + s]),
                 "llm_disk_read_mb_per_req_mean": A.mean([r["_llm_disk_mb"] for r in p + s]),
                 "available_min_mb_p50": A.q([r["_avail_min"] for r in p + s], 0.5),
                 "compressed_mb_mean": A.mean([r["_compressed"] for r in p + s]),
                 "alloc_footprint_mb_mean": A.mean([r["_alloc_fp"] for r in p + s]),
                 "thermal_fair_frac": A.mean([(r["_thermal"] or 0) >= 1 for r in p + s])}
    out["by_condition"] = by
    out["by_block_pos"] = {pos: {c: A.gm([r.get("probe_per_ktok") for r in probes if r["block_pos"] == pos and r["cond"] == c])
                                 for c in ("A", "B")} for pos in (1, 2, 3, 4)}
    out["by_user_block"] = [{"user": r0["user"], "cond": r0["cond"], "half": r0["half"], "pos": r0["block_pos"],
                             "target_mb": r0.get("alloc_target_mb"),
                             "probe_gm_s": A.gm([r.get("ttft_probe_s") for r in probes if r["session"] == r0["session"]]),
                             "probe_gm_s_per_ktok": A.gm([r.get("probe_per_ktok") for r in probes if r["session"] == r0["session"]])}
                            for r0 in {r["session"]: r for r in probes}.values()]

    # validity flags (reported, never used to drop data)
    alloc = json.loads((d / "alloc_summary.json").read_text()) if (d / "alloc_summary.json").exists() else {}
    pw = {r.get("power_source") for r in rows}
    targets = [p.get("target") for p in phases if p["phase"] == "BG" and p["kind"] == "start" and p.get("cond") == "B"]
    out["validity"] = {
        "display_asleep_samples": sum(1 for s in S if s.get("display_asleep") is True),
        "display_state_unknown_samples": sum(1 for s in S if s.get("display_asleep") is None),
        "n_samples": len(S),
        "pressure_max": max((s["pressure"] for s in S), default=None),
        "swap_growth_mb": (max(s["swap_used_mb"] for s in S) - S[0]["swap_used_mb"]) if S else None,
        "alloc_safety_events": alloc.get("safety_events"), "alloc_rc": alloc.get("rc"),
        "B_targets_mb": targets, "B_target_clipped_below_1800": any(t is not None and t < 1800 for t in targets),
        "power_sources": sorted(x for x in pw if x), "power_change": len({x for x in pw if x}) > 1,
        "thermal_states": {str(k): sum(s.get("thermal_state") == k for s in S) for k in sorted({s.get("thermal_state") for s in S}, key=str)},
    }
    idle = {}
    for nm in ("IDLE0", "IDLE1"):
        ss = A.in_spans(S, A.spans(phases, nm))
        idle[nm] = {"gpu_device_util_pct_mean": A.mean([s.get("gpu_device_util_pct") for s in ss]),
                    "available_mb_mean": A.mean([s.get("available_mb") for s in ss]), "n": len(ss)}
    out["idle_baseline"] = idle
    (d / "analysis.json").write_text(json.dumps(out, indent=1, default=str))
    figure(name, rows, S)
    return out


def figure(name, rows, S):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    t0 = S[0]["t"] if S else rows[0]["wall_start"]
    fig, ax = plt.subplots(3, 1, figsize=(10, 7.5), sharex=True, gridspec_kw={"height_ratios": [2, 1, 1]})
    for c in ("A", "B"):
        p = [r for r in rows if r.get("kind") == "probe" and r["cond"] == c and r.get("probe_per_ktok")]
        ax[0].scatter([(r["wall_start"] - t0) / 60 for r in p], [r["probe_per_ktok"] for r in p], s=14, color=COL[c],
                      label={"A": "A: 0 MiB", "B": "B: 2,048 MiB"}[c], edgecolors="white", linewidths=0.6)
    ax[0].set_ylabel("probe TTFT (s per 1K tokens)")
    ax[0].legend(frameon=False, loc="upper left")
    tm = [(s["t"] - t0) / 60 for s in S]
    ax[1].plot(tm, [s.get("alloc_footprint_mb") or 0 for s in S], color="#8a5cc2", lw=1.5)
    ax[1].set_ylabel("allocator (MB)")
    ax[2].plot(tm, [s["available_mb"] for s in S], color="#2e9e6b", lw=1.5)
    ax[2].set_ylabel("available (MB)")
    ax[2].set_xlabel("minutes since start")
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
        a.grid(axis="y", color="#e6e6e6", lw=0.8)
    fig.suptitle("Interleaved background-allocation check (dev users k-04 to k-07)", x=0.01, ha="left", fontsize=11)
    fig.tight_layout()
    p = ROOT / "reports" / "figures" / "p4a"
    p.mkdir(parents=True, exist_ok=True)
    fig.savefig(p / f"{name}.png", dpi=150)


if __name__ == "__main__":
    r = analyze(sys.argv[1])
    print(json.dumps({k: r[k] for k in ("n_rows", "errors", "skipped", "decision", "primary_probe_ttft", "validity")}, indent=1, default=str))
