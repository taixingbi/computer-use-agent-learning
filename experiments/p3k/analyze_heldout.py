"""P3-K HELD-OUT analysis (frozen with the protocol; decision rules in datasets/p3k/heldout_design.json).

  python experiments/p3k/analyze_heldout.py      -> results/p3k/heldout_analysis.json

Units: SciFact query (K3); synthetic user (K4-K6), i.e. every QA comparison is clustered by user (per-user means
first, then a bootstrap and an exact sign-flip over the 16 users). Primary score = normalised scorer (`correct`);
the dev scorer on the raw answer (`correct_raw`) is reported alongside.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
import analyze_k45 as A  # noqa: E402

RES = ROOT / "results/p3k"
DESIGN = json.loads((ROOT / "datasets/p3k/heldout_design.json").read_text())
NI, HYB_MARGIN, P95_MS, FALSE_INV_MAX = -0.05, 0.02, 100.0, 0.10


def rd(x, n=4):
    return round(x, n) if isinstance(x, float) else x


def ci_excl0(r, direction):
    return r["ci"][0] > 0 if direction > 0 else r["ci"][1] < 0


# ------------------------------------------------------------------ K3
def k3():
    import k3 as K3
    res = json.loads((RES / "heldout_k3/results.json").read_text())
    rows = {lv: [json.loads(x) for x in open(RES / f"heldout_k3/rows_{lv}.jsonl")] for lv in ("full", "10000")}
    out = {"levels": {lv: res["levels"][lv]["summary"] for lv in rows}, "n_queries": len(rows["full"]),
           "store_bytes": {lv: res["levels"][lv].get("store_bytes") for lv in rows},
           "build": {lv: {k: res["levels"][lv]["build"].get(k) for k in ("embed_s", "total_s", "build_footprint_delta_mb",
                                                                          "build_peak_footprint_mb")} for lv in rows},
           "open": {lv: {k: res["levels"][lv]["eval"].get(k) for k in ("open_s", "open_footprint_delta_mb",
                                                                        "after_eval_footprint_delta_mb", "peak_footprint_mb")}
                    for lv in rows},
           "guards": {"start": res.get("guard_start"), "end": res.get("guard_end")}}
    cmp = {f"{a}-{b}": K3.paired(rows["full"], a, b) for a, b in
           [("dense", "lexical"), ("hybrid_chunk", "dense"), ("hybrid_doc", "dense")]}
    for m in ("recall@5", "recall@10", "mrr@10"):
        cmp[f"dense-lexical {m}"] = K3.paired(rows["full"], "dense", "lexical", metric=m)
    out["comparisons"] = cmp
    p95 = out["levels"]["10000"]["dense"]["e2e_p95_ms"]
    out["H1_raw"] = cmp["dense-lexical"]
    out["E1"] = {"hybrid_chunk-dense_ci_upper": cmp["hybrid_chunk-dense"]["ci"][1],
                 "hybrid_doc-dense_ci_upper": cmp["hybrid_doc-dense"]["ci"][1],
                 "pass": cmp["hybrid_chunk-dense"]["ci"][1] < HYB_MARGIN and cmp["hybrid_doc-dense"]["ci"][1] < HYB_MARGIN}
    out["E2"] = {"dense_e2e_p95_ms_10000": p95, "pass": p95 <= P95_MS}
    return out


# ------------------------------------------------------------------ K4/K5
def k45():
    rows, raw = A.load("heldout_k45")
    arm = lambda r: r["exp"][3:]  # noqa: E731   ("k45A" -> "A")
    q = [r for r in rows if "correct" in r]
    out = {"health": A.health("heldout_k45", rows, raw), "gate": json.loads((RES / "heldout_k45/gate.json").read_text()),
           "arms": {}}
    acc_raw = lambda rs: A.mean([float(r["correct_raw"]) for r in rs])  # noqa: E731
    md = lambda rs: A.acc([r for r in rs if r["cat"] == "MD"])  # noqa: E731
    for a in DESIGN["k45"]["arms"]:
        rs = [r for r in q if arm(r) == a]
        rep = [r for r in rs if r["turn_kind"] == "repeat"]
        out["arms"][a] = {**DESIGN["k45"]["arms"][a], **A.cell(rs), "acc_raw_scorer": acc_raw(rs), "by_cat": A.by_cat(rs),
                          "repeat_acc": A.acc(rep), "repeat_cached_frac": A.cached_frac(rep),
                          "M3b_after_update": {"acc": A.acc([r for r in rs if r["qid"] == "M3b"]),
                                               "stale": A.mean([float(r["stale"]) for r in rs if r["qid"] == "M3b"])}}
    P = lambda a, b, f, geo=False, sub=None: A.paired(sub or q, arm, a, b, f, geo)  # noqa: E731
    h2 = P("A", "E", md)
    h3 = P("B", "A", A.ttft, True)
    out["H2_raw"], out["H3_raw"] = h2, h3
    n1, n2, n3 = P("B", "A", A.acc), P("D", "A", A.acc), P("C", "A", A.acc)
    out["N1"] = {**n1, "pass": n1["ci"][0] > NI}
    out["N2"] = {**n2, "pass": n2["ci"][0] > NI}
    out["N3"] = {"acc": n3, "ttft_ratio": P("C", "A", A.ttft, True), "e2e_ratio": P("C", "A", A.e2e, True)}
    sec = {}
    for b in ("B", "C", "D", "E"):
        sec[f"{b}-A acc"] = P(b, "A", A.acc)
        sec[f"{b}-A acc (raw scorer)"] = P(b, "A", acc_raw)
        sec[f"{b}/A TTFT"] = P(b, "A", A.ttft, True)
        sec[f"{b}/A e2e"] = P(b, "A", A.e2e, True)
        sec[f"{b}-A cached frac"] = P(b, "A", A.cached_frac)
        sec[f"{b}/A prompt tokens"] = P(b, "A", lambda rs: A.mean([r["prompt_tokens"] for r in rs]), True)
        for c in ("M", "D", "MD", "N"):
            sec[f"{b}-A acc {c}"] = P(b, "A", lambda rs, c=c: A.acc([r for r in rs if r["cat"] == c]))
    sec["A-E overall acc"] = P("A", "E", A.acc)
    out["secondary"] = sec
    return out


# ------------------------------------------------------------------ K6
def k6det():
    r = json.loads((RES / "heldout_k6det/results.json").read_text())
    G = ("removed_returned", "superseded_returned", "dangling", "citation_bad", "errors")
    out = {"seeds": r["seeds"], "backends": {}}
    ok_all = True
    for be in ("faiss", "lance"):
        sc = {k: v for k, v in r[f"scenarios_{be}"].items() if isinstance(v, dict)}
        probes = [v["probe"] for v in sc.values() if "probe" in v] + ([sc["probe_after_compact"]] if "probe_after_compact" in sc else [])
        cm = r[f"crash_{be}"]
        for c in cm:
            probes += [c[s]["probe"] for s in ("open_norepair", "open_repair", "after_sync")]
        st = r[f"stress_{be}"]
        probes.append(st["probe_totals"])
        gate = {g: sum(p.get(g, 0) for p in probes) for g in G}
        verify_ok = (all(v["verify"]["ok"] for v in sc.values() if "verify" in v)
                     and all(c["open_repair"]["verify"]["ok"] and c["after_sync"]["verify"]["ok"] for c in cm)
                     and st["verify_failures"] == 0 and st["final_verify"]["ok"])
        disk_ok = all(c["after_sync"]["disk"]["match"] for c in cm) and st["disk"]["match"]
        crash_planned = all(c["child_rc"] == 77 for c in cm)
        ok = all(v == 0 for v in gate.values()) and verify_ok and disk_ok and crash_planned
        ok_all &= ok
        out["backends"][be] = {"gate_counts": gate, "probe_hits": sum(p.get("hits", 0) for p in probes),
                               "verify_ok": verify_ok, "disk_consistent_after_sync": disk_ok,
                               "crash_states": len(cm), "crash_children_rc77": crash_planned,
                               "pre_repair_verify_fail": sum(not c["open_norepair"]["verify"]["ok"] for c in cm),
                               "pre_sync_window_states": sum((c["open_norepair"]["probe"]["stale_vs_disk"] +
                                                              c["open_norepair"]["probe"]["source_missing"]) > 0 for c in cm),
                               "stress_events": st["n_events"], "pass": ok,
                               "residue_before_after_compact": [sc.get("residue_before_compact"), sc.get("residue_after_compact")]}
    wc = r["working_contexts"]
    out["working_contexts"] = {rule: {"prompts": sum(1 for x in wc if x["rebuild"] == rb and x["kind"] == "prompt"),
                                      "nonlive_in_prompt": sum(x.get("nonlive_in_prompt", 0) for x in wc if x["rebuild"] == rb),
                                      "nonlive_resident_after_rule": sum(x.get("nonlive_in_block_after_rule", 0) for x in wc
                                                                         if x["rebuild"] == rb)}
                               for rule, rb in (("rebuild", True), ("naive", False))}
    out["pass"] = ok_all
    return out


def k6gen():
    rows, raw = A.load("heldout_k6gen")
    arm = lambda r: r["exp"][2:]  # noqa: E731   ("k6RI" -> "RI")
    q = [r for r in rows if "correct" in r]
    ev = [r for r in raw if str(r.get("event", "")).startswith("doc_")]
    out = {"health": A.health("heldout_k6gen", rows, raw), "arms": {}}
    for a in DESIGN["k6gen"]["arms"]:
        rs = [r for r in q if arm(r) == a]
        es = [r for r in ev if r["exp"][2:] == a]
        after = [r for r in rs if r["turn"] > min(e["turn"] for e in es if e["user"] == r["user"])] if es else []
        gt = [g for e in es for g in e.get("entries_gt", [])]
        unrel = [g for g in gt if not g["carries"] and not g["related"]]
        car = [g for g in gt if g["carries"]]
        out["arms"][a] = {
            **{k: v for k, v in A.cell(rs).items() if k in ("n", "acc", "ttft_gm", "e2e_gm", "cached_frac", "prompt_tok_mean")},
            "acc_raw_scorer": A.mean([float(r["correct_raw"]) for r in rs]),
            "ctx_nonlive_doc_items": sum(r["ctx_nonlive_doc_items"] for r in rs),
            "prompts_after_event": len(after),
            "prompts_with_changed_value": sum(bool(r["prompt_carries_changed_value"]) for r in after),
            "prompts_with_disclosed_tokens": sum(bool(r["prompt_disclosed_tokens"]) for r in after),
            "answers_with_changed_value": sum(bool(r["answer_carries_changed_value"]) for r in after),
            "stale_answers": sum(bool(r["stale"]) for r in rs),
            "invalid_citation_rate": A.mean([float(not r["cite_valid"]) for r in rs]),
            "cite_resolves_current_after_event": A.mean([float(r["cite_resolves_current"]) for r in after]),
            "cite_resolution_counts": {s: sum(r["cite_doc_resolution"].count(s) for r in after)
                                       for s in ("live", "same_content", "changed", "unresolved")},
            "verify_ok_all_events": all(e["verify"]["ok"] for e in es),
            "history": {"entries_checked": len(gt), "dropped": sum(g["dropped"] for g in gt),
                        "carrying": len(car), "carrying_kept": sum(not g["dropped"] for g in car),
                        "unrelated": len(unrel), "unrelated_dropped": sum(g["dropped"] for g in unrel),
                        "false_invalidation_rate": (sum(g["dropped"] for g in unrel) / len(unrel)) if unrel else None,
                        "reasons": {w: sum(w in g["why"] for g in gt) for w in sorted({w for g in gt for w in g["why"]})}},
            "event_ms": {e: {"p50": A.pct([x["doc_event_s"] * 1e3 for x in es if x["event"] == e], .5),
                             "max": max([x["doc_event_s"] * 1e3 for x in es if x["event"] == e], default=None),
                             "invalidation_ms_p50": A.pct([x["invalidation_s"] * 1e3 for x in es
                                                           if x["event"] == e and x.get("invalidation_s") is not None], .5),
                             "invalidation_ms_max": max([x["invalidation_s"] * 1e3 for x in es
                                                         if x["event"] == e and x.get("invalidation_s") is not None], default=None)}
                         for e in ("doc_update", "doc_remove")},
            "per_qid": {qid: {"acc": A.acc(g), "stale": A.mean([float(r["stale"]) for r in g]),
                              "abstained": A.mean([float(r["abstained"]) for r in g])}
                        for qid, g in sorted(A.by(rs, "qid").items())}}
        # user-level CI of the false-invalidation rate
        if unrel:
            per_u = {}
            for e in es:
                for g in e.get("entries_gt", []):
                    if not g["carries"] and not g["related"]:
                        per_u.setdefault(e["user"], []).append(float(g["dropped"]))
            vals = [sum(v) / len(v) for v in per_u.values()]
            out["arms"][a]["history"]["false_invalidation_user_ci"] = A.boot(vals)
    first_after = lambda rs: [r for r in rs if r["qid"] in ("MD1u", "MD3r")]  # noqa: E731
    P = lambda a, b, f, geo=False, sub=None: A.paired(sub if sub is not None else q, arm, a, b, f, geo)  # noqa: E731
    RI = out["arms"]["RI"]
    out["I1"] = {"RI_prompts_with_changed_value": RI["prompts_with_changed_value"],
                 "RI_carrying_kept": RI["history"]["carrying_kept"],
                 "R_prompts_with_changed_value": out["arms"]["R"]["prompts_with_changed_value"],
                 "pass": RI["prompts_with_changed_value"] == 0 and RI["history"]["carrying_kept"] == 0}
    fi = RI["history"]["false_invalidation_rate"]
    out["I2"] = {"RI_false_invalidation_rate": fi, "user_ci": RI["history"].get("false_invalidation_user_ci"),
                 "pass": (fi is not None and fi <= FALSE_INV_MAX)}
    out["I3"] = {"RI_cite_resolves_current_after_event": RI["cite_resolves_current_after_event"],
                 "counts": RI["cite_resolution_counts"],
                 "pass": RI["cite_resolution_counts"]["changed"] == 0 and RI["cite_resolution_counts"]["unresolved"] == 0}
    out["I4"] = {"invalidation_ms": RI["event_ms"],
                 "next_turn_ttft_ratio_RI_R": P("RI", "R", A.ttft, True, first_after(q)),
                 "next_turn_cached_frac_RI_minus_R": P("RI", "R", A.cached_frac, False, first_after(q))}
    out["G_k6gen"] = {"ctx_nonlive_doc_items": {a: out["arms"][a]["ctx_nonlive_doc_items"] for a in out["arms"]},
                      "verify_ok": {a: out["arms"][a]["verify_ok_all_events"] for a in out["arms"]},
                      "pass": all(out["arms"][a]["ctx_nonlive_doc_items"] == 0 and out["arms"][a]["verify_ok_all_events"]
                                  for a in out["arms"])}
    sec = {}
    for a, b in (("RI", "R"), ("RF", "RI")):
        sec[f"{a}-{b} acc"] = P(a, b, A.acc)
        for qid in ("MD1u", "MD3r", "MD1u2"):
            sub = [r for r in q if r["qid"] == qid]
            sec[f"{a}-{b} acc {qid}"] = P(a, b, A.acc, False, sub)
            sec[f"{a}-{b} stale {qid}"] = P(a, b, lambda rs: A.mean([float(r["stale"]) for r in rs]), False, sub)
    out["secondary"] = sec
    return out


def main():
    out = {"k3": k3(), "k45": k45(), "k6det": k6det(), "k6gen": k6gen()}
    fam = {"H1": out["k3"]["H1_raw"], "H2": out["k45"]["H2_raw"], "H3": out["k45"]["H3_raw"]}
    ps = [fam[h]["p_signflip"] if "p_signflip" in fam[h] else fam[h]["p"] for h in fam]
    hp = A.holm(ps)
    conf = {}
    for (h, r), p in zip(fam.items(), hp):
        direction = -1 if h == "H3" else 1          # H3: TTFT ratio < 1
        ci_ok = (r["ci"][1] < 1) if h == "H3" else ci_excl0(r, direction)
        conf[h] = {**{k: rd(v) if not isinstance(v, list) else [rd(x) for x in v] for k, v in r.items()},
                   "p_holm": p, "claim": DESIGN["confirmatory"][h]["claim"], "pass": bool(ci_ok and p < 0.05)}
    out["confirmatory"] = conf
    out["decisions"] = {
        "H1": conf["H1"]["pass"], "H2": conf["H2"]["pass"], "H3": conf["H3"]["pass"],
        "E1": out["k3"]["E1"]["pass"], "E2": out["k3"]["E2"]["pass"],
        "N1": out["k45"]["N1"]["pass"], "N2": out["k45"]["N2"]["pass"],
        "G": out["k6det"]["pass"] and out["k6gen"]["G_k6gen"]["pass"],
        "I1": out["k6gen"]["I1"]["pass"], "I2": out["k6gen"]["I2"]["pass"], "I3": out["k6gen"]["I3"]["pass"]}
    (RES / "heldout_analysis.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out["decisions"], indent=1))


if __name__ == "__main__":
    main()
