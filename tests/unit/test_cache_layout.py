"""P3 baseline layouts: invariants (no stale/deleted content) and prefix behaviour."""
import pytest

from adaptive_memory.policies.cache_layout import (AdaptiveCacheAware, B0Relevance, B1Stable, B2AppendOnly,
                                                   B3StableEvidence, B4Hybrid, Evidence, InvariantViolation,
                                                   MemItem, PromptPlan, TurnInput, check_invariants,
                                                   session_metrics)


def render(msgs):   # word-level stand-in for a tokenizer + chat template
    return " ".join(f"<{m['role']}> {m['content']}" for m in msgs).split()


def store(v=1, deleted=False):
    ms = [MemItem("a1", "A", "User lives in Ghent", "2026-01-01", lineage_first_seen="2026-01-01"),
          MemItem("b1", "B", "User's cat is Tamarind", "2026-01-02", lineage_first_seen="2026-01-02"),
          MemItem("c1", "C", "Rent is 1340 euros", "2026-01-03", "superseded" if v > 1 else "active",
                  lineage_first_seen="2026-01-03")]
    if v > 1:
        ms.append(MemItem("c2", "C", "Rent is 1460 euros", "2026-02-01", lineage_first_seen="2026-01-03"))
    if deleted:
        ms[1] = MemItem("b1", "B", "User's cat is Tamarind", "2026-01-02", "deleted", lineage_first_seen="2026-01-02")
    return ms


def inp(turn, mems, q="q", scores=None, ev=None, forbid=frozenset()):
    return TurnInput(turn, q, mems, scores or {}, ev or [], [], forbid)


ALL = [B0Relevance(), B1Stable(), B2AppendOnly(), B3StableEvidence(), B4Hybrid()]


@pytest.mark.parametrize("pol", ALL, ids=lambda p: p.name)
def test_no_superseded_or_deleted_memory_ever(pol):
    i = inp(1, store(v=2, deleted=True), scores={"c1": 9, "b1": 8, "c2": 1, "a1": 0.5},
            ev=[Evidence("r1", "my cat Tamarind"), Evidence("r2", "rent 1460")], forbid=frozenset({"r1"}))
    plan = pol.build(i)
    check_invariants(plan, i)
    assert "c1" not in plan.memory_ids and "b1" not in plan.memory_ids
    assert "1340" not in plan.messages[0]["content"] and "Tamarind" not in plan.messages[-1]["content"]


def test_checker_catches_violations():
    i = inp(0, store(v=2))
    bad = PromptPlan("x", ["c1"], "- Rent is 1340 euros", [], "", [{"role": "system", "content": "- Rent is 1340 euros"}])
    with pytest.raises(InvariantViolation):
        check_invariants(bad, i)


def test_stable_vs_relevance_prefix():
    mems = store()
    s1, s2 = {"a1": 0.9, "b1": 0.1, "c1": 0.5}, {"a1": 0.1, "b1": 0.9, "c1": 0.5}
    r0 = session_metrics([B0Relevance().build(inp(0, mems, "q1", s1)), B0Relevance().build(inp(1, mems, "q2", s2))], render)
    r1 = session_metrics([B1Stable().build(inp(0, mems, "q1", s1)), B1Stable().build(inp(1, mems, "q2", s2))], render)
    assert r1["turns"][1]["common_prefix"] > r0["turns"][1]["common_prefix"]
    assert r1["memory_update_frequency"] == 0 and r0["memory_update_frequency"] == 1


def test_update_in_place_vs_append():
    b1 = B1Stable().build(inp(1, store(v=2)))
    b2 = B2AppendOnly().build(inp(1, store(v=2)))
    assert b1.memory_ids == ["a1", "b1", "c2"] and b2.memory_ids == ["a1", "b1", "c2"]
    ms = store(v=2)
    ms.insert(0, MemItem("a2", "A", "User lives in Porto", "2026-03-01", lineage_first_seen="2026-01-01"))
    ms[1] = MemItem("a1", "A", "User lives in Ghent", "2026-01-01", "superseded", lineage_first_seen="2026-01-01")
    assert B1Stable().build(inp(2, ms)).memory_ids[0] == "a2"        # in place
    assert B2AppendOnly().build(inp(2, ms)).memory_ids[-1] == "a2"   # moved to the end


def test_b3_evidence_after_history_and_b4_fallback():
    i = TurnInput(1, "q", store(), {}, [Evidence("r1", "e1"), Evidence("r2", "e2")],
                  [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}])
    p = B3StableEvidence(evidence_k=1).build(i)
    assert p.messages[1]["content"] == "hi" and "e1" in p.messages[-1]["content"] and "e2" not in p.messages[-1]["content"]
    p4 = B4Hybrid().build(i)
    assert p4.fallback is not None and p4.fallback.memory_ids == [] and p4.fallback.evidence_ids


def test_budget_drops_oldest_for_stable():
    p = B1Stable(memory_budget=12, token_counter=lambda s: len(s.split())).build(inp(0, store()))
    assert p.memory_ids == ["b1", "c1"]


def test_adaptive_not_implemented():
    with pytest.raises(NotImplementedError):
        AdaptiveCacheAware().build(inp(0, store()))
