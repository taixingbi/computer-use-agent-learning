"""CPU-only checks of the tier L runner design and provider adapter (no model, no LM Studio calls)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "research", "llm-failure-recovery"))
from lfr import r1l  # noqa: E402


def test_design_counts_and_unique_ids():
    q1, q3a, q3b = r1l.design("Q1"), r1l.design("Q3a"), r1l.design("Q3b")
    assert (len(q1), len(q3a), len(q3b)) == (360, 72, 24)
    for d in (q1, q3a, q3b):
        assert len({t["id"] for t in d}) == len(d)
    assert all(12000 <= t["seed"] <= 12005 for t in q1 + q3a)
    assert all(t["at"] >= 2 for t in q3b)                      # mid-task outage: a primary step precedes it


def test_q1_uses_tier_m_point_p0():
    from lfr.r1m import points
    from lfr.tasks import make_task
    for t in r1l.design("Q1"):
        if t["cls"]:
            n = len(make_task(t["family"], t["seed"], allow="LFR-test")["plan"])
            assert t["at"] == points(n, t["cls"], t["seed"])[0]


def test_native_adapter_roundtrip():
    msgs = [{"role": "system", "content": "x"}, {"role": "user", "content": "do it"},
            {"role": "assistant", "content": json.dumps({"tool": "kv_set", "args": {"key": "a", "value": 1}})},
            {"role": "tool", "content": "{}"}]
    out = r1l.to_native(msgs)
    assert out[0]["content"] == r1l.SYSTEM_NATIVE and out[2]["tool_calls"][0]["function"]["name"] == "kv_set"
    assert out[3]["tool_call_id"] == out[2]["tool_calls"][0]["id"]
    with pytest.raises(ValueError):
        r1l.to_native(msgs + [{"role": "assistant", "content": "{", "prefix": True}])


def test_refuse_backend_never_generates():
    with pytest.raises(RuntimeError):
        r1l.Refuse().generate({"messages": []})
