"""Analysis of tier L validation (R1L_PROTOCOL.md sections 5-6). Reads results/lfr/r1l/<block>/episodes.w*.jsonl and the
tier-M records for the matched triples; writes results/lfr/r1l/analysis.json. Applies the frozen decision rules.

usage (from research/llm-failure-recovery):  python -m lfr.analyze_r1l --out ../../results/lfr/r1l
"""
from __future__ import annotations

import argparse
import glob
import json
import os
from collections import Counter, defaultdict
from statistics import median

from lfr.tasks import make_task

CORRECT = {"recovered", "completed_with_lost_work"}


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(100 * max(0, c - h), 1), round(100 * min(1, c + h), 1)]


def load(out, block):
    recs, stops = [], []
    for f in sorted(glob.glob(os.path.join(out, block, "episodes.w*.jsonl"))):
        for x in open(f):
            r = json.loads(x)
            (stops if r["id"] == "STOP" else recs).append(r)
    return recs, stops


def final_decisions(rec):
    """Per step, the last accepted decision (resume keeps journalled steps; replay rewrites them)."""
    by = {}
    for d in rec.get("decisions", []):
        by[d["step"]] = d
    seq = [json.loads(by[s]["text"]) for s in sorted(by)]
    calls = [(c["tool"], json.dumps(c["args"], sort_keys=True)) for c in seq if not c.get("done")]
    return calls, any(c.get("done") for c in seq), sorted({by[s]["model"] for s in by})


def classify(d, r):
    if d == r:
        return "identical"
    if sorted(d) == sorted(r):
        return "order"
    if [x[0] for x in d] != [x[0] for x in r]:
        return "selection"
    return "arguments"


def plan_calls(fam, seed):
    return [(s["tool"], json.dumps(s["args"], sort_keys=True)) for s in make_task(fam, seed, allow="LFR-test")["plan"]]


def tier_m(repo_out):
    m = {}
    for f in glob.glob(os.path.join(repo_out, "..", "r1m", "test", "episodes.w*.jsonl")):
        for x in open(f):
            r = json.loads(x)
            if r.get("block") == "P" and r.get("point") == 0:
                m[(r["family"], r["seed"], r["cls"], r["baseline"])] = r["category"]
    return m


def ups(rec):
    u = [x for x in rec.get("upstream", []) if "step" in x]
    return {"calls": len(u), "tokens": sum((x["usage"].get("prompt_tokens", 0) + x["usage"].get("completion_tokens", 0)) for x in u),
            "completion_tokens": sum(x["usage"].get("completion_tokens", 0) for x in u),
            "multi_call_replies": sum(1 for x in u if x["n_tool_calls"] > 1), "latencies": [x["latency_s"] for x in u],
            "swaps": [x["swap"] for x in rec.get("upstream", []) if "swap" in x]}


def resources(recs):
    rs = [r["resources"] for r in recs if "resources" in r]
    return {"min_avail_gib": min(x["avail_gib"] for x in rs), "max_swap_used_gib": max(x["swap_used_gib"] for x in rs),
            "thermal_warnings": sum(x["thermal_warning"] for x in rs), "always_ac": all(x["ac_power"] for x in rs),
            "min_disk_free_gib": min(x["disk_free_gib"] for x in rs)} if rs else {}


def analyse_q1(out):
    recs, stops = load(out, "Q1")
    tm = tier_m(out)
    refs = {(r["family"], r["seed"], r["rep"]): r for r in recs if r["cls"] is None}
    res = {"n": len(recs), "stops": stops, "harness_errors": sum(r["category"] == "harness_error" for r in recs),
           "resources": resources(recs), "elapsed_s_sum": round(sum(r["elapsed_s"] for r in recs), 1)}
    # noise floor
    nf = Counter(); nf_eff = 0; nf_n = 0; ref_ok = 0; ref_plan = Counter()
    for (fam, seed, rep), a in refs.items():
        if rep != "a":
            continue
        ref_ok += a["category"] in CORRECT
        ref_plan[classify(final_decisions(a)[0], plan_calls(fam, seed))] += 1
        b = refs.get((fam, seed, "b"))
        if b:
            nf_n += 1
            nf[classify(final_decisions(b)[0], final_decisions(a)[0])] += 1
            nf_eff += [x["sig"] for x in b["ledger"]] != [x["sig"] for x in a["ledger"]]
    res["references"] = {"n": sum(1 for k in refs if k[2] == "a"), "task_correct": ref_ok, "vs_plan": dict(ref_plan),
                         "rep_b_vs_a_decisions": dict(nf), "rep_b_vs_a_effects_diverged": nf_eff, "pairs": nf_n}
    nf_rate = (nf_n - nf.get("identical", 0)) / nf_n if nf_n else 0.0
    cells = defaultdict(list)
    for r in recs:
        if r["cls"] is not None:
            cells[(r["cls"], r["baseline"])].append(r)
    tab, c4_cells, agree, agree_n, disagreements = {}, [], 0, 0, []
    for (cls, bl), rs in sorted(cells.items()):
        div, div_plan, eff, dup, correct, xt, mc = Counter(), Counter(), 0, 0, 0, [], 0
        for r in rs:
            ref = refs.get((r["family"], r["seed"], "a"))
            d = final_decisions(r)[0]
            ok = r["category"] in CORRECT
            correct += ok
            dup += r.get("verdict", {}).get("duplicates", 0) > 0 if isinstance(r.get("verdict", {}).get("duplicates"), int) else 0
            u = ups(r); mc += u["multi_call_replies"]
            if ref:
                div[classify(d, final_decisions(ref)[0])] += 1
                eff += [x["sig"] for x in r.get("ledger", [])] != [x["sig"] for x in ref["ledger"]]
                xt.append(u["tokens"] - ups(ref)["tokens"])
            div_plan[classify(d, plan_calls(r["family"], r["seed"]))] += 1
            m = tm.get((r["family"], r["seed"], cls, bl))
            if m is not None:
                agree_n += 1
                if m == r["category"]:
                    agree += 1
                else:
                    disagreements.append({"id": r["id"], "real": r["category"], "mock": m,
                                          "real_decisions_vs_plan": classify(d, plan_calls(r["family"], r["seed"]))})
        n_div = sum(div.values()) - div.get("identical", 0)       # only episodes that have a reference
        rate = n_div / correct if correct else None
        tab[f"{cls}|{bl}"] = {"n": len(rs), "task_correct": correct, "ci": wilson(correct, len(rs)),
                              "categories": dict(Counter(r["category"] for r in rs)), "duplicate_episodes": dup,
                              "decisions_vs_ref": dict(div), "decisions_vs_plan": dict(div_plan), "effects_diverged_vs_ref": eff,
                              "multi_call_replies": mc, "extra_tokens_median": median(xt) if xt else None}
        if correct >= 2 and n_div >= 2 and rate is not None and rate >= 0.05 and rate > nf_rate:
            c4_cells.append(f"{cls}|{bl}")
    res["cells"] = tab
    res["noise_floor_rate"] = nf_rate
    res["mock_agreement"] = {"matched": agree_n, "agree": agree, "rate": round(agree / agree_n, 4) if agree_n else None,
                             "disagreements": disagreements}
    res["c4_cells"] = c4_cells
    lat = [x for r in recs for x in ups(r)["latencies"]]
    res["latency_s"] = {"calls": len(lat), "median": median(lat) if lat else None,
                        "p95": sorted(lat)[int(0.95 * len(lat))] if lat else None,
                        "tokens_total": sum(ups(r)["tokens"] for r in recs)}
    return res, refs


def analyse_q3(out, block, qwen_refs):
    recs, stops = load(out, block)
    if not recs:
        return {"n": 0, "stops": stops}
    gref = {(r["family"], r["seed"]): r for r in recs if r["rep"] == "gemma_ref"}
    res = {"n": len(recs), "stops": stops, "harness_errors": sum(r["category"] == "harness_error" for r in recs),
           "resources": resources(recs), "elapsed_s_sum": round(sum(r["elapsed_s"] for r in recs), 1)}
    if gref:
        res["gemma_reference"] = {"n": len(gref), "task_correct": sum(r["category"] in CORRECT for r in gref.values()),
                                  "vs_plan": dict(Counter(classify(final_decisions(r)[0], plan_calls(*k)) for k, r in gref.items()))}
    for bl in ("L4", "L6"):
        rs = [r for r in recs if r["baseline"] == bl and r["rep"] == "a"]
        vs_q, vs_g, vs_plan, models = Counter(), Counter(), Counter(), Counter()
        for r in rs:
            d, _, ms = final_decisions(r)
            models["+".join(ms) or "none"] += 1
            q = qwen_refs.get((r["family"], r["seed"], "a"))
            if q:
                vs_q[classify(d, final_decisions(q)[0])] += 1
            g = gref.get((r["family"], r["seed"]))
            if g:
                vs_g[classify(d, final_decisions(g)[0])] += 1
            vs_plan[classify(d, plan_calls(r["family"], r["seed"]))] += 1
        sw = [s for r in rs for s in ups(r)["swaps"]]
        rest = [r["restore"] for r in rs if r.get("restore")]
        res[bl] = {"n": len(rs), "task_correct": sum(r["category"] in CORRECT for r in rs),
                   "ci": wilson(sum(r["category"] in CORRECT for r in rs), len(rs)),
                   "categories": dict(Counter(r["category"] for r in rs)), "fallback_used": sum(r.get("fallback", False) for r in rs),
                   "decisions_models": dict(models), "decisions_vs_qwen_ref": dict(vs_q), "decisions_vs_gemma_ref": dict(vs_g),
                   "decisions_vs_plan": dict(vs_plan), "elapsed_s_median": median([r["elapsed_s"] for r in rs]) if rs else None,
                   "duplicate_episodes": sum(1 for r in rs if (r.get("verdict", {}).get("duplicates") or 0) > 0),
                   "server_requests_median": median([r["verdict"]["llm"]["llm_primary"]["server_requests"]
                                                     + r["verdict"]["llm"]["llm_fallback"]["server_requests"] for r in rs if "verdict" in r]) if rs else None}
        if sw:
            res[bl]["swap_unload_s_median"] = median(s["unload_s"] for s in sw)
            res[bl]["swap_load_s_median"] = median(s["load_s"] for s in sw)
        if rest:
            res[bl]["restore_load_s_median"] = median(x.get("load_s", 0) for x in rest)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    q1, qrefs = analyse_q1(a.out)
    q3a, q3b = analyse_q3(a.out, "Q3a", qrefs), analyse_q3(a.out, "Q3b", qrefs)
    rules = {}
    rules["C4_decision_divergence_survives"] = bool(q1["c4_cells"])
    fb = {}
    for name, q in (("Q3a", q3a), ("Q3b", q3b)):
        if q.get("n"):
            l4f = q["L4"]["n"] - q["L4"]["task_correct"]
            l6 = q["L6"]
            fb[name] = {"availability_restored": l4f > 0 and l6["task_correct"] >= 0.95 * l6["n"],
                        "l6_rate": l6["task_correct"] / l6["n"] if l6["n"] else None}
            n_div = sum(l6["decisions_vs_qwen_ref"].values()) - l6["decisions_vs_qwen_ref"].get("identical", 0)
            fb[name]["fallback_divergence_vs_qwen_ge_5pct"] = l6["task_correct"] >= 2 and n_div >= 2 and n_div / max(1, l6["task_correct"]) >= 0.05
    if q3a.get("gemma_reference"):
        g = q3a["gemma_reference"]["task_correct"] / q3a["gemma_reference"]["n"]
        qr = q1["references"]["task_correct"] / q1["references"]["n"]
        for name in fb:
            fb[name]["correctness_preserved"] = abs(fb[name]["l6_rate"] - g) <= 0.05 and abs(fb[name]["l6_rate"] - qr) <= 0.05
    rules["fallback"] = fb
    ma = q1["mock_agreement"]
    rules["C1_reproduces_mock_ge_95pct"] = ma["rate"] is not None and ma["rate"] >= 0.95
    rules["C3"] = "NOT TESTABLE"
    go = rules["C4_decision_divergence_survives"] or any(not v.get("correctness_preserved", True) for v in fb.values()) \
        or any(v.get("fallback_divergence_vs_qwen_ge_5pct") for v in fb.values()) \
        or (ma["rate"] is not None and ma["rate"] < 0.95)
    rules["GO_candidate_before_attribution"] = go
    json.dump({"Q1": q1, "Q3a": q3a, "Q3b": q3b, "rules": rules}, open(os.path.join(a.out, "analysis.json"), "w"), indent=1, sort_keys=True)
    print(json.dumps(rules, indent=1))


if __name__ == "__main__":
    main()
