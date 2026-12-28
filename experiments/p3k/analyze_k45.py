"""Analysis of P3-K4 / K5 / K6-gen dev runs (results/p3k/{k4_dev,k5_dev,k6gen_dev}).

Unit = synthetic user (8). Differences: user-level bootstrap 95% CI (5,000 resamples, seed 0), exact two-sided
sign-flip test (2^8), Holm within a family. Latency: geometric mean of per-user ratios of per-user geometric means.
Cached tokens: server-reported `rt_cached` from the aligned server log only.

  python experiments/p3k/analyze_k45.py [k4|k5|k6gen|all]
"""
from __future__ import annotations

import json
import math
import random
import statistics as S
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results/p3k"
B = 5000
NI = -0.05      # non-inferiority margin for correctness (draft protocol, unchanged)


def load(tag):
    p = RES / tag / f"annotated_{tag}.jsonl"
    rows = [json.loads(line) for line in open(p)]
    raw = [json.loads(line) for line in open(RES / tag / f"raw_{tag}.jsonl")]
    return rows, raw


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def gmean(xs):
    xs = [x for x in xs if x and x > 0]
    return math.exp(sum(map(math.log, xs)) / len(xs)) if xs else None


def pct(xs, p):
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None


def boot(vals: list, seed=0, geo=False):
    rng = random.Random(seed)
    out = []
    for _ in range(B):
        m = S.mean(vals[rng.randrange(len(vals))] for _ in vals)
        out.append(math.exp(m) if geo else m)
    out.sort()
    return [out[int(.025 * B)], out[int(.975 * B) - 1]]


def sign_flip_p(x):
    x = np.asarray(list(x), float)
    n = len(x)
    obs = abs(x.mean())
    if n == 0 or obs == 0:
        return 1.0
    signs = ((np.arange(2 ** n)[:, None] >> np.arange(n)) & 1) * 2 - 1
    return float(np.mean(np.abs((signs * x).mean(1)) >= obs - 1e-12))


def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    out, run = [None] * len(ps), 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - r) * ps[i]))
        out[i] = run
    return out


def by(rows, *keys):
    d = defaultdict(list)
    for r in rows:
        d[tuple(r.get(k) for k in keys) if len(keys) > 1 else r.get(keys[0])].append(r)
    return d


def paired(rows, arm_key, a, b, f, geo=False):
    """Per user: f(rows of arm a) - f(rows of arm b) (or log ratio). Returns estimate, CI, p, n."""
    U = by(rows, "user")
    d = []
    for u, rs in sorted(U.items()):
        A = [r for r in rs if arm_key(r) == a]
        Bb = [r for r in rs if arm_key(r) == b]
        if not A or not Bb:
            continue
        va, vb = f(A), f(Bb)
        if va is None or vb is None:
            continue
        d.append(math.log(va / vb) if geo else va - vb)
    if not d:
        return None
    est = math.exp(S.mean(d)) if geo else S.mean(d)
    return {"estimate": est, "ci": boot(d, geo=geo), "p": sign_flip_p(d), "n": len(d)}


acc = lambda rs: mean([float(r["correct"]) for r in rs])  # noqa: E731
ttft = lambda rs: gmean([r["ttft_s"] for r in rs])  # noqa: E731
e2e = lambda rs: gmean([r["e2e_s"] for r in rs])  # noqa: E731


def cached_frac(rs):
    c = [(r.get("rt_cached"), r["prompt_tokens"]) for r in rs if r.get("rt_cached") is not None and r.get("prompt_tokens")]
    return sum(a for a, _ in c) / sum(b for _, b in c) if c else None


def cell(rs):
    """Common per-arm summary."""
    q = [r for r in rs if "correct" in r]
    out = {"n": len(q), "acc": acc(q), "stale": mean([float(r["stale"]) for r in q]),
           "ttft_gm": ttft(q), "ttft_p95": pct([r["ttft_s"] for r in q], .95), "e2e_gm": e2e(q),
           "tpot_med": pct([r.get("tpot_s") for r in q], .5),
           "prompt_tok_mean": mean([r["prompt_tokens"] for r in q]),
           "cached_frac": cached_frac(q), "cached_mean": mean([r.get("rt_cached") for r in q]),
           "mem_tok": mean([r["sections"]["memory"] for r in q]), "raw_tok": mean([r["sections"]["raw"] for r in q]),
           "doc_tok": mean([r["sections"]["docs"] for r in q]), "stm_tok": mean([r["sections"]["stm"] for r in q]),
           "instr_tok": mean([r["sections"]["instructions"] for r in q]),
           "build_ms_p50": pct([r["build_s"] * 1e3 for r in q], .5),
           "build_ms_p95": pct([r["build_s"] * 1e3 for r in q], .95),
           "qembed_ms_p50": pct([r["query_embed_s"] * 1e3 for r in q if r.get("query_embed_s")], .5),
           "cite_valid": mean([float(r["cite_valid"]) for r in q]),
           "cite_any": mean([float(r["n_cited"] > 0) for r in q]),
           "errors": sum(bool(r.get("error")) for r in q),
           "length_stops": sum(r.get("finish_reason") == "length" for r in q)}
    return out


def by_cat(rs):
    out = {}
    for c, g in sorted(by(rs, "cat").items()):
        out[c] = {"n": len(g), "acc": acc(g), "stale": mean([float(r["stale"]) for r in g]),
                  "abstained": mean([float(r["abstained"]) for r in g]),
                  "mem_cov": mean([float(r["mem_cov"]) for r in g if r.get("mem_cov") is not None]),
                  "doc_cov": mean([float(r["doc_cov"]) for r in g if r.get("doc_cov") is not None]),
                  "cite_gold_mem": mean([float(r["cite_gold_mem"]) for r in g if "cite_gold_mem" in r]),
                  "cite_gold_doc": mean([float(r["cite_gold_doc"]) for r in g if "cite_gold_doc" in r]),
                  "misattributed": mean([float(r["misattributed"]) for r in g if "misattributed" in r]),
                  "retrieved_mem": mean([float(r["n_mem"] + r["n_raw"] > 0) for r in g]),
                  "retrieved_docs": mean([float(r["n_docs"] > 0) for r in g]),
                  "evidence_tok": mean([r["evidence_tokens"] for r in g])}
    return out


def health(tag, rows, raw):
    skipped = [r for r in raw if r.get("skipped")]
    st = json.loads((RES / tag / "status.json").read_text())
    al = json.loads((RES / tag / f"alignment_{tag}.json").read_text()) if (RES / tag / f"alignment_{tag}.json").exists() else {}
    return {"requests": len(rows), "skipped": len(skipped), "skip_reasons": dict(
        (k, len(v)) for k, v in by(skipped, "skipped").items()), "errors": sum(bool(r.get("error")) for r in rows),
        "aligned": al.get("aligned", al.get("n_aligned")), "prompt_token_mismatch": sum(
            r.get("prompt_token_match") is False for r in rows),
        "power": sorted({r.get("power_source") for r in rows}), "battery_min": min(
            (r.get("battery_pct") or 100) for r in rows), "guard_waits": sum(r.get("guard_waits") or 0 for r in rows),
        "status_events": [e for e in st.get("events", []) if e.get("event") not in (None, "progress")][:20]}


# ------------------------------------------------------------------ K4
def k4(tag="k4_dev"):
    rows, raw = load(tag)
    gate = json.loads((RES / tag / "gate.json").read_text())
    arm = lambda r: f"{r['doc_query']}/{r['routing']}"  # noqa: E731
    out = {"health": health(tag, rows, raw), "gate": gate, "arms": {}}
    for a, rs in sorted(by(rows, "doc_query", "routing").items()):
        k = "/".join(a)
        out["arms"][k] = {**cell(rs), "by_cat": by_cat(rs),
                          "n_unneeded_retrieval_N": mean([float(r["n_mem"] + r["n_raw"] + r["n_docs"] > 0)
                                                          for r in rs if r["cat"] == "N"])}
    md = lambda rs: acc([r for r in rs if r["cat"] == "MD"])  # noqa: E731
    fam = {"expand-plain (both) MD acc": paired(rows, arm, "expand/both", "plain/both", md),
           "expand-plain (both) all acc": paired(rows, arm, "expand/both", "plain/both", acc),
           "gate-both (expand) all acc": paired(rows, arm, "expand/gate", "expand/both", acc),
           "oracle-both (expand) all acc [diagnostic]": paired(rows, arm, "expand/oracle", "expand/both", acc)}
    ps = holm([v["p"] for v in fam.values()][:3])
    for (k, v), p in zip(list(fam.items())[:3], ps):
        v["p_holm"] = p
    fam["gate/both (expand) prompt tokens ratio"] = paired(rows, arm, "expand/gate", "expand/both",
                                                         lambda rs: mean([r["prompt_tokens"] for r in rs]), geo=True)
    fam["gate/both (expand) e2e ratio"] = paired(rows, arm, "expand/gate", "expand/both", e2e, geo=True)
    out["comparisons"] = fam
    # gate decisions vs need (diagnostic, uses gold only for scoring)
    g = [r for r in rows if r["routing"] == "gate" and r["doc_query"] == "expand"]
    need_m = lambda r: r["cat"] in ("M", "MD")  # noqa: E731
    need_d = lambda r: r["cat"] in ("D", "MD")  # noqa: E731
    out["gate_confusion"] = {
        "mem": {"needed_used": sum(need_m(r) and r["route"]["mem"] for r in g), "needed_skipped": sum(need_m(r) and not r["route"]["mem"] for r in g),
                "unneeded_used": sum(not need_m(r) and r["route"]["mem"] for r in g), "unneeded_skipped": sum(not need_m(r) and not r["route"]["mem"] for r in g)},
        "docs": {"needed_used": sum(need_d(r) and r["route"]["docs"] for r in g), "needed_skipped": sum(need_d(r) and not r["route"]["docs"] for r in g),
                 "unneeded_used": sum(not need_d(r) and r["route"]["docs"] for r in g), "unneeded_skipped": sum(not need_d(r) and not r["route"]["docs"] for r in g)}}
    # per question id (expand/both): where do MD failures come from?
    e = [r for r in rows if arm(r) == "expand/both"]
    out["per_qid_expand_both"] = {q: {"acc": acc(g), "doc_cov": mean([float(r["doc_cov"]) for r in g if r.get("doc_cov") is not None]),
                                      "mem_cov": mean([float(r["mem_cov"]) for r in g if r.get("mem_cov") is not None])}
                                  for q, g in sorted(by(e, "qid").items())}
    md_fail = [r for r in e if r["cat"] == "MD" and not r["correct"]]
    out["md_failure_split"] = {"n": len(md_fail), "doc_missing": sum(not r["doc_cov"] for r in md_fail),
                               "mem_missing": sum(not r["mem_cov"] for r in md_fail),
                               "evidence_present_but_wrong": sum(bool(r["doc_cov"]) and bool(r["mem_cov"]) for r in md_fail)}
    out["examples_md_evidence_present_wrong"] = [{"qid": r["qid"], "user": r["user"], "answer": r["answer"][:240],
                                                  "expect": r["expect"]} for r in md_fail if r["doc_cov"] and r["mem_cov"]][:6]
    return out


# ------------------------------------------------------------------ K5
def k5(tag="k5_dev"):
    rows, raw = load(tag)
    out = {"health": health(tag, rows, raw), "cells": {}, "comparisons": {}}
    pols = ["retrieve", "retrieve_reassign", "stable_m+dyn_d", "stable_m+reuse_d", "hybrid"]
    for (p, b, f), rs in sorted(by(rows, "strategy", "budget", "mem_frac").items()):
        kinds = by(rs, "turn_kind")
        c = cell(rs)
        c["by_cat"] = {k: {"acc": v["acc"], "mem_cov": v["mem_cov"], "doc_cov": v["doc_cov"], "stale": v["stale"]}
                       for k, v in by_cat(rs).items()}
        c["repeat_acc"] = acc(kinds.get("repeat", [])) if kinds.get("repeat") else None
        c["repeat_cached_frac"] = cached_frac(kinds.get("repeat", []))
        m3b = [r for r in rs if r["qid"] == "M3b"]
        c["after_update_M3b"] = {"acc": acc(m3b), "stale": mean([float(r["stale"]) for r in m3b])}
        c["builder_final"] = {k: mean([r["builder"].get(k, 0) for r in rs if r["turn"] == max(x["turn"] for x in rs if x["user"] == r["user"])])
                              for k in ("mem_block_builds", "mem_appends", "mem_compactions", "doc_block_resets",
                                        "doc_block_appends")}
        out["cells"][f"{p}|{b}|{f}"] = c
    arm = lambda r: r["strategy"]  # noqa: E731
    for (b, f), rs in sorted(by(rows, "budget", "mem_frac").items()):
        fam = {}
        for p in pols[1:]:
            fam[f"{p} vs retrieve acc"] = paired(rs, arm, p, "retrieve", acc)
        ps = holm([v["p"] for v in fam.values()])
        for v, p in zip(fam.values(), ps):
            v["p_holm"] = p
            v["noninferior_-0.05"] = v["ci"][0] > NI
        for p in pols[1:]:
            fam[f"{p}/retrieve TTFT ratio"] = paired(rs, arm, p, "retrieve", ttft, geo=True)
            fam[f"{p}/retrieve e2e ratio"] = paired(rs, arm, p, "retrieve", e2e, geo=True)
            fam[f"{p}-retrieve cached frac"] = paired(rs, arm, p, "retrieve", cached_frac)
        lat = [k for k in fam if "TTFT" in k]
        for k, p in zip(lat, holm([fam[k]["p"] for k in lat])):
            fam[k]["p_holm"] = p
        fam["reuse_d-dyn_d acc"] = paired(rs, arm, "stable_m+reuse_d", "stable_m+dyn_d", acc)
        fam["reuse_d/dyn_d TTFT ratio"] = paired(rs, arm, "stable_m+reuse_d", "stable_m+dyn_d", ttft, geo=True)
        out["comparisons"][f"{b}|{f}"] = fam
    # split effect within policy (budget fixed): 25/75 vs 75/25 on MD / M / D accuracy
    out["split_effect"] = {}
    for (p, b), rs in sorted(by(rows, "strategy", "budget").items()):
        ak = lambda r: r["mem_frac"]  # noqa: E731
        out["split_effect"][f"{p}|{b}"] = {
            cat: {f"{x}-0.5": paired([r for r in rs if r["cat"] == cat], ak, x, 0.5, acc) for x in (0.25, 0.75)}
            for cat in ("M", "D", "MD")}
    out["budget_effect"] = {}
    for (p, f), rs in sorted(by(rows, "strategy", "mem_frac").items()):
        out["budget_effect"][f"{p}|{f}"] = {"acc 4096-2048": paired(rs, lambda r: r["budget"], 4096, 2048, acc),
                                             "TTFT 4096/2048": paired(rs, lambda r: r["budget"], 4096, 2048, ttft, geo=True)}
    return out


# ------------------------------------------------------------------ K6 generation side
def k6gen(tag="k6gen_dev"):
    rows, raw = load(tag)
    arm = lambda r: f"{r['strategy']}/{'rebuild' if r['rebuild_rule'] else 'naive'}{'+stm_scrub' if r.get('stm_scrub') else ''}"  # noqa: E731
    out = {"health": health(tag, rows, raw), "arms": {}, "events": {}}
    for a, rs in sorted(by(rows, "strategy", "rebuild_rule", "stm_scrub").items(), key=str):
        k = arm(rs[0])
        q = {qid: g for qid, g in by(rs, "qid").items()}
        out["arms"][k] = {
            **{kk: v for kk, v in cell(rs).items() if kk in ("n", "acc", "ttft_gm", "e2e_gm", "cached_frac", "prompt_tok_mean")},
            "ctx_nonlive_items": sum(r["ctx_nonlive_doc_items"] for r in rs),
            "ctx_superseded_items": sum(r["ctx_superseded_doc_items"] for r in rs),
            "ctx_removed_items": sum(r["ctx_removed_doc_items"] for r in rs),
            "invalid_citation_rate": mean([float(not r["cite_valid"]) for r in rs]),
            "stale_answers_with_invalid_citation": sum(1 for r in rs if r["stale"] and not r["cite_valid"]),
            "stale_answers": sum(1 for r in rs if r["stale"]),
            "per_qid": {qid: {"acc": acc(g), "stale": mean([float(r["stale"]) for r in g]),
                              "abstained": mean([float(r["abstained"]) for r in g]),
                              "doc_cov": mean([float(r["doc_cov"]) for r in g if r.get("doc_cov") is not None]),
                              "cached_frac": cached_frac(g)} for qid, g in sorted(q.items())}}
    ev = [r for r in raw if r.get("event", "").startswith("doc_")]
    for (k, e), g in sorted(by(ev, "strategy", "event").items()):
        out["events"][f"{k}|{e}"] = {"n": len(g), "doc_event_ms_p50": pct([r["doc_event_s"] * 1e3 for r in g], .5),
                                     "doc_event_ms_max": max(r["doc_event_s"] * 1e3 for r in g),
                                     "verify_ok": all(r["verify"]["ok"] for r in g),
                                     "reused_embeddings": mean([r["ks_event"].get("reused_embeddings") for r in g]),
                                     "embedded": mean([r["ks_event"].get("embedded") for r in g])}
    out["md1u_cached_frac_after_update"] = {arm(g[0]): cached_frac(g) for _, g in by([r for r in rows if r["qid"] == "MD1u"], "strategy", "rebuild_rule", "stm_scrub").items()}
    out["stm_scrubbed_per_event"] = {f"{k}|{e}": mean([r.get("stm_scrubbed", 0) for r in g])
                                     for (k, e), g in by(ev, "strategy", "event").items()}
    return out


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    res = {}
    for w in (["k4", "k5", "k6gen", "k6gen_scrub"] if what == "all" else [what]):
        if (RES / f"{w}_dev" / f"annotated_{w}_dev.jsonl").exists():
            res[w] = (k6gen(tag="k6gen_scrub_dev") if w == "k6gen_scrub" else globals()[w]())
            (RES / ("k6gen_scrub_dev" if w == "k6gen_scrub" else f"{w}_dev") / "analysis.json").write_text(json.dumps(res[w], indent=1, default=str))
            print(w, "ok")
        else:
            print(w, "missing")
