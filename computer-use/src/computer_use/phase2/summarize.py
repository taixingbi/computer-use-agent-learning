"""Summarize Phase 2 experiment JSONL files: raw counts with denominators, per variant.

    python -m computer_use.phase2.summarize results/phase2/heldout.jsonl [--md out.md] [--json out.json]

No significance tests: samples are small. Paired comparisons are per (task, repeat).
"""
from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict

from .tasks import TASKS
from ..phase3.tasks import TASKS as P3_TASKS

BY_ID = {t.id: t for t in TASKS}
BY_ID.update({t.id: t for t in P3_TASKS})


def load(paths):
    rows = []
    for p in paths:
        with open(p) as f:
            rows += [json.loads(l) for l in f if l.strip()]
    return rows


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 1) if xs else None


def rejected_answer_verdicts(r):
    """Re-check each answer the verifier rejected: would the task checker have accepted it?"""
    task = BY_ID.get(r["task_id"])
    out = []
    for t in r.get("trace", []):
        if "finish_rejected" in t and task is not None:
            fake = dict(r, success_claimed=True, answer=t.get("answer"), stop_reason="finished")
            try:
                ok = bool(task.check(t.get("answer"), fake).get("success"))
            except Exception:
                ok = None
            out.append(ok)
    return out


def variant_stats(rs):
    n = len(rs)
    succ = sum(r["check"]["success"] for r in rs)
    ans = [r for r in rs if r.get("answerable", True)]
    una = [r for r in rs if not r.get("answerable", True)]
    tool_calls = sum(r["tool_calls"] for r in rs)
    decisions = tool_calls + sum(r["invalid_decisions"] for r in rs)
    rec_att = sum(r["recoveries_attempted"] for r in rs)
    rec_ok = sum(r["recoveries_succeeded"] for r in rs)
    claimed = [r for r in rs if r["success_claimed"]]
    false_claims = sum(1 for r in claimed if not r["check"]["success"])
    rej_verdicts = [v for r in rs for v in rejected_answer_verdicts(r)]
    res = [r.get("resources") or {} for r in rs]
    unver = [r for r in rs if r["stop_reason"] == "unverified_finish"]
    unver_pass = 0
    for r in unver:
        task = BY_ID.get(r["task_id"])
        if task is not None:
            fake = dict(r, success_claimed=True, stop_reason="finished")
            unver_pass += bool(task.check(r.get("answer"), fake).get("success"))
    wall_min = sum(r["wall_ms"] for r in rs) / 60000
    walls = sorted(r["wall_ms"] / 1000 for r in rs)
    return {
        "runs": n,
        "success": f"{succ}/{n}",
        "success_answerable": f"{sum(r['check']['success'] for r in ans)}/{len(ans)}",
        "success_unanswerable": f"{sum(r['check']['success'] for r in una)}/{len(una)}",
        "stop_reasons": dict(Counter(r["stop_reason"] for r in rs)),
        "valid_decisions": f"{tool_calls}/{decisions}",
        "tool_ok": f"{sum(r['tool_ok'] for r in rs)}/{tool_calls}",
        "error_kinds": dict(sum((Counter(r["error_kinds"]) for r in rs), Counter())),
        "repeated_actions": f"{sum(r['repeated_actions'] for r in rs)}/{tool_calls}",
        "reopened_pages": sum(r["reopened_pages"] for r in rs),
        "blocked_duplicates": sum(r["blocked_duplicates"] for r in rs),
        "recoveries": f"{rec_ok}/{rec_att}",
        "success_claims_false": f"{false_claims}/{len(claimed)}",
        "false_success_runs": f"{false_claims}/{n}",
        "unverified_finishes": len(unver),
        "unverified_answer_would_pass": f"{unver_pass}/{len(unver)}",
        "finish_rejections": len(rej_verdicts),
        "rejected_answer_would_pass": f"{sum(1 for v in rej_verdicts if v)}/{len(rej_verdicts)}",
        "accepted_after_max_rejections": sum(1 for r in rs if r.get("finish_rejections", 0) >= 2 and r["stop_reason"] == "finished"),
        "verifier_flagged": sum(1 for r in rs if r.get("verifier_flagged")),
        "verifier_flagged_and_wrong": sum(1 for r in rs if r.get("verifier_flagged") and not r["check"]["success"]),
        "mean_steps": _mean([r["steps"] for r in rs]),
        "mean_tool_calls": _mean([r["tool_calls"] for r in rs]),
        "mean_wall_s": _mean([r["wall_ms"] / 1000 for r in rs]),
        "mean_llm_s": _mean([r["llm_ms"] / 1000 for r in rs]),
        "mean_aux_calls": _mean([r["aux_calls"] for r in rs]),
        "mean_inference_calls": _mean([len(r.get("llm_requests") or []) for r in rs]),
        "median_wall_s": round(walls[len(walls) // 2], 1) if walls else None,
        "successes_per_10_min": round(10 * succ / wall_min, 2) if wall_min else None,
        "mean_aux_s": _mean([(r["aux_ms"] or 0) / 1000 for r in rs]),
        "mean_prompt_tokens": _mean([r["prompt_tokens_total"] for r in rs]),
        "mean_completion_tokens": _mean([r["completion_tokens_total"] for r in rs]),
        "peak_agent_rss_mib": max((x.get("agent_rss_mib_peak") or 0 for x in res), default=None),
        "peak_lms_rss_mib": max((x.get("lms_rss_mib_peak") or 0 for x in res), default=None),
        "min_sys_avail_mib": min((x["sys_avail_mib_min"] for x in res if x.get("sys_avail_mib_min") is not None), default=None),
        "max_swap_used_mib": max((x.get("swap_used_mib_max") or 0 for x in res), default=None),
    }


def paired(rows, a, b):
    """Per (task, port): b vs a -> wins (b ok, a fail), losses, ties."""
    idx = {(r["task_id"], r.get("port", r.get("repeat", 0)), r["variant"]): r["check"]["success"] for r in rows}
    keys = {(t, rep) for (t, rep, _v) in idx}
    w = l = t_ok = t_fail = 0
    wins, losses = [], []
    for k in sorted(keys):
        if (k + (a,)) in idx and (k + (b,)) in idx:
            sa, sb = idx[k + (a,)], idx[k + (b,)]
            if sb and not sa:
                w += 1; wins.append(f"{k[0]}#{k[1]}")
            elif sa and not sb:
                l += 1; losses.append(f"{k[0]}#{k[1]}")
            elif sa:
                t_ok += 1
            else:
                t_fail += 1
    return {"pair": f"{b} vs {a}", "wins": w, "losses": l, "both_ok": t_ok, "both_fail": t_fail,
            "win_items": wins, "loss_items": losses}


def table(rows):
    variants = sorted({r["variant"] for r in rows}, key=lambda v: (v.rstrip("+P"), v))
    tasks = sorted({r["task_id"] for r in rows})
    grid = defaultdict(dict)
    for r in rows:
        grid[r["task_id"]].setdefault(r["variant"], []).append(r["check"]["success"])
    return variants, tasks, grid


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--md")
    ap.add_argument("--json")
    ap.add_argument("--pairs", default=None, help="comma list of A:B pairs to compare (B vs A); default: consecutive B0-B3")
    ap.add_argument("--rescore", action="store_true",
                    help="recompute each run's check from its saved answer with the current task checkers")
    a = ap.parse_args(argv)
    rows = load(a.files)
    if a.rescore:
        for r in rows:
            r["check_original"] = r["check"]
            r["check"] = BY_ID[r["task_id"]].check(r.get("answer"), r)
    by_v = defaultdict(list)
    for r in rows:
        by_v[r["variant"]].append(r)
    variants, tasks, grid = table(rows)
    stats = {v: variant_stats(by_v[v]) for v in variants}
    if a.pairs:
        pairs = [paired(rows, *x.split(":")) for x in a.pairs.split(",")]
    else:
        order = [v for v in ("B0", "B1", "B2", "B3") if v in by_v]
        pairs = [paired(rows, order[i], order[i + 1]) for i in range(len(order) - 1)]
        if "B0" in by_v and "B3" in by_v:
            pairs.append(paired(rows, "B0", "B3"))
    out = {"files": a.files, "rescored": a.rescore, "runs": len(rows), "variants": stats, "paired": pairs,
           "per_task": {t: {v: f"{sum(grid[t].get(v, []))}/{len(grid[t].get(v, []))}" for v in variants} for t in tasks}}
    lines = ["| task | " + " | ".join(variants) + " |", "|---|" + "---|" * len(variants)]
    for t in tasks:
        lines.append(f"| {t} | " + " | ".join(out["per_task"][t][v] for v in variants) + " |")
    metrics = list(next(iter(stats.values())).keys()) if stats else []
    lines += ["", "| metric | " + " | ".join(variants) + " |", "|---|" + "---|" * len(variants)]
    for m in metrics:
        lines.append(f"| {m} | " + " | ".join(str(stats[v][m]) for v in variants) + " |")
    lines += ["", "| pair | wins | losses | both ok | both fail | wins | losses |", "|---|---|---|---|---|---|---|"]
    for p in pairs:
        lines.append(f"| {p['pair']} | {p['wins']} | {p['losses']} | {p['both_ok']} | {p['both_fail']} | "
                     f"{', '.join(p['win_items']) or '-'} | {', '.join(p['loss_items']) or '-'} |")
    md = "\n".join(lines)
    print(md)
    if a.md:
        open(a.md, "w").write(md + "\n")
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
