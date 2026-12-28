from computer_use.phase2.summarize import paired, variant_stats


def _row(task, v, ok, rep=0, **kw):
    r = {"task_id": task, "variant": v, "repeat": rep, "check": {"success": ok}, "answerable": True,
         "stop_reason": "finished", "tool_calls": 4, "invalid_decisions": 0, "tool_ok": 4, "error_kinds": {},
         "repeated_actions": 1, "reopened_pages": 0, "blocked_duplicates": 0, "recoveries_attempted": 0,
         "recoveries_succeeded": 0, "success_claimed": True, "trace": [], "verifier_flagged": None, "steps": 5,
         "wall_ms": 1000, "llm_ms": 900, "aux_calls": 0, "aux_ms": 0, "prompt_tokens_total": 10,
         "completion_tokens_total": 2, "resources": {}}
    r.update(kw)
    return r


def test_paired_counts_wins_losses_ties():
    rows = [_row("a", "B0", False), _row("a", "B3", True), _row("b", "B0", True), _row("b", "B3", False),
            _row("c", "B0", True), _row("c", "B3", True)]
    p = paired(rows, "B0", "B3")
    assert (p["wins"], p["losses"], p["both_ok"], p["both_fail"]) == (1, 1, 1, 0)


def test_variant_stats_denominators_and_false_claims():
    rows = [_row("a", "B0", False), _row("b", "B0", True)]
    s = variant_stats(rows)
    assert s["success"] == "1/2" and s["success_claims_false"] == "1/2" and s["repeated_actions"] == "2/8"


def test_bench_defaults_unchanged_and_fault_planner_delegates():
    from computer_use import bench
    assert len(bench.LLM_CONDS) == 6 and len(bench.DET_CONDS) == 9

    class P:
        name, kind = "p", "llm"

        async def complete_json(self, *a, **k):
            return {"ok": 1}, {}

    fp = bench.FaultPlanner(P(), 99, None)
    assert fp.complete_json.__self__ is fp.inner
