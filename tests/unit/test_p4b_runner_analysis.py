"""Unit tests for the P4-B runner helpers and analysis (no LM Studio; synthetic rows only)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


RUN = _load("p4b_run_t", ROOT / "experiments/p4b/run.py")
AN = _load("p4b_an_t", ROOT / "experiments/p4b/analyze.py")


def test_plan_primary_counterbalanced_and_within_budget():
    plan = RUN.plan_primary()
    flat = [(tuple(x["cell"]), x["rep"]) for s in plan for x in s]
    assert len(plan) == 3 and len(flat) == 42 and len(set(flat)) == 42
    r1 = [c for c, r in flat if r == 1]; r2 = [c for c, r in flat if r == 2]
    assert r2 == r1[::-1] and len(r1) == 21
    assert all(sum(x["est_s"] for x in s) <= RUN.SESSION_MEASURE_BUDGET_S for s in plan)
    assert plan == RUN.plan_primary()                     # deterministic (seed fixed before any data)


def test_primary_cells_and_visits():
    cells = RUN.primary_cells()
    assert len(cells) == 21 and sum(p == "ISO" for _, _, p in cells) == 3
    assert RUN.visits((2048, 1, "ISO")) == [0] * 8 and RUN.visits((4096, 2, "RR")) == [0, 1] * 4


def test_expected_reusable_from_prompts_only():
    a = list(range(3000)); b = list(range(2900)) + [-1] * 100
    assert RUN.expected_reusable(None, b) == 0
    assert RUN.expected_reusable(a, b) == 2816                 # LCP 2900 floored to 256-chunks
    assert RUN.expected_reusable(a, a) == 2816                 # capped at len - 1 = 2999 -> 2816


def test_stream_every_fourth():
    assert [RUN.is_stream(i) for i in range(8)] == [False, False, False, True] * 2


def test_guards_stop_rules():
    def g(th=0, sw=0.0, errs=(), clock=(0.0,), cap=100.0, checks=2):
        it = iter(clock); last = [clock[0]]
        def now():
            try: last[0] = next(it)
            except StopIteration: pass
            return last[0]
        G = RUN.Guards(lambda *a, **k: None, cap, thermal=lambda: th, swap=lambda: sw, now=now)
        for e in errs: G.record(e)
        try:
            for _ in range(checks): G.check()
        except RUN.Stop as e:
            return str(e).split()[1]
    assert g(th=3) == "thermal_critical" and g(th=2) == "thermal_serious_twice" and g(th=1) is None
    assert g(errs=[True] * 3) == "errors" and g(errs=[True, True] + [False] * 60) == "failure_rate"
    assert g(clock=(0.0, 0.0, 500.0)) == "elapsed_cap"


def _rv(c, p, s, t=0.5, L=2048):
    return {"kind": "session", "revisit": True, "rt_cached": c, "pred_cached": p, "expected_reusable": 1792,
            "prompt_token_match": True, "session": s, "ttft_probe_s": t, "L": L}


def test_residency_uses_observed_tokens_only():
    rr = [_rv(1792, 0, "a"), _rv(0, 1792, "b")]
    assert AN.residency(rr) == 0.5 and AN.residency(rr, "pred_cached") == 0.5
    rr = [_rv(1792, 0, "a"), _rv(1792, 0, "b")]
    assert AN.residency(rr) == 1.0 and AN.residency(rr, "pred_cached") == 0.0


def test_classify_rules():
    assert AN.classify(0.5, [0.4, 0.6], 3.0, [2.5, 3.5]) == "contended"
    assert AN.classify(1.0, [0.99, 1.0], 1.02, [0.98, 1.06]) == "not_contended"
    assert AN.classify(0.92, [0.88, 0.96], 1.15, [1.05, 1.25]) == "partial"
    assert AN.classify(0.5, None, 3.0, [2.5, 3.5]) == "insufficient"
    assert AN.classify_point(0.0, 6.0) == "contended" and AN.classify_point(1.0, 1.0) == "not_contended"


def test_t_ratio_and_jain():
    cell = [_rv(0, 0, "a", 2.0), _rv(0, 0, "b", 2.0)]
    iso = [_rv(1792, 1792, "i", 0.5)]
    assert abs(AN.t_ratio(cell, iso) - 4.0) < 1e-12
    assert AN.jain([1, 1, 1]) == 1.0 and abs(AN.jain([1, 0.0001]) - 0.5) < 1e-3


def test_frozen_estimator_guard():
    est = AN.frozen_estimator()
    assert est.budget == 1600.0 and est.size == {"kv": 4.0, "rot": 10.0} and est.w == 2


def test_h2_chunk_level_agreement_amendment2():
    rows = [{"kind": "session", "rt_cached": c, "pred_cached": p, "prompt_token_match": True, "L": 2048}
            for c, p in [(5, 0), (1792, 1792), (0, 1792), (1797, 1792)]]
    h = AN.h2_agreement(rows)
    assert h["agreement"] == 0.75 and h["exact_token_agreement"] == 0.25 and h["differ_only_by_token_reuse"] == 2


def test_runtime_check_exact_configuration():
    ok = [dict(x) for x in RUN.EXPECTED_RUNTIME]
    assert RUN.runtime_ok(ok) and RUN.runtime_ok(ok[::-1])
    assert not RUN.runtime_ok([ok[0]])                                   # embedding model missing
    assert not RUN.runtime_ok([{**ok[0], "contextLength": 8192}, ok[1]])  # wrong context
    assert not RUN.runtime_ok([{**ok[0], "parallel": 4}, ok[1]])          # wrong parallel
    assert not RUN.runtime_ok(ok + [{"identifier": "qwen/qwen3-vl-8b", "modelKey": "qwen/qwen3-vl-8b", "type": "llm",
                                     "contextLength": 8192, "parallel": 4}])
    assert not RUN.runtime_ok({"error": "x"})


def test_cell_verification_requires_every_request_aligned():
    base = {"cell": "L4K-N2-RR", "rep": 1, "mode": "prim", "prompt_token_match": True, "rt_cached": 0}
    rows = [{**base, "kind": "warmup", "req_n": 0}] + [{**base, "kind": "session", "req_n": i} for i in range(1, 9)]
    v = RUN.cell_verification(rows, "L4K-N2-RR", 1, "prim")
    assert v["verified"] and v["n_session"] == 8 and v["aligned"] == 9
    for bad in ({"rt_cached": None}, {"error": "boom"}, {"prompt_token_match": False}, {"skipped": "dispatch_guard"}):
        rr = rows[:4] + [{**rows[4], **bad}] + rows[5:]
        v = RUN.cell_verification(rr, "L4K-N2-RR", 1, "prim")
        assert not v["verified"] and v["failed_req_n"] == [4]
    assert not RUN.cell_verification(rows, "L4K-N2-RR", 2, "prim")["verified"]    # no rows: not verified


def test_guards_call_existing_safety_checks():
    calls = []

    def extra():
        calls.append(1)
        raise SystemExit("SAFETY ABORT: memory pressure level 2 > 1")
    g = RUN.Guards(lambda *a, **k: None, 3600, thermal=lambda: 0, swap=lambda: 0.0, extra=extra)
    try:
        g.check()
        raise AssertionError("expected abort")
    except SystemExit as e:
        assert "SAFETY ABORT" in str(e)
    assert calls == [1]
