"""Summarise P2-B: python scripts/p2b_analyze.py results/p2b/pilot"""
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

ORDER = ["nomem", "recent", "rag", "struct", "struct_fb", "oracle", "rag_full"]
LABEL = {"nomem": "No memory", "recent": "Recent history (4K)", "rag": "Raw RAG", "struct": "Structured memory",
         "struct_fb": "Structured + raw fallback", "oracle": "Oracle evidence", "rag_full": "Raw RAG, full S haystack"}
COL = {"nomem": "#666666", "recent": "#f47230", "rag": "#257de0", "struct": "#00b894", "struct_fb": "#6a4ce2",
       "oracle": "#191919", "rag_full": "#ee7fac"}


def ci(xs, n=2000, seed=0):
    if not xs:
        return (None, None)
    rng = random.Random(seed)
    v = sorted(sum(rng.choice(xs) for _ in xs) / len(xs) for _ in range(n))
    return (v[int(.025 * n)], v[int(.975 * n) - 1])


def med(xs):
    xs = [x for x in xs if x is not None]
    return st.median(xs) if xs else None


def main(run: Path):
    A = [json.loads(l) for l in open(run / "answers.jsonl")]
    by = defaultdict(dict)
    for r in A:
        by[r["qid"]][r["cond"]] = r
    for qid, d in by.items():  # compose struct -> raw fallback from the two measured calls
        if "struct" in d and "rag" in d:
            s, g = d["struct"], d["rag"]
            use = g if s["abstained"] else s
            by[qid]["struct_fb"] = {**use, "cond": "struct_fb", "fallback": s["abstained"],
                                    "e2e_s": (s["e2e_s"] or 0) + ((g["e2e_s"] or 0) if s["abstained"] else 0),
                                    # time to the first token of the answer the user finally sees
                                    "ttft_s": ((s["e2e_s"] or 0) + (g["ttft_s"] or 0)) if s["abstained"] else s["ttft_s"],
                                    "ctx_tokens": s["ctx_tokens"] + (g["ctx_tokens"] if s["abstained"] else 0),
                                    "prompt_tokens": (s["prompt_tokens"] or 0) + ((g["prompt_tokens"] or 0) if s["abstained"] else 0),
                                    "recall_any": s["recall_any"] or (g["recall_any"] if s["abstained"] else False),
                                    "recall_all": s["recall_all"] or (g["recall_all"] if s["abstained"] else False)}
    rows = [r for d in by.values() for r in d.values()]
    out = {}
    for c in ORDER:
        R = [r for r in rows if r["cond"] == c]
        if not R:
            continue
        ans, ab = [r for r in R if not r["abs"]], [r for r in R if r["abs"]]
        d = {"n": len(R), "n_answerable": len(ans), "n_abstention": len(ab),
             "answerable_strict": sum(r["strict"] for r in ans) / len(ans),
             "answerable_lenient": sum(r["lenient"] for r in ans) / len(ans),
             "answerable_lenient_ci95": ci([int(r["lenient"]) for r in ans]),
             "answerable_strict_ci95": ci([int(r["strict"]) for r in ans]),
             "abstention_acc": sum(r["strict"] for r in ab) / len(ab) if ab else None,
             "abstention_acc_ci95": ci([int(r["strict"]) for r in ab]),
             "false_abstention_rate": sum(r["abstained"] for r in ans) / len(ans),
             "recall_any": (lambda x: sum(x) / len(x) if x else None)([r["recall_any"] for r in ans if r["recall_any"] is not None]),
             "recall_all": (lambda x: sum(x) / len(x) if x else None)([r["recall_all"] for r in ans if r["recall_all"] is not None]),
             "ctx_tokens_median": med([r["ctx_tokens"] for r in R]), "prompt_tokens_median": med([r["prompt_tokens"] for r in R]),
             "ttft_median_s": med([r["ttft_s"] for r in R]), "ttft_p90_s": (lambda x: sorted(x)[int(.9 * len(x))] if x else None)(
                 [r["ttft_s"] for r in R if r["ttft_s"]]),
             "tpot_median_ms": (lambda x: 1000 * x if x else None)(med([r["tpot_s"] for r in R])),
             "e2e_median_s": med([r["e2e_s"] for r in R]),
             "errors": sum(bool(r.get("error")) for r in R),
             "available_mb_min": min((r["resources"].get("available_mb_min") for r in R if r.get("resources", {}).get("available_mb_min")), default=None),
             "pressure_max": max((r["resources"].get("pressure_level_max", 0) for r in R if r.get("resources")), default=None),
             "fallback_rate": (sum(r.get("fallback", False) for r in R) / len(R)) if c == "struct_fb" else None}
        for t in sorted({r["qtype"] for r in ans}):
            x = [r for r in ans if r["qtype"] == t]
            d[f"lenient_{t}"] = sum(r["lenient"] for r in x) / len(x)
        out[c] = d
    idx = [json.loads(l) for l in open(run / "index.jsonl")] if (run / "index.jsonl").exists() else []
    if idx:
        out["_indexing"] = {k: {"median": med([r[k] for r in idx]), "total": sum(r[k] for r in idx)} for k in
                            ("embed_reduced_s", "embed_full_s", "struct_s", "struct_calls", "struct_prompt_tokens",
                             "struct_completion_tokens", "struct_memories", "struct_failed_turns",
                             "n_rounds_reduced", "n_rounds_full", "evidence_verified")}
        out["_indexing"]["power_sources"] = sorted({r["power"] for r in idx})
    (run / "summary.json").write_text(json.dumps(out, indent=1))
    with open(run / "summary_conditions.csv", "w", newline="") as f:
        keys = sorted({k for c in ORDER if c in out for k in out[c]})
        w = csv.writer(f); w.writerow(["condition"] + keys)
        for c in ORDER:
            if c in out:
                w.writerow([c] + [out[c].get(k) for k in keys])
    with open(run / "human_label_template.csv", "w", newline="") as f:  # for INDEPENDENT human validation of the scorer
        w = csv.writer(f)
        w.writerow(["qid", "cond", "qtype", "abstention_q", "question_gold", "prediction", "auto_strict", "auto_lenient",
                    "HUMAN_LABEL (1 correct / 0 wrong)"])
        S = json.loads((Path(__file__).resolve().parents[1] / "data/longmemeval/longmemeval_s_cleaned.json").read_text())
        gold = {q["question_id"]: q for q in S}
        for r in sorted(rows, key=lambda r: (r["qid"], r["cond"])):
            if r["cond"] in ("rag", "struct_fb", "oracle"):
                g = gold[r["qid"]]
                w.writerow([r["qid"], r["cond"], r["qtype"], r["abs"], f"Q: {g['question']} || GOLD: {g['answer']}",
                            r["answer"], r["strict"], r["lenient"], ""])
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), dpi=150)
    for ax, yk, yl in ((axs[0], "answerable_strict", "answerable accuracy (strict, n=70)"),
                       (axs[1], "abstention_acc", "abstention accuracy (n=30)")):
        for c in ORDER:
            if c not in out or out[c].get(yk) is None:
                continue
            d = out[c]
            lo, hi = d[f"{yk}_ci95"]
            ax.errorbar(d["e2e_median_s"], d[yk], yerr=[[d[yk] - lo], [hi - d[yk]]], fmt="o", ms=8, capsize=3,
                        color=COL[c], lw=1.5)
            if ax is axs[0]:
                off = {"rag_full": (6, -12), "rag": (6, 6)}.get(c, (6, 4))
                ax.annotate(LABEL[c], (d["e2e_median_s"], d[yk]), xytext=off, textcoords="offset points",
                            fontsize=7.5, color="#191919")
            else:
                ax.plot([], [], "o", color=COL[c], label=LABEL[c])
        ax.set_xlabel("end-to-end answer latency, median (s)", color="#666666"); ax.set_ylabel(yl, color="#666666")
        ax.set_ylim(-0.03, 1.05); ax.grid(True, color="#e6e6e6"); ax.set_axisbelow(True)
        for s in ("top", "right"): ax.spines[s].set_visible(False)
    axs[1].set_ylim(0.6, 1.03)
    axs[1].legend(frameon=False, fontsize=7.5, loc="lower right")
    axs[0].set_title("LongMemEval pilot (reduced haystack): quality vs latency; bars = 95% bootstrap CI", loc="left",
                     fontsize=10)
    fig.tight_layout(); fig.savefig(run / "pareto_quality_vs_latency.png"); plt.close(fig)
    for c in ORDER:
        if c in out:
            d = out[c]
            print(f"{c:10s} ans_strict={d['answerable_strict']:.3f} ans_len={d['answerable_lenient']:.3f} "
                  f"abs={d['abstention_acc']} falseabs={d['false_abstention_rate']:.2f} rec_any={d['recall_any']} "
                  f"ctx={d['ctx_tokens_median']} ttft={d['ttft_median_s']} e2e={d['e2e_median_s']} err={d['errors']}")
    if idx:
        print(json.dumps(out["_indexing"], indent=0)[:900])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
