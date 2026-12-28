"""P4-B-V analysis (docs/P4BV_PROTOCOL.md).

  python experiments/p4bv/analyze.py check <session>   integrity check of one experiment session
  python experiments/p4bv/analyze.py smoke             smoke gates V1-V8
  python experiments/p4bv/analyze.py phase1            capacity validation (models A and B)
  python experiments/p4bv/analyze.py phase2            latency-drift diagnosis

Observed cached tokens come only from the aligned server log. Models A and B are the frozen record-LRU code with
budgets 1,600 and 1,792 MiB, replayed from empty after every cache reset; nothing is fitted.
"""
from __future__ import annotations

import importlib.util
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


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


D = _load("p4bv_design_an", HERE / "design.py")
RES = ROOT / "results" / "p4bv"
NB, SEED = 5000, 1
VAL_SESSIONS = tuple(f"val_s{k}" for k in range(1, 6))
DRIFT_SESSIONS = ("drift_s1", "drift_s2")
REC_MIB = 14.0


def jl(p):
    return [json.loads(l) for l in open(p)] if Path(p).exists() else []


def gm(v):
    v = [x for x in v if x]
    return math.exp(sum(math.log(x) for x in v) / len(v)) if v else None


def pct(xs, lo=0.025, hi=0.975):
    xs = sorted(xs)
    return [xs[int(lo * len(xs))], xs[int(hi * len(xs)) - 1]] if xs else None


def band(R):
    return None if R is None else ("resident" if R >= 0.95 else "lost" if R <= 0.90 else "between")


# ------------------------------------------------------------------ loading
def load(name):
    d = RES / name
    rows = sorted(jl(d / f"annotated_{name}.jsonl"), key=lambda r: r["wall_start"])
    raw = jl(d / f"raw_{name}.jsonl")
    S = [s for s in jl(d / f"samples_{name}.jsonl") if "pressure" in s]
    ph = jl(d / "phases.jsonl")
    al = json.loads((d / f"alignment_{name}.json").read_text()) if (d / f"alignment_{name}.json").exists() else {}
    return d, rows, raw, S, ph, al


def log_usage(al, rows):
    if not rows:
        return [], 0.0
    files = [LCL.LOG_DIR / f[:7] / f for f in al.get("files", [])]
    off = (al.get("offset_h") or 0) * 3600
    t0, t1 = rows[0]["wall_start"] + off - 2, rows[-1]["wall_end"] + off + 2
    return [u for u in O.read_cache_usage(files) if t0 - 600 <= u["log_ts"] <= t1 + 300], off


def segment_and_replay(rows, ph):
    """Run index = number of cache resets before the request; A and B replayed from empty in every segment."""
    resets = sorted(p["t"] for p in ph if p["phase"] == "RESET" and p["kind"] == "end")
    est, cur = None, None
    for r in rows:
        seg = sum(t <= r["wall_start"] for t in resets)
        r["seg"] = seg
        if seg != cur:
            cur = seg
            est = {m: RecordLRUEstimator(**D.MODELS[m]) for m in "AB"}
        if r.get("ck") is None:
            continue
        for m in "AB":
            r[f"pred_{m}"] = est[m].predict_keys(r["ck"])
            est[m].observe_keys(r["ck"])
    return resets


def valid_row(r):
    return not r.get("error") and not r.get("skipped") and r.get("rt_cached") is not None and r.get("prompt_token_match")


# ------------------------------------------------------------------ session integrity
def check(name):
    d, rows, raw, S, ph, al = load(name)
    req = [r for r in raw if "wall_start" in r]
    ck = json.loads((d / "checkpoint.json").read_text()) if (d / "checkpoint.json").exists() else []
    gc = json.loads((d / "guard_checks.json").read_text()) if (d / "guard_checks.json").exists() else {}
    restore = json.loads((d / "restore_check.json").read_text()) if (d / "restore_check.json").exists() else []
    rq = [x for x in restore if x.get("modelKey") == "qwen/qwen3-vl-8b"]
    resets = [p for p in ph if p["phase"] == "RESET" and p["kind"] == "end"]
    sys.path.insert(0, str(ROOT / "experiments/p4b"))
    rb_ok = _load("p4b_run_check", ROOT / "experiments/p4b/run.py").runtime_ok
    c = {"session": name, "completed": any(p["phase"] == "RUN_OK" for p in ph),
         "stops": [p for p in ph if p["phase"] == "STOP"], "skipped_cells": [p for p in ph if p["phase"] == "SKIP_CELL"],
         "n_requests": len(req), "n_aligned": sum(r.get("rt_cached") is not None for r in rows),
         "n_errors": sum(1 for r in rows if r.get("error")), "n_skipped": sum(1 for r in raw if r.get("skipped")),
         "inflight_max_at_dispatch": max((r.get("inflight_at_dispatch") or 0 for r in rows), default=None),
         "power": sorted({r.get("power_source") for r in rows if r.get("power_source")}),
         "pressure_max": max((x["pressure"] for x in S), default=None),
         "swap_growth_mb": (max(x["swap_used_mb"] for x in S) - S[0]["swap_used_mb"]) if S else None,
         "n_verified": sum(1 for x in ck if x["verified"]), "n_unverified": sum(1 for x in ck if not x["verified"]),
         "resets": len(resets), "resets_runtime_ok": all(rb_ok(p.get("runtime")) for p in resets),
         "guard_invocation": gc, "restore_ok": len(rq) == 1 and rq[0].get("contextLength") == 8192 and rq[0].get("parallel") == 4}
    c["integrity"] = c["n_aligned"] / c["n_requests"] if c["n_requests"] else None
    c["runner_checks_every_request"] = bool(gc) and gc.get("n_runner_checks") == gc.get("n_checks") >= gc.get("n_requests", 1)
    if name.startswith("val_s"):
        planned = [[x["tag"], x["rep"]] for x in D.plan()[int(name[-1]) - 1]]
        c["planned"] = planned
        c["all_planned_verified"] = [[x["cell"], x["rep"]] for x in ck if x["verified"]] == planned
    else:
        c["all_planned_verified"] = c["n_verified"] >= 1 and c["n_unverified"] == 0
    c["pass"] = bool(c["completed"] and not c["stops"] and not c["skipped_cells"] and c["all_planned_verified"]
                     and c["integrity"] is not None and c["integrity"] >= 0.99 and c["inflight_max_at_dispatch"] == 0
                     and c["power"] == ["AC Power"] and c["restore_ok"] and c["resets_runtime_ok"] and c["runner_checks_every_request"])
    (d / "session_check.json").write_text(json.dumps(c, indent=1, default=str))
    return c


# ------------------------------------------------------------------ smoke gates
def smoke():
    c = check("smoke")
    d, rows, raw, S, ph, al = load("smoke")
    resets = segment_and_replay(rows, ph)
    g = {}
    g["V1_all_aligned"] = {"pass": c["n_aligned"] == c["n_requests"] > 0, "aligned": c["n_aligned"], "requests": c["n_requests"]}
    firsts = []
    for seg in sorted({r["seg"] for r in rows if r["seg"] > 0}):
        sr = [r for r in rows if r["seg"] == seg and r.get("kind") in ("session", "p_x", "h_thrash", "h_light", "p_anchor_cold")]
        if sr:
            firsts.append(sr[0].get("rt_cached"))
    g["V2_reset_empties_cache"] = {"pass": bool(firsts) and all(x is not None and x < CHUNK for x in firsts) and c["resets_runtime_ok"],
                                   "first_request_cached_after_each_reset": firsts, "n_resets": len(resets)}
    scored = [r for r in rows if r.get("kind") == "session"]
    g["V3_replay"] = {"pass": bool(scored) and all("pred_A" in r and "pred_B" in r for r in scored), "n": len(scored),
                      "agree_A": sum(r["rt_cached"] // CHUNK == r["pred_A"] // CHUNK for r in scored if valid_row(r)),
                      "agree_B": sum(r["rt_cached"] // CHUNK == r["pred_B"] // CHUNK for r in scored if valid_row(r))}
    blocks = {r["block"] for r in rows if r.get("block") is not None and r["block"] >= 0 and r.get("kind") not in ("baseline_warmup", "baseline_sentinel")}
    sent = {r["block"] for r in rows if r.get("kind") == "sentinel"}
    g["V4_end_sentinel_every_block"] = {"pass": bool(blocks) and blocks <= sent, "blocks": len(blocks), "with_sentinel": len(blocks & sent)}
    slow = [s for s in jl(d / "samples_smoke.jsonl") if "gpu_device_util_pct" in s]
    g["V5_gpu_fields"] = {"pass": len(slow) > 0, "n_samples_with_gpu": len(slow)}
    g["V6_checkpoint_and_guards"] = {"pass": c["n_verified"] >= 5 and c["n_unverified"] == 0 and c["runner_checks_every_request"],
                                     "verified_runs": c["n_verified"], "guards": c["guard_invocation"]}
    kinds = defaultdict(set)
    for r in rows:
        if r.get("mode") == "dev-drift":
            kinds[r.get("hist")].add(r.get("kind"))
    need = {"warmup", "p_x", "p_anchor_cold", "p_anchor_rev", "p_cold2k", "sentinel"}
    g["V7_drift_cycles"] = {"pass": all(need <= kinds.get(h, set()) for h in ("THRASH", "LIGHT", "IDLE"))
                            and "h_thrash" in kinds.get("THRASH", set()) and "h_light" in kinds.get("LIGHT", set()),
                            "kinds": {h: sorted(v) for h, v in kinds.items()}}
    g["V8_restore"] = {"pass": c["restore_ok"]}
    out = {"gates": g, "all_pass": all(x["pass"] for x in g.values()), "session_check": c["pass"]}
    (d / "smoke_gates.json").write_text(json.dumps(out, indent=1, default=str))
    return out


# ------------------------------------------------------------------ Phase 1
def boot(clusters, stat, nb=NB, seed=SEED):
    keys = list(clusters)
    rng = random.Random(seed)
    out = []
    for _ in range(nb):
        s = sum((clusters[rng.choice(keys)] for _ in keys), [])
        v = stat(s)
        if v is not None:
            out.append(v)
    return pct(out)


def acc(rr, m):
    return sum(r["rt_cached"] // CHUNK == r[f"pred_{m}"] // CHUNK for r in rr) / len(rr) if rr else None


def phase1():
    checks = {n: json.loads((RES / n / "session_check.json").read_text()) for n in VAL_SESSIONS if (RES / n / "session_check.json").exists()}
    rows_all, runs, usage_all, samples = [], [], {}, {}
    for n in VAL_SESSIONS:
        if n not in checks:
            continue
        d, rows, raw, S, ph, al = load(n)
        segment_and_replay(rows, ph)
        usage, off = log_usage(al, rows)
        sent = {p["block"]: p for p in ph if p["phase"] == "SENTINEL"}
        slow = [s for s in jl(d / f"samples_{n}.jsonl") if "gpu_device_util_pct" in s]
        for r in rows:
            r["exp_session"] = n
            r["sent_flag"] = bool(sent.get(r.get("block"), {}).get("flag"))
            r["sent_ratio"] = sent.get(r.get("block"), {}).get("ratio")
        # reuse distance (requests and MiB newly written since the session's previous visit), per run
        for seg in sorted({r["seg"] for r in rows}):
            sr = [r for r in rows if r["seg"] == seg]
            last = {}
            for i, r in enumerate(sr):
                if r.get("kind") == "session" and r.get("session") in last:
                    j = last[r["session"]]
                    between = sr[j + 1:i]
                    r["reuse_requests"] = len(between)
                    r["reuse_sessions"] = len({x.get("session") for x in between if x.get("kind") == "session"})
                    r["reuse_new_mib"] = sum((len(x["ck"]) - (x.get("rt_cached") or 0) // CHUNK) * REC_MIB for x in between if x.get("ck"))
                if r.get("kind") == "session":
                    last[r["session"]] = i
        for (cell, rep) in sorted({(r["cell"], r["rep"]) for r in rows if r.get("mode") == "val"}, key=str):
            rr = [r for r in rows if r.get("mode") == "val" and r.get("cell") == cell and r.get("rep") == rep]
            t0, t1 = min(r["wall_start"] for r in rr), max(r["wall_end"] for r in rr)
            u = [x for x in usage if t0 + off - 5 <= x["log_ts"] <= t1 + off + 5]
            rv = [r for r in rr if r.get("kind") == "session" and r.get("revisit") and valid_row(r) and r.get("expected_reusable")]
            den = sum(r["expected_reusable"] for r in rv)
            win = [s for s in slow if t0 <= s["t"] <= t1]
            win4 = [s for s in S if t0 <= s["t"] <= t1]
            runs.append({"session": n, "cell": cell, "rep": rep, "L": rr[0]["L"], "N": rr[0]["N"], "pattern": rr[0]["pattern"],
                         "n_revisits": len(rv),
                         "R_obs": sum(r["rt_cached"] for r in rv) / den if den else None,
                         "R_A": sum(min(r["pred_A"], r["expected_reusable"]) for r in rv) / den if den else None,
                         "R_B": sum(min(r["pred_B"], r["expected_reusable"]) for r in rv) / den if den else None,
                         "R_obs_unflagged": (lambda v: sum(r["rt_cached"] for r in v) / sum(r["expected_reusable"] for r in v) if v else None)([r for r in rv if not r["sent_flag"]]),
                         "planned_R": json.loads((RES / "frozen_predictions.json").read_text())["planned_R"].get(f"{cell}|r{rep}"),
                         "revisit_ttft_gm": gm([r["ttft_probe_s"] for r in rv if not r.get("streamed")]),
                         "evicted_mib_delta": (u[-1]["lifetime_evicted_mib"] - u[0]["lifetime_evicted_mib"]) if len(u) > 1 else None,
                         "store_used_mib_max": max((x["used_mib"] for x in u), default=None),
                         "store_records_max": max((x.get("records") or 0 for x in u), default=None), "n_store_lines": len(u),
                         "llm_footprint_mb_max": max((s.get("llm_footprint_mb") or 0 for s in win4), default=None),
                         "gpu_in_use_mb_max": max((s.get("gpu_in_use_mb") or 0 for s in win), default=None),
                         "gpu_util_mean": (sum(s["gpu_device_util_pct"] for s in win) / len(win)) if win else None,
                         "active_s": sum((r["wall_end"] - r["wall_start"]) for r in rr),
                         "sentinel_flags": sum(1 for b in {r["block"] for r in rr} if sent.get(b, {}).get("flag")),
                         "n_blocks": len({r["block"] for r in rr})})
        rows_all += rows
        samples[n] = S
    val = [r for r in rows_all if r.get("mode") == "val" and r.get("pattern") not in ("ISO",)]
    scored = [r for r in val if r.get("kind") == "session" and r.get("revisit") and valid_row(r)]
    cl = defaultdict(list)
    for r in scored:
        cl[r["session"]].append(r)
    out = {"n_scored_revisits": len(scored), "n_clusters": len(cl)}
    M1 = {}
    for m in "AB":
        M1[m] = {"overall": acc(scored, m), "overall_ci": boot(cl, lambda s, m=m: acc(s, m))}
        for L in (4096, 8192):
            sub = {k: v for k, v in cl.items() if v[0]["L"] == L}
            rl = [r for r in scored if r["L"] == L]
            M1[m][L] = acc(rl, m); M1[m][f"{L}_ci"] = boot(sub, lambda s, m=m: acc(s, m))
    out["M1"] = M1
    dl = lambda s: (acc(s, "B") - acc(s, "A")) if s else None
    out["M2_delta_B_minus_A"] = {"value": dl(scored), "ci": boot(cl, dl)}
    vr = [x for x in runs if x["pattern"] != "ISO" and x["R_obs"] is not None]
    out["M3_band_agreement"] = {m: sum(band(x["R_obs"]) == band(x[f"R_{m}"]) for x in vr) / len(vr) if vr else None for m in "AB"}
    out["M3_band_disagreements"] = {m: [(x["cell"], x["rep"], x["R_obs"], x[f"R_{m}"]) for x in vr if band(x["R_obs"]) != band(x[f"R_{m}"])] for m in "AB"}
    inf = [r for r in scored if r["pred_A"] // CHUNK != r["pred_B"] // CHUNK]
    icl = defaultdict(list)
    for r in inf:
        icl[r["session"]].append(r)
    out["M4_informative"] = {"n": len(inf), "A": acc(inf, "A"), "B": acc(inf, "B"),
                             "A_ci": boot(icl, lambda s: acc(s, "A")) if len(icl) > 1 else None,
                             "B_ci": boot(icl, lambda s: acc(s, "B")) if len(icl) > 1 else None,
                             "cells": sorted({r["cell"] for r in inf})}
    def passes(m):
        x = M1[m]
        return bool(x["overall"] is not None and x["overall"] >= 0.95 and x["overall_ci"][0] >= 0.90
                    and all(x[L] is not None and x[L] >= 0.95 and x[f"{L}_ci"][0] >= 0.90 for L in (4096, 8192))
                    and out["M3_band_agreement"][m] >= 0.90)
    out["pass"] = {m: passes(m) for m in "AB"}
    # validity
    nreq = sum(c["n_requests"] for c in checks.values()); nal = sum(c["n_aligned"] for c in checks.values())
    v = {"sessions": sorted(checks), "session_checks_pass": {n: c["pass"] for n, c in checks.items()},
         "alignment": nal / nreq if nreq else None, "resets_runtime_ok": all(c["resets_runtime_ok"] for c in checks.values()),
         "runs_4K8RR": sum(1 for x in vr if x["cell"] == "L4K-N8-RR"), "n_informative": len(inf)}
    v["valid"] = bool(len(checks) == len(VAL_SESSIONS) and all(v["session_checks_pass"].values()) and v["alignment"] >= 0.99
                      and v["resets_runtime_ok"] and v["runs_4K8RR"] >= 2 and v["n_informative"] >= 40)
    out["validity"] = v
    d_ci = out["M2_delta_B_minus_A"]["ci"]
    pA, pB = out["pass"]["A"], out["pass"]["B"]
    if not v["valid"]:
        dec = "INCONCLUSIVE (validity)"
    elif pB and d_ci and d_ci[0] > 0:
        dec = "B validated, better than A"
    elif pA and d_ci and d_ci[1] < 0:
        dec = "A validated, better than B"
    elif pA and pB:
        dec = "Both pass, not distinguishable"
    elif pB or pA:
        dec = f"{'B' if pB else 'A'} passes; comparison {'favours B' if d_ci and d_ci[0] > 0 else 'favours A' if d_ci and d_ci[1] < 0 else 'inconclusive'}"
    else:
        dec = "FAIL: neither model passes"
    out["decision"] = dec
    # Q-cliff
    rr8 = lambda n_: [x["R_obs"] for x in vr if x["L"] == 8192 and x["pattern"] == "RR" and x["N"] == n_]
    out["Q_cliff"] = {"8K_RR": {n_: rr8(n_) for n_ in (4, 5, 6, 8)},
                      "reproduced": bool(rr8(4) and rr8(6) and rr8(8)) and all(x >= 0.95 for x in rr8(4)) and all(x <= 0.10 for x in rr8(6) + rr8(8))}
    # Q-signal
    cells = defaultdict(list)
    for x in vr:
        cells[x["cell"]].append(x)
    rep_agree = [len({band(x["R_obs"]) for x in v_}) == 1 for v_ in cells.values()]
    def pooled(v_, key):
        num = sum((x[key] or 0) * x["n_revisits"] for x in v_ if x[key] is not None)
        den = sum(x["n_revisits"] for x in v_ if x[key] is not None)
        return num / den if den else None
    s1_change = [c for c, v_ in cells.items() if band(pooled(v_, "R_obs_unflagged")) not in (None, band(pooled(v_, "R_obs")))]
    between = sum(band(x["R_obs"]) == "between" for x in vr) / len(vr) if vr else None
    out["Q_signal"] = {"rep_band_agreement": sum(rep_agree) / len(rep_agree) if rep_agree else None, "S1_band_changes": s1_change,
                       "share_between": between}
    out["Q_signal"]["reliable"] = bool(out["Q_signal"]["rep_band_agreement"] is not None and out["Q_signal"]["rep_band_agreement"] >= 0.90
                                       and not s1_change and between is not None and between <= 0.10)
    # descriptive: eviction evidence vs residency, reuse distance, TTFT
    out["runs"] = runs
    rv_all = [r for r in scored if r.get("reuse_new_mib") is not None]
    bins = [(0, 800), (800, 1400), (1400, 1700), (1700, 1800), (1800, 2400), (2400, 1e9)]
    out["reuse_distance_bins_new_MiB"] = [{"bin": b, "n": len(v_ := [r for r in rv_all if b[0] <= r["reuse_new_mib"] < b[1]]),
                                           "obs_full_share": (sum(r["rt_cached"] >= r["expected_reusable"] for r in v_) / len(v_)) if v_ else None,
                                           "A_full_share": (sum(r["pred_A"] >= r["expected_reusable"] for r in v_) / len(v_)) if v_ else None,
                                           "B_full_share": (sum(r["pred_B"] >= r["expected_reusable"] for r in v_) / len(v_)) if v_ else None}
                                          for b in bins]
    out["iso_ttft"] = {x["cell"] + f"|{x['session']}": x["revisit_ttft_gm"] for x in runs if x["pattern"] == "ISO"}
    out["session_checks"] = {n: c["pass"] for n, c in checks.items()}
    out["thermal"] = {n: {"flagged_blocks": sum(x["sentinel_flags"] for x in runs if x["session"] == n),
                          "blocks": sum(x["n_blocks"] for x in runs if x["session"] == n),
                          "thermal_max": max((s.get("thermal_state") or 0 for s in samples.get(n, [])), default=None)} for n in checks}
    (RES / "phase1.json").write_text(json.dumps(out, indent=1, default=str))
    figure_phase1(out)
    return out


def figure_phase1(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    runs = [x for x in out["runs"] if x["pattern"] != "ISO" and x["R_obs"] is not None]
    if not runs:
        return
    cells = sorted({x["cell"] for x in runs}, key=lambda c: (c.split("-")[0], c.split("-")[2], int(c.split("-")[1][1:])))
    fig, ax = plt.subplots(figsize=(12, 4.6))
    col = {"obs": "#222222", "A": "#2a6fdb", "B": "#e07a1f"}
    for i, c in enumerate(cells):
        v = [x for x in runs if x["cell"] == c]
        for j, x in enumerate(v):
            dx = (j - (len(v) - 1) / 2) * 0.09
            ax.plot(i + dx - 0.22, x["R_A"], "s", color=col["A"], ms=6, label="Model A (1,600 MiB) predicted" if (i == 0 and j == 0) else None)
            ax.plot(i + dx + 0.22, x["R_B"], "^", color=col["B"], ms=7, label="Model B (1,792 MiB) predicted" if (i == 0 and j == 0) else None)
            ax.plot(i + dx, x["R_obs"], "o", color=col["obs"], ms=8, mfc="white", mew=2, label="observed (server cached tokens)" if (i == 0 and j == 0) else None)
    ax.set_xticks(range(len(cells))); ax.set_xticklabels(cells, rotation=40, ha="right")
    ax.set_ylabel("revisit residency R per run"); ax.set_ylim(-0.05, 1.08)
    ax.axhline(0.95, color="#999", ls="--", lw=0.8); ax.axhline(0.90, color="#999", ls=":", lw=0.8)
    ax.spines[["top", "right"]].set_visible(False); ax.grid(axis="y", color="#e6e6e6", lw=0.8)
    ax.legend(frameon=False, fontsize=8, loc="lower left")
    fig.tight_layout()
    p = ROOT / "reports" / "figures" / "p4bv"; p.mkdir(parents=True, exist_ok=True)
    fig.savefig(p / "residency_observed_vs_predicted.png", dpi=150); plt.close(fig)


# ------------------------------------------------------------------ Phase 2
def cycle_table(name, mode="drift"):
    d, rows, raw, S, ph, al = load(name)
    sent = {p["block"]: p.get("ratio") for p in ph if p["phase"] == "SENTINEL"}
    slow = [s for s in jl(d / f"samples_{name}.jsonl") if "gpu_device_util_pct" in s]
    t_start = next((p["t"] for p in ph if p["phase"] == "RUN"), rows[0]["wall_start"] if rows else 0)
    cyc = []
    for i in sorted({r["rep"] for r in rows if r.get("mode") == mode}):
        rr = [r for r in rows if r.get("mode") == mode and r.get("rep") == i]
        hist = rr[0].get("hist")
        px = [r for r in rr if r["kind"] == "p_x"]
        if not px:
            continue
        pblock = px[0]["block"]
        pr = [r for r in rr if r["block"] == pblock]
        hr = [r for r in rr if r["block"] != pblock]
        rev = sorted([r for r in pr if r["kind"] == "p_anchor_rev"], key=lambda r: r["wall_start"])
        cold = [r for r in pr if r["kind"] == "p_anchor_cold"]
        c2 = [r for r in pr if r["kind"] == "p_cold2k"]
        wu = [r for r in pr if r["kind"] == "warmup"]
        t0, t1 = min(r["wall_start"] for r in pr), max(r["wall_end"] for r in pr)
        win = [s for s in slow if t0 <= s["t"] <= t1]
        cyc.append({"session": name, "cycle": i, "hist": hist, "t_min": (t0 - t_start) / 60,
                    "restore": gm([r["ttft_probe_s"] for r in rev]),
                    "restore_cached_min": min((r.get("rt_cached") or 0 for r in rev), default=None),
                    "first_rev": rev[0]["ttft_probe_s"] if rev else None, "later_rev": gm([r["ttft_probe_s"] for r in rev[1:]]),
                    "compute": (cold[0]["ttft_probe_s"] / cold[0]["local_prompt_tokens"] * 1000) if cold else None,
                    "compute_cached": cold[0].get("rt_cached") if cold else None,
                    "cold2k": (c2[0]["ttft_probe_s"] / c2[0]["local_prompt_tokens"] * 1000) if c2 else None,
                    "first": wu[0]["ttft_probe_s"] if wu else None,
                    "x_cached": px[0].get("rt_cached"), "x_ttft": px[0]["ttft_probe_s"],
                    "sentinel_p": sent.get(pblock), "sentinel_h": sent.get(hr[0]["block"]) if hr else None,
                    "h_requests": sum(1 for r in hr if r["kind"].startswith("h_")),
                    "gpu_util_mean": (sum(s["gpu_device_util_pct"] for s in win) / len(win)) if win else None,
                    "gpu_in_use_mb_max": max((s.get("gpu_in_use_mb") or 0 for s in win), default=None),
                    "thermal_max": max((s.get("thermal_state") or 0 for s in S if t0 <= s["t"] <= t1), default=None),
                    "cum_active_s": pr[0].get("cum_active_s"), "aligned": all(r.get("rt_cached") is not None for r in rr)})
    return cyc


def ratio_ci(a, b, nb=NB, seed=SEED):
    """gm(a)/gm(b), percentile bootstrap resampling each group's values independently."""
    a, b = [x for x in a if x], [x for x in b if x]
    if not a or not b:
        return None, None
    rng = random.Random(seed)
    out = [gm([rng.choice(a) for _ in a]) / gm([rng.choice(b) for _ in b]) for _ in range(nb)]
    return gm(a) / gm(b), pct(out)


def within(ci, lo=0.95, hi=1.05):
    return ci is not None and ci[0] >= lo and ci[1] <= hi


def phase2():
    checks = {n: json.loads((RES / n / "session_check.json").read_text()) for n in DRIFT_SESSIONS if (RES / n / "session_check.json").exists()}
    cyc = sum((cycle_table(n) for n in DRIFT_SESSIONS if n in checks), [])
    out = {"session_checks": {n: c["pass"] for n, c in checks.items()}, "cycles": cyc}
    dt = {}
    for n in checks:
        c = sorted([x for x in cyc if x["session"] == n], key=lambda x: x["cycle"])
        m = len(c) // 3
        early, late = c[:m], c[-m:] if m else []
        dt[n] = {"n_cycles": len(c), "third": m}
        for k in ("restore", "compute", "cold2k", "first", "sentinel_p"):
            v, ci = ratio_ci([x[k] for x in late], [x[k] for x in early])
            dt[n][k] = {"ratio": v, "ci": ci}
        rr, rc = dt[n]["restore"], dt[n]["compute"]
        # ratio of restore drift to compute drift (bootstrap over the same cycles)
        rng = random.Random(SEED); vals = []
        for _ in range(NB):
            e = [rng.choice(early) for _ in early]; l_ = [rng.choice(late) for _ in late]
            try:
                vals.append((gm([x["restore"] for x in l_]) / gm([x["restore"] for x in e])) / (gm([x["compute"] for x in l_]) / gm([x["compute"] for x in e])))
            except (TypeError, ZeroDivisionError):
                pass
        dt[n]["restore_over_compute"] = {"ratio": (rr["ratio"] / rc["ratio"]) if rr["ratio"] and rc["ratio"] else None, "ci": pct(vals)}
    out["D_time"] = dt
    dh = {}
    for k in ("restore", "compute", "first"):
        for h in ("THRASH", "LIGHT"):
            v, ci = ratio_ci([x[k] for x in cyc if x["hist"] == h], [x[k] for x in cyc if x["hist"] == "IDLE"])
            dh[f"{k}_{h}_over_IDLE"] = {"ratio": v, "ci": ci}
    out["D_hist"] = dh
    v, ci = ratio_ci([x["first_rev"] for x in cyc], [x["later_rev"] for x in cyc])
    out["D_first"] = {"first_rev_over_later": {"ratio": v, "ci": ci},
                      "warmup_ttft_by_third": {n: [gm([x["first"] for x in sorted([y for y in cyc if y["session"] == n], key=lambda y: y["cycle"])[a:b]])
                                                   for a, b in ((0, dt[n]["third"]), (dt[n]["third"], -dt[n]["third"] or None), (-dt[n]["third"] or None, None))]
                                               for n in dt if dt[n]["third"]}}
    out["X_after_history"] = {h: {"cached_share_full": (sum((x["x_cached"] or 0) >= 3840 for x in cyc if x["hist"] == h) / max(1, sum(1 for x in cyc if x["hist"] == h))),
                                  "ttft_gm_when_cached": gm([x["x_ttft"] for x in cyc if x["hist"] == h and (x["x_cached"] or 0) >= 3840])}
                              for h in ("THRASH", "LIGHT", "IDLE")}
    reproduced = any(d_["restore"]["ratio"] and d_["restore"]["ci"] and d_["restore"]["ratio"] >= 1.10 and d_["restore"]["ci"][0] > 1.05 for d_ in dt.values())
    controlled = bool(dt) and all(within(d_["restore"]["ci"]) for d_ in dt.values()) and within(dh["restore_THRASH_over_IDLE"]["ci"]) and within(dh["restore_LIGHT_over_IDLE"]["ci"])
    hist_effect = bool(dh["restore_THRASH_over_IDLE"]["ratio"] and dh["restore_THRASH_over_IDLE"]["ci"]
                       and dh["restore_THRASH_over_IDLE"]["ratio"] >= 1.10 and dh["restore_THRASH_over_IDLE"]["ci"][0] > 1.05)
    out["conclusion"] = "drift reproduced" if reproduced else "drift controlled" if controlled else "inconclusive"
    attr = []
    if reproduced or hist_effect:
        if hist_effect:
            attr.append("history")
        for n, d_ in dt.items():
            rr, rc, roc, sp = d_["restore"], d_["compute"], d_["restore_over_compute"], d_["sentinel_p"]
            if not (rr["ci"] and rr["ci"][0] > 1.05):
                continue
            if rc["ci"] and rc["ci"][0] > 1.0 and roc["ci"] and roc["ci"][0] <= 1 <= roc["ci"][1] and sp["ratio"] and sp["ratio"] > 1:
                attr.append(f"heat-consistent ({n})")
            elif rc["ci"] and rc["ci"][0] <= 1 <= rc["ci"][1]:
                attr.append(f"restore-path specific ({n})")
        if not attr:
            attr.append("unidentified")
    out["attribution"] = attr
    out["history_effect"] = hist_effect
    (RES / "phase2.json").write_text(json.dumps(out, indent=1, default=str))
    figure_phase2(out)
    return out


def figure_phase2(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cyc = out["cycles"]
    if not cyc:
        return
    col = {"THRASH": "#c0392b", "LIGHT": "#2a6fdb", "IDLE": "#7f8c8d"}
    mk = {"drift_s1": "o", "drift_s2": "s"}
    fig, ax = plt.subplots(1, 3, figsize=(14, 4))
    for x in cyc:
        for a, k in zip(ax, ("restore", "compute", "sentinel_p")):
            if x[k]:
                a.plot(x["t_min"], x[k], mk.get(x["session"], "o"), color=col[x["hist"]], ms=6)
    for h, c in col.items():
        ax[0].plot([], [], "o", color=c, label=f"after {h}")
    ax[0].plot([], [], "o", color="#999", mfc="white", label="session 1 (o) / 2 (s)")
    labels = ("cached anchor revisit TTFT (s, gm of 4)", "cold 4K prefill (s per 1K tokens)", "end-of-block sentinel / cool baseline")
    for a, lab in zip(ax, labels):
        a.set_xlabel("minutes since session start"); a.set_ylabel(lab)
        a.spines[["top", "right"]].set_visible(False); a.grid(axis="y", color="#e6e6e6", lw=0.8)
    ax[0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    p = ROOT / "reports" / "figures" / "p4bv"; p.mkdir(parents=True, exist_ok=True)
    fig.savefig(p / "drift_timeline.png", dpi=150); plt.close(fig)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "check":
        c = check(sys.argv[2])
        print(json.dumps({k: c[k] for k in ("session", "pass", "integrity", "n_requests", "all_planned_verified", "completed", "stops", "restore_ok", "resets", "resets_runtime_ok", "runner_checks_every_request")}, default=str))
    elif mode == "smoke":
        r = smoke()
        print(json.dumps({k: v["pass"] for k, v in r["gates"].items()}, indent=1), "ALL_PASS", r["all_pass"])
    elif mode == "phase1":
        r = phase1()
        print(json.dumps({"M1": r["M1"], "M2": r["M2_delta_B_minus_A"], "M3": r["M3_band_agreement"], "pass": r["pass"],
                          "validity": r["validity"], "decision": r["decision"], "Q_cliff": r["Q_cliff"], "Q_signal": r["Q_signal"]}, indent=1, default=str))
    elif mode == "phase2":
        r = phase2()
        print(json.dumps({"D_time": r["D_time"], "D_hist": r["D_hist"], "conclusion": r["conclusion"], "attribution": r["attribution"]}, indent=1, default=str))
    else:
        raise SystemExit(f"unknown mode {mode}")
