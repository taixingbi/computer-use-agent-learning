"""Paper A (B3): regenerate the claim table and figures from committed P4-D raw/frozen results.

Reads only committed files under results/p4d4, results/p4d5, results/p4d6 (and the frozen code hashes),
verifies the frozen SHA-256 of every analysis module before use, and writes:
  results/paper_a/claims.json, reports/paper_a/CLAIMS_TABLE.md (generated; do not edit by hand)
  reports/figures/paper_a/fig1..fig4 (*.png) and their data tables (*.csv)
It runs no experiment and modifies no phase result.  Usage: .venv/bin/python experiments/paper_a/build_paper_a.py
"""
import csv, hashlib, json, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
R = lambda *p: os.path.join(ROOT, *p)
J = lambda *p: json.load(open(R(*p)))

# ---------- 1. hash verification ----------
def verify(phase):
    fz = J("results", phase, "frozen.json")
    bad = []
    for path, h in fz["sha256"].items():
        got = hashlib.sha256(open(R(path), "rb").read()).hexdigest()
        if got != h:
            bad.append(path)
    return {"phase": phase, "files": len(fz["sha256"]), "mismatch": bad}


def ci(d):
    if not d or d.get("NE") or d.get("point") is None:
        return "not estimable (n=%s)" % (d or {}).get("n")
    return "%.2f [%.2f, %.2f] (n=%d)" % (d["point"], d["lo"], d["hi"], d["n"])


def build_claims():
    d4 = J("results/p4d4/primary/analysis.json")
    d5 = J("results/p4d5/analysis_final.json")
    d6 = J("results/p4d6/analysis_final.json")
    f5, f6 = J("results/p4d5/fault/fault.json"), J("results/p4d6/fault/fault.json")
    s5, s6 = J("results/p4d5/scale/scale.json")["segments"]["B7"]["rows"], J("results/p4d6/scale/scale.json")["segments"]["B7"]["rows"]
    mp = J("results/p4d6/model_params.json")
    g5, g6 = d5["gates"], d6["phaseC"]["gates"]

    # A1: default allocator growth (gemma P4-D4 W1 primary; Qwen P4-D6 W1)
    g_def = [r for k, r in d4["runs"].items() if r["workload"] == "W1" and r["config"] == "default"]
    q_def = [r for r in d6["A1"]["runs"] if r["config"] == "default"]
    q_c = [r for r in d6["A1"]["runs"] if r["config"] == "C512"]
    A1 = {
        "gemma_default_trips": "%d/%d" % (sum(r["trip"] for r in g_def), len(g_def)),
        "gemma_default_cache_max_mb": round(max(r["cache_max_read_mb"] for r in g_def)),
        "qwen_default_stops": "%d/%d" % (sum(r["trip"] for r in q_def), len(q_def)),
        "qwen_default_stop_s": [round((r["abort"] or {}).get("el") or 0, 1) for r in q_def],
        "qwen_default_cache_max_mb": [round(r["cache_max_read_mb"]) for r in q_def],
        "qwen_default_cotenant_at_stop_mb": [round((r["abort"] or {}).get("co_held_mb") or 0) for r in q_def],
    }
    # A2: bound
    A2 = {"gemma_E1_all_limits": d4["E1_all"] if isinstance(d4["E1_all"], bool) else all(v.get("E1a") and v.get("E1b") for v in d4["E1_all"].values()),
          "qwen_c512_bounded": d6["A1"]["c512_bounded"],
          "qwen_c512_cache_max_mb": [round(r["cache_max_read_mb"]) for r in q_c]}
    # A3: survival and cost (gemma); Qwen coded A1
    c = d4["gates"]["C512"]
    A3 = {"gemma_C512_W1_trips_vs_default": "%d vs %d (seeds %s)" % (c["M1"]["trips_cx"], c["M1"]["trips_default"], c["M1"]["valid_seeds"]),
          "gemma_C512_P95_ratio": ci(c["L1"]["p95"]), "gemma_C512_throughput_ratio": ci(c["T1"]["throughput"]),
          "gemma_decisions": d4["decisions"], "qwen_A1_coded": d6["A1"]["A1"],
          "qwen_c512_projected_stops": "%d/%d" % (sum(r["trip"] for r in q_c), len(q_c)),
          "qwen_min_headroom_mb_W1": round(min(r["headroom_min_mb"] for r in d6["A1"]["runs"]))}

    # R3/C4: live KV materiality
    def kv_at(m, key):
        return [round(v.get(key) or 0) for v in m.values()]
    R3 = {"gemma_kv_per_token": "20 MiB + 16 KiB/token (P4-D5 audit)",
          "qwen_kv_per_token": "%d MiB + %d KiB/token (P4-D6 audit fit)" % (mp["kv_a_mb"], mp["kv_b_kib"]),
          "gemma_UNB_live_kv_at_min_mb": kv_at(d5["metrics"]["UNB"], "live_kv_at_min_mb"),
          "qwen_UNB_live_kv_at_stop_mb": kv_at(d6["phaseC"]["metrics"]["UNB"], "live_kv_at_trip_mb"),
          "gemma_kv_scaling": g5["kv_scaling"], "qwen_kv_scaling": g6["kv_scaling"]}
    # R2/C5: offload vs recompute
    r5, r6 = d5["ratios"]["OFF512_vs_LRU512"], d6["phaseC"]["ratios"]["OFF512_vs_LRU512"]
    R2 = {"gemma_OFF512_vs_LRU512_P95": ci(r5["p95"]), "qwen_OFF512_vs_LRU512_P95": ci(r6["p95"]),
          "gemma_2b": g5["offload_beats_recompute"], "qwen_2b": g6["offload_beats_recompute"]}
    # R4 static, R1 adaptive
    R4 = {"gemma_static": g5["static"], "gemma_best": g5["best_static"], "qwen_static": g6["static"], "qwen_best": g6["best_static"],
          "gemma_OFF512_vs_UNB_P95": ci(d5["ratios"]["OFF512"]["p95"])}
    pd = d6["phaseD"]
    R1 = {"gemma_phase_d_entered": g5["phase_d_entered"], "gemma_adaptive": g5["adaptive"],
          "qwen_phase_d_entered": g6["phase_d_entered"], "qwen_adaptive": g6["adaptive"],
          "qwen_D2R_served": {s: "%d/%d" % (m["served"], m["n"]) for s, m in pd["metrics"]["D2R"].items()},
          "qwen_D2R_detector_on_s": {s: m["warn_s"] for s, m in pd["metrics"]["D2R"].items()},
          "qwen_D2R_cotenant_at_stop_mb": {s: (m["abort"] or {}).get("co_held_mb") for s, m in pd["metrics"]["D2R"].items()}}
    # K1 restore vs recompute; K4 verification
    sp = lambda rows: {r["L"]: round(r["recompute_s"] / r["restore_cold_s"], 1) for r in rows}
    def faults(f):
        return {"cases_detected_and_equal": "%d/%d" % (sum(c["detected"] and c["continuation_equal_reference"] for c in f["cases"]), len(f["cases"])),
                "control_silent_wrong_kv": "%d/%d" % (sum(not c["fp_equal_offload"] for c in f["control"]), len(f["control"])),
                "control_changed_tokens": sum(not c["continuation_equal_reference"] for c in f["control"])}
    restores = lambda m: sum((v.get("restores") or 0) for p in m.values() for v in p.values())
    silent = lambda m: sum((v.get("silent_wrong") or 0) for p in m.values() for v in p.values())
    K = {"gemma_cold_restore_speedup_x": sp(s5), "qwen_cold_restore_speedup_x": sp(s6),
         "gemma_faults": faults(f5), "qwen_faults": faults(f6),
         "gemma_phaseC_restores_silent": [restores(d5["metrics"]), silent(d5["metrics"])],
         "qwen_phaseC_D_restores_silent": [restores(d6["phaseC"]["metrics"]) + restores(pd["metrics"]),
                                           silent(d6["phaseC"]["metrics"]) + silent(pd["metrics"])],
         "gemma_recovery": g5["recovery"], "qwen_recovery": g6["recovery"]}
    return {"A1": A1, "A2": A2, "A3": A3, "R3_C4": R3, "R2_C5": R2, "R4": R4, "R1_C3": R1, "K": K,
            "qwen_verdicts_coded": d6["verdicts"]}


def write_md(cl, hashes):
    L = ["# Paper A claim table (generated)", "",
         "Generated by `experiments/paper_a/build_paper_a.py` from committed P4-D4/D5/D6 frozen analyses and raw records. "
         "**Do not edit by hand**; re-run the script. Interpretation and scope: `reports/P4_CLAIM_EVIDENCE_MATRIX.md`.", "",
         "Frozen-code hash check: " + "; ".join("%s %d files, %s" % (h["phase"], h["files"], "OK" if not h["mismatch"] else "MISMATCH " + ",".join(h["mismatch"])) for h in hashes), ""]
    names = {"A1": "A1 allocator growth (C1)", "A2": "A2 limit bounds cache (C2a)", "A3": "A3 survival at no cost (C2b)",
             "R3_C4": "R3 live KV materiality (C4)", "R2_C5": "R2 offload vs recompute (C5)", "R4": "R4 static sufficiency",
             "R1_C3": "R1 adaptive control (C3)", "K": "K1/K4 restore speed and verification (C6)"}
    for k, title in names.items():
        L += ["## " + title, "", "| Quantity | Value |", "|---|---|"]
        for q, v in cl[k].items():
            L.append("| `%s` | %s |" % (q, json.dumps(v) if not isinstance(v, str) else v))
        L.append("")
    L += ["## P4-D6 coded replication verdicts (§7.1)", "", "| Claim | Verdict |", "|---|---|"]
    L += ["| %s | %s |" % kv for kv in cl["qwen_verdicts_coded"].items()]
    os.makedirs(R("reports/paper_a"), exist_ok=True)
    open(R("reports/paper_a/CLAIMS_TABLE.md"), "w").write("\n".join(L) + "\n")


# ---------- figures ----------
SURF, INK, INK2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
S1, S2, S3 = "#257de0", "#f47230", "#00b894"   # validated default slots 1-3 (light)


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.yaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.xaxis.label.set_color(INK2); ax.yaxis.label.set_color(INK2)


def save_csv(name, header, rows):
    with open(R("reports/figures/paper_a", name + ".csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)


def figs():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.titlecolor": INK, "figure.facecolor": SURF, "axes.facecolor": SURF})
    os.makedirs(R("reports/figures/paper_a"), exist_ok=True)
    out = []

    # Fig 1: allocator cache over time, default vs C512 (W1), gemma (P4-D4 s71) | Qwen (P4-D6 s101)
    fig, axs = plt.subplots(1, 2, figsize=(8.2, 3.0), sharey=True)
    rows = []
    for ax, (title, f) in zip(axs, [("gemma-4-E4B (S4, seed 71)", "results/p4d4/primary/limit_s71.json"),
                                    ("Qwen3-VL-8B (S6, seed 101)", "results/p4d6/w1/limit_s101.json")]):
        d = J(f)
        for r in d["runs"]:
            if r["workload"] != "W1" or r["config"] not in ("default", "C512"):
                continue
            col = S1 if r["config"] == "default" else S2
            t0 = r["samples"][0]["t"]
            xs = [s["t"] - t0 for s in r["samples"]]; ys = [s["mx_cache_mb"] / 1024 for s in r["samples"]]
            lab = "512 MiB limit" if r["config"] == "C512" else r["config"]
            ax.plot(xs, ys, color=col, lw=2, label=lab)
            if r.get("abort"):
                ax.plot(xs[-1], ys[-1], "x", color=INK, ms=8, mew=2)
            ax.annotate(lab, (xs[-1], ys[-1]), xytext=(4, 2), textcoords="offset points", color=INK, fontsize=8)
            rows += [[title, r["config"], round(x, 2), round(y, 4)] for x, y in zip(xs[::4], ys[::4])]
        ax.set_title(title, fontsize=9, loc="left"); ax.set_xlabel("seconds into allocator-workload run"); style(ax)
    axs[0].set_ylabel("MLX allocator cache (GiB)")
    axs[1].legend(frameon=False, fontsize=8, loc="upper right")
    fig.text(0.01, -0.04, "x = run stopped (gemma: observed 4 GiB guard trip; Qwen: projected trip, pre-registered request rule). Default runs stop with no co-tenant.", fontsize=7.5, color=INK2)
    fig.tight_layout(); fig.savefig(R("reports/figures/paper_a/fig1_allocator_cache.png"), dpi=200, bbox_inches="tight"); plt.close(fig)
    save_csv("fig1_allocator_cache", ["panel", "config", "t_s", "cache_gib"], rows); out.append("fig1_allocator_cache")

    # Fig 2: live KV per state vs context length (measured, audits)
    fig, ax = plt.subplots(figsize=(4.4, 3.0)); rows = []
    for name, f, col in [("gemma-4-E4B", "results/p4d5/audit/audit.json", S1), ("Qwen3-VL-8B", "results/p4d6/audit/audit.json", S2)]:
        kv = J(f)["kv_vs_length"]
        xs = [r["L"] for r in kv]; ys = [r["kv_logical_after_1_decode_mb"] for r in kv]
        ax.plot(xs, ys, color=col, lw=2, marker="o", ms=5, label=name)
        ax.annotate(name, (xs[-1], ys[-1]), xytext=(-4, 6), textcoords="offset points", ha="right", color=INK, fontsize=8)
        rows += [[name, x, round(y, 2)] for x, y in zip(xs, ys)]
    ax.set_xlabel("context length (tokens)"); ax.set_ylabel("live KV per state (MiB)"); style(ax); ax.set_ylim(bottom=0)
    fig.tight_layout(); fig.savefig(R("reports/figures/paper_a/fig2_kv_per_state.png"), dpi=200, bbox_inches="tight"); plt.close(fig)
    save_csv("fig2_kv_per_state", ["model", "tokens", "kv_mb"], rows); out.append("fig2_kv_per_state")

    # Fig 3: verified cold restore vs recompute (B7), small multiples per model, log y
    fig, axs = plt.subplots(1, 2, figsize=(8.2, 3.0), sharey=True); rows = []
    for ax, (name, f) in zip(axs, [("gemma-4-E4B (S5)", "results/p4d5/scale/scale.json"), ("Qwen3-VL-8B (S6)", "results/p4d6/scale/scale.json")]):
        b7 = J(f)["segments"]["B7"]["rows"]
        xs = [r["L"] for r in b7]
        for key, lab, col in [("recompute_s", "recompute", S2), ("restore_cold_s", "verified cold restore", S1)]:
            ys = [r[key] for r in b7]
            ax.plot(xs, ys, color=col, lw=2, marker="o", ms=5, label=lab)
            rows += [[name, lab, x, round(y, 4)] for x, y in zip(xs, ys)]
        ax.set_yscale("log"); ax.set_xscale("log", base=2); ax.set_xlabel("context length (tokens)")
        ax.set_title(name, fontsize=9, loc="left"); style(ax)
    axs[0].set_ylabel("time (s, log scale)"); axs[0].legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout(); fig.savefig(R("reports/figures/paper_a/fig3_restore_vs_recompute.png"), dpi=200, bbox_inches="tight"); plt.close(fig)
    save_csv("fig3_restore_vs_recompute", ["panel", "series", "tokens", "seconds"], rows); out.append("fig3_restore_vs_recompute")

    # Fig 4: share of requests served per KV policy, per seed (agent workload WA), both models
    d5, d6 = J("results/p4d5/analysis_final.json"), J("results/p4d6/analysis_final.json")
    pols = ["UNB", "CAP6", "LRU512", "OFF512"]
    fig, axs = plt.subplots(1, 2, figsize=(8.2, 2.9), sharey=True); rows = []
    for ax, (name, m) in zip(axs, [("gemma-4-E4B (S5)", d5["metrics"]), ("Qwen3-VL-8B (S6)", d6["phaseC"]["metrics"])]):
        for i, p in enumerate(pols):
            for j, (s, v) in enumerate(sorted(m[p].items())):
                y = v["served"] / v["n"]
                ax.plot(i + (j - 1) * 0.12, y, "o", ms=7, color=S1 if not v["trip"] else S2, mec=SURF, mew=1.5)
                rows.append([name, p, s, v["served"], v["n"], v["trip"]])
        ax.set_xticks(range(len(pols))); ax.set_xticklabels(pols); ax.set_ylim(-0.05, 1.08)
        ax.set_title(name, fontsize=9, loc="left"); style(ax)
    axs[0].set_ylabel("share of requests served")
    from matplotlib.lines import Line2D
    axs[1].legend(handles=[Line2D([], [], ls="", marker="o", color=S1, label="completed"), Line2D([], [], ls="", marker="o", color=S2, label="stopped (guard trip or projected trip)")],
                  frameon=False, fontsize=8, loc="upper left")
    fig.text(0.01, -0.05, "One dot per seed. gemma: observed 4 GiB guard; Qwen: stricter pre-registered request projection, which applied post hoc to S4 records also stops gemma's bounded runs.", fontsize=7.5, color=INK2)
    fig.tight_layout(); fig.savefig(R("reports/figures/paper_a/fig4_policy_survival.png"), dpi=200, bbox_inches="tight"); plt.close(fig)
    save_csv("fig4_policy_survival", ["panel", "policy", "seed", "served", "n", "stopped"], rows); out.append("fig4_policy_survival")
    return out


def main():
    hashes = [verify(p) for p in ("p4d4", "p4d5", "p4d6")]
    if any(h["mismatch"] for h in hashes):
        print("frozen hash mismatch:", hashes); sys.exit(2)
    cl = build_claims()
    os.makedirs(R("results/paper_a"), exist_ok=True)
    json.dump({"hash_check": hashes, "claims": cl}, open(R("results/paper_a/claims.json"), "w"), indent=1, default=str)
    write_md(cl, hashes)
    print("figures:", figs())
    print(json.dumps(hashes))


if __name__ == "__main__":
    main()
