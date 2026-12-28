"""P4-A analysis: monitoring reliability and overhead, workload resource costs, figures.

  python experiments/p4a/analyze.py dev|smoke

Reads results/p4a/<tag>/ and writes results/p4a/<tag>/analysis.json and reports/figures/p4a/*_<tag>.png.
Descriptive development analysis: no confirmatory test and no gate is evaluated on these data (docs/P4A_PROTOCOL.md).
"""
from __future__ import annotations

import json
import math
import random
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime import lms_cache_log as LCL  # noqa: E402
from adaptive_memory.runtime import observability as O  # noqa: E402
from adaptive_memory.runtime.cache_state import RecordLRUEstimator, CHUNK  # noqa: E402

P2G = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())
B = 5000


def jl(p: Path):
    return [json.loads(l) for l in open(p)] if p.exists() else []


def q(v, p):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def mean(v):
    v = [x for x in v if x is not None]
    return sum(v) / len(v) if v else None


def sd(v):
    v = [x for x in v if x is not None]
    return st.pstdev(v) if len(v) > 1 else None


def gm(v):
    v = [x for x in v if x]
    return math.exp(sum(math.log(x) for x in v) / len(v)) if v else None


def boot(vals, f=mean, seed=1):
    vals = [x for x in vals if x is not None]
    if len(vals) < 2:
        return None
    rng = random.Random(seed)
    bs = sorted(f([rng.choice(vals) for _ in vals]) for _ in range(B))
    return [bs[int(0.025 * B)], bs[int(0.975 * B) - 1]]


def boot_cluster(pairs, seed=1):
    """pairs: list of (cluster, log ratio). Cluster bootstrap of the geometric-mean ratio."""
    by = defaultdict(list)
    for c, x in pairs:
        by[c].append(x)
    cl = list(by)
    est = math.exp(mean([x for _, x in pairs]))
    if len(cl) < 2:
        return est, None
    rng = random.Random(seed)
    bs = []
    for _ in range(B):
        xs = sum((by[rng.choice(cl)] for _ in cl), [])
        bs.append(math.exp(mean(xs)))
    bs.sort()
    return est, [bs[int(0.025 * B)], bs[int(0.975 * B) - 1]]


def linfit(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx == 0:
        return None
    b = sum((a - mx) * (c - my) for a, c in zip(x, y)) / sxx
    a0 = my - b * mx
    res = [c - (a0 + b * a) for a, c in zip(x, y)]
    syy = sum((c - my) ** 2 for c in y)
    r2 = 1 - sum(r * r for r in res) / syy if syy else None
    return {"slope": b, "intercept": a0, "r2": r2, "resid_sd": st.pstdev(res), "n": n}


def spans(phases, name):
    """[(t0, t1, start_record)] for phase `name` (start/end pairs, in order)."""
    out, open_ = [], None
    for p in phases:
        if p["phase"] != name:
            continue
        if p["kind"] == "start":
            open_ = p
        elif p["kind"] == "end" and open_:
            out.append((open_["t"], p["t"], open_)); open_ = None
    return out


def in_spans(samples, sp):
    return [s for s in samples if any(a <= s["t"] <= b for a, b, *_ in sp)]


def summ(samples, keys):
    return {k: {"mean": mean([s.get(k) for s in samples]), "sd": sd([s.get(k) for s in samples]),
                "min": q([s.get(k) for s in samples], 0), "max": q([s.get(k) for s in samples], 1)} for k in keys}


KEYS = ["available_mb", "free_mb", "compressed_mb", "swap_used_mb", "pressure", "cpu_sys_pct", "llm_footprint_mb",
        "llm_resident_mb", "emb_footprint_mb", "self_footprint_mb", "app_footprint_mb", "alloc_footprint_mb",
        "gpu_device_util_pct", "gpu_alloc_mb", "gpu_in_use_mb", "bg_footprint_mb", "thermal_state", "llm_cpu_pct"]


def analyze(tag: str) -> dict:
    d = ROOT / "results" / "p4a" / tag
    phases = jl(d / "phases.jsonl")
    pre = [s for s in jl(d / "samples_pre.jsonl") if "pressure" in s]
    main = [s for s in jl(d / f"samples_{tag}.jsonl") if "pressure" in s]
    S = sorted(pre + main, key=lambda s: s["t"])
    rows = sorted(jl(d / f"annotated_{tag}.jsonl"), key=lambda r: r["wall_start"])
    raw = jl(d / f"raw_{tag}.jsonl")
    status = json.loads((d / "status.json").read_text())
    out: dict = {"tag": tag}

    # ---------------------------------------------------------------- run health
    skipped = [r for r in raw if r.get("skipped")]
    out["health"] = {
        "requests": len(rows), "errors": sum(bool(r.get("error")) for r in rows),
        "retries": sum(r.get("retries") or 0 for r in rows), "skipped": len(skipped),
        "skip_reasons": dict(sorted({s["skipped"]: sum(x["skipped"] == s["skipped"] for x in skipped) for s in skipped}.items())),
        "aligned": sum(r.get("rt_cached") is not None for r in rows),
        "prompt_token_mismatch": sum(r.get("prompt_token_match") is False for r in rows),
        "power_sources": sorted({s.get("power_source") for s in S if s.get("power_source")}),
        "battery_min": q([s.get("battery_pct") for s in S], 0), "guard_waits": sum(r.get("guard_waits") or 0 for r in rows),
        "status": status["state"], "status_events": [e for e in status["events"] if e.get("event") not in ("load",)][-12:],
        "pressure_max": q([s["pressure"] for s in S], 1), "swap_growth_max_mb": q([s.get("swap_growth_mb") for s in main], 1),
        "available_min_mb": q([s["available_mb"] for s in S], 0),
    }
    al = d / "alloc_summary.json"
    out["health"]["allocator"] = json.loads(al.read_text()) if al.exists() else None

    # ---------------------------------------------------------------- metric inventory and availability
    inv = {}
    for k, m in O.METRICS.items():
        keys = [k] if k in S[0] or any(k in s for s in S[:50]) else []
        frac = None
        if keys:
            frac = sum(s.get(k) is not None for s in main) / max(1, len(main))
        inv[k] = {**m, "present_frac_main": frac}
    out["metric_inventory"] = inv

    # ---------------------------------------------------------------- sampling reliability
    def regularity(ss):
        ts = [s["t"] for s in ss]
        dt = [b - a for a, b in zip(ts, ts[1:])]
        dt_active = [x for x in dt if x < 2.0]                     # pauses (OV off arm) excluded
        return {"n": len(ss), "interval_p50_s": q(dt_active, 0.5), "interval_p99_s": q(dt_active, 0.99),
                "max_gap_s": max(dt) if dt else None, "gaps_over_1s": sum(x > 1.0 for x in dt),
                "sample_cost_ms_p50": q([s.get("sample_cost_ms") for s in ss], 0.5),
                "sample_cost_ms_p99": q([s.get("sample_cost_ms") for s in ss], 0.99),
                "scan_age_s_p95": q([s.get("slow_age_s") for s in ss], 0.95),
                "gpu_present_frac": sum(s.get("gpu_alloc_mb") is not None for s in ss) / max(1, len(ss)),
                "gpu_src": sorted({s.get("gpu_src") for s in ss if s.get("gpu_src")})}
    errors = sum(1 for s in jl(d / f"samples_{tag}.jsonl") if "sampler_error" in s) + \
        sum(1 for s in jl(d / "samples_pre.jsonl") if "sampler_error" in s)
    out["sampling"] = {"pre": regularity(pre), "main": regularity(main), "sampler_errors": errors}
    so = d / "sampler_overhead.json"
    out["sampling"]["self_accounting"] = json.loads(so.read_text()) if so.exists() else None

    # ---------------------------------------------------------------- monitoring overhead A/B
    ov = json.loads((d / "overhead.json").read_text()) if (d / "overhead.json").exists() else None
    orows = [r for r in rows if r.get("wl") == "OV" and not r.get("error")]
    pairs = defaultdict(dict)
    for r in orows:
        pairs[r["pair"]][r["arm"]] = r
    de2e = [p["on"]["e2e_s"] - p["off"]["e2e_s"] for p in pairs.values() if "on" in p and "off" in p]
    dttft = [p["on"]["ttft_s"] - p["off"]["ttft_s"] for p in pairs.values() if "on" in p and "off" in p]
    ratio = [math.log(p["on"]["e2e_s"] / p["off"]["e2e_s"]) for p in pairs.values() if "on" in p and "off" in p]
    o = {"n_pairs": len(de2e), "e2e_diff_s_mean": mean(de2e), "e2e_diff_ci": boot(de2e),
         "ttft_stream_diff_s_mean": mean(dttft), "ttft_stream_diff_ci": boot(dttft),
         "e2e_ratio_gm": math.exp(mean(ratio)) if ratio else None,
         "e2e_ratio_ci": [math.exp(x) for x in boot(ratio)] if len(ratio) > 1 else None}
    if ov:
        rq = defaultdict(list)
        for x in ov["requests"]:
            rq[x["arm"]].append(x["proc_cpu_s"] / x["wall_s"] * 100)
        o["proc_cpu_pct_of_core_during_request"] = {k: mean(v) for k, v in rq.items()}
        o["idle_proc_cpu_pct_of_core"] = {k: v["proc_cpu_s"] / v["wall_s"] * 100 for k, v in ov["idle"].items()}
        o["idle_sampler_cost_pct_of_core"] = o["idle_proc_cpu_pct_of_core"]["on"] - o["idle_proc_cpu_pct_of_core"]["off"]
        o["idle_sampler_cost_pct_of_machine"] = o["idle_sampler_cost_pct_of_core"] / 10   # M5: 10 cores
    out["overhead"] = o

    # ---------------------------------------------------------------- W0 idle baselines
    w0 = {}
    for name in ("W0a", "W0b"):
        sp = spans(phases, name)
        w0[name] = {"duration_s": sum(b - a for a, b, _ in sp), **summ(in_spans(S, sp), KEYS)}
    out["W0"] = w0

    # ---------------------------------------------------------------- load / unload cycles
    lc = json.loads((d / "load_cycles.json").read_text())
    def cyc(cs, comp):
        return {"n": len(cs), "load_s": [c["load"]["wall_s"] for c in cs], "unload_s": [c["unload"]["wall_s"] for c in cs],
                "load_s_mean": mean([c["load"]["wall_s"] for c in cs]),
                "footprint_loaded_mb": [c["loaded"][f"{comp}_footprint_mb"] for c in cs],
                "available_drop_mb": [c["avail_before"] - c["avail_loaded"] for c in cs],
                "available_recovered_mb": [c["avail_after"] - c["avail_loaded"] for c in cs],
                "residual_after_unload_mb": [c["avail_before"] - c["avail_after"] for c in cs],
                "worker_gone_after_unload": [c["after"][f"{comp}_n"] == 0 for c in cs],
                **({"gpu_alloc_delta_mb": [(c["gpu_alloc_loaded"] or 0) - (c["gpu_alloc_after"] or 0) for c in cs],
                    "gpu_in_use_delta_mb": [(c["gpu_in_use_loaded"] or 0) - (c["gpu_in_use_after"] or 0) for c in cs]}
                   if comp == "llm" else {})}
    out["load_cycles"] = {"llm": cyc(lc["llm_cycles"], "llm"), "emb": cyc(lc["emb_cycles"], "emb")}
    # disk reads while the LLM loads (weights paged in from the SSD)
    lsp = spans(phases, "LC")
    if lsp:
        ss = in_spans(pre, lsp)
        if ss:
            out["load_cycles"]["system_disk_read_mb_during_LC"] = (ss[-1].get("disk_read_mb") or 0) - (ss[0].get("disk_read_mb") or 0)

    # ---------------------------------------------------------------- embedding, knowledge store, release
    for name in ("embedding", "knowledge_store", "release", "components"):
        p = d / f"{name}.json"
        if p.exists():
            v = json.loads(p.read_text())
            if name == "embedding":
                v = {"single_ms_p50": q(v["single"], 0.5) * 1e3, "single_ms_p95": q(v["single"], 0.95) * 1e3,
                     "batch64_ms_p50": q(v["batch64"], 0.5) * 1e3, "n_single": len(v["single"]),
                     "n_batch": len(v["batch64"]), "emb_footprint_mb": v["emb_footprint_mb"]}
            out[name] = v

    # ---------------------------------------------------------------- per-request derived values
    def transient(r):
        w = r.get("res3") or {}
        b, du, af = w.get("before", {}), w.get("during", {}), w.get("after", {})
        if not b.get("n") or not du.get("n"):
            return {}
        x = {"avail_drop_mb": (b["available_mb_mean"] - du["available_mb_min"]) if du.get("available_mb_min") is not None else None,
             "llm_fp_rise_mb": ((du.get("llm_footprint_mb_max") or 0) - (b.get("llm_footprint_mb_max") or 0)),
             "gpu_util_during": du.get("gpu_util_mean"), "gpu_util_before": b.get("gpu_util_mean"),
             "avail_recovery_mb": ((af.get("available_mb_mean") or 0) - du["available_mb_min"]) if af.get("n") else None}
        return x
    for r in rows:
        r["_tr"] = transient(r)
    import bisect
    ts_main = [x["t"] for x in main]
    for r in rows:
        i0, i1 = bisect.bisect_left(ts_main, r["wall_start"]), bisect.bisect_right(ts_main, r["wall_end"])
        ss = main[i0:i1]
        r["_alloc"] = max((x.get("alloc_footprint_mb") or 0 for x in ss), default=None) if ss else None
        r["_pageins"] = (ss[-1]["pageins"] - ss[0]["pageins"]) if len(ss) > 1 else None
        r["_llm_disk_mb"] = ((ss[-1].get("llm_disk_read_mb") or 0) - (ss[0].get("llm_disk_read_mb") or 0)) if len(ss) > 1 else None
        r["_thermal"] = max((x.get("thermal_state") or 0 for x in ss), default=None) if ss else None

    # ---------------------------------------------------------------- W1
    w1 = defaultdict(dict)
    w1rows = [r for r in rows if r.get("wl") == "W1" and not r.get("error")]
    for L in sorted({r["length"] for r in w1rows}):
        g = {k: [r for r in w1rows if r["length"] == L and r["kind"] == k] for k in ("cold", "cached", "probe_cold")}
        e = {}
        for k, rr in g.items():
            e[k] = {"n": len(rr), "ttft_s_p50": q([r["ttft_s"] for r in rr], 0.5), "e2e_s_p50": q([r["e2e_s"] for r in rr], 0.5),
                    "tpot_ms_p50": (q([r.get("tpot_s") for r in rr], 0.5) or 0) * 1e3 if k != "probe_cold" else None,
                    "rt_cached_mean": mean([r.get("rt_cached") for r in rr]), "prompt_tokens": q([r["prompt_tokens"] for r in rr], 0.5),
                    "avail_drop_mb_p50": q([r["_tr"].get("avail_drop_mb") for r in rr], 0.5),
                    "llm_fp_rise_mb_p50": q([r["_tr"].get("llm_fp_rise_mb") for r in rr], 0.5),
                    "gpu_util_during_mean": mean([r["_tr"].get("gpu_util_during") for r in rr]),
                    "avail_recovery_mb_p50": q([r["_tr"].get("avail_recovery_mb") for r in rr], 0.5)}
        hb = [c["ttft_s"] - p["ttft_s"] for c, p in zip(g["cold"], g["probe_cold"])]
        e["holdback_s"] = {"mean": mean(hb), "values": hb,
                           "note": "streamed cold TTFT minus the max_tokens=1 cold probe of the same length (different prompt)"}
        w1[L] = e
    fit_rows = [(r["prompt_tokens"] / 1000, r["_tr"]["avail_drop_mb"]) for r in w1rows
                if r["kind"] in ("cold", "probe_cold") and r["_tr"].get("avail_drop_mb") is not None]
    fit_c = [(r["prompt_tokens"] / 1000, r["_tr"]["avail_drop_mb"]) for r in w1rows
             if r["kind"] == "cached" and r["_tr"].get("avail_drop_mb") is not None]
    out["W1"] = {"by_length": w1, "avail_drop_vs_ktokens_cold": linfit(*zip(*fit_rows)) if len(fit_rows) > 2 else None,
                 "avail_drop_vs_ktokens_cached": linfit(*zip(*fit_c)) if len(fit_c) > 2 else None,
                 "ttft_probe_vs_ktokens": linfit(*zip(*[(r["prompt_tokens"] / 1000, r["ttft_s"]) for r in w1rows
                                                         if r["kind"] == "probe_cold"])) if sum(r["kind"] == "probe_cold" for r in w1rows) > 2 else None}

    # ---------------------------------------------------------------- KV cache signal: P2-G estimator replay over every request
    est = RecordLRUEstimator(budget_mib=P2G["estimator"]["budget_mib"])
    exact, tot, short = 0, 0, []
    for r in rows:
        if not r.get("ck"):
            continue
        p = est.predict_keys(r["ck"]); est.observe_keys(r["ck"])
        r["_pred_p2g"] = p
        if r.get("rt_cached") is not None and r.get("prompt_token_match"):
            tot += 1; exact += p == r["rt_cached"]
            if r["rt_cached"] < p:
                short.append({"wl": r.get("wl"), "pred": p, "rt": r["rt_cached"]})
    chunk_lcp = []
    for r in rows:
        if r.get("pred_reusable_prefix") is not None and r.get("rt_cached") is not None:
            lcp = min(r["pred_reusable_prefix"], (r.get("prompt_tokens") or 1) - 1)
            chunk_lcp.append((lcp // CHUNK) * CHUNK == r["rt_cached"])
    out["kv_cache_signal"] = {"p2g_record_lru_exact": exact / tot if tot else None, "n": tot,
                              "rt_below_prediction": len(short), "examples_below": short[:10],
                              "within_session_chunk_floor_lcp_exact": (sum(chunk_lcp) / len(chunk_lcp)) if chunk_lcp else None,
                              "n_within_session": len(chunk_lcp),
                              "note": "the server restores whole 256-token chunks; a shared prefix under 256 tokens restores 0"}
    al_ = json.loads((d / f"alignment_{tag}.json").read_text())
    files = [LCL.LOG_DIR / f[:7] / f for f in al_.get("files", [])]
    off = (al_.get("offset_h") or 0) * 3600
    if files and rows:
        t0, t1 = rows[0]["wall_start"] + off - 5, rows[-1]["wall_end"] + off + 5
        cu = [u for u in O.read_cache_usage(files) if t0 <= u["log_ts"] <= t1]
        out["kv_cache_signal"]["disk_store"] = {
            "n_lines": len(cu), "used_mib_max": max((u["used_mib"] for u in cu), default=None),
            "cap_mib": cu[-1]["cap_mib"] if cu else None, "records_max": max((u["records"] for u in cu), default=None),
            "lifetime_evicted_mib_end": cu[-1]["lifetime_evicted_mib"] if cu else None}

    # ---------------------------------------------------------------- W2-W6 workloads
    def wl_summary(rr):
        ok = [r for r in rr if not r.get("error")]
        cats = defaultdict(list)
        for r in ok:
            cats[r["cat"]].append(bool(r.get("correct")))
        pt = [r.get("prompt_tokens") for r in ok]
        return {"n": len(ok), "acc": mean([bool(r.get("correct")) for r in ok]),
                "acc_by_cat": {c: {"n": len(v), "acc": mean(v)} for c, v in sorted(cats.items())},
                "prompt_tokens_mean": mean(pt), "sections_mean": {k: mean([r["sections"].get(k) for r in ok]) for k in
                                                                   ("instructions", "memory", "raw", "docs", "stm", "question")},
                "stm_tokens_mean": mean([r.get("stm_tokens") for r in ok]), "stm_turns_mean": mean([r.get("stm_turns") for r in ok]),
                "retrieval_ms_p50": (q([r.get("retrieval_s") for r in ok], 0.5) or 0) * 1e3,
                "retrieval_ms_p95": (q([r.get("retrieval_s") for r in ok], 0.95) or 0) * 1e3,
                "query_embed_ms_p50": (q([r.get("query_embed_s") for r in ok], 0.5) or 0) * 1e3,
                "embed_calls_mean": mean([r.get("embed_calls") for r in ok]),
                "embed_ms_per_request_p50": (q([r.get("embed_s") for r in ok], 0.5) or 0) * 1e3,
                "ltm_read_ms_p50": (q([r.get("ltm_read_s") for r in ok], 0.5) or 0) * 1e3,
                "ltm_rank_ms_p50": (q([r.get("ltm_rank_s") for r in ok], 0.5) or 0) * 1e3,
                "doc_search_ms_p50": (q([r.get("doc_search_s") for r in ok], 0.5) or 0) * 1e3,
                "ttft_stream_s_p50": q([r.get("ttft_s") for r in ok], 0.5), "ttft_stream_s_p95": q([r.get("ttft_s") for r in ok], 0.95),
                "e2e_s_p50": q([r.get("e2e_s") for r in ok], 0.5), "e2e_s_p95": q([r.get("e2e_s") for r in ok], 0.95),
                "e2e_s_gm": gm([r.get("e2e_s") for r in ok]), "tpot_ms_p50": (q([r.get("tpot_s") for r in ok], 0.5) or 0) * 1e3,
                "cached_frac_mean": mean([(r["rt_cached"] / r["prompt_tokens"]) for r in ok if r.get("rt_cached") is not None and r.get("prompt_tokens")]),
                "avail_drop_mb_p50": q([r["_tr"].get("avail_drop_mb") for r in ok], 0.5),
                "avail_drop_mb_p95": q([r["_tr"].get("avail_drop_mb") for r in ok], 0.95),
                "llm_fp_rise_mb_p50": q([r["_tr"].get("llm_fp_rise_mb") for r in ok], 0.5),
                "gpu_util_during_mean": mean([r["_tr"].get("gpu_util_during") for r in ok]),
                "pressure_max": q([(r.get("res3") or {}).get("during", {}).get("pressure_max") for r in ok], 1),
                "self_footprint_mb_mean": mean([(r.get("res3") or {}).get("during", {}).get("self_footprint_mb_max") for r in ok]),
                "emb_footprint_mb_mean": mean([(r.get("res3") or {}).get("during", {}).get("emb_footprint_mb_max") for r in ok])}
    wls = {}
    for w in ("W2", "W3", "W4", "W5", "W6"):
        rr = [r for r in rows if r.get("wl") == w]
        if rr:
            wls[w] = wl_summary(rr)
            sp = spans(phases, w)
            wls[w]["phase_samples"] = summ(in_spans(S, sp), ["available_mb", "llm_footprint_mb", "self_footprint_mb",
                                                             "emb_footprint_mb", "gpu_device_util_pct", "cpu_sys_pct",
                                                             "alloc_footprint_mb", "compressed_mb", "pressure"])
    for w, lv in (("W5", None),):
        pass
    # W5 by level, paired with W4 on (user, qid)
    w4 = {(r["user"], r["qid"]): r for r in rows if r.get("wl") == "W4" and not r.get("error")}
    w5 = defaultdict(list)
    for r in rows:
        if r.get("wl") == "W5" and not r.get("error"):
            w5[r["session"].split("-")[-2]].append(r)          # session id: W5-<uid>-<level>-<hex>
    by_level = {}
    for lv, rr in sorted(w5.items(), key=lambda x: int(x[0])):
        pr = [(r["user"], math.log(r["e2e_s"] / w4[(r["user"], r["qid"])]["e2e_s"])) for r in rr if (r["user"], r["qid"]) in w4]
        pt = [(r["user"], math.log(r["ttft_s"] / w4[(r["user"], r["qid"])]["ttft_s"])) for r in rr if (r["user"], r["qid"]) in w4]
        e, ci = boot_cluster(pr) if pr else (None, None)
        et, cit = boot_cluster(pt) if pt else (None, None)
        by_level[lv] = {**wl_summary(rr), "e2e_ratio_vs_W4_gm": e, "e2e_ratio_ci": ci, "ttft_ratio_vs_W4_gm": et,
                        "ttft_ratio_ci": cit, "n_paired": len(pr),
                        "alloc_footprint_mb_mean": mean([r.get("_alloc") for r in rr]),
                        "same_answer_as_W4": mean([(r.get("answer") or "") == (w4[(r["user"], r["qid"])].get("answer") or "")
                                                   for r in rr if (r["user"], r["qid"]) in w4])}
    out["workloads"] = wls
    out["W5_by_level"] = by_level

    # W6: per-phase latency, and the step response of available memory
    w6p = [p for p in phases if p["phase"] == "W6"]
    w6rows = [r for r in rows if r.get("wl") == "W6" and not r.get("error")]
    w6 = {"events": [{k: p.get(k) for k in ("kind", "user", "q", "target", "time")} for p in w6p]}
    pr = [(r["user"], math.log(r["e2e_s"] / w4[(r["user"], r["qid"])]["e2e_s"])) for r in w6rows if (r["user"], r["qid"]) in w4]
    w6["e2e_ratio_vs_W4_gm"], w6["e2e_ratio_ci"] = boot_cluster(pr) if pr else (None, None)
    w6["by_alloc_target"] = {}
    for tgt in sorted({r.get("alloc_target_mb") or 0 for r in w6rows}):
        rr = [r for r in w6rows if (r.get("alloc_target_mb") or 0) == tgt]
        pr = [(r["user"], math.log(r["e2e_s"] / w4[(r["user"], r["qid"])]["e2e_s"])) for r in rr if (r["user"], r["qid"]) in w4]
        w6["by_alloc_target"][str(int(tgt))] = {"n": len(rr), "e2e_ratio_vs_W4_gm": math.exp(mean([x for _, x in pr])) if pr else None,
                                                 "avail_min_mb": q([(r.get("res3") or {}).get("during", {}).get("available_mb_min") for r in rr], 0)}
    steps = []
    for p in w6p:
        if p["kind"] == "step" and p.get("target"):
            t0 = p["t"]
            base = mean([s["available_mb"] for s in S if t0 - 3 <= s["t"] < t0])
            fp0 = mean([s.get("alloc_footprint_mb") or 0 for s in S if t0 - 3 <= s["t"] < t0])
            t_alloc = next((s["t"] - t0 for s in S if s["t"] >= t0 and (s.get("alloc_footprint_mb") or 0) - fp0 >= 0.8 * p["target"]), None)
            t_avail = next((s["t"] - t0 for s in S if s["t"] >= t0 and base is not None and base - s["available_mb"] >= 0.8 * p["target"]), None)
            steps.append({"user": p.get("user"), "target": p["target"], "alloc_reached_80pct_s": t_alloc,
                          "available_dropped_80pct_s": t_avail, "base_available_mb": base})
    w6["step_response"] = steps
    w6["by_user_alloc"] = {}
    for u in sorted({r["user"] for r in w6rows}):
        for on in (False, True):
            rr = [r for r in w6rows if r["user"] == u and ((r.get("_alloc") or 0) > 300) == on]
            w6["by_user_alloc"][f"{u}:{'alloc' if on else 'no_alloc'}"] = {
                "n": len(rr), "ttft_stream_s_p50": q([r["ttft_s"] for r in rr], 0.5), "e2e_s_p50": q([r["e2e_s"] for r in rr], 0.5),
                "pageins_p50": q([r.get("_pageins") for r in rr], 0.5), "llm_disk_read_mb_p50": q([r.get("_llm_disk_mb") for r in rr], 0.5)}
    out["W6"] = w6
    # session-order drift: per (workload, user) session in run order
    sess = defaultdict(list)
    for r in rows:
        if r.get("wl") in ("W2", "W3", "W4", "W5", "W6") and not r.get("error"):
            sess[r["session"]].append(r)
    out["session_order"] = [{"start": min(r["wall_start"] for r in v), "wl": v[0]["wl"], "user": v[0]["user"],
                             "ttft_stream_s_p50": q([r["ttft_s"] for r in v], 0.5), "tpot_ms_p50": (q([r.get("tpot_s") for r in v], 0.5) or 0) * 1e3,
                             "alloc_mb_p50": q([r.get("_alloc") for r in v], 0.5), "pageins_p50": q([r.get("_pageins") for r in v], 0.5),
                             "llm_disk_read_mb_p50": q([r.get("_llm_disk_mb") for r in v], 0.5),
                             "thermal_fair_frac": mean([(r.get("_thermal") or 0) >= 1 for r in v])}
                            for v in sorted(sess.values(), key=lambda v: min(r["wall_start"] for r in v))]

    # ---------------------------------------------------------------- signal reliability: available memory tracks the allocator
    al_s = [s for s in main if s.get("alloc_footprint_mb") is not None]
    track = {}
    for name, sel in (("between_requests", lambda s: not s.get("inflight")), ("during_requests", lambda s: s.get("inflight"))):
        ss = [s for s in al_s if sel(s)]
        if len(ss) > 5:
            track[name] = linfit([s["alloc_footprint_mb"] for s in ss], [s["available_mb"] for s in ss])
    out["signal_tracking"] = {"available_vs_alloc_footprint": track}
    # idle noise vs inference noise of available memory (detectability of a 512 MiB change)
    w0b = in_spans(S, spans(phases, "W0b"))
    w4s = in_spans(S, spans(phases, "W4"))
    out["signal_tracking"]["available_sd_idle_mb"] = sd([s["available_mb"] for s in w0b])
    out["signal_tracking"]["available_sd_W4_mb"] = sd([s["available_mb"] for s in w4s])
    # within-request swing: per W4 request, max - min available during the request
    sw = [(r["res3"]["during"].get("available_mb_mean"), r["_tr"].get("avail_drop_mb")) for r in rows if r.get("wl") == "W4" and r.get("res3")]
    out["signal_tracking"]["W4_request_avail_drop_mb_p50_p95"] = [q([x[1] for x in sw], 0.5), q([x[1] for x in sw], 0.95)]
    # GPU utilisation: idle vs inference
    g_idle = [s.get("gpu_device_util_pct") for s in w0b if s.get("gpu_device_util_pct") is not None]
    w1s = in_spans(S, spans(phases, "W1"))
    g_inf = [s.get("gpu_device_util_pct") for s in w1s if s.get("inflight") and s.get("gpu_device_util_pct") is not None]
    g_idle_w1 = [s.get("gpu_device_util_pct") for s in w1s if not s.get("inflight") and s.get("gpu_device_util_pct") is not None]
    p95i = q(g_idle, 0.95)
    out["signal_tracking"]["gpu_util"] = {"idle_W0b_mean": mean(g_idle), "idle_W0b_p95": p95i, "idle_W0b_sd": sd(g_idle),
                                          "W1_between_requests_mean": mean(g_idle_w1), "W1_inflight_mean": mean(g_inf),
                                          "W1_inflight_frac_above_idle_p95": (sum(x > p95i for x in g_inf) / len(g_inf)) if g_inf and p95i is not None else None,
                                          "n_idle": len(g_idle), "n_inflight": len(g_inf)}
    # thermal / pressure / background variability
    out["signal_tracking"]["thermal_states"] = dict(sorted({str(k): sum(s.get("thermal_state") == k for s in S) for k in {s.get("thermal_state") for s in S}}.items()))
    out["signal_tracking"]["pressure_levels"] = dict(sorted({str(k): sum(s.get("pressure") == k for s in S) for k in {s.get("pressure") for s in S}}.items()))
    bg = [s.get("bg_footprint_mb") for s in S if s.get("bg_footprint_mb") is not None]
    out["signal_tracking"]["background"] = {"bg_footprint_mb_mean": mean(bg), "bg_footprint_mb_sd": sd(bg),
                                            "bg_footprint_mb_range": [q(bg, 0), q(bg, 1)],
                                            "top_last": next((s.get("bg_top") for s in reversed(S) if s.get("bg_top")), None)}
    # component accounting: tracked process footprints vs the system's own view (never summed with GPU memory)
    acc = []
    for s in w0b:
        comp = sum(s.get(k) or 0 for k in ("llm_footprint_mb", "emb_footprint_mb", "app_footprint_mb", "self_footprint_mb", "bg_footprint_mb"))
        used = O.R.TOTAL_MB - s["available_mb"]
        acc.append((comp, used, s.get("gpu_alloc_mb")))
    out["signal_tracking"]["accounting_W0b"] = {
        "readable_footprints_sum_mb": mean([a[0] for a in acc]), "total_minus_available_mb": mean([a[1] for a in acc]),
        "gpu_alloc_mb": mean([a[2] for a in acc]),
        "note": "footprints include compressed and Metal memory; total-minus-available counts wired, active and compressor pages; "
                "root-owned processes are unreadable. The figures are different views of the same memory and are not added."}

    # ---------------------------------------------------------------- release after completion
    rel = {}
    for name in ("W1", "W2-W4", "W5", "W6"):
        rs = [p for p in phases if p["phase"] == name and p["kind"] in ("release", "release_end")]
        if len(rs) >= 2:
            ss = [s for s in S if rs[0]["t"] + 2 <= s["t"] <= rs[1]["t"]]
            rel[name] = {k: mean([s.get(k) for s in ss]) for k in ("available_mb", "llm_footprint_mb", "self_footprint_mb",
                                                                    "emb_footprint_mb", "alloc_footprint_mb", "compressed_mb")}
    out["llm_footprint_by_phase"] = {nm: mean([x.get("llm_footprint_mb") for x in in_spans(S, spans(phases, nm))])
                                     for nm in ("W0b", "W1", "W2", "W3", "W4", "W5", "W6")}
    rel["W0b"] = {k: w0["W0b"][k]["mean"] for k in ("available_mb", "llm_footprint_mb", "self_footprint_mb", "emb_footprint_mb", "compressed_mb")}
    out["release_windows"] = rel
    return out, S, rows, phases


# ------------------------------------------------------------------ figures
def figures(tag, S, rows, phases):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig_dir = ROOT / "reports" / "figures" / "p4a"
    fig_dir.mkdir(parents=True, exist_ok=True)
    ink, grid = "#333333", "#dddddd"
    c1, c2, c3, c4 = "#2a6fdb", "#e07a1f", "#2e9e6b", "#8a5cc2"
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": ink, "axes.labelcolor": ink, "xtick.color": ink,
                         "ytick.color": ink, "axes.spines.top": False, "axes.spines.right": False})
    t0 = S[0]["t"]
    tm = lambda t: (t - t0) / 60

    def line(ax, ss, k, **kw):
        """Plot with breaks at sampling gaps > 1.5 s (no interpolation across pauses or missing pids)."""
        xs, ys, prev = [], [], None
        for s_ in ss:
            if s_.get(k) is None:
                prev = None
                continue
            if prev is not None and s_["t"] - prev > 1.5:
                xs.append(float("nan")); ys.append(float("nan"))
            xs.append(tm(s_["t"])); ys.append(s_[k]); prev = s_["t"]
        if xs:
            ax.plot(xs, ys, **kw)

    # 1. whole-run timeline, small multiples (one unit per panel)
    panels = [("Available memory (MB)", [("available_mb", "available", c1)]),
              ("Process footprint (MB)", [("llm_footprint_mb", "LLM worker", c1), ("emb_footprint_mb", "embedding worker", c2),
                                          ("self_footprint_mb", "pipeline process", c3), ("alloc_footprint_mb", "background allocator", c4)]),
              ("GPU device utilisation (%)", [("gpu_device_util_pct", "system-wide", c1)]),
              ("CPU, all cores (%)", [("cpu_sys_pct", "system", c1)])]
    fig, axs = plt.subplots(len(panels), 1, figsize=(11, 8.2), sharex=True)
    names = [p for p in dict.fromkeys(p["phase"] for p in phases) if p not in ("RUN",)]
    for ax, (title, series) in zip(axs, panels):
        for k, lab, col in series:
            line(ax, S, k, color=col, lw=1.0, label=lab)
        ax.set_ylabel(title, fontsize=8)
        ax.grid(axis="y", color=grid, lw=0.6)
        if len(series) > 1:
            ax.legend(fontsize=7, frameon=True, framealpha=0.9, edgecolor="none", loc="center right", ncol=2)
    total = S[-1]["t"] - t0
    allsp = sorted((a, b, nm) for nm in names for a, b, _ in spans(phases, nm))
    for i, (a, b, nm) in enumerate(allsp):
        for ax in axs:
            ax.axvspan(tm(a), tm(b), color="#f1f1f1", zorder=0)
        if b - a >= 0.008 * total:              # labels staggered on two rows; sub-0.8% phases (EMB, KS) unlabelled
            axs[0].text((tm(a) + tm(b)) / 2, 1.02 + 0.09 * (i % 2), nm, transform=axs[0].get_xaxis_transform(),
                        ha="center", fontsize=6.5, color=ink)
    axs[-1].set_xlabel("Minutes since run start")
    fig.suptitle(f"P4-A resource timeline ({tag}); shaded = workload phases", fontsize=10, y=1.0)
    fig.tight_layout()
    fig.savefig(fig_dir / f"timeline_{tag}.png", dpi=150)
    plt.close(fig)

    # 2. W1 latency and transient memory by prompt length (two separate panels; no shared axis)
    w1 = [r for r in rows if r.get("wl") == "W1" and not r.get("error")]
    if w1:
        fig, axs = plt.subplots(1, 2, figsize=(10, 3.6))
        for kind, lab, col in (("probe_cold", "cold, max_tokens=1 probe", c1), ("cold", "cold, streamed (holdback)", c2),
                               ("cached", "fully cached repeat, streamed", c3)):
            rr = [r for r in w1 if r["kind"] == kind]
            axs[0].scatter([r["prompt_tokens"] for r in rr], [r["ttft_s"] for r in rr], s=18, color=col, label=lab,
                           edgecolor="white", linewidth=0.8)
        axs[0].set_xlabel("Prompt tokens"); axs[0].set_ylabel("TTFT (s)"); axs[0].grid(color=grid, lw=0.6)
        axs[0].legend(fontsize=7, frameon=False)
        for kind, lab, col in (("cold", "cold", c2), ("probe_cold", "cold probe", c1), ("cached", "cached", c3)):
            rr = [r for r in w1 if r["kind"] == kind and r["_tr"].get("avail_drop_mb") is not None]
            axs[1].scatter([r["prompt_tokens"] for r in rr], [r["_tr"]["avail_drop_mb"] for r in rr], s=18, color=col,
                           label=lab, edgecolor="white", linewidth=0.8)
        axs[1].set_xlabel("Prompt tokens"); axs[1].set_ylabel("Available-memory drop during request (MB)")
        axs[1].grid(color=grid, lw=0.6); axs[1].legend(fontsize=7, frameon=False)
        fig.suptitle("W1 (LLM only): TTFT and transient memory by prompt length", fontsize=10)
        fig.tight_layout(); fig.savefig(fig_dir / f"w1_{tag}.png", dpi=150); plt.close(fig)

    # 3. W5/W6 allocator tracking: allocator footprint and available memory (same unit), request E2E below
    sp = spans(phases, "W5") + spans(phases, "W6")
    if sp:
        a0, a1 = min(a for a, _, _ in sp) - 10, max(b for _, b, _ in sp) + 10
        ss = [s for s in S if a0 <= s["t"] <= a1]
        fig, axs = plt.subplots(2, 1, figsize=(11, 5.2), sharex=True)
        line(axs[0], ss, "available_mb", color=c1, lw=1.0, label="available memory")
        line(axs[0], ss, "alloc_footprint_mb", color=c4, lw=1.0, label="allocator footprint")
        axs[0].set_ylabel("MB"); axs[0].grid(axis="y", color=grid, lw=0.6); axs[0].legend(fontsize=7, frameon=False, ncol=2)
        rr = [r for r in rows if r.get("wl") in ("W5", "W6") and not r.get("error")]
        for w, col in (("W5", c2), ("W6", c3)):
            x = [r for r in rr if r["wl"] == w]
            axs[1].scatter([tm(r["wall_start"]) for r in x], [r["e2e_s"] for r in x], s=12, color=col, label=w,
                           edgecolor="white", linewidth=0.6)
        axs[1].set_ylabel("Request E2E (s)"); axs[1].set_xlabel("Minutes since run start")
        axs[1].grid(axis="y", color=grid, lw=0.6); axs[1].legend(fontsize=7, frameon=False)
        for a, b, _ in sp:
            for ax in axs:
                ax.axvspan(tm(a), tm(b), color="#f1f1f1", zorder=0)
        fig.suptitle("W5/W6: controlled background allocation, available memory and request latency", fontsize=10)
        fig.tight_layout(); fig.savefig(fig_dir / f"background_{tag}.png", dpi=150); plt.close(fig)


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "dev"
    res, S, rows, phases = analyze(tag)
    out = ROOT / "results" / "p4a" / tag / "analysis.json"
    out.write_text(json.dumps(res, indent=1, default=str))
    figures(tag, S, rows, phases)
    h = res["health"]
    print(json.dumps({"health": {k: h[k] for k in ("requests", "errors", "retries", "skipped", "aligned", "power_sources", "pressure_max")},
                      "overhead": res["overhead"], "kv": {k: res["kv_cache_signal"].get(k) for k in ("p2g_record_lru_exact", "n", "rt_below_prediction")}},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
