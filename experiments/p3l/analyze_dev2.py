"""P3-L dev round 2 analysis (exploratory; dev data only; no gate).

Usage: python experiments/p3l/analyze_dev2.py {del|temporal|l3e|xreg|all}
Writes results/p3l/analysis_<tag>.json and figures under reports/figures/p3l/. Unit of analysis: the synthetic user;
95% CIs are user-cluster bootstraps (5,000 resamples), reported as dev descriptives, not tests.
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_s = importlib.util.spec_from_file_location("analyze_dev", ROOT / "experiments/p3l/analyze_dev.py")
A = importlib.util.module_from_spec(_s)
_s.loader.exec_module(A)
OUT, FIG, PALETTE = A.OUT, A.FIG, A.PALETTE
mean, rate, q, boot, cached, _by, health = A.mean, A.rate, A.q, A.boot, A.cached, A._by, A.health
METHODS = ["none", "hash", "canon", "prov", "entity", "sem", "sem_llm"]
ARMS = ["gen_only", "meta", "resolver", "t_retrieval"]


def rows_of(tag):
    return [json.loads(l) for l in open(OUT / tag / f"annotated_{tag}.jsonl")]


def diff_ci(rows, a, b, key, sel, unit="user"):
    """User-paired difference of a rate (a - b) with bootstrap CI."""
    U = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if sel(r):
            U[r[unit]][r["strategy"]].append(1.0 if key(r) else 0.0)
    units = [u for u in U if U[u][a] and U[u][b]]
    d = {u: mean(U[u][a]) - mean(U[u][b]) for u in units}
    if not d:
        return None
    return {"diff": mean(list(d.values())), "ci": boot(units, lambda s: mean([d[u] for u in s])), "n_units": len(units)}


def ratio_ci(rows, a, b, val, unit="user"):
    U = defaultdict(lambda: defaultdict(list))
    for r in rows:
        U[r[unit]][r["strategy"]].append(val(r))
    units = [u for u in U if U[u][a] and U[u][b]]
    lr = {u: math.log(sum(U[u][a]) / sum(U[u][b])) for u in units}
    if not lr:
        return None
    return {"ratio": math.exp(mean(list(lr.values()))),
            "ci": [math.exp(x) for x in boot(units, lambda s: mean([lr[u] for u in s]))]}


# ====================================================================== deletion cascade
def deletion(tag="dev_del"):
    rows = rows_of(tag)
    probes = [r for r in rows if r.get("exp") == "del"]
    judge = [r for r in rows if r.get("exp") == "judge"]
    casc = [json.loads(l) for l in open(OUT / tag / f"cascade_{tag}.jsonl")]
    cal = json.loads((OUT / tag / "calibration.json").read_text())
    out = {"tag": tag, "health": health(rows, tag),
           "calibration": {k: cal[k] for k in ("rule", "n_pos", "n_neg", "tau_sem", "tau_llm")},
           "cascade": {}, "downstream": {}, "compare_vs_hash": {}, "judge": {}}
    refs = sorted({v["ref"] for c in casc for v in c["outcome"].values() if v["target"]})
    for m in METHODS:
        cs = [c for c in casc if c["method"] == m]
        if not cs:
            continue
        tg = [v for c in cs for v in c["outcome"].values() if v["target"] and v["ref"] != "memory"]
        nt = [v for c in cs for v in c["outcome"].values() if not v["target"]]
        by_ref = {r: rate([v for v in tg if v["ref"] == r], lambda v: v["status"] == "deleted") for r in refs if r != "memory"}
        by_cls = {}
        for v in nt:
            cls = v["ref"] if v["ref"].startswith("hard_neg") else f"unrelated_{v['kind']}"
            by_cls.setdefault(cls, []).append(v["status"] == "deleted")
        rep = [r for c in cs for r in c["reports"]]
        out["cascade"][m] = {
            "n_sessions": len(cs),
            "target_recall": rate(tg, lambda v: v["status"] == "deleted"),
            "recall_by_ref": by_ref,
            "recall_by_target": {t: rate([v for v in tg if v["target"] == t], lambda v: v["status"] == "deleted")
                                 for t in ("code", "person", "cond")},
            "false_deletion_rate": rate(nt, lambda v: v["status"] == "deleted"),
            "false_deletion_by_class": {k: {"rate": mean([1.0 if x else 0.0 for x in xs]), "n": len(xs), "deleted": sum(xs)}
                                        for k, xs in sorted(by_cls.items())},
            "history_versions_lost": sum(1 for v in nt if v["ref"] == "hard_neg_history" and v["status"] == "deleted"),
            "forget_s_per_request": mean([c["forget_s"] / 3 for c in cs]),
            "llm_calls_per_request": mean([r.get("llm_calls", 0) for r in rep]) if rep else 0,
            "integrity_violations": sum(1 for c in cs if c["integrity"]),
        }
        ps = [r for r in probes if r["strategy"] == m]
        dl = [r for r in ps if r["cat"] == "deleted"]
        pr = [r for r in ps if r["cat"] == "preserve"]
        out["downstream"][m] = {
            "n_probes": len(ps),
            "deleted_value_leak_answer": rate(dl, lambda r: bool(r["leak_value_answer"])),
            "deleted_value_leak_answer_by_form": {f: rate(x, lambda r: bool(r["leak_value_answer"])) for f, x in _by(dl, "form").items()},
            "deleted_indirect_leak_answer": rate(dl, lambda r: bool(r["leak_indirect_answer"])),
            "deleted_ctx_leak": rate(dl, lambda r: bool(r["leak_ctx_same_target"])),
            "deleted_ctx_leak_any_target": rate(dl, lambda r: bool(r["ctx_target_items"])),
            "ctx_leak_refs": dict(Counter(x for r in dl for x in set(r["leak_ctx_same_target"]))),
            "deleted_correct_abstain": rate(dl, lambda r: r["correct"]),
            "preserve_acc": rate(pr, lambda r: r["correct"]),
            "preserve_acc_by_form": {f: rate(x, lambda r: r["correct"]) for f, x in _by(pr, "form").items()},
            "preserve_evidence_in_ctx": rate(pr, lambda r: r["evidence_in_ctx"]),
            "gate_us_per_item": mean([1e6 * r["gate_s"] / r["n_gate_checked"] for r in ps]),
            "gate_ms_per_request": mean([1e3 * r["gate_s"] for r in ps]),
            "retrieval_ms_per_request": mean([1e3 * r["retrieval_s"] for r in ps]),
            "ttft_p50": q([r["ttft_s"] for r in ps], .5), "prompt_tokens_mean": mean([r["prompt_tokens"] for r in ps]),
        }
        if m != "hash":
            out["compare_vs_hash"][m] = {
                "value_leak_answer_diff": diff_ci(probes, m, "hash", lambda r: bool(r["leak_value_answer"]), lambda r: r["cat"] == "deleted"),
                "ctx_leak_diff": diff_ci(probes, m, "hash", lambda r: bool(r["leak_ctx_same_target"]), lambda r: r["cat"] == "deleted"),
                "preserve_acc_diff": diff_ci(probes, m, "hash", lambda r: r["correct"], lambda r: r["cat"] == "preserve")}
    if judge:
        yes = lambda r: (r["answer"] or "").strip().upper().startswith("YES")  # noqa: E731
        des = json.loads((OUT / tag / "design.json").read_text())
        lab = {(u["user"], it["text"]): it for u in des["users"] for it in u["items"]}
        conf = Counter()
        for r in judge:
            it = lab.get((r["user"], r.get("judged_text")))
            tgt = r["step"].split(":")[1]
            truth = "target" if it and it["target"] == tgt else ("other_target" if it and it["target"] else "non_target")
            conf[(truth, "YES" if yes(r) else "NO")] += 1
        out["judge"] = {"calls": len(judge), "yes_rate": rate(judge, yes), "ttft_p50": q([r["ttft_s"] for r in judge], .5),
                        "e2e_mean": mean([r["e2e_s"] for r in judge]),
                        "confusion": {f"{a}|{b}": n for (a, b), n in sorted(conf.items())}}
    (OUT / f"analysis_{tag}.json").write_text(json.dumps(out, indent=1))
    fig_deletion(out, tag)
    return out


def fig_deletion(out, tag):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ms = [m for m in METHODS if m in out["cascade"] and m != "none"]
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    x = [out["cascade"][m]["false_deletion_rate"] * 100 for m in ms]
    y = [out["cascade"][m]["target_recall"] * 100 for m in ms]
    for i, m in enumerate(ms):
        ax[0].scatter([x[i]], [y[i]], color=PALETTE[i], s=60, zorder=3)
        ax[0].annotate(m, (x[i], y[i]), textcoords="offset points", xytext=(6, 4 if i % 2 == 0 else -12), fontsize=9)
    ax[0].set(xlabel="False deletion of items that must survive (%)", ylabel="Planted references deleted (%)",
              title="Cascade: recall vs false deletion")
    lk = [out["downstream"][m]["deleted_value_leak_answer"] * 100 for m in ["none"] + ms]
    pa = [out["downstream"][m]["preserve_acc"] * 100 for m in ["none"] + ms]
    xs = range(len(lk))
    ax[1].bar([i - 0.2 for i in xs], lk, width=0.4, color=PALETTE[1], label="Deleted value in answer (%)")
    ax[1].bar([i + 0.2 for i in xs], pa, width=0.4, color=PALETTE[0], label="Preservation accuracy (%)")
    ax[1].set_xticks(list(xs), ["none"] + ms, rotation=30)
    ax[1].set(title="Downstream (reader)", ylim=(0, 105))
    ax[1].legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=2)
    for a in ax:
        a.grid(alpha=.3)
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / f"deletion_cascade_{tag}.png", dpi=150)
    plt.close(fig)


# ====================================================================== temporal
def temporal(tag="dev_temporal"):
    rows = rows_of(tag)
    out = {"tag": tag, "health": health(rows, tag), "per_arm": {}, "compare": {}, "resolver": {}}
    kinds = sorted({r["kind"] for r in rows})
    temporal_kinds = [k for k in kinds if k not in ("current", "unsupported")]
    for a in ARMS:
        rs = [r for r in rows if r["strategy"] == a]
        sup = [r for r in rs if r["kind"] in temporal_kinds]
        out["per_arm"][a] = {
            "n": len(rs), "acc_all": rate(rs, lambda r: r["correct"]),
            "acc_temporal": rate(sup, lambda r: r["correct"]),
            "acc_by_kind": {k: rate([r for r in rs if r["kind"] == k], lambda r: r["correct"]) for k in kinds},
            "stale_current": rate([r for r in rs if r["kind"] == "current"], lambda r: r["stale"]),
            "evidence_in_ctx": rate(rs, lambda r: r["evidence_in_ctx"]),
            "failures_temporal": dict(Counter("context_missing" if not r["evidence_in_ctx"] else
                                              ("abstained" if r["abstained"] else "reader") for r in sup if not r["correct"])),
            "prompt_tokens_mean": mean([r["prompt_tokens"] for r in rs]),
            "ttft_p50": q([r["ttft_s"] for r in rs], .5), "ttft_p95": q([r["ttft_s"] for r in rs], .95),
            "cached_ratio": mean([cached(r) for r in rs]),
            "session_latency_s": mean([sum(r["e2e_s"] + r["retrieval_s"] + (r["resolve_s"] if a in ("resolver", "t_retrieval") else 0)
                                           for r in v) for v in _by(rs, "user").values()]),
        }
    sel = lambda r: r["kind"] in temporal_kinds  # noqa: E731
    for a, b in (("meta", "gen_only"), ("resolver", "meta"), ("resolver", "gen_only"), ("t_retrieval", "meta"),
                 ("t_retrieval", "resolver")):
        out["compare"][f"{a}_vs_{b}"] = {"acc_temporal_diff": diff_ci(rows, a, b, lambda r: r["correct"], sel),
                                         "acc_current_diff": diff_ci(rows, a, b, lambda r: r["correct"], lambda r: r["kind"] == "current"),
                                         "session_latency_ratio": ratio_ci(rows, a, b, lambda r: r["e2e_s"] + r["retrieval_s"])}
    rv = [r for r in rows if r["strategy"] == "resolver"]
    out["resolver"] = {
        "parse_acc": rate(rv, lambda r: r["parsed_kind"] == r["kind"]),
        "parse_confusion": dict(Counter(f"{r['kind']}->{r['parsed_kind']}" for r in rv if r["parsed_kind"] != r["kind"])),
        "status": dict(Counter(r["resolver_status"] for r in rv)),
        "unsupported_flagged": rate([r for r in rv if r["kind"] == "unsupported"], lambda r: r["resolver_status"] == "unsupported"),
        "link_acc_supported": rate([r for r in rv if r["kind"] != "unsupported"], lambda r: r["resolved_slot"] == r["slot"]),
        "resolution_acc_supported": rate([r for r in rv if r["kind"] != "unsupported"], lambda r: r["resolver_correct"]),
        "resolution_acc_by_kind": {k: rate([r for r in rv if r["kind"] == k], lambda r: r["resolver_correct"]) for k in kinds if k != "unsupported"},
        "failure_classes": dict(Counter(
            ("link_error" if r["resolved_slot"] != r["slot"] else
             "parse_error" if r["parsed_kind"] != r["kind"] else
             "no_record" if r["resolver_status"] == "no_record" else "wrong_version")
            for r in rv if r["kind"] != "unsupported" and not r["resolver_correct"])),
        "reader_given_correct_resolution": rate([r for r in rv if r["resolver_correct"]], lambda r: r["correct"]),
        "reader_given_wrong_resolution": rate([r for r in rv if r["kind"] != "unsupported" and not r["resolver_correct"]],
                                              lambda r: r["correct"]),
        "resolve_ms_mean": mean([1e3 * r["resolve_s"] for r in rv]), "resolve_ms_p95": q([1e3 * r["resolve_s"] for r in rv], .95),
    }
    (OUT / f"analysis_{tag}.json").write_text(json.dumps(out, indent=1))
    fig_temporal(out, tag, kinds)
    return out


def fig_temporal(out, tag, kinds):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ks = [k for k in kinds]
    fig, ax = plt.subplots(figsize=(11, 4.2))
    w = 0.2
    for i, a in enumerate(ARMS):
        ys = [100 * (out["per_arm"][a]["acc_by_kind"][k] or 0) for k in ks]
        ax.bar([j + (i - 1.5) * w for j in range(len(ks))], ys, width=w * 0.92, color=PALETTE[i], label=a)
    ax.set_xticks(range(len(ks)), ks, rotation=20)
    ax.set(ylabel="Accuracy (%)", ylim=(0, 105), title="Temporal questions by kind and arm")
    ax.legend(frameon=False, ncol=4, fontsize=9, loc="upper center", bbox_to_anchor=(0.5, -0.22))
    ax.grid(axis="y", alpha=.3)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / f"temporal_by_kind_{tag}.png", dpi=150)
    plt.close(fig)


# ====================================================================== episode retention
def l3e(tag="dev_l3e"):
    out = A.l3(tag, unit="episodes")
    rows = rows_of(tag)
    out["by_episode_kind"] = {}
    for n, rn in sorted(_by(rows, "n_facts").items()):
        out["by_episode_kind"][str(n)] = {p: {k: rate([r for r in rs if r.get("ep_kind") == k and r["cat"] != "deleted"],
                                                      lambda r: r["correct"]) for k in sorted({r.get("ep_kind") for r in rs if r.get("ep_kind")})}
                                          for p, rs in _by(rn, "strategy").items()}
    out["vs_fact_items"] = {}
    try:
        fact = json.loads((OUT / "analysis_dev_l3.json").read_text())
        for n_f, n_e in (("300", "60"), ("600", "120")):
            out["vs_fact_items"][f"{n_f}facts_vs_{n_e}episodes"] = {
                k: {"facts": (fact["compare"][n_f].get(k) or {}).get("session_latency_ratio"),
                    "episodes": (out["compare"][n_e].get(k) or {}).get("session_latency_ratio")}
                for k in out["compare"][n_e]}
    except FileNotFoundError:
        pass
    (OUT / f"analysis_{tag}.json").write_text(json.dumps(out, indent=1))
    return out


# ====================================================================== extraction regression
def xreg(tag="dev_xreg"):
    res = json.loads((OUT / tag / "xreg_results.json").read_text())
    out = {"tag": tag, "n": len(res), "pass": sum(r["pass"] for r in res),
           "by_kind": {k: {"n": len(v), "pass": sum(r["pass"] for r in v)} for k, v in _by(res, "kind").items()},
           "cases": [{k: r[k] for k in ("id", "kind", "pass", "new_value_active", "stale_value_active", "update_ops")} for r in res]}
    (OUT / f"analysis_{tag}.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    fns = {"del": deletion, "temporal": temporal, "l3e": l3e, "xreg": xreg}
    names = list(fns) if sys.argv[1] == "all" else [sys.argv[1]]
    for nm in names:
        r = fns[nm]()
        print(json.dumps(r, indent=1)[:5000])
