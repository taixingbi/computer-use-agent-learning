"""P3-C controller unit tests (no LM Studio; synthetic items; a character-count tokenizer)."""
import dataclasses
import importlib.util
from pathlib import Path

from adaptive_memory.policies import context_selection as CS
from adaptive_memory.runtime.cache_state import RecordLRUEstimator, chunk_keys

ROOT = Path(__file__).resolve().parents[2]


def ntok(c):
    return len(c) // 4 + 1


def keys(c):
    ids = [ord(ch) for ch in c[::4]]           # deterministic pseudo-token ids, 1 per 4 characters
    return len(ids), chunk_keys(ids, max(0, (len(ids) - 1) // 256))


def items(n=40, owner="u1", day0=1):
    return [CS.Item(f"r:{owner}|{i}", "raw", owner, f"2023/01/{day0 + i % 20:02d}", f"[2023/01/{day0 + i % 20:02d}] " + f"round {i} " * 60,
                    (f"2023/01/{day0 + i % 20:02d}", owner, i)) for i in range(n)]


def mems(owner="u1"):
    return [CS.Item(f"m:{owner}{i}", "mem", owner, "2023/01/01", f"[2023-01-01] fact {i}", ("2023/01/01", owner, i)) for i in range(5)]


LIM = CS.Limits(max_prompt_tokens=4000, transient_intercept_mb=794, transient_slope_mb_per_1k=112, floor_available_mb=2600, safety_factor=1.25)


def setup(n=40, lim=LIM):
    raws = items(n)
    b = CS.Builder(mems(), raws, ntok, lim, k=10, r=5, history_reserve=200)
    est = RecordLRUEstimator(budget_mib=1600)
    ctrl = CS.AdaptiveController(b, est, lambda P, C: 0.2 + 0.5 * (P - C) / 1e3 + 0.02 * C / 1e3, keys)
    return raws, b, est, ctrl


def turn(raws, idx, q="what?"):
    return CS.Turn(q, "2023/02/01 (Wed) 10:00", [raws[i] for i in idx])


def send(est, ctx, st, t):
    _, ks = keys(CS.render(ctx, st.history, t.date, t.question))
    est.observe_keys(ks)
    CS.commit(st, ctx, t.question, "answer")


def test_items_carry_no_gold_labels():
    names = {f.name for f in dataclasses.fields(CS.Item)}
    assert not names & {"has_answer", "gold", "answer", "label"}
    assert {f.name for f in dataclasses.fields(CS.Turn)} == {"question", "date", "ranked_raw"}


def test_adaptive_meets_evidence_requirement_and_cap():
    raws, b, est, ctrl = setup()
    st = CS.SessionState()
    for j in range(8):
        t = turn(raws, [(j * 7 + i) % 40 for i in range(10)])
        ctx, dec, scored = ctrl.choose(st, t, available_mb=None)
        assert ctx is not None
        assert CS.requirement_met(ctx, t, 5)
        assert dec["P"] <= LIM.max_prompt_tokens
        assert all(s["P"] <= LIM.max_prompt_tokens for s in scored if s["feasible"])
        send(est, ctx, st, t)


def test_headroom_rule_rejects_large_prompts_when_memory_is_low():
    assert LIM.fits(3000, None)
    assert LIM.fits(3000, 6000)                    # 6000 - 1.25 * (794 + 336) = 4587 >= 2600
    assert not LIM.fits(3000, 3500)                # 3500 - 1412 = 2088 < 2600
    assert not LIM.fits(4001, None)                # hard cap
    raws, b, est, ctrl = setup()
    ctx, dec, scored = ctrl.choose(CS.SessionState(), turn(raws, range(10)), available_mb=3000)
    assert ctx is None and all(not s["feasible"] for s in scored)


def test_extend_is_append_only_and_prefers_cached_prefix():
    raws, b, est, ctrl = setup()
    st = CS.SessionState()
    t1 = turn(raws, list(range(10)))
    c1 = b.candidates(st, t1)["reset"]
    send(est, c1, st, t1)
    t2 = turn(raws, [3, 4, 20, 21, 22, 5, 6, 7, 8, 9])
    c2 = b.candidates(st, t2)["extend"]
    assert [i.id for i in c2.stable[:len(c1.stable)]] == [i.id for i in c1.stable]     # previous block is a prefix
    ctx, dec, scored = ctrl.choose(st, t2, None)
    by = {s["cand"]: s for s in scored if s["feasible"]}
    assert by["extend"]["C_pred"] > 0 and by["topk"]["C_pred"] == 0
    assert dec["cand"] == "extend"


def test_stable_strategy_resets_when_over_cap():
    lim = CS.Limits(1500, 794, 112, 2600, 1.25)
    raws, b, est, ctrl = setup(lim=lim)
    st = CS.SessionState()
    for j in range(6):
        t = turn(raws, [(j * 5 + i) % 40 for i in range(10)])
        ctx, n, note = b.fixed("stable", st, t, None)
        assert n <= 1500 or note == "reset"
        send(est, ctx, st, t)


def test_full_block_is_fixed_and_fits():
    raws, b, est, ctrl = setup()
    st = CS.SessionState()
    blk = b.full_block(st)
    assert blk and blk == sorted(blk, key=lambda i: i.order)
    assert blk[-1].id == sorted(raws, key=lambda i: i.order)[-1].id                     # most recent kept
    t = turn(raws, range(10))
    ctx, n, _ = b.fixed("full", st, t, None)
    assert n <= LIM.max_prompt_tokens
    assert b.fixed("full", st, turn(raws, range(5, 15)), None)[0].stable == ctx.stable  # query-independent


def test_integrity_violations():
    raws = items(3)
    ctx = CS.Context("hybrid", [], [], raws + [CS.Item("r:x|0", "raw", "x", "2023/01/02", "t", ())])
    v = CS.integrity_violations(ctx, {"u1"}, "2023/01/02")
    assert "foreign:r:x|0" in v
    assert any(s.startswith("future:") for s in v)            # items dated 2023/01/03 > turn date
    assert CS.integrity_violations(CS.Context("x", [], [], raws), {"u1"}, "2023/02/01") == []


def test_persona_grouping_respects_date_rule():
    spec = importlib.util.spec_from_file_location("p3c_prepare", ROOT / "experiments/p3c/prepare.py")
    P = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(P)
    D = {"a": ("2023/01/05", "2023/02/01"), "b": ("2023/01/20", "2023/01/25"), "c": ("2023/01/10", "2023/03/01"),
         "d": ("2023/01/01", "2023/01/30"), "e": ("2023/02/10", "2023/02/15")}
    P.dates = lambda S, u: D[u]
    gs = P.group(None, list(D))
    for g in gs:
        assert max(D[u][0] for u in g) <= min(D[u][1] for u in g)
    assert gs and all(len(g) == 4 for g in gs)


def test_reuse_rate_is_online_and_counts_seen_evidence():
    raws, b, est, ctrl = setup()
    st = CS.SessionState()
    assert st.reuse_rate() == 0.5
    t1 = turn(raws, range(10)); CS.commit(st, CS.Context("x", [], [], []), "q1", "a", t1, 5)
    t2 = turn(raws, [4, 3, 2, 1, 0, 30, 31, 32, 33, 34]); CS.commit(st, CS.Context("x", [], [], []), "q2", "a", t2, 5)
    t3 = turn(raws, range(20, 30)); CS.commit(st, CS.Context("x", [], [], []), "q3", "a", t3, 5)
    assert (st.n_turns, st.n_reuse) == (3, 1)
    assert abs(st.reuse_rate() - 1.5 / 4) < 1e-9


def test_lookahead_builds_a_reusable_block_when_reuse_is_likely():
    raws, b, est, _ = setup()
    ttft = lambda P, C: 0.2 + 0.5 * (P - C) / 1e3 + 0.02 * C / 1e3
    st = CS.SessionState(n_turns=8, n_reuse=8)          # a session where questions keep returning to seen evidence
    t = turn(raws, range(10))
    myopic = CS.AdaptiveController(b, est, ttft, keys, lookahead=False).choose(st, t, None)[1]
    ahead = CS.AdaptiveController(b, est, ttft, keys, lookahead=True).choose(st, t, None)[1]
    assert ahead["cand"] in ("extend", "reset")
    assert ahead["objective"] <= next(s["objective"] for s in CS.AdaptiveController(b, est, ttft, keys, lookahead=True)
                                      .choose(st, t, None)[2] if s["cand"] == "hybrid")
    assert myopic["objective"] == myopic["cost"]
