"""P4-B analysis (docs/P4B_PROTOCOL.md sections 3-6, docs/P4B_AMENDMENT_1.md).

  python experiments/p4b/analyze.py smoke | sentinel_dev | primary_s1 ...

Observed quantities come only from server-reported cached tokens (aligned server log) and client timings.
The frozen P2-G estimator is replayed only to fill `pred_*` fields (predictions), never observed ones.
"""
from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime import lms_cache_log as LCL  # noqa: E402
from adaptive_memory.runtime import observability as O  # noqa: E402
from adaptive_memory.runtime.cache_state import CHUNK, RecordLRUEstimator  # noqa: E402

FROZEN = {"name": "record_lru", "kv_mib": 4.0, "rot_mib": 10.0, "budget_mib": 1600.0, "window_chunks": 2}
NB, SEED = 5000, 1


def jl(p):
    return [json.loads(l) for l in open(p)] if Path(p).exists() else []


def gm(v):
    v = [x for x in v if x]
    return math.exp(sum(math.log(x) for x in v) / len(v)) if v else None


def frozen_estimator():
    est = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())["estimator"]
    for k, v in FROZEN.items():
        if est.get(k) != v:
            raise SystemExit(f"P2-G estimator parameters differ from the frozen values: {k}={est.get(k)} != {v}")
    return RecordLRUEstimator(kv_mib=est["kv_mib"], rot_mib=est["rot_mib"], budget_mib=est["budget_mib"],
                              window_chunks=est["window_chunks"])


# ------------------------------------------------------------------ observed (server-reported) residency and class
def revisits(rows):
    return [r for r in rows if r.get("kind") == "session" and r.get("revisit") and not r.get("error")
            and not r.get("skipped") and r.get("rt_cached") is not None and r.get("prompt_token_match")
            and r.get("expected_reusable")]


def residency(rr, key="rt_cached"):
    """Sum of cached tokens over sum of expected reusable tokens. key='rt_cached' is the observed value."""
    den = sum(r["expected_reusable"] for r in rr)
    return sum(r[key] for r in rr) / den if den else None


def boot_clusters(rr, stat, by="session", seed=SEED, nb=NB):
    cl = defaultdict(list)
    for r in rr:
        cl[r[by]].append(r)
    keys = list(cl)
    if len(keys) < 2:
        return None
    rng = random.Random(seed)
    out = []
    for _ in range(nb):
        s = sum((cl[rng.choice(keys)] for _ in keys), [])
        v = stat(s)
        if v is not None:
            out.append(v)
    out.sort()
    return [out[int(0.025 * len(out))], out[int(0.975 * len(out)) - 1]] if out else None


def ttft_rows(rr):
    return [r for r in rr if not r.get("streamed") and r.get("ttft_probe_s")]


def t_ratio(cell_rr, iso_rr, key="ttft_probe_s"):
    a, b = gm([r[key] for r in ttft_rows(cell_rr)]), gm([r[key] for r in ttft_rows(iso_rr)])
    return a / b if a and b else None


def t_ratio_ci(cell_rr, iso_rr, seed=SEED, nb=NB):
    """Clusters (logical sessions) resampled in the cell; the ISO arm resampled by session if it has >= 2 clusters,
    otherwise by revisit."""
    c, i = ttft_rows(cell_rr), ttft_rows(iso_rr)
    if not c or not i:
        return None
    cc = defaultdict(list)
    for r in c:
        cc[r["session"]].append(r)
    ic = defaultdict(list)
    for r in i:
        ic[r["session"]].append(r)
    iso_units = list(ic.values()) if len(ic) >= 2 else [[r] for r in i]
    keys = list(cc)
    if len(keys) < 2:
        return None
    rng = random.Random(seed)
    out = []
    for _ in range(nb):
        s = sum((cc[rng.choice(keys)] for _ in keys), [])
        t = sum((rng.choice(iso_units) for _ in iso_units), [])
        v = t_ratio(s, t)
        if v:
            out.append(v)
    out.sort()
    return [out[int(0.025 * len(out))], out[int(0.975 * len(out)) - 1]]


def classify(R, R_ci, T, T_ci):
    if None in (R, T) or R_ci is None or T_ci is None:
        return "insufficient"
    if R <= 0.90 and R_ci[1] < 0.95 and T >= 1.25 and T_ci[0] > 1.10:
        return "contended"
    if R_ci[0] >= 0.95 and T_ci[1] <= 1.10:
        return "not_contended"
    return "partial"


def classify_point(R, T):
    if None in (R, T):
        return "insufficient"
    if R <= 0.90 and T >= 1.25:
        return "contended"
    if R >= 0.95 and T <= 1.10:
        return "not_contended"
    return "partial"


def jain(xs):
    xs = [x for x in xs if x]
    return (sum(xs) ** 2) / (len(xs) * sum(x * x for x in xs)) if xs else None


# ------------------------------------------------------------------ prediction (frozen estimator, never observed)
def ttft_model(cached, uncached):
    return 0.13 + 0.524 * uncached / 1000 + ((0.2 + 0.03 * cached / 1000) if cached else 0.0)


def add_predictions(rows):
    est = frozen_estimator()
    for r in sorted([r for r in rows if r.get("ck") is not None], key=lambda r: r["wall_start"]):
        r["pred_cached"] = est.predict_keys(r["ck"])
        est.observe_keys(r["ck"])
        pt = r.get("prompt_tokens") or r.get("local_prompt_tokens")
        if pt:
            r["pred_ttft"] = ttft_model(r["pred_cached"], pt - r["pred_cached"])


def cell_table(rows, pool_reps=False):
    """Per (mode, cell, rep, sentinel condition): observed R, T, class; predicted R, T, class; fairness.
    pool_reps=True (primary, protocol section 4): one row per cell over both reps; clusters stay session x rep."""
    groups = defaultdict(list)
    for r in revisits(rows):
        groups[(r.get("mode"), r["cell"], None if pool_reps else r.get("rep"), r.get("sentinel_cond"))].append(r)
    out = []
    for (mode, cell, rep, sc), rr in sorted(groups.items(), key=lambda kv: str(kv[0])):
        L, pat = rr[0]["L"], rr[0]["pattern"]
        iso = [x for (m2, c2, rep2, sc2), v in groups.items() for x in v
               if m2 == mode and sc2 == sc and v[0]["pattern"] == "ISO" and v[0]["L"] == L]
        iso_same_rep = [x for x in iso if rep is not None and x.get("rep") == rep]
        iso = iso_same_rep or iso
        R = residency(rr)
        R_ci = boot_clusters(rr, residency)
        if pat == "ISO":
            T, T_ci = 1.0, [1.0, 1.0]
        else:
            T, T_ci = t_ratio(rr, iso), t_ratio_ci(rr, iso)
        pR = residency(rr, "pred_cached") if all("pred_cached" in r for r in rr) else None
        pT = (gm([r["pred_ttft"] for r in ttft_rows(rr)]) / gm([r["pred_ttft"] for r in ttft_rows(iso)])) if (pat != "ISO" and iso and all("pred_ttft" in r for r in rr + iso)) else (1.0 if pat == "ISO" else None)
        per_sess = defaultdict(list)
        for r in ttft_rows(rr):
            per_sess[r["session"]].append(r["ttft_probe_s"])
        out.append({"mode": mode, "cell": cell, "rep": rep, "sentinel": sc, "L": L, "N": rr[0]["N"], "pattern": pat,
                    "n_revisits": len(rr), "n_sessions": len({r["session"] for r in rr}),
                    "R_obs": R, "R_obs_ci": R_ci, "T_obs": T, "T_obs_ci": T_ci,
                    "class_obs": "not_contended" if pat == "ISO" else classify(R, R_ci, T, T_ci),
                    "R_pred": pR, "T_pred": pT, "class_pred": classify_point(pR, pT) if pat != "ISO" else "not_contended",
                    "jain": jain([sum(v) / len(v) for v in per_sess.values()]),
                    "revisit_ttft_gm": gm([r["ttft_probe_s"] for r in ttft_rows(rr)])})
    return out


def h2_agreement(rows):
    rr = [r for r in rows if r.get("kind") == "session" and r.get("rt_cached") is not None and r.get("prompt_token_match")
          and "pred_cached" in r]
    by_L = defaultdict(list)
    for r in rr:
        by_L[r["L"]].append(r["rt_cached"] == r["pred_cached"])
    ch = lambda r: r["rt_cached"] // CHUNK == r["pred_cached"] // CHUNK      # Amendment 2 P2: chunk-level agreement
    by_Lc = defaultdict(list)
    for r in rr:
        by_Lc[r["L"]].append(ch(r))
    return {"n": len(rr), "agreement": (sum(ch(r) for r in rr) / len(rr)) if rr else None,
            "by_L": {L: sum(v) / len(v) for L, v in sorted(by_Lc.items())},
            "exact_token_agreement": (sum(r["rt_cached"] == r["pred_cached"] for r in rr) / len(rr)) if rr else None,
            "exact_by_L": {L: sum(v) / len(v) for L, v in sorted(by_L.items())},
            "differ_only_by_token_reuse": sum(ch(r) and r["rt_cached"] != r["pred_cached"] for r in rr),
            "shortfalls_unexplained": sum(r["rt_cached"] < r["pred_cached"] for r in rr),
            "unexpected_hits": sum(r["rt_cached"] > r["pred_cached"] for r in rr)}


# ------------------------------------------------------------------ loading
def load(name):
    d = ROOT / "results" / "p4b" / name
    rows = sorted(jl(d / f"annotated_{name}.jsonl"), key=lambda r: r["wall_start"])
    raw = jl(d / f"raw_{name}.jsonl")
    S = [s for s in jl(d / f"samples_{name}.jsonl") if "pressure" in s]
    ph = jl(d / "phases.jsonl")
    al = json.loads((d / f"alignment_{name}.json").read_text()) if (d / f"alignment_{name}.json").exists() else {}
    return d, rows, raw, S, ph, al


def log_window(al, rows, t_min=None):
    files = [LCL.LOG_DIR / f[:7] / f for f in al.get("files", [])]
    off = (al.get("offset_h") or 0) * 3600
    t0 = (t_min if t_min is not None else rows[0]["wall_start"]) + off - 2
    t1 = rows[-1]["wall_end"] + off + 2
    restores = [x for x in LCL.read_restores(files) if t0 <= x.log_ts <= t1]
    usage = [u for u in O.read_cache_usage(files) if t0 <= u["log_ts"] <= t1]
    return restores, usage, off


# ------------------------------------------------------------------ smoke gates
def smoke_gates(name="smoke"):
    sys.path.insert(0, str(HERE))
    import run as RUNP4B  # noqa: E402  (pure helpers only)
    d, rows, raw, S, ph, al = load(name)
    add_predictions(rows)
    by = defaultdict(list)
    for r in rows:
        by[r.get("kind")].append(r)
    g = {}

    def first(k):
        return by[k][0] if by.get(k) else {}

    # S1
    w = [first("s1_warmup_a").get("rt_cached"), first("s1_warmup_b").get("rt_cached")]
    xb, xa = first("s1_x_before").get("rt_cached"), first("s1_x_after").get("rt_cached")
    wu_all = [r.get("rt_cached") for r in rows if r.get("kind") in ("warmup", "baseline_warmup", "s1_warmup_a", "s1_warmup_b", "s1_warmup_c")]
    cold = lambda x: x is not None and x < CHUNK                               # Amendment 2 P1: no chunk restored
    g["S1_warmup_no_write"] = {"pass": all(cold(x) for x in w) and xb is not None and xb > 0 and xa == xb and all(cold(x) for x in wu_all),
                               "warmup_cached": w, "x_before": xb, "x_after_warmups": xa,
                               "all_warmups_no_chunk": all(cold(x) for x in wu_all), "n_warmups": len(wu_all),
                               "warmup_token_reuse_values": sorted({x for x in wu_all if x}),
                               "warmup_prompt_tokens_max": max((r.get("prompt_tokens") or 0) for r in rows if "warmup" in str(r.get("kind")))}
    # S2
    rl = [p for p in ph if p["phase"] == "RELOAD" and p["kind"] == "end"]
    restores, usage, off = log_window(al, rows)
    after = [u for u in usage if rl and u["log_ts"] >= rl[0]["t"] + off]
    x2 = first("s2_x_after_reload").get("rt_cached")
    g["S2_reload_empty_cache"] = {"pass": bool(rl) and x2 == 0 and bool(after) and after[0]["lifetime_evicted_mib"] == 0.0,
                                  "x_after_reload_cached": x2, "first_usage_after_reload": after[0] if after else None,
                                  "reload": {k: rl[0].get(k) for k in ("unload", "load", "runtime")} if rl else None}
    # S3
    s, sr = first("s3_sentinel"), first("s3_sentinel_repeat")
    exp_rep = ((sr.get("prompt_tokens") or 1) - 1) // CHUNK * CHUNK if sr else None
    sent_all = [r.get("rt_cached") for r in rows if r.get("kind") in ("sentinel", "baseline_sentinel")]
    u_pre = [u for u in usage if s and u["log_ts"] < s["wall_start"] + off]
    u_post = [u for u in usage if sr and s and s["wall_end"] + off <= u["log_ts"] < sr["wall_start"] + off]
    delta = ({"records": u_post[0]["records"] - u_pre[-1]["records"], "used_mib": u_post[0]["used_mib"] - u_pre[-1]["used_mib"]}
             if (u_pre and u_post) else None)
    g["S3_sentinel_cold_footprint"] = {"pass": cold(s.get("rt_cached")) and sr.get("rt_cached") == exp_rep == 2048 and all(cold(x) for x in sent_all),
                                       "sentinel_token_reuse_values": sorted({x for x in sent_all if x}),
                                       "first_cached": s.get("rt_cached"), "repeat_cached": sr.get("rt_cached"),
                                       "expected_repeat": exp_rep, "chunks": (exp_rep or 0) // CHUNK,
                                       "footprint_mib_inferred": (exp_rep or 0) // CHUNK * (FROZEN["kv_mib"] + FROZEN["rot_mib"]),
                                       "all_block_and_baseline_sentinels_no_chunk": all(cold(x) for x in sent_all), "n_sentinels": len(sent_all),
                                       "usage_line_delta_between_sentinel_and_repeat": delta}
    # S4
    sent = [r for r in raw if "wall_start" in r]
    aligned = [r for r in rows if r.get("rt_cached") is not None]
    mism = [r for r in aligned if not r.get("prompt_token_match")]
    g["S4_log_matching"] = {"pass": len(sent) > 0 and len(aligned) / len(sent) >= 0.99 and not mism and len(restores) == len(sent),
                            "client_requests": len(sent), "aligned": len(aligned), "token_mismatch": len(mism),
                            "server_restore_lines_in_window": len(restores)}
    # S5: (a) synthetic rows: R ignores predictions; (b) recompute R from raw log lines matched by order
    syn = [{"kind": "session", "revisit": True, "rt_cached": c, "pred_cached": p, "expected_reusable": 1792,
            "prompt_token_match": True, "session": s_, "ttft_probe_s": 0.5} for c, p, s_ in [(1792, 0, "a"), (0, 1792, "b"), (1792, 1792, "c")]]
    a_ok = abs(residency(syn) - 2 / 3) < 1e-12 and abs(residency(syn, "pred_cached") - 2 / 3) < 1e-12 and residency(syn[:2]) == 0.5
    ordered = sorted(sent, key=lambda r: r["wall_start"])
    if len(restores) == len(ordered):
        idx = {r["req_n"]: i for i, r in enumerate(ordered) if "req_n" in r}
        rv = revisits(rows)
        rv_raw = [{**r, "rt_cached": restores[idx[r["req_n"]]].cached} for r in rv if r.get("req_n") in idx]
        cells = defaultdict(lambda: ([], []))
        for r, rr_ in zip(rv, rv_raw):
            cells[(r["cell"], r["rep"])][0].append(r); cells[(r["cell"], r["rep"])][1].append(rr_)
        diffs = {f"{k[0]} r{k[1]}": abs(residency(a) - residency(b)) for k, (a, b) in cells.items()}
        b_ok = bool(diffs) and max(diffs.values()) < 1e-9
    else:
        diffs, b_ok = {"error": "restore count differs from request count"}, False
    g["S5_residency_from_observed"] = {"pass": a_ok and b_ok, "synthetic_check": a_ok, "raw_log_recompute_max_abs_diff": diffs}
    # S6
    try:
        plan = RUNP4B.plan_primary()
        flat = [(tuple(x["cell"]), x["rep"]) for s_ in plan for x in s_]
        r1 = [c for c, rep in flat if rep == 1]
        r2 = [c for c, rep in flat if rep == 2]
        a6 = (len(plan) == 3 and r2 == r1[::-1] and len(flat) == 42 and len(set(flat)) == 42
              and all(sum(x["est_s"] for x in s_) <= RUNP4B.SESSION_MEASURE_BUDGET_S for s_ in plan))
        sess_min = [round(sum(x["est_s"] for x in s_) / 60, 1) for s_ in plan]
    except Exception as e:  # noqa: BLE001
        a6, sess_min = False, str(e)
    planned = json.loads((d / "planned_order.json").read_text()) if (d / "planned_order.json").exists() else []
    executed = [[p["cell"], p["rep"]] for p in ph if p["phase"] == "CELL" and p["kind"] == "start"]
    g["S6_counterbalanced_order"] = {"pass": a6 and planned == executed and len(planned) > 0, "primary_plan_ok": a6,
                                     "primary_session_est_min": sess_min, "smoke_planned": planned, "smoke_executed": executed}
    # S7
    fake_t = {"v": 0}
    marks = []

    def scenario(**kw):
        th = kw.get("th", [0]); sw = kw.get("sw", [0.0]); clock = kw.get("clock", [0.0])
        it = {"th": iter(th), "sw": iter(sw), "clock": iter(clock)}
        last = {"th": 0, "sw": 0.0, "clock": 0.0}

        def nxt(k):
            try:
                last[k] = next(it[k])
            except StopIteration:
                pass
            return last[k]
        G = RUNP4B.Guards(lambda *a, **k: marks.append(a), kw.get("cap", 100.0), thermal=lambda: nxt("th"),
                          swap=lambda: nxt("sw"), now=lambda: nxt("clock"))
        for e in kw.get("errors", []):
            G.record(e)
        try:
            for _ in range(kw.get("checks", 3)):
                G.check()
        except RUNP4B.Stop as e:
            return str(e).split()[1]
        return None
    unit = {"thermal_critical": scenario(th=[3]) == "thermal_critical",
            "thermal_serious_twice": scenario(th=[2, 2]) == "thermal_serious_twice",
            "thermal_serious_once_ok": scenario(th=[2, 1, 2, 1]) is None,
            "swap_growth": scenario(sw=[0.0, 600.0]) == "swap_growth",
            "errors": scenario(errors=[True] * 3) == "errors",
            "failure_rate": scenario(errors=[True, True] + [False] * 60) == "failure_rate",
            "elapsed_cap": scenario(clock=[0.0, 0.0, 200.0], cap=100.0) == "elapsed_cap"}
    oc = next((r for r in raw if r.get("kind") == "s7_overcap"), {})          # refused rows are only in the raw file
    gc = json.loads((d / "guard_checks.json").read_text()) if (d / "guard_checks.json").exists() else {}
    sent_flags = [p for p in ph if p["phase"] == "SENTINEL"]
    blocks_with_sent = [p for p in ph if p["phase"] == "BLOCK" and p["kind"] == "start" and p.get("sentinel_on")]
    swap_growth = (max(s_["swap_used_mb"] for s_ in S) - S[0]["swap_used_mb"]) if S else None
    infl = [r.get("inflight_at_dispatch") for r in raw if "inflight_at_dispatch" in r]
    g["S7_safety_checks"] = {"pass": all(unit.values()) and oc.get("skipped") == "dispatch_guard" and "wall_start" not in oc
                             and gc.get("n_checks") == gc.get("n_requests") and len(sent_flags) == len(blocks_with_sent) > 0
                             and max((s_["pressure"] for s_ in S), default=9) <= 1 and swap_growth == 0 and set(infl) <= {0},
                             "guard_unit_scenarios": unit, "overcap_refused": oc.get("skipped"), "overcap_local_tokens": oc.get("local_ids_n"),
                             "guard_checks": gc, "sentinel_flags": len(sent_flags), "blocks_with_sentinel": len(blocks_with_sent),
                             "pressure_max": max((s_["pressure"] for s_ in S), default=None), "swap_growth_mb": swap_growth,
                             "inflight_at_dispatch_values": sorted(set(infl))}
    # S8
    rc = json.loads((d / "restore_check.json").read_text()) if (d / "restore_check.json").exists() else None
    ok8 = (isinstance(rc, list) and len(rc) == 1 and rc[0].get("modelKey") == "qwen/qwen3-vl-8b"
           and rc[0].get("contextLength") == 8192 and rc[0].get("parallel") == 4)
    g["S8_runtime_restored"] = {"pass": ok8, "lms_ps_after_restore": rc}
    rt = json.loads((d / "runtime.json").read_text()) if (d / "runtime.json").exists() else {}
    base = next((p for p in ph if p["phase"] == "COOL_BASELINE"), {})
    tr = [r.get("rt_cached") for r in rows if r.get("rt_cached") and r["rt_cached"] < CHUNK]
    out = {"gates": g, "all_pass": all(v["pass"] for v in g.values()), "runtime_at_start": rt,
           "cool_baseline": {"pk": base.get("pk"), "pks": base.get("pks"),
                             "block_sentinel_ratios": [p.get("ratio") for p in ph if p["phase"] == "SENTINEL"]},
           "token_level_reuse": {"n_rows": len(tr), "values": sorted(set(tr))},
           "cells": cell_table(rows), "h2_agreement_dev": h2_agreement(rows)}
    (d / "smoke_gates.json").write_text(json.dumps(out, indent=1, default=str))
    return out


# ------------------------------------------------------------------ sentinel development check
def sentinel_dev(name="sentinel_dev"):
    d, rows, raw, S, ph, al = load(name)
    add_predictions(rows)
    tab = cell_table(rows)
    out = {"cells": tab, "pairs": [], "h2_agreement_dev": h2_agreement(rows)}
    material = False
    for cell in sorted({t["cell"] for t in tab if t["pattern"] != "ISO"}):
        on = next((t for t in tab if t["cell"] == cell and t["sentinel"] == "ON"), None)
        off = next((t for t in tab if t["cell"] == cell and t["sentinel"] == "OFF"), None)
        if not on or not off:
            out["pairs"].append({"cell": cell, "missing": True}); material = True; continue
        dR = on["R_obs"] - off["R_obs"]
        m = on["class_obs"] != off["class_obs"] or abs(dR) >= 0.10
        material |= m
        out["pairs"].append({"cell": cell, "R_on": on["R_obs"], "R_off": off["R_obs"], "dR": dR,
                             "class_on": on["class_obs"], "class_off": off["class_obs"], "T_on": on["T_obs"], "T_off": off["T_obs"],
                             "R_pred_on": on["R_pred"], "R_pred_off": off["R_pred"], "material": m})
    out["material_change"] = material
    out["decision"] = "redesign sentinel before primary" if material else "keep sentinel as proposed"
    restores, usage, off_ = log_window(al, rows)
    out["validity"] = {"n_requests": len([r for r in raw if "wall_start" in r]), "aligned": sum(r.get("rt_cached") is not None for r in rows),
                       "errors": sum(1 for r in rows if r.get("error")), "pressure_max": max((s["pressure"] for s in S), default=None),
                       "swap_growth_mb": (max(s["swap_used_mb"] for s in S) - S[0]["swap_used_mb"]) if S else None,
                       "display_asleep_samples": sum(1 for s in S if s.get("display_asleep") is True),
                       "power": sorted({r.get("power_source") for r in rows if r.get("power_source")}),
                       "completed": any(p["phase"] == "RUN_OK" for p in ph), "stops": [p for p in ph if p["phase"] == "STOP"],
                       "sentinel_flags": [{k: p.get(k) for k in ("block", "ratio", "flag")} for p in ph if p["phase"] == "SENTINEL"],
                       "cool_baseline": [p for p in ph if p["phase"] == "COOL_BASELINE"],
                       "thermal_max": max((s.get("thermal_state") or 0 for s in S), default=None),
                       "store_lines": len(usage),
                       "planned_vs_executed": json.loads((d / "planned_order.json").read_text()) if (d / "planned_order.json").exists() else None}
    (d / "sentinel_dev.json").write_text(json.dumps(out, indent=1, default=str))
    figure_sentinel(out)
    return out


def figure_sentinel(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    pairs = [p for p in out["pairs"] if not p.get("missing")]
    if not pairs:
        return
    tab = {(t["cell"], t["sentinel"]): t for t in out["cells"]}
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    col = {"ON": "#e07a1f", "OFF": "#2a6fdb"}
    for i, p in enumerate(pairs):
        for j, sc in enumerate(("OFF", "ON")):
            t = tab[(p["cell"], sc)]
            x = i + (j - 0.5) * 0.25
            ci = t["R_obs_ci"] or [t["R_obs"], t["R_obs"]]
            ax[0].errorbar(x, t["R_obs"], yerr=[[t["R_obs"] - ci[0]], [ci[1] - t["R_obs"]]], fmt="o", color=col[sc],
                           label=f"sentinel {sc}" if i == 0 else None, capsize=3)
            ax[0].scatter(x, t["R_pred"], marker="x", color="#555555", label="P2-G prediction" if (i == 0 and j == 0) else None)
            tci = t["T_obs_ci"] or [t["T_obs"], t["T_obs"]]
            ax[1].errorbar(x, t["T_obs"], yerr=[[t["T_obs"] - tci[0]], [tci[1] - t["T_obs"]]], fmt="o", color=col[sc], capsize=3)
    for a, lab in zip(ax, ("observed residency R (server cached tokens)", "revisit TTFT / ISO")):
        a.set_xticks(range(len(pairs))); a.set_xticklabels([p["cell"] for p in pairs]); a.set_ylabel(lab)
        a.spines[["top", "right"]].set_visible(False); a.grid(axis="y", color="#e6e6e6", lw=0.8)
    ax[0].axhline(0.90, color="#999999", ls="--", lw=0.8); ax[1].axhline(1.25, color="#999999", ls="--", lw=0.8)
    ax[0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    p = ROOT / "reports" / "figures" / "p4b"; p.mkdir(parents=True, exist_ok=True)
    fig.savefig(p / "sentinel_dev.png", dpi=150); plt.close(fig)


# ------------------------------------------------------------------ primary (protocol sections 3-8)
PRIMARY_SESSIONS = ("primary_s1", "primary_s2", "primary_s3")


def primary_check(name):
    """Per experiment session integrity (G1 inputs, stopping rules, completion, restore). Writes session_check.json."""
    sys.path.insert(0, str(HERE))
    import run as RUNP4B  # noqa: E402  (pure helpers only)
    d, rows, raw, S, ph, al = load(name)
    k = int(name[-1]) if name[-1].isdigit() else None
    if name.startswith("sentinel_cb"):
        planned = [[RUNP4B.cell_tag(c), r] for c, r, sc in RUNP4B.CB_ORDER[k]]
    else:
        planned = [[RUNP4B.cell_tag(tuple(x["cell"])), x["rep"]] for x in RUNP4B.plan_primary()[k - 1]] if k else None
    ck = json.loads((d / "checkpoint.json").read_text()) if (d / "checkpoint.json").exists() else []
    verified = [[c["cell"], c["rep"]] for c in ck if c["verified"]]
    req = [r for r in raw if "wall_start" in r]
    restore = json.loads((d / "restore_check.json").read_text()) if (d / "restore_check.json").exists() else []
    rq = [x for x in restore if x.get("modelKey") == "qwen/qwen3-vl-8b"]
    c = {"session": name, "planned": planned, "verified_cells": verified,
         "all_planned_verified": verified == planned,
         "completed": any(p["phase"] == "RUN_OK" for p in ph),
         "stops": [p for p in ph if p["phase"] == "STOP"], "skipped_cells": [p for p in ph if p["phase"] == "SKIP_CELL"],
         "n_requests": len(req), "n_aligned": sum(r.get("rt_cached") is not None for r in rows),
         "n_errors": sum(1 for r in rows if r.get("error")), "n_skipped": sum(1 for r in raw if r.get("skipped")),
         "n_token_mismatch": sum(1 for r in rows if not r.get("prompt_token_match")),
         "inflight_max_at_dispatch": max((r.get("inflight_at_dispatch") or 0 for r in rows), default=None),
         "power": sorted({r.get("power_source") for r in rows if r.get("power_source")}),
         "pressure_max": max((x["pressure"] for x in S), default=None),
         "swap_growth_mb": (max(x["swap_used_mb"] for x in S) - S[0]["swap_used_mb"]) if S else None,
         "restore_ok": len(rq) == 1 and rq[0].get("contextLength") == 8192 and rq[0].get("parallel") == 4,
         "runtime": json.loads((d / "runtime.json").read_text()).get("lms_ps")}
    c["integrity"] = (c["n_aligned"] / c["n_requests"]) if c["n_requests"] else None
    gc = json.loads((d / "guard_checks.json").read_text()) if (d / "guard_checks.json").exists() else {}
    c["guard_invocation"] = {**gc, "runner_checks_every_request": bool(gc) and gc.get("n_runner_checks") == gc.get("n_checks") >= gc.get("n_requests", 1)}
    c["resets"] = [{k2: p.get(k2) for k2 in ("t", "kind", "runtime")} for p in ph if p["phase"] == "RESET" and p["kind"] == "end"]
    c["pass"] = bool(c["completed"] and not c["stops"] and not c["skipped_cells"] and c["all_planned_verified"]
                     and c["integrity"] is not None and c["integrity"] >= 0.99 and c["inflight_max_at_dispatch"] == 0
                     and c["power"] == ["AC Power"] and c["restore_ok"] and c["guard_invocation"]["runner_checks_every_request"])
    (d / "session_check.json").write_text(json.dumps(c, indent=1, default=str))
    return c


# ------------------------------------------------------------------ Amendment 3: counterbalanced sentinel check
CB_SESSIONS = ("sentinel_cb1", "sentinel_cb2")
CB_PAIR_ORDER = {1: "ON->OFF", 2: "OFF->ON", 3: "OFF->ON", 4: "ON->OFF"}


def _cell_stats(rr, iso):
    R = residency(rr)
    R_ci = boot_clusters(rr, residency)
    T, T_ci = t_ratio(rr, iso), t_ratio_ci(rr, iso)
    return {"n_revisits": len(rr), "n_clusters": len({r["session"] for r in rr}), "R": R, "R_ci": R_ci, "T": T, "T_ci": T_ci,
            "class": classify(R, R_ci, T, T_ci), "revisit_ttft_gm": gm([r["ttft_probe_s"] for r in ttft_rows(rr)])}


def _lam(on, off):
    return {"ratio": t_ratio(on, off), "ci": t_ratio_ci(on, off), "n_on": len(ttft_rows(on)), "n_off": len(ttft_rows(off))}


def sentinel_cb(sessions=CB_SESSIONS):
    """Amendment 3 section 3, exactly as pre-registered."""
    checks = {n: json.loads((ROOT / "results/p4b" / n / "session_check.json").read_text())
              for n in sessions if (ROOT / "results/p4b" / n / "session_check.json").exists()}
    rows, usage_all, sentinels, S_all = [], [], [], []
    for n in sessions:
        d, rr, raw, S, ph, al = load(n)
        for r in rr:
            r["exp_session"] = n
        runs = defaultdict(list)
        for r in rr:
            if r.get("mode") == "dev-cb":
                runs[(r["cell"], r["rep"], r["sentinel_cond"])].append(r)
        for key, v in runs.items():
            b0 = min(x["block"] for x in v)
            for x in v:
                x["block_in_run"] = x["block"] - b0 + 1
            t0, t1 = min(x["wall_start"] for x in v), max(x["wall_end"] for x in v)
            restores, usage, off = log_window(al, rr)
            u = [x for x in usage if t0 + off - 1 <= x["log_ts"] <= t1 + off + 1]
            usage_all.append({"session": n, "cell": key[0], "rep": key[1], "sentinel": key[2],
                              "used_mib_max": max((x["used_mib"] for x in u), default=None),
                              "cap_mib": u[-1]["cap_mib"] if u else None,
                              "evicted_mib_delta": (u[-1]["lifetime_evicted_mib"] - u[0]["lifetime_evicted_mib"]) if len(u) > 1 else None,
                              "n_lines": len(u)})
        sentinels += [{**{k: p.get(k) for k in ("block", "ratio", "flag", "pos")}, "session": n} for p in ph if p["phase"] == "SENTINEL"]
        rows += rr
        S_all += S
    cb = [r for r in rows if r.get("mode") == "dev-cb"]
    rv = revisits(cb)
    main_rv = [r for r in rv if r["cell"] == "L4K-N8-RR"]
    iso = {sc: [r for r in rv if r["pattern"] == "ISO" and r["sentinel_cond"] == sc] for sc in ("ON", "OFF")}
    on = [r for r in main_rv if r["sentinel_cond"] == "ON"]
    off = [r for r in main_rv if r["sentinel_cond"] == "OFF"]
    out = {"pooled": {"ON": _cell_stats(on, iso["ON"]), "OFF": _cell_stats(off, iso["OFF"])}}
    out["pooled"]["dR"] = (out["pooled"]["ON"]["R"] or 0) - (out["pooled"]["OFF"]["R"] or 0)
    # S3: drop the first session request of each block from T
    on3 = [r for r in on if not r.get("first_session_req_in_block")]; off3 = [r for r in off if not r.get("first_session_req_in_block")]
    out["pooled_S3"] = {"ON": _cell_stats(on3, iso["ON"])["class"], "OFF": _cell_stats(off3, iso["OFF"])["class"]}
    # per run and per pair
    pairs = []
    for rep_ in sorted({r["rep"] for r in main_rv}):
        pr = {"pair": rep_, "order": CB_PAIR_ORDER.get(rep_)}
        for sc in ("ON", "OFF"):
            rr = [r for r in main_rv if r["rep"] == rep_ and r["sentinel_cond"] == sc]
            sess = rr[0]["exp_session"] if rr else None
            iso_s = [r for r in iso[sc] if r["exp_session"] == sess]
            pr[sc] = _cell_stats(rr, iso_s) if rr else None
        pr["class_differs"] = bool(pr["ON"] and pr["OFF"]) and pr["ON"]["class"] != pr["OFF"]["class"]
        pr["lambda"] = t_ratio([r for r in on if r["rep"] == rep_], [r for r in off if r["rep"] == rep_])
        pairs.append(pr)
    out["pairs"] = pairs
    out["iso"] = {sc: {"revisit_ttft_gm": gm([r["ttft_probe_s"] for r in ttft_rows(v)]), "R": residency(v), "n": len(v)} for sc, v in iso.items()}
    # Q3 / Q4 / Q5 / Q6
    out["Lambda"] = _lam(on, off)
    b1 = lambda v: [r for r in v if r.get("block_in_run") == 1]
    b2 = lambda v: [r for r in v if (r.get("block_in_run") or 0) >= 2]
    out["Lambda_b1"] = _lam(b1(on), b1(off))
    out["Lambda_carry"] = _lam(b2(on), b2(off))
    out["dR_carry"] = (residency(b2(on)) or 0) - (residency(b2(off)) or 0) if b2(on) and b2(off) else None
    out["R_blocks"] = {"ON_b1": residency(b1(on)), "OFF_b1": residency(b1(off)), "ON_b2+": residency(b2(on)), "OFF_b2+": residency(b2(off))}
    fr = lambda v: [r for r in v if r.get("first_session_req_in_block")]
    out["first_request"] = {"ratio": t_ratio(fr(on), fr(off)), "n_on": len(ttft_rows(fr(on))), "n_off": len(ttft_rows(fr(off))),
                            "ON_gm": gm([r["ttft_probe_s"] for r in ttft_rows(fr(on))]), "OFF_gm": gm([r["ttft_probe_s"] for r in ttft_rows(fr(off))])}
    out["order"] = {o: t_ratio([r for r in on if CB_PAIR_ORDER.get(r["rep"]) == o], [r for r in off if CB_PAIR_ORDER.get(r["rep"]) == o])
                    for o in ("ON->OFF", "OFF->ON")}
    out["store"] = usage_all
    out["sentinels"] = sentinels
    # materiality (Amendment 3 section 3)
    P = out["pooled"]
    lam, lc = out["Lambda"], out["Lambda_carry"]
    crit = {
        "1_pooled_class_differs": P["ON"]["class"] != P["OFF"]["class"],
        "2_abs_dR_ge_0.10": abs(P["dR"]) >= 0.10,
        "3_pair_class_differs_in_2plus": sum(p["class_differs"] for p in pairs) >= 2,
        "4_Lambda_ge_1.10_ci_lo_gt_1.05": bool(lam["ratio"] and lam["ci"] and lam["ratio"] >= 1.10 and lam["ci"][0] > 1.05),
        "5_carry": bool((lc["ratio"] and lc["ci"] and lc["ratio"] >= 1.10 and lc["ci"][0] > 1.05)
                        or (out["dR_carry"] is not None and abs(out["dR_carry"]) >= 0.10))}
    out["criteria"] = crit
    out["material"] = any(crit.values())
    # validity
    v = {"sessions_present": sorted(checks), "session_checks_pass": {n: c["pass"] for n, c in checks.items()},
         "n_requests": sum(c["n_requests"] for c in checks.values()), "n_aligned": sum(c["n_aligned"] for c in checks.values()),
         "stops": sum(len(c["stops"]) for c in checks.values()),
         "resets_ok": all(len(c["resets"]) == 6 for c in checks.values()),
         "pressure_max": max((x["pressure"] for x in S_all), default=None),
         "power": sorted({p for c in checks.values() for p in c["power"]}),
         "guard_invocation": {n: c["guard_invocation"] for n, c in checks.items()},
         "pairs_complete": len(pairs) == 4 and all(p["ON"] and p["OFF"] for p in pairs)}
    v["valid"] = bool(len(checks) == len(sessions) and all(v["session_checks_pass"].values()) and v["n_aligned"] == v["n_requests"]
                      and v["stops"] == 0 and v["resets_ok"] and (v["pressure_max"] or 0) <= 1 and v["power"] == ["AC Power"]
                      and v["pairs_complete"])
    out["validity"] = v
    out["decision"] = ("inconclusive (validity failed): report, do not proceed" if not v["valid"] else
                       "MATERIAL: stop and report" if out["material"] else
                       "not material: end-of-block sentinel is a candidate for the primary run, subject to review")
    (ROOT / "results/p4b/sentinel_cb.json").write_text(json.dumps(out, indent=1, default=str))
    figure_cb(out)
    return out


def figure_cb(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    pairs = [p for p in out["pairs"] if p["ON"] and p["OFF"]]
    if not pairs:
        return
    col = {"ON": "#e07a1f", "OFF": "#2a6fdb"}
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    for i, p in enumerate(pairs):
        for j, sc in enumerate(("OFF", "ON")):
            t = p[sc]
            ci = t["T_ci"] or [t["T"], t["T"]]
            ax[0].errorbar(i + (j - 0.5) * 0.25, t["T"], yerr=[[t["T"] - ci[0]], [ci[1] - t["T"]]], fmt="o", color=col[sc],
                           capsize=3, label=f"sentinel {sc}" if i == 0 else None)
    ax[0].set_xticks(range(len(pairs))); ax[0].set_xticklabels([f"pair {p['pair']}\n{p['order']}" for p in pairs])
    ax[0].axhline(1.10, color="#999", ls="--", lw=0.8); ax[0].axhline(1.25, color="#999", ls=":", lw=0.8)
    ax[0].set_ylabel("4K x 8 revisit TTFT / ISO 4K (same condition)"); ax[0].legend(frameon=False, fontsize=8)
    labs, vals, cis = [], [], []
    for k, lab in (("Lambda", "all revisits"), ("Lambda_b1", "block 1\n(no prior sentinel)"), ("Lambda_carry", "blocks 2+\n(after sentinel)")):
        x = out[k]
        if x["ratio"]:
            labs.append(lab); vals.append(x["ratio"]); cis.append(x["ci"] or [x["ratio"]] * 2)
    ax[1].errorbar(range(len(vals)), vals, yerr=[[v - c[0] for v, c in zip(vals, cis)], [c[1] - v for v, c in zip(vals, cis)]],
                   fmt="o", color="#555", capsize=3)
    ax[1].set_xticks(range(len(vals))); ax[1].set_xticklabels(labs); ax[1].axhline(1.0, color="#999", lw=0.8)
    ax[1].axhline(1.10, color="#999", ls="--", lw=0.8); ax[1].set_ylabel("revisit TTFT ratio ON / OFF")
    for a in ax:
        a.spines[["top", "right"]].set_visible(False); a.grid(axis="y", color="#e6e6e6", lw=0.8)
    fig.tight_layout()
    p = ROOT / "reports" / "figures" / "p4b"; p.mkdir(parents=True, exist_ok=True)
    fig.savefig(p / "sentinel_cb.png", dpi=150); plt.close(fig)


def _ols_cluster(X, y, groups):
    import numpy as np
    X, y = np.asarray(X, float), np.asarray(y, float)
    XtX_inv = np.linalg.pinv(X.T @ X)
    b = XtX_inv @ X.T @ y
    e = y - X @ b
    meat = np.zeros((X.shape[1], X.shape[1]))
    for g in set(groups):
        idx = [i for i, x in enumerate(groups) if x == g]
        u = X[idx].T @ e[idx]
        meat += np.outer(u, u)
    G, n, kx = len(set(groups)), len(y), X.shape[1]
    corr = (G / (G - 1)) * ((n - 1) / (n - kx)) if G > 1 and n > kx else 1.0
    V = corr * XtX_inv @ meat @ XtX_inv
    return b.tolist(), np.sqrt(np.clip(np.diag(V), 0, None)).tolist()


def primary(sessions=PRIMARY_SESSIONS, out_name="primary_analysis.json", mode="prim"):
    """Pre-registered primary analysis over the three experiment sessions."""
    checks = {n: json.loads((ROOT / "results/p4b" / n / "session_check.json").read_text())
              for n in sessions if (ROOT / "results/p4b" / n / "session_check.json").exists()}
    rows, sent, S_all, usage_all, flags_by_sess, excl = [], {}, {}, [], {}, {}
    for n in sessions:
        if n not in checks:
            continue
        d, rr, raw, S, ph, al = load(n)
        add_predictions(rr)                          # replayed per experiment session: each starts from a fresh model load
        for r in rr:
            r["exp_session"] = n
        blk = {p["block"]: p for p in ph if p["phase"] == "BLOCK" and p["kind"] == "start"}
        for p in ph:
            if p["phase"] == "SENTINEL":
                sent[(n, p["block"])] = p
        for r in rr:
            r["display_asleep"] = blk.get(r.get("block"), {}).get("display_asleep")
            r["sent_ratio"] = sent.get((n, r.get("block")), {}).get("ratio")
            r["sent_flag"] = sent.get((n, r.get("block")), {}).get("flag")
        fl = [p.get("flag") for p in ph if p["phase"] == "SENTINEL"]
        flags_by_sess[n] = {"n_blocks": len(fl), "n_flagged": sum(bool(x) for x in fl),
                            "share": (sum(bool(x) for x in fl) / len(fl)) if fl else None,
                            "cool_baseline": next((p.get("pk") for p in ph if p["phase"] == "COOL_BASELINE"), None)}
        flags_by_sess[n]["thermally_compromised"] = bool(fl) and flags_by_sess[n]["share"] > 0.25
        restores, usage, off = log_window(al, rr)
        for u in usage:
            u["exp_session"] = n
            u["t_client"] = u["log_ts"] - off
        usage_all += usage
        S_all[n] = S
        req = [r for r in raw if "wall_start" in r or r.get("skipped")]
        bad = [r for r in rr if r.get("display_asleep") or r.get("power_source") != "AC Power"]
        excl[n] = {"requests": len(req), "errors_or_skips": sum(1 for r in req if r.get("error") or r.get("skipped")),
                   "unaligned_or_mismatch": sum(1 for r in rr if not r.get("error") and (r.get("rt_cached") is None or not r.get("prompt_token_match"))),
                   "asleep_or_not_ac": len(bad), "asleep_or_not_ac_share": len(bad) / len(rr) if rr else None}
        excl[n]["session_invalid"] = bool(rr) and excl[n]["asleep_or_not_ac_share"] >= 0.05
        rows += [r for r in rr if not (r.get("display_asleep") or r.get("power_source") != "AC Power") or excl[n]["session_invalid"]]
    prim = [r for r in rows if r.get("mode") == mode]
    out = {"session_checks": {n: c["pass"] for n, c in checks.items()}, "exclusions": excl, "thermal": flags_by_sess}
    # G1
    nreq = sum(c["n_requests"] for c in checks.values()); nal = sum(c["n_aligned"] for c in checks.values())
    out["G1"] = {"n_requests": nreq, "n_aligned": nal, "integrity": nal / nreq if nreq else None,
                 "stops": sum(len(c["stops"]) for c in checks.values()),
                 "inflight_max": max((c["inflight_max_at_dispatch"] or 0 for c in checks.values()), default=None),
                 "sessions_complete": sum(c["pass"] for c in checks.values())}
    out["G1"]["pass"] = bool(nreq and out["G1"]["integrity"] >= 0.99 and out["G1"]["stops"] == 0
                             and out["G1"]["inflight_max"] == 0 and out["G1"]["sessions_complete"] == 3)
    # cells (pooled over reps) and the sensitivity variants
    tab = cell_table(prim, pool_reps=True)
    rows_S1 = [r for r in prim if not r.get("sent_flag")]
    rows_S3 = [r for r in prim if not r.get("first_session_req_in_block")]
    s1 = {t["cell"]: t for t in cell_table(rows_S1, pool_reps=True)}
    s3 = {t["cell"]: t for t in cell_table(rows_S3, pool_reps=True)}
    by_rep = cell_table(prim, pool_reps=False)
    for t in tab:
        rr = [r for r in revisits(prim) if r["cell"] == t["cell"]]
        t0, t1 = min(r["wall_start"] for r in rr), max(r["wall_end"] for r in rr)
        # G2: pressure / swap / dispatch-guard waits inside the cell's measurement window
        sw, pr = [], []
        for n in {r["exp_session"] for r in rr}:
            win = [x for x in S_all[n] if t0 - 1 <= x["t"] <= t1 + 1 and any(r["exp_session"] == n and r["wall_start"] - 1 <= x["t"] <= r["wall_end"] + 1 for r in rr)]
            pr += [x["pressure"] for x in win]
            sw.append((max(x["swap_used_mb"] for x in S_all[n]) - S_all[n][0]["swap_used_mb"]) if S_all[n] else None)
        waits = sum((r.get("guard_waits") or 0) for r in prim if r["cell"] == t["cell"])
        skips = sum(1 for r in prim if r["cell"] == t["cell"] and r.get("skipped"))
        t["G2"] = {"pressure_max": max(pr, default=None), "swap_growth_mb_session_max": max((x for x in sw if x is not None), default=None),
                   "guard_waits": waits, "skips": skips}
        t["G2"]["pass"] = (t["G2"]["pressure_max"] or 0) <= 1 and (t["G2"]["swap_growth_mb_session_max"] or 0) <= 256 and waits == 0 and skips == 0
        t["class_S1"] = s1.get(t["cell"], {}).get("class_obs")
        t["class_S3"] = s3.get(t["cell"], {}).get("class_obs")
        t["thermally_sensitive"] = t["class_S1"] is not None and t["class_S1"] != t["class_obs"]
        t["borderline_pred"] = t["R_pred"] is not None and 0.85 <= t["R_pred"] <= 0.95
        t["jain_by_rep"] = {x["rep"]: x["jain"] for x in by_rep if x["cell"] == t["cell"]}
        t["R_obs_by_rep"] = {x["rep"]: x["R_obs"] for x in by_rep if x["cell"] == t["cell"]}
        if t["class_obs"] == "contended" and not t["G2"]["pass"]:
            t["class_obs_reported"] = "contention mixed with memory pressure"
    out["cells"] = tab
    # H2
    out["H2"] = h2_agreement(prim)
    out["H2"]["pass"] = bool(out["H2"]["agreement"] is not None and out["H2"]["agreement"] >= 0.95
                             and all(v >= 0.95 for v in out["H2"]["by_L"].values()))
    # H1 (observed class from observed data only vs predicted class from the estimator only)
    scored = [t for t in tab if t["pattern"] != "ISO" and not t["borderline_pred"] and t["R_pred"] is not None
              and t.get("class_obs_reported") is None]
    agree = [t["class_obs"] == t["class_pred"] for t in scored]
    out["H1"] = {"n_scored": len(scored), "n_agree": sum(agree), "agreement": (sum(agree) / len(agree)) if agree else None,
                 "borderline_cells": [t["cell"] for t in tab if t["borderline_pred"]],
                 "excluded_G2": [t["cell"] for t in tab if t.get("class_obs_reported")],
                 "disagreements": [{k: t[k] for k in ("cell", "class_obs", "class_pred", "R_obs", "R_pred", "T_obs", "T_pred")}
                                   for t in scored if t["class_obs"] != t["class_pred"]],
                 "H2_failed_note": None if out["H2"]["pass"] else "H2 failed: shortfalls reported as unexplained misses, not attributed to capacity eviction"}
    out["H1"]["supported"] = bool(agree) and out["H1"]["agreement"] >= 0.90
    # contention point N*(L, pattern) and monotonicity
    cp = {}
    for L in sorted({t["L"] for t in tab}):
        for pat in sorted({t["pattern"] for t in tab if t["pattern"] != "ISO"}):
            cs = sorted([t for t in tab if t["L"] == L and t["pattern"] == pat], key=lambda t: t["N"])
            ns = [t["N"] for t in cs if t["class_obs"] == "contended"]
            nstar = ns[0] if ns else None
            mono = None if nstar is None else all(t["class_obs"] in ("contended", "partial") for t in cs if t["N"] > nstar)
            cp[f"L{L // 1024}K-{pat}"] = {"N_star": nstar, "monotone_above": mono, "classes": {t["N"]: t["class_obs"] for t in cs}}
    out["contention_point"] = cp
    # sensitivity model (log TTFT), cluster-robust by logical session
    rr = [r for r in ttft_rows(revisits(prim)) if r.get("rt_uncached") is not None]
    def used_before(r):
        u = [x for x in usage_all if x["exp_session"] == r["exp_session"] and x["t_client"] <= r["wall_start"]]
        return u[-1]["used_mib"] if u else 0.0
    names = ["const", "cached_k", "uncached_k", "sentinel_ratio", "elapsed_min", "cum_active_min", "since_prev_s", "first_in_block", "cache_used_gib"]
    X, y, g = [], [], []
    for r in rr:
        if r.get("sent_ratio") is None:
            continue
        X.append([1.0, r["rt_cached"] / 1000, r["rt_uncached"] / 1000, r["sent_ratio"], (r.get("elapsed_s") or 0) / 60,
                  (r.get("cum_active_s") or 0) / 60, r.get("since_prev_s") or 0, float(bool(r.get("first_session_req_in_block"))),
                  used_before(r) / 1024])
        y.append(math.log(r["ttft_probe_s"])); g.append(r["session"])
    if len(y) > len(names):
        b, se = _ols_cluster(X, y, g)
        out["sensitivity_model"] = {"n": len(y), "clusters": len(set(g)), "coef": dict(zip(names, b)), "se": dict(zip(names, se))}
    # descriptive
    first = [r for r in prim if r.get("kind") == "session" and not r.get("revisit") and r.get("rt_cached") is not None
             and r["rt_cached"] < CHUNK and not r.get("streamed") and r.get("ttft_probe_s")]
    out["descriptive"] = {
        "first_visit_cold_ttft_gm_by_L": {L: gm([r["ttft_probe_s"] for r in first if r["L"] == L]) for L in sorted({r["L"] for r in first})},
        "streamed_e2e_gm_by_L": {L: gm([r["e2e_s"] for r in prim if r.get("streamed") and r["L"] == L and r.get("e2e_s")]) for L in sorted({r["L"] for r in prim if r.get("L")})},
        "disk_store": {n: {"lifetime_evicted_mib_last": ([u for u in usage_all if u["exp_session"] == n] or [{}])[-1].get("lifetime_evicted_mib"),
                           "used_mib_max": max((u["used_mib"] for u in usage_all if u["exp_session"] == n), default=None)} for n in checks}}
    out["frozen_estimator"] = FROZEN
    (ROOT / "results/p4b" / out_name).write_text(json.dumps(out, indent=1, default=str))
    if out_name == "primary_analysis.json":
        figure_primary(out)
    return out


def figure_primary(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    tab = [t for t in out["cells"] if t["pattern"] != "ISO"]
    if not tab:
        return
    Ls = sorted({t["L"] for t in tab})
    pats = sorted({t["pattern"] for t in tab})
    col = {"RR": "#2a6fdb", "ZIPF": "#e07a1f"}
    fig, ax = plt.subplots(2, len(Ls), figsize=(4 * len(Ls), 6.5), squeeze=False)
    for j, L in enumerate(Ls):
        for pat in pats:
            cs = sorted([t for t in tab if t["L"] == L and t["pattern"] == pat], key=lambda t: t["N"])
            xs = [t["N"] + (0.08 if pat == "ZIPF" else -0.08) for t in cs]
            for row, key, ci, pk in ((0, "R_obs", "R_obs_ci", "R_pred"), (1, "T_obs", "T_obs_ci", "T_pred")):
                v = [t[key] for t in cs]
                lo = [t[key] - (t[ci] or [t[key]] * 2)[0] for t in cs]
                hi = [(t[ci] or [t[key]] * 2)[1] - t[key] for t in cs]
                ax[row][j].errorbar(xs, v, yerr=[lo, hi], fmt="o-", color=col.get(pat, "#555"), lw=2, ms=6, capsize=3,
                                    label=f"{pat} observed" if j == 0 else None)
                ax[row][j].plot(xs, [t[pk] for t in cs], "x", color=col.get(pat, "#555"), ms=7, alpha=0.7,
                                label=f"{pat} P2-G predicted" if j == 0 else None)
        ax[0][j].set_title(f"L = {L // 1024}K"); ax[0][j].axhline(0.90, color="#999", ls="--", lw=0.8)
        ax[1][j].axhline(1.25, color="#999", ls="--", lw=0.8); ax[1][j].set_xlabel("logical sessions N")
        for r in (0, 1):
            ax[r][j].set_xticks(sorted({t["N"] for t in tab})); ax[r][j].spines[["top", "right"]].set_visible(False)
            ax[r][j].grid(axis="y", color="#e6e6e6", lw=0.8)
    ax[0][0].set_ylabel("revisit residency R (server cached / expected)"); ax[1][0].set_ylabel("revisit TTFT / ISO")
    ax[0][0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    p = ROOT / "reports" / "figures" / "p4b"; p.mkdir(parents=True, exist_ok=True)
    fig.savefig(p / "primary_cells.png", dpi=150); plt.close(fig)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode.startswith("smoke"):
        r = smoke_gates(mode)
        print(json.dumps({k: v["pass"] for k, v in r["gates"].items()}, indent=1), "ALL_PASS", r["all_pass"])
    elif mode == "sentinel_dev":
        r = sentinel_dev()
        print(json.dumps({"pairs": r["pairs"], "decision": r["decision"]}, indent=1, default=str))
    elif mode in ("primary_check", "sentinel_cb_check"):
        c = primary_check(sys.argv[2])
        print(json.dumps({k: c[k] for k in ("session", "pass", "integrity", "all_planned_verified", "completed", "stops", "restore_ok")}, default=str))
    elif mode == "sentinel_cb":
        r = sentinel_cb()
        print(json.dumps({"criteria": r["criteria"], "valid": r["validity"]["valid"], "decision": r["decision"]}, indent=1, default=str))
    elif mode == "primary":
        r = primary()
        print(json.dumps({"G1": r["G1"]["pass"], "H2": r["H2"]["pass"], "H1": r["H1"]["supported"]}, default=str))
    else:
        raise SystemExit(f"unknown mode {mode}")
