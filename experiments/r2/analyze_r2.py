"""Paper B R2: analysis per docs/AGENT_RECOVERY_R2_PREREGISTRATION.md section 6 and the pre-data declarations in
docs/AGENT_RECOVERY_R2_RUNLOG.md section 2.4. Reads results/r2/episodes.jsonl and write_ledger.jsonl; writes
results/r2/analysis.json and prints a compact table. Descriptive only: no gate for M2 is evaluated (M2 is not built)."""
from __future__ import annotations

import json
import math
import os
import statistics as st
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "results", "r2")
BASES = ("B0", "B1", "B2", "B3", "B4", "B5", "B6")
CATS = ("recovered", "completed_with_lost_work", "completed_but_wrong", "completed_with_duplicate", "not_completed",
        "missing_outcome")
SCEN = {"pre_intent": "a", "pre_dispatch": "a", "inflight": "b", "post_effect_pre_ack": "b", "post_ack_pre_durable": "b",
        "post_durable": "c", "mid_prefill": "llm", "mid_decode": "llm"}
MISSING_STATUS = {"safety_stop", "timeout", "error", "no_record"}


def wilson(k, n, z=1.96):
    if n == 0:
        return [None, None]
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [max(0.0, c - h), min(1.0, c + h)]


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs); i = min(len(xs) - 1, max(0, math.ceil(q * len(xs)) - 1))
    return xs[i]


def outcome(r):
    if r.get("status") != "run":
        return "missing_outcome"
    if any((s in MISSING_STATUS) or rc == 76 or rc == "timeout" for s, rc in r["attempt_status"]):
        return "missing_outcome"
    return r["verdict"]["category"]


def fault_hit(r):
    return any(e[0] == "fault" for a in r.get("events", []) for e in a)


def recovery_time(r):
    at = r.get("attempt_times") or []
    crash = next((a for a in at if a["status"] in ("killed", "pressure_stop")), None)
    if crash is None:
        return None
    i0 = at.index(crash)
    for a in at[i0 + 1:]:
        if a.get("recover_end"):
            return a["recover_end"] - crash["t_end"]
    return None


def rec_attempts(r):
    ev = r.get("events", [])
    n = max(0, len(ev) - 1)
    rf = sum(1 for a in ev[1:] if any(e[0] == "refault" for e in a))
    return n, rf


def llm_attempts(r):
    return r.get("llm") or []


def summarize(rows):
    n = len(rows)
    cats = defaultdict(int)
    for r in rows:
        cats[outcome(r)] += 1
    ran = [r for r in rows if r.get("status") == "run"]
    v = [r["verdict"] for r in ran]
    nrec = sum(rec_attempts(r)[0] for r in ran); nrf = sum(rec_attempts(r)[1] for r in ran)
    rt = [x for x in (recovery_time(r) for r in ran) if x is not None]
    rec_min_h = [l["min_headroom_mb"] for r in ran for l in llm_attempts(r)[1:] if l.get("min_headroom_mb") is not None]
    press = [l.get("max_pressure") for r in ran for l in llm_attempts(r) if l.get("max_pressure") is not None]
    p2 = sum(l.get("pressure_ge2_samples", 0) for r in ran for l in llm_attempts(r))
    swapg = [l.get("max_swap_growth_mb", 0.0) for r in ran for l in llm_attempts(r)]
    guards = sum(1 for r in ran for s, rc in r["attempt_status"] if s == "safety_stop" or rc == 76)
    timeouts = sum(1 for r in ran for s, rc in r["attempt_status"] if s == "timeout" or rc == "timeout")
    ck = [sum(a.get("ckpt_bytes", 0) for a in r.get("attempt_times", [])) for r in ran]
    jb = [sum(a.get("journal_bytes", 0) for a in r.get("attempt_times", [])) for r in ran]
    claimed = sum(1 for x in v if x["claimed"]); over = sum(1 for x in v if x["overclaim"])
    return {
        "n": n, "fault_hit": sum(1 for r in ran if fault_hit(r)),
        "categories": {c: {"k": cats[c], "rate": cats[c] / n if n else None, "ci95": wilson(cats[c], n)} for c in CATS},
        "projected_refault": {"recovery_attempts": nrec, "refault_attempts": nrf, "rate": nrf / nrec if nrec else None,
                              "ci95": wilson(nrf, nrec), "episodes_with_refault": sum(1 for x in v if x["refaults"] > 0)},
        "observed_os_pressure": {"max_level": max(press) if press else None, "samples_level_ge2": p2},
        "max_swap_growth_mb_in_attempt": max(swapg) if swapg else None,
        "guard_trips": guards, "attempt_timeouts": timeouts,
        "overclaim": {"k": over, "rate": over / n if n else None, "ci95": wilson(over, n), "claimed": claimed},
        "duplicates": {"total": sum(x["duplicates"] for x in v), "per_100_faults": 100 * sum(x["duplicates"] for x in v) / n if n else None,
                       "episodes": sum(1 for x in v if x["duplicates"] > 0), "ci95_episodes": wilson(sum(1 for x in v if x["duplicates"] > 0), n)},
        "lost_work_resends": sum(x["lost_work_resends"] for x in v),
        "lost_committed_resends": sum(x["lost_committed_resends"] for x in v),
        "episodes_lost_committed": sum(1 for x in v if x["lost_committed_resends"] > 0),
        "orphaned": sum(x["orphaned"] for x in v), "ambiguous": sum(x["ambiguous"] for x in v),
        "unresolved": sum(x["unresolved"] for x in v), "omissions": sum(x["omissions"] for x in v),
        "recovery_time_s": {"n": len(rt), "median": st.median(rt) if rt else None, "p95": pct(rt, 0.95)},
        "min_headroom_during_recovery_mb": min(rec_min_h) if rec_min_h else None,
        "ckpt_bytes_per_episode_mean": sum(ck) / len(ck) if ck else None,
        "journal_bytes_per_episode_mean": sum(jb) / len(jb) if jb else None,
    }


def main():
    rows = [json.loads(l) for l in open(os.path.join(OUT, "episodes.jsonl")) if l.strip()]
    main_rows = [r for r in rows if r["kind"] in ("kill", "mem")]
    A = {"n_records": len(rows), "by_kind": defaultdict(int)}
    for r in rows:
        A["by_kind"][r["kind"]] += 1
    A["eligibility"] = [{"family": r["family"], "inst": r["inst"], "category": outcome(r)} for r in rows if r["kind"] == "elig"]
    A["baselines"] = {}
    for b in BASES:
        br = [r for r in main_rows if r["baseline"] == b]
        s = summarize(br)
        s["kill"] = summarize([r for r in br if r["kind"] == "kill"])
        s["memory"] = summarize([r for r in br if r["kind"] == "mem"])
        s["by_scenario"] = {}
        for sc in ("a", "b", "c", "llm"):
            s["by_scenario"][sc] = {k: v for k, v in summarize([r for r in br if r["kind"] == "kill" and SCEN[r["point"]] == sc]).items()
                                    if k in ("n", "categories", "duplicates", "lost_committed_resends", "recovery_time_s")}
        for m in "def":
            s["by_scenario"][m] = {k: v for k, v in summarize([r for r in br if r["kind"] == "mem" and r["mem"] == m]).items()
                                   if k in ("n", "categories", "projected_refault", "duplicates", "recovery_time_s",
                                            "min_headroom_during_recovery_mb")}
        s["by_point"] = {p: {"n": len(x), "recovered": sum(1 for r in x if outcome(r) == "recovered"),
                             "dup_episodes": sum(1 for r in x if r.get("verdict", {}).get("duplicates", 0) > 0)}
                         for p in SCEN for x in [[r for r in br if r["kind"] == "kill" and r["point"] == p]]}
        A["baselines"][b] = s
    A["controls"] = {c: summarize([r for r in rows if r["kind"] == "ctrl" and r["ctrl"] == c]) for c in ("damaged", "late")}
    # ---- frozen kill criterion (reading declared in the run log, section 2.4)
    kc = {}
    for b in ("B3", "B5"):
        s = A["baselines"][b]
        rec_all = s["categories"]["recovered"]["rate"]; rec_mem = s["memory"]["categories"]["recovered"]["rate"]
        rf = s["memory"]["projected_refault"]["rate"]
        kc[b] = {"recovered_all": rec_all, "recovered_all_ci95": s["categories"]["recovered"]["ci95"],
                 "recovered_memory_only": rec_mem, "refault_rate_memory": rf,
                 "fires_declared_reading": (rec_all is not None and rec_all >= 0.99 and rf is not None and rf < 0.01),
                 "fires_alternative_reading": (rec_mem is not None and rec_mem >= 0.99 and rf is not None and rf < 0.01)}
    A["kill_criterion"] = {"per_baseline": kc, "fires": any(x["fires_declared_reading"] for x in kc.values()),
                           "fires_alternative": any(x["fires_alternative_reading"] for x in kc.values())}
    # ---- RQ2 entry rule
    cells = defaultdict(dict)
    for r in main_rows:
        if r["baseline"] in ("B5", "B6") and r.get("status") == "run":
            t = recovery_time(r)
            if t is not None and outcome(r) == "recovered":
                cells[r["cell"]][r["baseline"]] = t
    b5 = [c["B5"] for c in cells.values() if "B5" in c]
    orc = [min(c.values()) for c in cells.values() if "B5" in c]
    med5, medo = (st.median(b5) if b5 else None), (st.median(orc) if orc else None)
    gap = (med5 / medo - 1) if (med5 and medo) else None
    rf5 = A["baselines"]["B5"]["memory"]["projected_refault"]["rate"]
    A["rq2_entry"] = {"B5_median_recovery_s": med5, "oracle_median_recovery_s": medo, "gap": gap, "n_cells": len(b5),
                      "B5_projected_refault_rate_memory": rf5,
                      "gap_condition": gap is not None and gap >= 0.20, "refault_condition": rf5 is not None and rf5 >= 0.05}
    A["rq2_entry"]["enter_RQ2"] = (not A["kill_criterion"]["fires"]) and (A["rq2_entry"]["gap_condition"] or A["rq2_entry"]["refault_condition"])
    # ---- paired (descriptive, not pre-registered for R2): B5 vs each baseline, recovered per matched cell
    byc = defaultdict(dict)
    for r in main_rows:
        byc[r["cell"]][r["baseline"]] = outcome(r) == "recovered"
    pairs = {}
    for b in BASES:
        if b == "B5":
            continue
        both = [(c["B5"], c[b]) for c in byc.values() if "B5" in c and b in c]
        n10 = sum(1 for x, y in both if x and not y); n01 = sum(1 for x, y in both if y and not x)
        n = n10 + n01
        p = min(1.0, 2 * sum(math.comb(n, k) for k in range(0, min(n10, n01) + 1)) / 2 ** n) if n else 1.0
        pairs[b] = {"cells": len(both), "B5_only_recovered": n10, "other_only_recovered": n01, "exact_mcnemar_p": p}
    A["paired_B5_vs"] = pairs
    # ---- writes
    led = [json.loads(l) for l in open(os.path.join(OUT, "write_ledger.jsonl"))]
    A["writes"] = {"sessions": [{"tag": x["tag"], "GB": x["device_bytes"] / 1e9, "rc": x["rc"], "s": x["t1"] - x["t0"],
                                 "swap_before_mb": x["swap_before_mb"], "swap_after_mb": x["swap_after_mb"]} for x in led],
                   "total_GB": sum(x["device_bytes"] for x in led) / 1e9}
    tasks = sum(1 for r in rows if r.get("status") == "run")
    A["writes"]["per_episode_GB_mean"] = A["writes"]["total_GB"] / tasks if tasks else None
    json.dump(A, open(os.path.join(OUT, "analysis.json"), "w"), indent=1)
    print(f"{'base':4} {'n':>4} {'hit':>4} {'recov':>6} {'dup':>4} {'wrong':>5} {'lostc':>5} {'notc':>4} {'miss':>4} "
          f"{'dupE':>4} {'LCE':>4} {'rfA/recA':>9} {'over':>4} {'med_s':>6} {'p95_s':>6} {'ckptMB':>7}")
    for b in BASES:
        s = A["baselines"][b]; c = s["categories"]
        print(f"{b:4} {s['n']:4} {s['fault_hit']:4} {c['recovered']['k']:6} {c['completed_with_duplicate']['k']:4} "
              f"{c['completed_but_wrong']['k']:5} {c['completed_with_lost_work']['k']:5} {c['not_completed']['k']:4} "
              f"{c['missing_outcome']['k']:4} {s['duplicates']['episodes']:4} {s['episodes_lost_committed']:4} "
              f"{s['projected_refault']['refault_attempts']:4}/{s['projected_refault']['recovery_attempts']:<4} "
              f"{s['overclaim']['k']:4} {s['recovery_time_s']['median'] or 0:6.2f} {s['recovery_time_s']['p95'] or 0:6.2f} "
              f"{(s['ckpt_bytes_per_episode_mean'] or 0) / 1e6:7.0f}")
    print("kill criterion", json.dumps(A["kill_criterion"]["per_baseline"]), "fires", A["kill_criterion"]["fires"])
    print("rq2", json.dumps(A["rq2_entry"]))
    print("writes total GB", round(A["writes"]["total_GB"], 2))


if __name__ == "__main__":
    sys.exit(main())
