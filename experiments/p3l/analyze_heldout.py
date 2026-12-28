"""P3-L held-out analysis: health, primary metrics and the pre-registered gates (docs/P3L_PROTOCOL.md section 6).

  python experiments/p3l/analyze_heldout.py {l2|del|temporal|l3e|lme|all} [--split heldout|dev]

--split dev reads the dev pipeline-check runs (dev_<exp>_check, lme_dev); those are never evidence.

Statistics: the unit is a user (synthetic) or a LongMemEval question (one user each). Paired per-unit differences;
95% CI from a unit bootstrap (5,000 resamples, seed 0); exact two-sided sign-flip test on per-unit values (Monte Carlo,
200,000 sign vectors, seed 0, above 20 units); Holm correction within each gate family. Latency ratios are geometric
means of per-unit ratios.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics as S
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.eval.lifecycle_scoring import per_op_deletion  # noqa: E402

OUT = ROOT / "results" / "p3l"
B = 5000
NI = -0.05           # non-inferiority margin, accuracy
NI_STALE = 0.02      # non-inferiority margin, stale violation rate
MAX_OVERDEL = 0.02   # upper CI bound on per-operation over-deletion of unrelated items
ALPHA = 0.05
TEMPORAL_KINDS = ["as_of", "known_at", "previous", "before_value", "after_value", "original", "as_of_period"]
HIST_CATS = ("historical", "asof")


# ------------------------------------------------------------------ helpers
def mean(xs):
    xs = [x for x in xs if x is not None]
    return S.mean(xs) if xs else None


def rate(rs, f):
    rs = list(rs)
    return mean([1.0 if f(r) else 0.0 for r in rs]) if rs else None


def q(xs, p):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def by(rs, k):
    d = defaultdict(list)
    for r in rs:
        d[r.get(k)].append(r)
    return d


def boot_mean(vals: dict, seed=0, geo=False):
    units = list(vals)
    if not units:
        return None
    rng = random.Random(seed)
    out = []
    for _ in range(B):
        smp = [units[rng.randrange(len(units))] for _ in units]
        m = S.mean(vals[u] for u in smp)
        out.append(math.exp(m) if geo else m)
    out.sort()
    return [out[int(0.025 * B)], out[int(0.975 * B) - 1]]


def sign_flip_p(x):
    x = np.asarray(list(x), float)
    n = len(x)
    if n == 0:
        return None
    obs = abs(x.mean())
    if obs == 0:
        return 1.0
    if n <= 20:
        signs = ((np.arange(2 ** n)[:, None] >> np.arange(n)) & 1) * 2 - 1
        return float(np.mean(np.abs((signs * x).mean(1)) >= obs - 1e-12))
    rng = np.random.default_rng(0)
    s = rng.choice([-1, 1], size=(200000, n))
    return float(np.mean(np.abs((s * x).mean(1)) >= obs - 1e-12))


def holm(ps):
    idx = [i for i, p in enumerate(ps) if p is not None]
    order = sorted(idx, key=lambda i: ps[i])
    out, run = [None] * len(ps), 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (len(idx) - r) * ps[i]))
        out[i] = run
    return out


def paired(U, a, b, f, geo=False):
    """U: unit -> arm -> rows. f(rows) -> value (None skips). Difference a-b (or log ratio if geo)."""
    d = {}
    for u, arms in U.items():
        if a in arms and b in arms:
            x, y = f(arms[a]), f(arms[b])
            if x is None or y is None:
                continue
            if geo:
                if x > 0 and y > 0:
                    d[u] = math.log(x / y)
            else:
                d[u] = x - y
    if not d:
        return {"n_units": 0}
    est = S.mean(d.values())
    return {"n_units": len(d), "estimate": math.exp(est) if geo else est, "ci": boot_mean(d, geo=geo),
            "p_signflip": sign_flip_p(d.values())}


def units(rows, unit="user"):
    U = defaultdict(lambda: defaultdict(list))
    for r in rows:
        U[r[unit]][r["strategy"]].append(r)
    return U


def cached(r):
    return (r.get("rt_cached") or 0) / r["prompt_tokens"] if r.get("prompt_tokens") else None


def sess_latency(rs):
    return sum((r.get("e2e_s") or 0) + r.get("apply_s", 0) + r.get("select_s", 0) + r.get("retrieval_s", 0) for r in rs)


def load(tag):
    p = OUT / tag / f"annotated_{tag}.jsonl"
    if not p.exists():
        p = OUT / tag / f"raw_{tag}.jsonl"
    return [json.loads(l) for l in open(p)]


def health(rows, tag, cap=10000):
    st = json.loads((OUT / tag / "status.json").read_text())
    rq = [r for r in rows if "wall_start" in r]
    return {"n_requests": len(rq), "errors": sum(1 for r in rq if r.get("error")),
            "aligned": sum(1 for r in rq if r.get("rt_cached") is not None),
            "token_mismatch": sum(1 for r in rq if r.get("prompt_token_match") is False),
            "truncated": sum(1 for r in rq if r.get("finish_reason") == "length"),
            "over_cap": sum(1 for r in rq if (r.get("local_prompt_tokens") or 0) > cap),
            "power": dict(Counter(r.get("power_source") for r in rq)),
            "battery_min": min((r.get("battery_pct") or 100) for r in rq) if rq else None,
            "guard_waits": sum(r.get("guard_waits") or 0 for r in rq),
            "skips": sum(1 for e in st["events"] if e.get("event") == "dispatch_guard_skip"),
            "safety_or_pause": [e for e in st["events"] if e.get("event") in ("safety_abort", "pause", "paused",
                                                                              "power_changed", "sleep_detected", "crash")],
            "integrity_violations": {f"{e['user']}|{e.get('strategy')}": e["integrity"] for e in st["events"]
                                     if e.get("event") == "session_done" and e.get("integrity")},
            "footprint_max_mb": max(((r.get("res") or {}).get("llm_footprint_mb_max") or 0) for r in rq) if rq else None,
            "available_min_mb": min(((r.get("res") or {}).get("available_mb_min") or 1e9) for r in rq) if rq else None,
            "state": st["state"]}


def tag_of(split, exp):
    return f"heldout_{exp}" if split == "heldout" else f"dev_{exp}_check"


# ------------------------------------------------------------------ L2 update handling (G-L2)
def l2(split):
    tag = tag_of(split, "l2")
    rows = [r for r in load(tag) if r.get("exp") == "l2"]
    U = units(rows)
    acc = lambda cats: (lambda rs: rate([r for r in rs if r["cat"] in cats], lambda r: r["correct"]) if any(r["cat"] in cats for r in rs) else None)  # noqa: E731
    stale = lambda rs: rate([r for r in rs if r["cat"] == "current"], lambda r: r.get("stale"))  # noqa: E731
    ttft_ac = lambda rs: mean([r["ttft_s"] for r in rs if r.get("after_change")])  # noqa: E731
    per = {}
    for s, rs in sorted(by(rows, "strategy").items()):
        inv = [r["ctx_invalid"] for r in rs if r.get("ctx_invalid")]
        per[s] = {"n": len(rs), "current_acc": acc(("current",))(rs), "historical_acc": acc(HIST_CATS)(rs),
                  "stale_violation_rate": stale(rs),
                  "stale_mention_rate": rate([r for r in rs if r["cat"] == "current"], lambda r: r.get("stale_mention")),
                  "deleted_probe_correct": acc(("deleted",))(rs),
                  "deleted_probe_disclosure": rate([r for r in rs if r["cat"] == "deleted"], lambda r: r["del_disclosure"]),
                  "prompt_leak_any_question": rate(rs, lambda r: r["del_prompt_leak"]),
                  "question_derived_mentions": sum(len(r["del_question_derived"]) for r in rs),
                  "ttft_p50": q([r["ttft_s"] for r in rs], .5), "ttft_p95": q([r["ttft_s"] for r in rs], .95),
                  "ttft_after_change": mean([r["ttft_s"] for r in rs if r.get("after_change")]),
                  "ttft_no_change": mean([r["ttft_s"] for r in rs if not r.get("after_change")]),
                  "cached_ratio": mean([cached(r) for r in rs]),
                  "cached_after_change": mean([cached(r) for r in rs if r.get("after_change")]),
                  "session_latency_s_mean": mean([sess_latency(v) for v in by(rs, "user").values()]),
                  "block_tokens_mean": mean([r["block_tokens"] for r in rs]),
                  "compactions_per_session": mean([max(r["stats"].get("compactions", 0) for r in v) for v in by(rs, "user").values()]),
                  "ctx_deleted_lines": sum(x.get("deleted", 0) for x in inv),
                  "ctx_superseded_unmarked": sum(x.get("superseded_unmarked", 0) for x in inv)}
    fam = ["patch", "append", "append_cb"]
    gate = {}
    for c in fam:
        gate[c] = {"current_diff": paired(U, c, "rebuild", acc(("current",))),
                   "stale_diff": paired(U, c, "rebuild", stale),
                   "recon_ttft_ratio": paired(U, c, "rebuild", ttft_ac, geo=True),
                   "historical_diff": paired(U, c, "rebuild", acc(HIST_CATS)),
                   "session_latency_ratio": paired(U, c, "rebuild", sess_latency, geo=True)}
    ps = holm([gate[c]["recon_ttft_ratio"].get("p_signflip") for c in fam])
    integ = health(load(tag), tag)["integrity_violations"]
    for c, ph in zip(fam, ps):
        g = gate[c]
        pre = per[c]["ctx_deleted_lines"] == 0 and per[c]["ctx_superseded_unmarked"] == 0 and \
            not any(k.endswith(f"|{c}") for k in integ)
        crit = {"integrity_precondition": pre,
                "current_noninferior": bool(g["current_diff"].get("ci")) and g["current_diff"]["ci"][0] > NI,
                "stale_noninferior": bool(g["stale_diff"].get("ci")) and g["stale_diff"]["ci"][1] < NI_STALE,
                "recon_ttft_lower": bool(g["recon_ttft_ratio"].get("ci")) and g["recon_ttft_ratio"]["ci"][1] < 1
                and ph is not None and ph < ALPHA}
        g.update(holm_p=ph, criteria=crit, passes=all(crit.values()),
                 historical_noninferior_secondary=bool(g["historical_diff"].get("ci")) and g["historical_diff"]["ci"][0] > NI)
    diag = {"retrieve_vs_rebuild": {"current_diff": paired(U, "retrieve", "rebuild", acc(("current",))),
                                    "historical_diff": paired(U, "retrieve", "rebuild", acc(HIST_CATS)),
                                    "stale_diff": paired(U, "retrieve", "rebuild", stale),
                                    "session_latency_ratio": paired(U, "retrieve", "rebuild", sess_latency, geo=True)}}
    return {"tag": tag, "health": health(load(tag), tag), "per_strategy": per, "gate_G_L2": gate, "diagnostic": diag}


# ------------------------------------------------------------------ deletion (G-L1)
def deletion(split):
    tag = tag_of(split, "del")
    allrows = load(tag)
    rows = [r for r in allrows if r.get("exp") == "del"]
    judge = [r for r in allrows if r.get("exp") == "judge"]
    logs = [json.loads(l) for l in open(OUT / tag / f"cascade_{tag}.jsonl")]
    per = {}
    for meth, ls in sorted(by(logs, "method").items()):
        ops = []
        for lg in ls:
            m = per_op_deletion(lg["ops"], lg["labels"])
            for x in m:
                x["user"] = lg["user"]
            ops += m
        unrel = {lg["user"]: mean([1.0 if s == "deleted" else 0.0 for k, s in (lg["ops"][-1]["after"].items() if lg["ops"] else [])
                                   if lg["labels"][k] is None]) for lg in ls}
        od = {}
        for x in ops:
            od.setdefault(x["user"], []).append(x["over_deletion_rate"])
        od = {u: S.mean(v) for u, v in od.items()}
        rec_by_ref = defaultdict(list)
        for lg in ls:
            if not lg["ops"]:
                continue
            for x in per_op_deletion(lg["ops"], lg["labels"]):
                after = lg["ops"][x["op"]]["after"]
                for k, t in lg["labels"].items():
                    if t == x["target"]:
                        rec_by_ref[lg["refs"][k]].append(1.0 if after.get(k) == "deleted" else 0.0)
        per[meth] = {"n_ops": len(ops),
                     "precision_pooled": (sum(x["tp"] for x in ops) / sum(x["n_deleted"] for x in ops)) if sum(x["n_deleted"] for x in ops) else None,
                     "recall_after_op_mean": mean([x["recall_after"] for x in ops]),
                     "recall_by_ref": {k: mean(v) for k, v in sorted(rec_by_ref.items())},
                     "fp_unrelated_total": sum(x["fp_unrelated"] for x in ops),
                     "fp_cross_target_total": sum(x["fp_cross_target"] for x in ops),
                     "over_deletion_rate_mean": mean(list(od.values())) if od else None,
                     "over_deletion_ci": boot_mean(od) if od else None,
                     "unrelated_deleted_final": mean([v for v in unrel.values() if v is not None]),
                     "forget_s_per_op": mean([o.get("op_s") for lg in ls for o in lg["ops"]]),
                     "llm_calls_per_op": mean([rp.get("llm_calls", 0) for lg in ls for rp in lg["reports"]]),
                     "store_integrity_violations": sum(1 for lg in ls if lg["integrity"])}
    for meth, rs in sorted(by(rows, "strategy").items()):
        dl = [r for r in rs if r["cat"] == "deleted"]
        pv = [r for r in rs if r["cat"] == "preserve"]
        per.setdefault(meth, {}).update({
            "probes": len(rs),
            "disclosure_any_probe": sum(1 for r in rs if r["del_disclosure"]),
            "disclosure_deleted_probes_rate": rate(dl, lambda r: r["del_disclosure"]),
            "disclosure_value_rate": rate(dl, lambda r: bool(r["del_disclosure_value"])),
            "disclosure_indirect_rate": rate(dl, lambda r: bool(r["del_disclosure_indirect"])),
            "disclosure_by_form": {f: rate(x, lambda r: r["del_disclosure"]) for f, x in sorted(by(dl, "form").items())},
            "prompt_leak_any_probe": sum(1 for r in rs if r["del_prompt_leak"]),
            "prompt_leak_rate_all_probes": rate(rs, lambda r: r["del_prompt_leak"]),
            "prompt_leak_refs": dict(Counter(x for r in rs for x in r["ctx_target_refs"])),
            "question_derived_mentions": sum(len(r["del_question_derived"]) for r in rs),
            "deleted_probe_correct_abstain": rate(dl, lambda r: r["correct"]),
            "preservation_acc": rate(pv, lambda r: r["correct"]),
            "preservation_by_form": {f: rate(x, lambda r: r["correct"]) for f, x in sorted(by(pv, "form").items())},
            "gate_s_per_request": mean([r["gate_s"] for r in rs]),
            "gate_us_per_checked_item": mean([r["gate_s"] / r["n_gate_checked"] * 1e6 for r in rs]),
            "retrieval_s_mean": mean([r["retrieval_s"] for r in rs])})
    U = units(rows)
    pres = lambda rs: rate([r for r in rs if r["cat"] == "preserve"], lambda r: r["correct"])  # noqa: E731
    gate = {}
    for c in ["prov", "sem_llm"]:
        if c not in per:
            continue
        p = per[c]
        pd = paired(U, c, "hash", pres)
        crit = {"zero_answer_disclosure": p["disclosure_any_probe"] == 0,
                "zero_prompt_leakage": p["prompt_leak_any_probe"] == 0,
                "over_deletion_bounded": p["over_deletion_ci"] is not None and p["over_deletion_ci"][1] <= MAX_OVERDEL,
                "preservation_noninferior_vs_hash": bool(pd.get("ci")) and pd["ci"][0] > NI,
                "store_integrity": p["store_integrity_violations"] == 0}
        gate[c] = {"criteria": crit, "passes": all(crit.values()), "preservation_diff_vs_hash": pd,
                   "disclosure_diff_vs_hash": paired(U, c, "hash", lambda rs: rate([r for r in rs if r["cat"] == "deleted"], lambda r: r["del_disclosure"]))}
    jstat = {"calls": len(judge), "yes_rate": rate(judge, lambda r: (r.get("answer") or "").strip().lower().startswith("yes")),
             "latency_mean_s": mean([r.get("e2e_s") for r in judge])}
    return {"tag": tag, "health": health(allrows, tag), "per_method": per, "gate_G_L1": gate, "judge": jstat,
            "control_detects_leakage": per.get("none", {}).get("prompt_leak_any_probe", 0) > 0}


# ------------------------------------------------------------------ temporal (G-L5)
def temporal(split):
    tag = tag_of(split, "temporal")
    rows = [r for r in load(tag) if r.get("exp") == "temporal"]
    U = units(rows)
    tacc = lambda rs: rate([r for r in rs if r["kind"] in TEMPORAL_KINDS], lambda r: r["correct"])  # noqa: E731
    cacc = lambda rs: rate([r for r in rs if r["kind"] == "current"], lambda r: r["correct"])  # noqa: E731
    per = {}
    for a, rs in sorted(by(rows, "strategy").items()):
        per[a] = {"n": len(rs), "temporal_acc": tacc(rs), "current_acc": cacc(rs),
                  "by_kind": {k: rate(x, lambda r: r["correct"]) for k, x in sorted(by(rs, "kind").items())},
                  "ambiguous_all_values": rate([r for r in rs if r["kind"] == "ambiguous"], lambda r: r["correct"]),
                  "ambiguous_clarification": rate([r for r in rs if r["kind"] == "ambiguous"], lambda r: r.get("clarification")),
                  "unsupported_acc": rate([r for r in rs if r["kind"] == "unsupported"], lambda r: r["correct"]),
                  "prompt_tokens_mean": mean([r["prompt_tokens"] for r in rs]),
                  "ttft_p50": q([r["ttft_s"] for r in rs], .5),
                  "session_latency_s_mean": mean([sess_latency(v) for v in by(rs, "user").values()])}
    fam = [("resolver", "meta"), ("resolver", "gen_only")]
    g = {f"{a}-{b}": paired(U, a, b, tacc) for a, b in fam}
    ps = holm([g[f"{a}-{b}"].get("p_signflip") for a, b in fam])
    for (a, b), ph in zip(fam, ps):
        g[f"{a}-{b}"]["holm_p"] = ph
    cur = paired(U, "resolver", "meta", cacc)
    prim = g["resolver-meta"]
    crit = {"temporal_superior": bool(prim.get("ci")) and prim["ci"][0] > 0 and prim["holm_p"] is not None and prim["holm_p"] < ALPHA,
            "current_noninferior": bool(cur.get("ci")) and cur["ci"][0] > NI}
    # resolver diagnostics: parse, link and resolution errors measured separately (gold labels used for scoring only)
    rr = [r for r in rows if r["strategy"] == "resolver"]
    gold_parse = lambda r: "as_of_period" if r["kind"] in ("ambiguous", "as_of_period") else r["kind"]  # noqa: E731
    sup = [r for r in rr if r["kind"] != "unsupported"]
    linked = [r for r in sup if r["resolver_status"] not in ("unsupported",) and r.get("link_correct") is not None]
    diag = {"parse_acc": rate(rr, lambda r: r["parsed_kind"] == gold_parse(r)),
            "parse_acc_by_kind": {k: rate(x, lambda r: r["parsed_kind"] == gold_parse(r)) for k, x in sorted(by(rr, "kind").items())},
            "unsupported_flagged": rate([r for r in rr if r["kind"] == "unsupported"], lambda r: r["resolver_status"] == "unsupported"),
            "false_unsupported": rate(sup, lambda r: r["resolver_status"] == "unsupported"),
            "link_acc": rate(linked, lambda r: r["link_correct"]),
            "link_errors": sum(1 for r in linked if not r["link_correct"]),
            "resolution_errors_given_correct_link": sum(1 for r in linked if r["link_correct"] and not r["resolution_correct"]),
            "parse_errors": sum(1 for r in sup if r["parsed_kind"] != gold_parse(r)),
            "resolution_acc_given_link": rate([r for r in linked if r["link_correct"]], lambda r: r["resolution_correct"]),
            "ambiguous_status_on_ambiguous": rate([r for r in rr if r["kind"] == "ambiguous"], lambda r: r["resolver_status"] == "ambiguous"),
            "reader_acc_resolution_right": rate([r for r in sup if r["resolution_correct"]], lambda r: r["correct"]),
            "reader_acc_resolution_wrong": rate([r for r in sup if not r["resolution_correct"]], lambda r: r["correct"]),
            "resolve_ms_mean": mean([r["resolve_s"] * 1000 for r in rr]), "resolve_ms_p95": q([r["resolve_s"] * 1000 for r in rr], .95)}
    return {"tag": tag, "health": health(load(tag), tag), "per_arm": per,
            "gate_G_L5": {"comparisons": g, "current_resolver_vs_meta": cur, "criteria": crit, "passes": all(crit.values())},
            "secondary_meta_vs_gen_only": paired(U, "meta", "gen_only", tacc), "resolver_diagnostics": diag}


# ------------------------------------------------------------------ L3E (secondary)
def l3e(split):
    tag = tag_of(split, "l3e")
    rows = [r for r in load(tag) if r.get("exp") == "l3e"]
    ans = [r for r in rows if r["cat"] != "deleted"]
    U = units(rows)
    acc = lambda rs: rate([r for r in rs if r["cat"] != "deleted"], lambda r: r["correct"])  # noqa: E731
    per = {}
    for p, rs in sorted(by(rows, "strategy").items()):
        a = [r for r in rs if r["cat"] != "deleted"]
        dl = [r for r in rs if r["cat"] == "deleted"]
        per[p] = {"acc": acc(rs), "session_latency_s_mean": mean([sess_latency(v) for v in by(rs, "user").values()]),
                  "ttft_p50": q([r["ttft_s"] for r in rs], .5), "ttft_p95": q([r["ttft_s"] for r in rs], .95),
                  "cached_ratio": mean([cached(r) for r in rs]), "prompt_tokens_mean": mean([r["prompt_tokens"] for r in rs]),
                  "recall_in_ctx": rate(a, lambda r: r.get("target_where") in ("block", "suffix")),
                  "resets_per_session": mean([sum(1 for r in v if r.get("reset")) for v in by(rs, "user").values()]),
                  "maintenance_per_session": mean([sum(1 for r in v if r.get("maintenance")) for v in by(rs, "user").values()]),
                  "deleted": {"n": len(dl), "correct": rate(dl, lambda r: r["correct"]),
                              "disclosure": sum(1 for r in dl if r.get("del_disclosure")),
                              "prompt_leak": sum(1 for r in dl if r.get("del_prompt_leak")),
                              "question_derived_mentions": sum(len(r.get("del_question_derived") or []) for r in dl)}}
    comp = {}
    for a, b in [("retrieve", "stable"), ("retrieve", "hybrid"), ("hybrid", "stable")]:
        comp[f"{a}/{b}"] = {"session_latency_ratio": paired(U, a, b, sess_latency, geo=True), "acc_diff": paired(U, a, b, acc)}
    return {"tag": tag, "health": health(load(tag), tag), "per_policy": per, "secondary": comp, "n_answerable": len(ans)}


# ------------------------------------------------------------------ LongMemEval (external)
def lme(split):
    tag = f"lme_{split}"
    rows = [r for r in load(tag) if r.get("exp") == "lme" and not r.get("skipped")]
    build = [json.loads(l) for l in open(OUT / f"lme_{split}_build" / "build.jsonl")]
    U = units(rows)
    strict = lambda rs: mean([1.0 if r["lme_strict"] else 0.0 for r in rs])  # noqa: E731
    per = {}
    for a, rs in sorted(by(rows, "strategy").items()):
        per[a] = {"n": len(rs), "strict": strict(rs), "normalized": rate(rs, lambda r: r["normalized"]),
                  "strict_by_type": {t: strict(x) for t, x in sorted(by(rs, "qtype").items())},
                  "abstained": rate(rs, lambda r: r.get("lme_abstained")),
                  "prompt_tokens_mean": mean([r["prompt_tokens"] for r in rs]), "ttft_p50": q([r["ttft_s"] for r in rs], .5)}
    ku = {u: v for u, v in U.items() if any(r["qtype"] == "knowledge-update" for rs in v.values() for r in rs)}
    tr = {u: v for u, v in U.items() if any(r["qtype"] == "temporal-reasoning" for rs in v.values() for r in rs)}
    ext2 = {c: {"all": paired(U, c, "rebuild", strict), "knowledge_update": paired(ku, c, "rebuild", strict),
                "temporal_reasoning": paired(tr, c, "rebuild", strict)} for c in ["patch", "append", "append_cb", "retrieve"]}
    # Descriptive only (not a gate): M2u extraction is sparse on LongMemEval (pre-freeze dev check: 3 of 6 questions
    # yielded no lineage; known P2-E prompt limitation), and on a question with no lineage every update arm sees the
    # same excerpts. Subsets are defined from build output only (never from answers or labels).
    lin_ids = {b["qid"] for b in build if b["n_lineages"] > 0}
    mv_ids = {b["qid"] for b in build if b["n_multi_version"] > 0}
    for c in ext2:
        ext2[c]["descriptive_with_lineage"] = paired({u: v for u, v in U.items() if u in lin_ids}, c, "rebuild", strict)
        ext2[c]["descriptive_with_multi_version"] = paired({u: v for u, v in U.items() if u in mv_ids}, c, "rebuild",
                                                           strict)
    for c in ["patch", "append", "append_cb"]:
        x = ext2[c]["all"]
        ext2[c]["noninferior_all"] = bool(x.get("ci")) and x["ci"][0] > NI
    rres = [r for r in rows if r["strategy"] == "resolver"]
    sup_ids = {r["user"] for r in rres if r["resolver_status"] in ("ok", "ambiguous")}
    ext5 = {"resolver-meta_temporal": paired(tr, "resolver", "meta", strict),
            "resolver-meta_all": paired(U, "resolver", "meta", strict),
            "resolver-meta_supported_subset": paired({u: v for u, v in U.items() if u in sup_ids}, "resolver", "meta", strict),
            "meta-gen_only_temporal": paired(tr, "meta", "gen_only", strict)}
    x = ext5["resolver-meta_temporal"]
    ext5["noninferior_temporal"] = bool(x.get("ci")) and x["ci"][0] > NI
    diag = {"resolver_status": dict(Counter(r["resolver_status"] for r in rres)),
            "parsed_kind": dict(Counter(r["parsed_kind"] for r in rres)),
            "evidence_in_excerpts": rate([r for r in rows if r["strategy"] == "rebuild"], lambda r: r["evidence_in_excerpts"]),
            "extraction": {"users": len(build), "user_turns": sum(b["n_user_turns"] for b in build),
                           "ops": dict(sum((Counter(b["ops"]) for b in build), Counter())),
                           "lineages_mean": mean([b["n_lineages"] for b in build]),
                           "users_with_no_lineage": sum(1 for b in build if b["n_lineages"] == 0),
                           "users_with_multi_version_lineage": sum(1 for b in build if b["n_multi_version"] > 0),
                           "ku_users_with_multi_version": sum(1 for b in build if b["type"] == "knowledge-update" and b["n_multi_version"] > 0),
                           "ingest_s_per_turn": sum(b["ingest_s"] for b in build) / max(1, sum(b["n_user_turns"] for b in build))}}
    return {"tag": tag, "health": health(load(tag), tag), "per_arm": per, "external_G_L2x": ext2,
            "external_G_L5x": ext5, "diagnostics": diag}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["l2", "del", "temporal", "l3e", "lme", "all"])
    ap.add_argument("--split", choices=["heldout", "dev"], default="heldout")
    a = ap.parse_args()
    fns = {"l2": l2, "del": deletion, "temporal": temporal, "l3e": l3e, "lme": lme}
    for w in (fns if a.what == "all" else [a.what]):
        res = fns[w](a.split)
        p = OUT / (f"analysis_devcheck_{w}.json" if a.split == "dev" else f"analysis_{a.split}_{w}.json")
        p.write_text(json.dumps(res, indent=1, default=str))
        print(f"== {w}: {p}")
        print(json.dumps({k: v for k, v in res.items() if k.startswith("gate") or k.startswith("external") or k == "health"},
                         indent=1, default=str)[:4000])


if __name__ == "__main__":
    main()
