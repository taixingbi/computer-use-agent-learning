"""Summarise P2-C raw files in results/p2c: python scripts/p2c_analyze.py [tag]"""
from __future__ import annotations

import csv
import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

P = Path(__file__).resolve().parents[1] / "results" / "p2c"
INK, INK2, GRID, BLUE, ORANGE, AQUA = "#191919", "#666666", "#e6e6e6", "#257de0", "#f47230", "#00b894"


def load(name, tag):
    p = P / f"raw_{name}{'_' + tag if tag else ''}.jsonl"
    return [json.loads(l) for l in open(p)] if p.exists() else []


def q(xs, p):
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None


def agg(rows):
    t = [r["ttft_s"] for r in rows if r.get("ttft_s")]
    return {"n": len(rows), "errors": sum(bool(r["error"]) for r in rows),
            "prompt_tokens_median": st.median(r["prompt_tokens"] for r in rows if r.get("prompt_tokens")),
            "prompt_token_match_rate": sum(r["prompt_token_match"] for r in rows) / len(rows),
            "common_prefix_median": st.median(r["common_prefix_tokens"] for r in rows),
            "shared_ratio_median": st.median(r["shared_ratio_actual"] for r in rows),
            "ttft_median_s": st.median(t) if t else None, "ttft_p10_s": q(t, .1), "ttft_p90_s": q(t, .9),
            "tpot_median_ms": (lambda x: 1000 * st.median(x) if x else None)([r["tpot_s"] for r in rows if r.get("tpot_s")]),
            "e2e_median_s": st.median(r["e2e_s"] for r in rows if r.get("e2e_s")),
            "completion_tokens_median": st.median(r["completion_tokens"] for r in rows if r.get("completion_tokens")),
            "pressure_max": max(r["resources"].get("pressure_level_max", 0) for r in rows),
            "swap_mb_max": max(r["resources"].get("swap_used_mb_max", 0) for r in rows),
            "available_mb_min": min(r["resources"].get("available_mb_min", 1e9) for r in rows),
            "power": sorted({r["power_source"] for r in rows})}


def style(ax, xl, yl, title):
    ax.set_xlabel(xl, color=INK2); ax.set_ylabel(yl, color=INK2); ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
    for s in ("top", "right"): ax.spines[s].set_visible(False)
    ax.tick_params(colors=INK2)


def main(tag=""):
    out = {}
    sw = [r for r in load("sweep", tag) if r["kind"] == "measure"]
    if sw:
        g = defaultdict(list)
        for r in sw:
            g[r["cond"]].append(r)
        out["sweep"] = {c: agg(v) for c, v in sorted(g.items())}
        x = np.array([r["prompt_tokens"] - r["common_prefix_tokens"] for r in sw if r.get("ttft_s")])
        y = np.array([r["ttft_s"] for r in sw if r.get("ttft_s")])
        b, a = np.polyfit(x, y, 1)
        out["sweep_fit"] = {"model": "TTFT = a + b * (prompt_tokens - common_prefix_tokens)", "a_s": a, "b_ms_per_token": b * 1000,
                            "r2": 1 - ((y - (a + b * x)) ** 2).sum() / ((y - y.mean()) ** 2).sum()}
        fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
        ax.scatter([100 * r["shared_ratio_actual"] for r in sw], [r["ttft_s"] for r in sw], s=10, color=BLUE, alpha=.35,
                   lw=0, label="individual requests")
        xs = [100 * out["sweep"][c]["shared_ratio_median"] for c in out["sweep"]]
        ax.plot(xs, [out["sweep"][c]["ttft_median_s"] for c in out["sweep"]], color=BLUE, lw=2, marker="o", ms=6)
        xx = np.linspace(0, 100, 50)
        ax.plot(xx, a + b * 16384 * (1 - xx / 100), color=ORANGE, lw=1.5, ls="--")
        ax.annotate(f"linear fit: {a:.2f} s + {b * 1000:.3f} ms × uncached tokens (R²={out['sweep_fit']['r2']:.3f})",
                    (xx[12], a + b * 16384 * (1 - xx[12] / 100)), xytext=(10, 12), textcoords="offset points",
                    fontsize=8, color=INK)
        style(ax, "shared prefix with previous request (% of 16K prompt, token-level, measured)",
              "time to first token (s)", "TTFT vs shared-prefix ratio, 16,384-token prompts (median line, n=20/point)")
        fig.text(0.01, 0.01, "Prefix reuse is inferred from TTFT; LM Studio exposes no cache-hit counter.", fontsize=7, color=INK2)
        fig.tight_layout(); fig.savefig(P / f"ttft_vs_shared_prefix{'_' + tag if tag else ''}.png"); plt.close(fig)
    # time-matched view: each measure vs the cold prime sent seconds before it (controls for drift)
    allsw = load("sweep", tag)
    if allsw:
        pairs = defaultdict(list)
        prime = {}
        for r in allsw:
            if r["kind"] == "prime":
                prime[(r["cond"], r["rep"])] = r
            elif (r["cond"], r["rep"]) in prime and r.get("ttft_s"):
                pr = prime[(r["cond"], r["rep"])]
                pairs[r["cond"]].append({"ratio": r["ttft_s"] / pr["ttft_s"], "prime_ttft": pr["ttft_s"],
                                         "measure_ttft": r["ttft_s"], "shared": r["shared_ratio_actual"],
                                         "uncached": r["prompt_tokens"] - r["common_prefix_tokens"],
                                         "t": r["wall_start"]})
        out["sweep_time_matched"] = {c: {"measure_over_prime_median": st.median(x["ratio"] for x in v),
                                         "measure_over_prime_p10": q([x["ratio"] for x in v], .1),
                                         "measure_over_prime_p90": q([x["ratio"] for x in v], .9),
                                         "prime_ttft_median": st.median(x["prime_ttft"] for x in v),
                                         "speedup_median": st.median(1 / x["ratio"] for x in v)}
                                     for c, v in sorted(pairs.items())}
        # per-pair cost model: measure = a + (prime_per_token) * uncached  ->  fit a with prime-derived slope
        allp = [x for v in pairs.values() for x in v]
        resid = [x["measure_ttft"] - x["prime_ttft"] * x["uncached"] / 16384 for x in allp]
        out["sweep_time_matched_fit"] = {"model": "TTFT_measure = a + (TTFT_prime/16384) * uncached_tokens",
                                         "a_median_s": st.median(resid), "a_p10": q(resid, .1), "a_p90": q(resid, .9)}
        t0 = min(r["wall_start"] for r in allsw)
        fig, ax = plt.subplots(figsize=(7, 3.6), dpi=150)
        pr = [r for r in allsw if r["kind"] == "prime" and r.get("ttft_s")]
        ax.plot([(r["wall_start"] - t0) / 60 for r in pr], [r["ttft_s"] for r in pr], "o", ms=3, color=BLUE)
        style(ax, "minutes since sweep start", "cold 16K prefill TTFT (s)",
              "Drift: identical-length cold 16K prompts over the sweep (no OS thermal warning recorded)")
        fig.tight_layout(); fig.savefig(P / f"drift_cold_prefill{'_' + tag if tag else ''}.png"); plt.close(fig)
    sc = [r for r in load("scenarios", tag) if r["kind"] == "measure"]
    if sc:
        g = defaultdict(list)
        for r in sc:
            g[r["cond"]].append(r)
        out["scenarios"] = {c: agg(v) for c, v in sorted(g.items())}
        order = sorted(out["scenarios"], key=lambda c: out["scenarios"][c]["ttft_median_s"])
        fig, ax = plt.subplots(figsize=(7.5, 4), dpi=150)
        ys = range(len(order))
        ax.barh(list(ys), [out["scenarios"][c]["ttft_median_s"] for c in order], color=BLUE, height=.6)
        ax.errorbar([out["scenarios"][c]["ttft_median_s"] for c in order], list(ys),
                    xerr=[[out["scenarios"][c]["ttft_median_s"] - out["scenarios"][c]["ttft_p10_s"] for c in order],
                          [out["scenarios"][c]["ttft_p90_s"] - out["scenarios"][c]["ttft_median_s"] for c in order]],
                    fmt="none", color=INK2, capsize=3, lw=1)
        for i, c in enumerate(order):
            d = out["scenarios"][c]
            ax.annotate(f"{d['ttft_median_s']:.2f}s  (shared {100 * d['shared_ratio_median']:.0f}%)",
                        (d["ttft_p90_s"], i), xytext=(6, -3), textcoords="offset points", fontsize=8, color=INK)
        ax.set_yticks(list(ys)); ax.set_yticklabels(order)
        ax.set_xlim(0, max(out["scenarios"][c]["ttft_p90_s"] for c in order) * 1.45)
        style(ax, "time to first token (s); bar = median, whisker = p10-p90, n=20", "",
              "Prompt-update patterns at ~16K tokens")
        fig.tight_layout(); fig.savefig(P / f"ttft_scenarios{'_' + tag if tag else ''}.png"); plt.close(fig)
    wl = load("workload", tag)
    if wl:
        g = defaultdict(list)
        for r in wl:
            g[(r["policy"], r["turn"])].append(r)
        out["workload"] = {}
        fig, ax = plt.subplots(figsize=(7, 4), dpi=150)
        for pol, col in (("stable", BLUE), ("relevance", ORANGE), ("tail", AQUA)):
            turns = sorted(t for p, t in g if p == pol)
            med = [st.median(r["ttft_s"] for r in g[(pol, t)]) for t in turns]
            shr = [st.median(r["shared_ratio_actual"] for r in g[(pol, t)]) for t in turns]
            tot = [sum(r["e2e_s"] for r in wl if r["policy"] == pol and r["rep"] == rep) for rep in sorted({r["rep"] for r in wl})]
            out["workload"][pol] = {"ttft_median_by_turn": med, "shared_ratio_by_turn": shr,
                                    "session_e2e_total_median_s": st.median(tot),
                                    "ttft_mean_turns_1plus": st.mean(med[1:]),
                                    "prompt_tokens_last_turn": st.median(r["prompt_tokens"] for r in g[(pol, turns[-1])])}
            ax.plot(turns, med, color=col, lw=2, marker="o", ms=5)
            ax.annotate(pol, (turns[-1], med[-1]), xytext=(6, 0), textcoords="offset points", fontsize=8, color=INK)
        style(ax, "turn within session (memory changes at turns 3 and 6)", "TTFT median (s)",
              "Multi-turn workload: memory layout policy (n=reps per point)")
        fig.tight_layout(); fig.savefig(P / f"ttft_workload{'_' + tag if tag else ''}.png"); plt.close(fig)
    tp = load("tpot", tag)
    if tp:
        g = defaultdict(list)
        for r in tp:
            g[r["cond"]].append(r)
        out["tpot"] = {c: {**agg(v), "chunks_per_token": st.median((r.get("n_chunks") or 0) / max(1, r.get("completion_tokens") or 1) for r in v)}
                       for c, v in sorted(g.items())}
    (P / f"summary{'_' + tag if tag else ''}.json").write_text(json.dumps(out, indent=1, default=str))
    for sec in ("sweep", "scenarios", "tpot"):
        if sec in out:
            with open(P / f"summary_{sec}{'_' + tag if tag else ''}.csv", "w", newline="") as f:
                keys = list(next(iter(out[sec].values())).keys())
                w = csv.writer(f); w.writerow(["condition"] + keys)
                for c, d in out[sec].items():
                    w.writerow([c] + [d[k] for k in keys])
            print(f"== {sec}")
            for c, d in out[sec].items():
                print(f"  {c:22s} n={d['n']} pt={d['prompt_tokens_median']} lcp={d['common_prefix_median']} "
                      f"ttft={d['ttft_median_s']} (p90 {d['ttft_p90_s']}) tpot={d['tpot_median_ms']} ct={d['completion_tokens_median']} "
                      f"match={d['prompt_token_match_rate']:.2f} plvl={d['pressure_max']} pw={d['power']}")
    if "sweep_fit" in out:
        print(out["sweep_fit"])
    if "sweep_time_matched" in out:
        print(json.dumps(out["sweep_time_matched"], indent=0)); print(out["sweep_time_matched_fit"])
    if "workload" in out:
        print(json.dumps(out["workload"], indent=0)[:1500])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
