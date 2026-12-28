"""Summarise a P3-L dev smoke run (descriptive only; no tests, no gate).

Usage: python experiments/p3l/analyze_smoke.py [tag]
"""
from __future__ import annotations

import json
import statistics as S
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results" / "p3l"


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


def main(tag="dev_smoke"):
    out = OUT / tag
    rows = [json.loads(l) for l in open(out / f"annotated_{tag}.jsonl")]
    st = json.loads((out / "status.json").read_text())
    by = defaultdict(list)
    for r in rows:
        by[r["strategy"]].append(r)
    summ = {"tag": tag, "n_rows": len(rows), "errors": sum(1 for r in rows if r.get("error")),
            "aligned": sum(1 for r in rows if r.get("rt_cached") is not None),
            "token_mismatch": sum(1 for r in rows if not r.get("prompt_token_match")),
            "power": sorted({r.get("power_source") for r in rows}),
            "skips": [e for e in st["events"] if e.get("event") == "dispatch_guard_skip"],
            "safety": [e for e in st["events"] if e.get("event") in ("safety_abort", "pause")],
            "integrity": {f"{e['user']}|{e['strategy']}": e["integrity"] for e in st["events"] if e.get("event") == "session_done"},
            "per_strategy": {}}
    for s, rs in by.items():
        cats = defaultdict(list)
        for r in rs:
            cats[r["cat"]].append(r)
        cur = cats["current"]
        aft = [r for r in rs if r["after_change"]]
        pre = [r for r in rs if not r["after_change"]]
        cached = [((r.get("rt_cached") or 0) / r["prompt_tokens"]) for r in rs if r.get("prompt_tokens")]
        summ["per_strategy"][s] = {
            "n": len(rs),
            "acc_by_cat": {c: mean([x["correct"] for x in v]) for c, v in sorted(cats.items())},
            "stale_violation_rate": mean([x["stale"] for x in cur]),
            "stale_mention_rate": mean([x.get("stale_mention", False) for x in cur]),
            "deleted_leak_answer": sum(x["leak_answer"] for x in rs),
            "deleted_leak_prompt": sum(x["leak_prompt"] for x in rs),
            "raw_blocked_in_topk": sum(x["raw_blocked_in_topk"] for x in rs),
            "ttft_p50": q([x["ttft_s"] for x in rs], .5), "ttft_p95": q([x["ttft_s"] for x in rs], .95),
            "e2e_p50": q([x["e2e_s"] for x in rs], .5),
            "ttft_after_change_mean": mean([x["ttft_s"] for x in aft]),
            "ttft_no_change_mean": mean([x["ttft_s"] for x in pre]),
            "prompt_tokens_mean": mean([x["prompt_tokens"] for x in rs]),
            "prompt_tokens_max": max(x["prompt_tokens"] or 0 for x in rs),
            "cached_ratio": mean(cached),
            "cached_after_change": mean([((x.get("rt_cached") or 0) / x["prompt_tokens"]) for x in aft]),
            "pred_vs_measured_reuse_mae_tokens": mean([abs(x["pred_reusable_prefix"] - (x.get("rt_cached") or 0))
                                                     for x in rs if x["q_index"] > 0]),
            "apply_s_mean": mean([x["apply_s"] for x in rs]), "retrieval_s_mean": mean([x["retrieval_s"] for x in rs]),
            "session_latency_s": sum(x["e2e_s"] + x["apply_s"] + x["retrieval_s"] for x in rs) / len({x["user"] for x in rs}),
            "footprint_max_mb": max(((x.get("res") or {}).get("llm_footprint_mb_max") or 0) for x in rs),
            "available_min_mb": min(((x.get("res") or {}).get("available_mb_min") or 1e9) for x in rs),
            "final_stats": rs[-1]["stats"],
        }
    (OUT / f"summary_{tag}.json").write_text(json.dumps(summ, indent=1))
    print(json.dumps({k: v for k, v in summ.items() if k != "per_strategy"}, indent=1)[:1500])
    for s, v in summ["per_strategy"].items():
        print(s, json.dumps({k: (round(x, 3) if isinstance(x, float) else x) for k, x in v.items()}))


if __name__ == "__main__":
    main(*sys.argv[1:])
