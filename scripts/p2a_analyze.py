"""Summarise a P2-A run directory: python scripts/p2a_analyze.py results/p2a/test_final"""
from __future__ import annotations

import csv
import json
import random
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

COL = {"M0": "#257de0", "M1": "#f47230", "M2": "#00b894", "M3": "#f2a600", "M4": "#ee7fac", "M5": "#6a4ce2",
       "M2u": "#0b7a5a", "M5u": "#191919"}
STORE_OF = {"M5": "M3", "M5u": "M2u"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
CATS = ["atomic", "multi", "date", "relative_date", "numeric", "location", "negation", "preference", "conflict"]


def boot_ci(per_dialogue_pairs, n=2000, seed=0):
    """per_dialogue_pairs: list of (numerator, denominator) per dialogue -> ratio CI by resampling dialogues."""
    rng = random.Random(seed)
    k = len(per_dialogue_pairs)
    vals = []
    for _ in range(n):
        s = [per_dialogue_pairs[rng.randrange(k)] for _ in range(k)]
        den = sum(d for _, d in s)
        if den:
            vals.append(sum(x for x, _ in s) / den)
    vals.sort()
    return (vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]) if vals else (None, None)


def main(run: Path):
    R = [json.loads(l) for l in open(run / "raw.jsonl")]
    stores = [r for r in R if r["type"] == "store"]
    turns = [r for r in R if r["type"] == "turn"]
    qas = [r for r in R if r["type"] == "qa"]
    present = {json.loads(l)["method"] for l in open(run / "raw.jsonl") if '"type": "qa"' in l}
    methods = [m for m in ["M0", "M1", "M2", "M3", "M4", "M5", "M2u", "M5u"] if m in present]
    out = {}
    for m in methods:
        sm = [s for s in stores if s["method"] == STORE_OF.get(m, m)]
        d = {}
        if m not in ("M4",) and sm and sm[0]["score"]:
            rec = [(sum(s["score"]["recalled"].values()), s["score"]["n_gold_current"]) for s in sm]
            prc = [(s["score"]["supported"], s["score"]["n_active"]) for s in sm]
            d["fact_recall"] = sum(a for a, _ in rec) / sum(b for _, b in rec)
            d["fact_recall_ci95"] = boot_ci(rec)
            d["fact_precision"] = sum(a for a, _ in prc) / max(1, sum(b for _, b in prc))
            d["fact_precision_ci95"] = boot_ci(prc)
            d["active_memories"] = sum(s["score"]["n_active"] for s in sm)
            d["stale_memories"] = sum(s["score"]["stale"] for s in sm)
            d["superseded_value_still_active"] = sum(s["score"]["superseded_value_still_active"] for s in sm)
            d["forgotten_leak_memories"] = sum(s["score"]["forgotten_leak_memories"] for s in sm)
            d["unsupported_memories"] = sum(s["score"]["unsupported"] for s in sm)
            for t in ("number", "date", "entity"):
                a = sum(s["score"]["preservation"][t][0] for s in sm); b = sum(s["score"]["preservation"][t][1] for s in sm)
                d[f"preserve_{t}"] = a / b if b else None
            for c in CATS:
                a = sum(s["score"]["recall_by_category"].get(c, [0, 0])[0] for s in sm)
                b = sum(s["score"]["recall_by_category"].get(c, [0, 0])[1] for s in sm)
                d[f"recall_{c}"] = a / b if b else None
            ev = [s["evidence"] for s in sm if s.get("evidence")]
            if ev:
                d["evidence_verified_rate"] = sum(e["verified"] for e in ev) / max(1, sum(e["links"] for e in ev))
            c = [s["counters"] for s in sm]
            if any(c):
                d["verify_checked"] = sum(x.get("verify_checked", 0) for x in c)
                d["verify_repairs"] = sum(x.get("verify_repairs", 0) for x in c)
        rr = [s.get("raw_forgotten_retained") for s in sm]
        if m == "M4":
            rr = [s.get("raw_forgotten_retained") for s in stores if s["method"] == "M4"]
        d["raw_forgotten_retained"] = sum(x for x in rr if x is not None) if any(x is not None for x in rr) else None
        tm = [t for t in turns if t["method"] == STORE_OF.get(m, m)]
        if tm:
            d["ingest_s_per_turn_median"] = st.median(t["ingest_s"] for t in tm)
            d["ingest_s_per_turn_mean"] = st.mean(t["ingest_s"] for t in tm)
            d["llm_calls_per_turn"] = sum(t["llm_calls"] for t in tm) / len(tm)
            d["prompt_tokens_per_turn"] = sum(t["prompt_tokens"] for t in tm) / len(tm)
            d["completion_tokens_per_turn"] = sum(t["completion_tokens"] for t in tm) / len(tm)
            d["fallback_ops"] = sum(t["fallbacks"] for t in tm)
        qm = [q for q in qas if q["method"] == m]
        per_dl = defaultdict(lambda: [0, 0])
        for q in qm:
            per_dl[q["dialogue"]][0] += q["correct"]; per_dl[q["dialogue"]][1] += 1
        d["qa_accuracy"] = sum(q["correct"] for q in qm) / len(qm)
        d["qa_accuracy_ci95"] = boot_ci(list(per_dl.values()))
        d["qa_accuracy_p1_rule"] = sum(q["correct_p1_rule"] for q in qm) / len(qm)
        ans = [q for q in qm if not q["abstain_expected"]]
        ab = [q for q in qm if q["abstain_expected"]]
        d["qa_answerable_acc"] = sum(q["correct"] for q in ans) / len(ans)
        d["qa_abstention_acc"] = sum(q["correct"] for q in ab) / len(ab) if ab else None
        for t in sorted({q["qtype"] for q in qm}):
            x = [q for q in qm if q["qtype"] == t]
            d[f"qa_{t}"] = sum(q["correct"] for q in x) / len(x)
        d["answer_s_median"] = st.median(q["answer_s"] for q in qm)
        d["context_tokens_mean"] = st.mean(q["context_tokens"] for q in qm)
        d["fallback_rate"] = sum(q["fallback"] for q in qm) / len(qm)
        d["n_questions"] = len(qm)
        out[m] = d
    (run / "summary.json").write_text(json.dumps(out, indent=1))
    keys = sorted({k for d in out.values() for k in d})
    with open(run / "summary_methods.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["metric"] + methods)
        for k in keys:
            w.writerow([k] + [json.dumps(out[m].get(k)) if isinstance(out[m].get(k), (list, tuple)) else out[m].get(k)
                              for m in methods])
    # failure examples
    fails = defaultdict(list)
    for q in qas:
        if not q["correct"] and len(fails[(q["method"], q["qtype"])]) < 3:
            fails[(q["method"], q["qtype"])].append({"dialogue": q["dialogue"], "q": q["q"], "answer": q["answer"],
                                                      "why": q["why"]})
    missed = defaultdict(list)
    for s in stores:
        if s["score"]:
            for mem in s["score"]["per_memory"]:
                if not mem["supported"] and len(missed[(s["method"], "bad_memory")]) < 6:
                    missed[(s["method"], "bad_memory")].append({"dialogue": s["dialogue"], **mem})
    (run / "failure_examples.json").write_text(json.dumps({f"{k[0]}|{k[1]}": v for k, v in {**fails, **missed}.items()},
                                                          indent=1))
    # Pareto: QA accuracy vs ingest cost and vs answer latency
    fig, axs = plt.subplots(1, 2, figsize=(10, 4), dpi=150)
    for ax, xk, xl in ((axs[0], "ingest_s_per_turn_mean", "ingest time per turn, mean (s)"),
                       (axs[1], "answer_s_median", "answer latency per question, median (s)")):
        for m in methods:
            d = out[m]
            if d.get(xk) is None:
                continue
            lo, hi = d["qa_accuracy_ci95"]
            ax.errorbar(d[xk], d["qa_accuracy"], yerr=[[d["qa_accuracy"] - lo], [hi - d["qa_accuracy"]]],
                        fmt="o", color=COL[m], ms=8, capsize=3, lw=1.5)
            ax.annotate(m, (d[xk], d["qa_accuracy"]), xytext=(7, 4), textcoords="offset points", fontsize=9, color=INK)
        ax.set_xlabel(xl, color=INK2); ax.set_ylabel("QA accuracy (strict rule)", color=INK2)
        ax.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
        for s in ("top", "right"): ax.spines[s].set_visible(False)
        ax.tick_params(colors=INK2)
    axs[0].set_title(f"P2-A quality vs cost ({run.name}); bars = 95% bootstrap CI over dialogues", loc="left",
                     fontsize=10, color=INK)
    fig.tight_layout(); fig.savefig(run / "pareto_quality_vs_cost.png"); plt.close(fig)
    # fact preservation figure
    fig, ax = plt.subplots(figsize=(8, 3.8), dpi=150)
    groups = ["fact_recall", "fact_precision", "preserve_number", "preserve_date", "preserve_entity"]
    ms = [m for m in ("M0", "M1", "M2", "M3", "M2u") if m in out and out[m].get("fact_recall") is not None]
    w = 0.8 / len(ms)
    for i, m in enumerate(ms):
        ax.bar([g + i * w for g in range(len(groups))], [out[m].get(k) or 0 for k in groups], w * 0.92,
               color=COL[m], label=m)
    ax.set_xticks([g + w * (len(ms) - 1) / 2 for g in range(len(groups))])
    ax.set_xticklabels(["fact recall", "fact precision", "numbers kept", "dates kept", "entities kept"], color=INK2)
    ax.set_ylim(0, 1.05); ax.grid(True, axis="y", color=GRID); ax.set_axisbelow(True)
    for s in ("top", "right"): ax.spines[s].set_visible(False)
    ax.set_ylim(0, 1.15); ax.legend(frameon=False, ncol=4, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, 1.0))
    ax.set_title(f"Fact preservation by method ({run.name})", loc="left", fontsize=10, color=INK)
    fig.tight_layout(); fig.savefig(run / "fact_preservation.png"); plt.close(fig)
    pr = ["fact_recall", "fact_precision", "preserve_number", "preserve_date", "preserve_entity", "stale_memories",
          "forgotten_leak_memories", "raw_forgotten_retained", "qa_accuracy", "qa_accuracy_p1_rule", "qa_answerable_acc", "qa_abstention_acc",
          "qa_forget", "ingest_s_per_turn_mean", "llm_calls_per_turn", "answer_s_median", "fallback_rate"]
    for k in pr:
        print(f"{k:28s}", "  ".join(f"{m}={out[m][k]:.3f}" if isinstance(out[m].get(k), float) else f"{m}={out[m].get(k)}"
                                     for m in methods))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
