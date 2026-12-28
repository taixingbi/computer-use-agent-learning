"""Analyse P2-D: python scripts/p2d_analyze.py results/p2d/pilot
Writes summary.json, summary.csv, paired.json, pareto_reader.png, annotation_blinded.csv, annotation_key.csv
(the key is a separate file so annotators stay blind to model and condition)."""
from __future__ import annotations

import csv
import json
import random
import statistics as st
import sys
from collections import defaultdict
from math import comb
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SHORT = {"google/gemma-4-e4b": "Gemma 4 E4B", "qwen/qwen3-vl-8b": "Qwen3-VL-8B"}
COL = {"google/gemma-4-e4b": "#257de0", "qwen/qwen3-vl-8b": "#f47230"}
MARK = {"base": "o", "encourage": "s", "turns": "^"}


def boot(xs, n=4000, seed=0):
    rng = random.Random(seed)
    if not xs:
        return (None, None)
    m = sorted(sum(rng.choice(xs) for _ in xs) / len(xs) for _ in range(n))
    return (m[int(0.025 * n)], m[int(0.975 * n) - 1])


def mcnemar(b, c):
    n = b + c
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def med(xs):
    xs = [x for x in xs if x is not None]
    return st.median(xs) if xs else None


def main(run: Path):
    rows = [json.loads(l) for f in sorted(run.glob("answers_*.jsonl")) for l in open(f)]
    aborts = [r for r in rows if "safety_abort" in r]
    rows = [r for r in rows if "safety_abort" not in r]
    by = defaultdict(list)
    for r in rows:
        by[(r["model"], r["cond"])].append(r)
    out = {"_safety_aborts": aborts}
    for (mdl, cond), R in sorted(by.items()):
        ans, ab = [r for r in R if not r["abs"]], [r for r in R if r["abs"]]
        long_out = [r["tpot_s"] * 1000 for r in R if r.get("tpot_s") and (r.get("completion_tokens") or 0) >= 8]
        d = {"n": len(R), "n_answerable": len(ans), "n_abstention": len(ab),
             "errors": sum(bool(r["error"]) for r in R)}
        for k in ("strict", "normalized", "lenient"):
            xs = [int(r[k]) for r in ans]
            d[f"answerable_{k}"] = sum(xs) / len(xs) if xs else None
            d[f"answerable_{k}_ci95"] = boot(xs)
        d["incorrect_abstention_rate"] = sum(r["abstained"] for r in ans) / len(ans) if ans else None
        d["correct_abstention_rate"] = sum(r["abstained"] for r in ab) / len(ab) if ab else None
        d["truncated_rate"] = sum(r.get("finish_reason") == "length" for r in R) / len(R)
        d["ttft_median_s"] = med([r["ttft_s"] for r in R])
        d["tpot_median_ms_outputs_ge8"] = med(long_out)
        d["e2e_median_s"] = med([r["e2e_s"] for r in R])
        d["prompt_tokens_median"] = med([r["prompt_tokens"] for r in R])
        d["completion_tokens_median"] = med([r["completion_tokens"] for r in R])
        d["ctx_tokens_gemma_tok_median"] = med([r["ctx_tokens_gemma_tok"] for r in R])
        d["pressure_max"] = max((r["resources"].get("pressure_level_max", 0) for r in R), default=None)
        d["available_mb_min"] = min((r["resources"].get("available_mb_min", 1e9) for r in R), default=None)
        d["power"] = sorted({r["power"] for r in R})
        d["by_type_normalized"] = {t: sum(r["normalized"] for r in ans if r["qtype"] == t) /
                                   max(1, sum(r["qtype"] == t for r in ans)) for t in sorted({r["qtype"] for r in ans})}
        out[f"{mdl}|{cond}"] = d
    # paired comparisons on answerable questions
    idx = {(r["model"], r["cond"], r["qid"]): r for r in rows}
    models = sorted({r["model"] for r in rows})
    conds = sorted({r["cond"] for r in rows})
    pairs = [((models[0], c), (models[1], c)) for c in conds] if len(models) == 2 else []
    pairs += [((m, c), (m, "base")) for m in models for c in conds if c != "base"]
    paired = {}
    for (ma, ca), (mb, cb) in pairs:
        qs = [q for (m, c, q) in idx if m == ma and c == ca and (mb, cb, q) in idx and not idx[(m, c, q)]["abs"]]
        for k in ("strict", "normalized"):
            b = sum(idx[(ma, ca, q)][k] and not idx[(mb, cb, q)][k] for q in qs)
            c_ = sum(idx[(mb, cb, q)][k] and not idx[(ma, ca, q)][k] for q in qs)
            paired[f"{k}: {SHORT.get(ma, ma)}/{ca} - {SHORT.get(mb, mb)}/{cb}"] = {
                "n": len(qs), "diff": (b - c_) / len(qs) if qs else None, "a_only": b, "b_only": c_, "p": mcnemar(b, c_)}
    # reproducibility: Gemma base vs P2-B oracle (same prompt, same evidence)
    p2b = ROOT / "results/p2b/pilot/answers.jsonl"
    if p2b.exists():
        ref = {j["qid"]: j for j in map(json.loads, open(p2b)) if j["cond"] == "oracle"}
        g = [r for r in rows if r["model"] == "google/gemma-4-e4b" and r["cond"] == "base" and r["qid"] in ref]
        out["_repro_vs_p2b_oracle"] = {"n": len(g), "identical_answer": sum(r["answer"] == ref[r["qid"]]["answer"] for r in g),
                                       "same_strict": sum(r["strict"] == ref[r["qid"]]["strict"] for r in g)}
    (run / "summary.json").write_text(json.dumps(out, indent=1, default=str))
    (run / "paired.json").write_text(json.dumps(paired, indent=1))
    keys = ["answerable_strict", "answerable_normalized", "answerable_lenient", "incorrect_abstention_rate",
            "correct_abstention_rate", "truncated_rate", "ttft_median_s", "tpot_median_ms_outputs_ge8",
            "e2e_median_s", "prompt_tokens_median", "completion_tokens_median", "pressure_max", "errors"]
    with open(run / "summary.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["model", "cond"] + keys)
        for k, d in out.items():
            if not k.startswith("_"):
                w.writerow(k.split("|") + [d[x] for x in keys])
    # figure: normalized answerable accuracy vs median E2E
    fig, ax = plt.subplots(figsize=(7.5, 4.4), dpi=150)
    for k, d in out.items():
        if k.startswith("_"):
            continue
        mdl, cond = k.split("|")
        lo, hi = d["answerable_normalized_ci95"]
        y = d["answerable_normalized"]
        ax.errorbar(d["e2e_median_s"], y, yerr=[[y - lo], [hi - y]], fmt=MARK.get(cond, "o"), ms=8, capsize=3,
                    color=COL.get(mdl, "#666666"), lw=1.5)
        ax.annotate(f"{SHORT.get(mdl, mdl)} · {cond}", (d["e2e_median_s"], y), xytext=(7, 3), textcoords="offset points",
                    fontsize=7.5, color="#191919")
    ax.set_xlabel("end-to-end latency per question, median (s)", color="#666666")
    ax.set_ylabel("answerable accuracy, normalized match (n=70)", color="#666666")
    ax.set_title("P2-D reader capability on oracle evidence (95% bootstrap CI)", loc="left", fontsize=10)
    ax.grid(True, color="#e6e6e6"); ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout(); fig.savefig(run / "pareto_reader.png"); plt.close(fig)
    # blinded annotation template (all rows; shuffled; model/cond hidden)
    rng = random.Random(4242)
    items = sorted(rows, key=lambda r: (r["qid"], r["model"], r["cond"]))
    rng.shuffle(items)
    with open(run / "annotation_blinded.csv", "w", newline="") as f, open(run / "annotation_key.csv", "w", newline="") as g:
        w, wk = csv.writer(f), csv.writer(g)
        w.writerow(["item_id", "question", "gold_answer", "is_abstention_question", "model_answer",
                    "HUMAN_correct(1/0)", "HUMAN_abstained(1/0)", "HUMAN_notes"])
        wk.writerow(["item_id", "qid", "model", "cond", "auto_strict", "auto_normalized", "auto_lenient"])
        for i, r in enumerate(items):
            iid = f"A{i:04d}"
            w.writerow([iid, r["question"], r["gold"], int(r["abs"]), r["answer"], "", "", ""])
            wk.writerow([iid, r["qid"], r["model"], r["cond"], int(r["strict"]), int(r["normalized"]), int(r["lenient"])])
    for k, d in out.items():
        if not k.startswith("_"):
            print(f"{k:32s} strict={d['answerable_strict']:.3f} norm={d['answerable_normalized']:.3f} "
                  f"len={d['answerable_lenient']:.3f} wrongAbs={d['incorrect_abstention_rate']:.2f} "
                  f"rightAbs={d['correct_abstention_rate']} ttft={d['ttft_median_s']} e2e={d['e2e_median_s']} "
                  f"trunc={d['truncated_rate']:.2f}")
    print(json.dumps(paired, indent=0)[:2000])
    print(out.get("_repro_vs_p2b_oracle"))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
