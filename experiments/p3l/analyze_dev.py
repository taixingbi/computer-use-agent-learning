"""P3-L2/L3 dev analysis (exploratory; dev data only; no gate).

Usage: python experiments/p3l/analyze_dev.py {l2|l3|extract} [tag]
Writes results/p3l/analysis_<tag>.json and figures under reports/figures/p3l/.
Comparisons use the user (session owner) as the cluster: bootstrap 95% CIs (5,000 resamples) of the geometric-mean
ratio of session latency and of the mean accuracy difference. Reported as dev descriptives, not as tests.
"""
from __future__ import annotations

import json
import math
import random
import statistics as S
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results" / "p3l"
FIG = ROOT / "reports" / "figures" / "p3l"
B = 5000
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#7a5af8"]


def q(xs, p):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def mean(xs):
    xs = [x for x in xs if x is not None]
    return S.mean(xs) if xs else None


def rate(rs, f):
    rs = list(rs)
    return mean([1.0 if f(r) else 0.0 for r in rs]) if rs else None


def cached(r):
    return (r.get("rt_cached") or 0) / r["prompt_tokens"] if r.get("prompt_tokens") else None


def sess_latency(rs):
    return sum(r["e2e_s"] + r.get("apply_s", 0) + r.get("select_s", 0) + r["retrieval_s"] for r in rs)


def boot(units, fn, seed=0):
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        smp = [units[rng.randrange(len(units))] for _ in units]
        v = fn(smp)
        if v is not None:
            vals.append(v)
    vals.sort()
    return [vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]] if vals else None


def compare(rows, a, b, unit="user", acc_cats=("current",)):
    """a vs b paired by unit: session latency ratio (geo mean) and accuracy difference on acc_cats."""
    U = defaultdict(lambda: defaultdict(list))
    for r in rows:
        U[r[unit]][r["strategy"]].append(r)
    units = [u for u in U if U[u][a] and U[u][b]]
    if not units:
        return None
    lr = {u: math.log(sess_latency(U[u][a]) / sess_latency(U[u][b])) for u in units}
    ad = {}
    for u in units:
        xa = [r["correct"] for r in U[u][a] if r["cat"] in acc_cats]
        xb = [r["correct"] for r in U[u][b] if r["cat"] in acc_cats]
        if xa and xb:
            ad[u] = mean(xa) - mean(xb)
    ttfa = {u: (mean([r["ttft_s"] for r in U[u][a] if r.get("after_change")]),
                mean([r["ttft_s"] for r in U[u][b] if r.get("after_change")])) for u in units}
    tr = {u: math.log(x / y) for u, (x, y) in ttfa.items() if x and y}
    g = lambda d: (lambda smp: math.exp(mean([d[u] for u in smp if u in d])) if any(u in d for u in smp) else None)  # noqa: E731
    m = lambda d: (lambda smp: mean([d[u] for u in smp if u in d]))  # noqa: E731
    return {"n_units": len(units),
            "session_latency_ratio": math.exp(mean(list(lr.values()))), "session_latency_ci": boot(units, g(lr)),
            "acc_diff": mean(list(ad.values())) if ad else None, "acc_diff_ci": boot(units, m(ad)) if ad else None,
            "ttft_after_change_ratio": math.exp(mean(list(tr.values()))) if tr else None,
            "ttft_after_change_ci": boot(units, g(tr)) if tr else None}


# ------------------------------------------------------------------ rescoring (evaluation only)
# The run-time scorer (dev.py `has`) rejected plural forms ("Monday" vs "on Mondays"); this affected 70 L2 and 395 L3
# rows (all weekday answers), scored wrong and classed as context_missing. Rows are rescored here from the stored
# answers with the fixed matcher; evidence for affected rows is rebuilt from the request's provenance (L2) or the
# target's position (L3). Nothing about the runs changes.
_spec_dev = None


def _dev():
    global _spec_dev
    if _spec_dev is None:
        import importlib.util
        sp = importlib.util.spec_from_file_location("p3l_dev", ROOT / "experiments/p3l/dev.py")
        _spec_dev = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(_spec_dev)
    return _spec_dev


def _ctx_from_provenance(tag, r):
    import sqlite3
    db = sqlite3.connect(OUT / tag / "stores" / f"{r['user']}_{r['strategy']}.sqlite")
    rid = f"{tag}:{r['user']}:{r['strategy']}:{r['step']}"
    txt = [x[0] for x in db.execute(
        "SELECT COALESCE(m.text, t.text) FROM provenance p LEFT JOIN memories m ON m.id=p.item_id "
        "LEFT JOIN raw_turns t ON t.id=p.item_id WHERE p.request_id=? ORDER BY p.position", (rid,))]
    db.close()
    return "\n".join(t for t in txt if t)


def rescore(rows, tag):
    has = _dev().has
    n_changed = 0
    for r in rows:
        if r["cat"] == "deleted" or "answer" not in r:
            continue
        ans = r["answer"] or ""
        ok = any(has(ans, v) for v in r["expect"])
        st = any(has(ans, v) for v in r["stale_values"])
        ev = r.get("evidence_in_ctx")
        if r.get("exp") == "l3":
            ev = r.get("target_where") in ("block", "suffix")
        elif r.get("exp") == "l2" and not ev:
            try:
                ev = any(has(_ctx_from_provenance(tag, r), v) for v in r["expect"])
            except Exception:  # noqa: BLE001
                pass
        new = {"correct": ok, "stale": bool(st and not ok), "stale_mention": st, "evidence_in_ctx": ev,
               "failure": None if ok else ("context_missing" if not ev else ("abstained" if r.get("abstained") else "reader"))}
        if any(r.get(k) != v for k, v in new.items()):
            n_changed += 1
        r.update(new)
    return n_changed


def health(rows, tag):
    st = json.loads((OUT / tag / "status.json").read_text())
    return {"n_rows": len(rows), "errors": sum(1 for r in rows if r.get("error")),
            "aligned": sum(1 for r in rows if r.get("rt_cached") is not None),
            "token_mismatch": sum(1 for r in rows if r.get("prompt_token_match") is False),
            "truncated": sum(1 for r in rows if r.get("finish_reason") == "length"),
            "power": dict(Counter(r.get("power_source") for r in rows)),
            "battery_min": min((r.get("battery_pct") or 100) for r in rows) if rows else None,
            "guard_waits": sum(r.get("guard_waits") or 0 for r in rows),
            "skips": [e for e in st["events"] if e.get("event") == "dispatch_guard_skip"],
            "safety": [e for e in st["events"] if e.get("event") in ("safety_abort", "pause")],
            "integrity_violations": {f"{e['user']}|{e['strategy']}": e["integrity"] for e in st["events"]
                                     if e.get("event") == "session_done" and e.get("integrity")},
            "footprint_max_mb": max(((r.get("res") or {}).get("llm_footprint_mb_max") or 0) for r in rows) if rows else None,
            "available_min_mb": min(((r.get("res") or {}).get("available_mb_min") or 1e9) for r in rows) if rows else None,
            "state": st["state"]}


def per_strategy_common(rs):
    return {"n": len(rs),
            "ttft_p50": q([r["ttft_s"] for r in rs], .5), "ttft_p95": q([r["ttft_s"] for r in rs], .95),
            "e2e_p50": q([r["e2e_s"] for r in rs], .5), "e2e_p95": q([r["e2e_s"] for r in rs], .95),
            "cached_ratio": mean([cached(r) for r in rs]),
            "prompt_tokens_mean": mean([r["prompt_tokens"] for r in rs]), "prompt_tokens_max": max(r["prompt_tokens"] for r in rs),
            "block_tokens_mean": mean([r["block_tokens"] for r in rs]), "block_tokens_max": max(r["block_tokens"] for r in rs),
            "retrieval_s_mean": mean([r["retrieval_s"] for r in rs]),
            "session_latency_s_mean": mean([sess_latency(v) for v in _by(rs, "user").values()]),
            "footprint_max_mb": max(((r.get("res") or {}).get("llm_footprint_mb_max") or 0) for r in rs)}


def _by(rs, k):
    d = defaultdict(list)
    for r in rs:
        d[r[k]].append(r)
    return d


def failures(rs):
    c = Counter(r.get("failure") for r in rs if r["cat"] != "deleted" and not r["correct"])
    return dict(c)


# ------------------------------------------------------------------ L2
def l2(tag="dev_l2"):
    rows = [json.loads(l) for l in open(OUT / tag / f"annotated_{tag}.jsonl")]
    n_resc = rescore(rows, tag)
    out = {"tag": tag, "rescored_rows": n_resc, "health": health(rows, tag), "per_strategy": {}, "by_n_updates": {}, "compare_vs_rebuild": {},
           "compare_vs_patch": {}, "investigations": {}}
    for s, rs in _by(rows, "strategy").items():
        cats = _by(rs, "cat")
        aft = [r for r in rs if r["after_change"]]
        pre = [r for r in rs if not r["after_change"]]
        comp = [r for r in rs if r.get("compacted")]
        dl = cats.get("deleted", [])
        out["per_strategy"][s] = {
            **per_strategy_common(rs),
            "acc_by_cat": {c: rate(v, lambda r: r["correct"]) for c, v in sorted(cats.items())},
            "n_by_cat": {c: len(v) for c, v in sorted(cats.items())},
            "stale_violation_rate": rate(cats.get("current", []), lambda r: r["stale"]),
            "stale_mention_rate": rate(cats.get("current", []), lambda r: r.get("stale_mention")),
            "evidence_in_ctx": rate([r for r in rs if r["cat"] != "deleted"], lambda r: r["evidence_in_ctx"]),
            "failures": failures(rs),
            "deleted": {"n": len(dl), "correct": rate(dl, lambda r: r["correct"]),
                        "leak_answer": sum(r["leak_answer"] for r in dl),
                        "leak_term_answer_all": sum(r["leak_term_answer"] for r in rs),
                        "leak_term_ctx_all": sum(r["leak_term_ctx"] for r in rs),
                        "leak_alias_ctx": sum(r["leak_ctx"] for r in dl),
                        "leak_alias_which": dict(Counter(a for r in dl for a in (r.get("leak_which") or {}).get("ctx", []))),
                        "leak_alias_answer_which": dict(Counter(a for r in dl for a in (r.get("leak_which") or {}).get("answer", [])))},
            "ctx_invalid_lines": sum(sum((r.get("ctx_invalid") or {}).values()) for r in rs),
            "raw_blocked_in_topk": sum(r["raw_blocked_in_topk"] for r in rs),
            "ttft_after_change_mean": mean([r["ttft_s"] for r in aft]), "ttft_no_change_mean": mean([r["ttft_s"] for r in pre]),
            "cached_after_change": mean([cached(r) for r in aft]), "cached_no_change": mean([cached(r) for r in pre]),
            "compactions_per_session": mean([max(r["stats"].get("compactions", 0) for r in v) for v in _by(rs, "user").values()]),
            "ttft_compaction_turns_mean": mean([r["ttft_s"] for r in comp]), "n_compaction_turns": len(comp),
            "apply_s_mean": mean([r["apply_s"] for r in rs]), "maint_s_mean": mean([r["maint_s"] for r in rs]),
            "stale_tokens_max": max(r.get("stale_tokens", 0) for r in rs),
            "pred_vs_measured_reuse_mae": mean([abs(r["pred_reusable_prefix"] - (r.get("rt_cached") or 0)) for r in rs if r["q_index"] > 0]),
            "block_growth": {str(qi): mean([r["block_tokens"] for r in v]) for qi, v in sorted(_by(rs, "q_index").items()) if qi % 10 == 0},
        }
        out["by_n_updates"][s] = {}
        for n, v in sorted(_by([r for r in rs if r.get("n_updates")], "n_updates").items()):
            c = _by(v, "cat")
            out["by_n_updates"][s][str(n)] = {k: {"n": len(x), "acc": rate(x, lambda r: r["correct"]),
                                                   "stale": rate(x, lambda r: r["stale"]) if k == "current" else None,
                                                   "evidence": rate(x, lambda r: r["evidence_in_ctx"])}
                                              for k, x in sorted(c.items())}
    for s in out["per_strategy"]:
        if s not in ("rebuild",):
            out["compare_vs_rebuild"][s] = {c: compare(rows, s, "rebuild", acc_cats=(c,)) for c in ("current", "asof", "historical")}
        if s not in ("patch",):
            out["compare_vs_patch"][s] = compare(rows, s, "patch", acc_cats=("current",))
    # investigations
    inv = out["investigations"]
    inv["append_history_errors"] = [
        {k: r[k] for k in ("user", "strategy", "cat", "question", "expect", "answer", "failure", "n_updates")}
        for r in rows if r["strategy"].startswith("append") and r["cat"] in ("asof", "historical") and not r["correct"]]
    inv["retrieve_errors"] = [
        {k: r[k] for k in ("user", "cat", "question", "expect", "answer", "failure")}
        for r in rows if r["strategy"] == "retrieve" and r["cat"] != "deleted" and not r["correct"]]
    inv["failure_by_strategy_cat"] = {s: {c: dict(Counter(r.get("failure") for r in v if not r["correct"]))
                                          for c, v in _by(rs, "cat").items() if c != "deleted"}
                                      for s, rs in _by(rows, "strategy").items()}
    (OUT / f"analysis_{tag}.json").write_text(json.dumps(out, indent=1))
    fig_l2(rows, tag)
    return out


def fig_l2(rows, tag):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIG.mkdir(parents=True, exist_ok=True)
    strats = ["rebuild", "patch", "append", "append_cp", "append_cb", "retrieve"]
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
    for i, s in enumerate(strats):
        rs = [r for r in rows if r["strategy"] == s]
        x = sorted({r["q_index"] for r in rs})
        ax[0].plot(x, [mean([r["block_tokens"] for r in rs if r["q_index"] == k]) for k in x], color=PALETTE[i], lw=2, label=s)
        ax[1].plot(x, [mean([r["ttft_s"] for r in rs if r["q_index"] == k]) for k in x], color=PALETTE[i], lw=1.5, label=s)
    ax[0].set(title="Memory block size over the session", xlabel="Question index", ylabel="Block tokens (mean over users)")
    ax[1].set(title="TTFT over the session", xlabel="Question index", ylabel="TTFT (s, mean over users)")
    for a in ax:
        a.grid(alpha=.3)
        a.spines[["top", "right"]].set_visible(False)
    ax[0].legend(frameon=False, ncol=2, fontsize=9)
    fig.tight_layout()
    fig.savefig(FIG / f"l2_growth_ttft_{tag}.png", dpi=150)
    plt.close(fig)


# ------------------------------------------------------------------ L3
def l3(tag="dev_l3", unit="facts"):
    rows = [json.loads(l) for l in open(OUT / tag / f"annotated_{tag}.jsonl")]
    n_resc = rescore(rows, tag)
    out = {"tag": tag, "rescored_rows": n_resc, "health": health(rows, tag), "per_size": {}, "compare": {}}
    for n, rn in sorted(_by(rows, "n_facts").items()):
        out["per_size"][str(n)] = {}
        out["compare"][str(n)] = {}
        for s, rs in _by(rn, "strategy").items():
            ans = [r for r in rs if r["cat"] != "deleted"]
            dl = [r for r in rs if r["cat"] == "deleted"]
            out["per_size"][str(n)][s] = {
                **per_strategy_common(rs),
                "acc": rate(ans, lambda r: r["correct"]),
                "acc_by_visit": {v: rate(x, lambda r: r["correct"]) for v, x in sorted(_by(ans, "visit").items())},
                "cached_by_visit": {v: mean([cached(r) for r in x]) for v, x in sorted(_by(ans, "visit").items())},
                "stale_violation_rate": rate([r for r in rs if r["cat"] == "current"], lambda r: r["stale"]),
                "target_where": dict(Counter(r["target_where"] for r in ans)),
                "target_in_topk": rate(ans, lambda r: r["target_in_topk"]),
                "recall_in_ctx": rate(ans, lambda r: r["target_where"] in ("block", "suffix")),
                "failures": failures(rs),
                "deleted": {"n": len(dl), "correct": rate(dl, lambda r: r["correct"]),
                            "leak_answer": sum(r["leak_answer"] for r in dl), "leak_ctx": sum(r["leak_ctx"] for r in dl)},
                "suffix_tokens_mean": mean([r["suffix_tokens"] for r in rs]),
                "maintenance_per_session": mean([sum(r["maintenance"] for r in v) for v in _by(rs, "user").values()]),
                "promoted_per_session": mean([sum(r["promoted"] for r in v) for v in _by(rs, "user").values()]),
                "evicted_per_session": mean([sum(r["evicted"] for r in v) for v in _by(rs, "user").values()]),
                "resets_per_session": mean([max(r["rlog"]["resets"] for r in v) for v in _by(rs, "user").values()]),
                "ttft_maintenance_turns": mean([r["ttft_s"] for r in rs if r["maintenance"] or r["reset"]]),
                "ttft_other_turns": mean([r["ttft_s"] for r in rs if not (r["maintenance"] or r["reset"])]),
                "select_s_mean": mean([r["select_s"] for r in rs]), "select_s_max": max(r["select_s"] for r in rs),
            }
            if s not in ("stable", "hybrid"):
                for b in ("stable", "hybrid"):
                    out["compare"][str(n)][f"{s}_vs_{b}"] = compare(rn, s, b, acc_cats=("filler", "current"))
    (OUT / f"analysis_{tag}.json").write_text(json.dumps(out, indent=1))
    fig_l3(rows, tag, unit)
    return out


def fig_l3(rows, tag, unit="facts"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIG.mkdir(parents=True, exist_ok=True)
    pols = ["retrieve", "stable", "hybrid", "recency", "frequency", "cost_aware"]
    sizes = sorted({r["n_facts"] for r in rows})
    fig, ax = plt.subplots(1, len(sizes), figsize=(5 * len(sizes), 4.2), sharey=True)
    for j, n in enumerate(sizes):
        for i, p in enumerate(pols):
            rs = [r for r in rows if r["n_facts"] == n and r["strategy"] == p]
            if not rs:
                continue
            x = mean([sess_latency(v) for v in _by(rs, "user").values()])
            y = rate([r for r in rs if r["cat"] != "deleted"], lambda r: r["correct"])
            ax[j].scatter([x], [y], color=PALETTE[i], s=60, zorder=3)
            ax[j].annotate(p, (x, y), textcoords="offset points", xytext=(6, 4 if i % 2 == 0 else -12), fontsize=9)
        ax[j].set(title=f"{n} {unit}", xlabel="Mean session latency (s)")
        ax[j].grid(alpha=.3)
        ax[j].spines[["top", "right"]].set_visible(False)
    ax[0].set_ylabel("Accuracy (answerable questions)")
    fig.tight_layout()
    fig.savefig(FIG / f"l3_quality_latency_{tag}.png", dpi=150)
    plt.close(fig)


# ------------------------------------------------------------------ extraction arm
def extract(tag="dev_extract", l2tag="dev_l2"):
    rows = [json.loads(l) for l in open(OUT / tag / f"raw_{tag}.jsonl")]     # includes store-state-only rows
    rescore([r for r in rows if "answer" in r and r.get("answer") is not None], tag)
    ing = [json.loads(l) for l in open(OUT / tag / f"ingest_{tag}.jsonl")]
    l2rows = [json.loads(l) for l in open(OUT / l2tag / f"annotated_{l2tag}.jsonl")] if (OUT / l2tag).exists() else []
    cur = [r for r in rows if r["cat"] == "current"]
    dl = [r for r in rows if r["cat"] == "deleted"]
    users = {r["user"] for r in rows}
    oracle = {(r["user"], r["step"]): r for r in l2rows if r["strategy"] == "patch" and r["user"] in users}
    ann = OUT / tag / f"annotated_{tag}.jsonl"           # request rows annotated with the server log
    hrows = [json.loads(l) for l in open(ann)] if ann.exists() else [r for r in rows if "ttft_s" in r]
    out = {"tag": tag, "users": sorted(users), "health": health(hrows, tag),
           "ingest": {"n_turns": len(ing), "ingest_s_mean": mean([x["ingest_s"] for x in ing]),
                      "llm_calls_per_turn": mean([x["llm_calls"] for x in ing]),
                      "ops": dict(Counter(o["event"] for x in ing for o in x["ops"])),
                      "fallbacks": sum(o.get("decided_by") in ("fallback", "extract_failed") for x in ing for o in x["ops"])},
           "store_level": {
               "current_value_present": rate(cur, lambda r: r["store_state"]["current_in_store"]),
               "missed_update_rate": rate(cur, lambda r: not r["store_state"]["current_in_store"]),
               "stale_value_active_rate": rate(cur, lambda r: r["store_state"]["stale_in_store"]),
               "deleted_still_active": sum(r["store_state"]["deleted_in_store"] for r in dl), "n_deleted_probes": len(dl),
               "by_n_updates": {str(n): {"n": len(v), "current_present": rate(v, lambda r: r["store_state"]["current_in_store"]),
                                         "stale_active": rate(v, lambda r: r["store_state"]["stale_in_store"])}
                                for n, v in sorted(_by([r for r in cur if r.get("n_updates")], "n_updates").items())}},
           "qa": {"current_acc_extracted": rate([r for r in cur if "correct" in r], lambda r: r["correct"]),
                  "current_stale_violation": rate([r for r in cur if "correct" in r], lambda r: r["stale"]),
                  "deleted_correct": rate([r for r in dl if "correct" in r], lambda r: r["correct"]),
                  "deleted_leak_answer": sum(r.get("leak_answer", False) for r in dl),
                  "oracle_patch_same_questions": rate([oracle[(r["user"], r["step"])] for r in cur if (r["user"], r["step"]) in oracle],
                                                      lambda r: r["correct"]),
                  "paired_n": sum(1 for r in cur if (r["user"], r["step"]) in oracle)},
           "examples_missed": [{k: r[k] for k in ("user", "slot", "question", "expect", "store_state")}
                               for r in cur if not r["store_state"]["current_in_store"]][:12]}
    (OUT / f"analysis_{tag}.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    exp = sys.argv[1]
    res = {"l2": l2, "l3": l3, "extract": extract}[exp](*sys.argv[2:])
    print(json.dumps(res, indent=1)[:6000])
