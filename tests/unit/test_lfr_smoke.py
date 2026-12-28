"""LFR track: deterministic CPU-only episode smoke tests.

These are harness validations (each mechanism's positive / negative control on ONE matched episode), not a baseline
comparison: no rates, no tables, LFR-dev seeds only. Expected outcomes follow by construction (R1_PROTOCOL.md s.9);
the point is that the harness and the independent checker *detect* them.
"""
import hashlib
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "research", "llm-failure-recovery"))

from lfr import r1bridge  # noqa: E402
from lfr.checker import extra_tokens  # noqa: E402
from lfr.episode import run_episode  # noqa: E402
from lfr.faults import Fault  # noqa: E402
from lfr.runtime import BASELINES  # noqa: E402
from lfr.tasks import make_task  # noqa: E402

KV = make_task("kv", 10001)            # plan: kv_set, kv_incr, kv_incr, kv_set ; LLM requests 1..5


def ep(tmp_path, baseline, fault=None, task=KV, name=None, **kw):
    return run_episode(task, baseline, fault, str(tmp_path / (name or baseline)), seed=7, **kw)


def cat(r):
    return r["verdict"]["category"]


def kinds(r):
    return [e["kind"] for e in r["trace"]]


@pytest.mark.parametrize("baseline", sorted(BASELINES))
def test_fault_free_all_baselines(tmp_path, baseline):
    r = ep(tmp_path, baseline)
    v = r["verdict"]
    assert cat(r) == "recovered" and v["duplicates"] == 0 and v["recheck_ok"] and v["llm"]["amplification"] == 1.0


def test_trace_is_deterministic(tmp_path):
    f = Fault("F3", 2, 2, {"retry_after_ms": 20})
    a, b = ep(tmp_path, "L2", f, name="a"), ep(tmp_path, "L2", f, name="b")
    assert a["trace_digest"] == b["trace_digest"] and cat(a) == "recovered"


def test_f3_rate_limit_no_recovery_vs_retry(tmp_path):
    f = Fault("F3", 2, 1, {"retry_after_ms": 30})
    assert cat(ep(tmp_path, "L0", f)) == "not_completed"
    r = ep(tmp_path, "L1", f)
    assert cat(r) == "recovered" and r["verdict"]["llm"]["amplification"] > 1.0
    assert any(e["kind"] == "backoff" and e["delay"] >= 0.03 for e in r["trace"])      # Retry-After honoured


@pytest.mark.parametrize("cls,params", [("F1", {}), ("F2", {"hang_s": 0.6}), ("F4", {"status": 502}),
                                        ("F7", {"loading_s": 0.2}), ("F8", {})])
def test_llm_side_transients_recovered_by_retry(tmp_path, cls, params):
    f = Fault(cls, 2, 1, params)
    assert cat(ep(tmp_path, "L0", f)) == "not_completed"
    r = ep(tmp_path, "L1", f)
    assert cat(r) == "recovered" and r["verdict"]["duplicates"] == 0


def test_f9t_tool_ambiguity_blind_retry_duplicates_keys_do_not(tmp_path):
    f = Fault("F9t", 1)                           # connection lost after sending kv_incr (non-idempotent)
    r1 = ep(tmp_path, "L1", f)
    assert cat(r1) == "completed_with_duplicate" and r1["verdict"]["duplicates"] == 1
    r2 = ep(tmp_path, "L2", f)
    assert cat(r2) == "recovered" and r2["verdict"]["duplicates"] == 0
    assert any(e["kind"] == "tool_lookup" and e["status"] == "applied" for e in r2["trace"])


def test_f10_agent_failure_after_effect(tmp_path):
    f = Fault("F10", 2)                           # second kv_incr applied, outcome not durable, agent fails
    assert cat(ep(tmp_path, "L2", f)) == "not_completed"          # no supervisor
    r3 = ep(tmp_path, "L3", f)                                     # replay from step 0 without keys
    assert cat(r3) == "completed_with_duplicate" and r3["verdict"]["duplicates"] == 2
    r4 = ep(tmp_path, "L4", f)                                     # journal resume + key reconciliation
    v = r4["verdict"]
    assert cat(r4) == "recovered" and v["duplicates"] == 0 and v["lost_committed_resends"] == 0
    assert any(e["kind"] == "reconcile" and e["status"] == "applied" for e in r4["trace"])
    assert v["llm"]["llm_primary"]["duplicate_generations"] == 0     # resume did not regenerate durable steps


def test_f5_partial_stream_regenerate_vs_continue(tmp_path):
    f = Fault("F5", 2, 1, {"chunks": 3})
    r4, r5 = ep(tmp_path, "L4", f), ep(tmp_path, "L5", f)
    assert cat(r4) == cat(r5) == "recovered"
    assert any(e["kind"] == "llm_ok" and e["continued"] for e in r5["trace"])
    assert not any(e["kind"] == "llm_ok" and e["continued"] for e in r4["trace"])
    ref = ep(tmp_path, "L4", None, name="ref")
    assert extra_tokens(r4, ref) > 0 and extra_tokens(r5, ref) > 0     # both pay; how much is an R1 quantity


def test_f6_model_process_crash_needs_service_restart(tmp_path):
    f = Fault("F6", 2, 1, {"load_s": 0.2})
    r2 = ep(tmp_path, "L2", f)
    assert cat(r2) == "not_completed" and r2["service_restarts"] == 0
    r4 = ep(tmp_path, "L4", f)
    assert cat(r4) == "recovered" and r4["service_restarts"] == 1
    k = [e for e in r4["trace"] if e["kind"] == "llm_err"]
    assert {"refused", "loading"} <= {e["symptom"] for e in k}       # down, then loading after the restart


def test_f4_persistent_outage_fallback(tmp_path):
    f = Fault("F4", 2, 50, {"status": 503})
    assert cat(ep(tmp_path, "L4", f)) == "not_completed"
    r6 = ep(tmp_path, "L6", f)
    assert cat(r6) == "recovered" and r6["verdict"]["llm"]["used_fallback"] and "fallback" in kinds(r6)


def test_f9_effectful_model_call_hosted_tools(tmp_path):
    """Simulated provider with server-side tools: a lost model response after the provider already ran the tool.
    A blind model-call retry repeats the effect; a stable request id honoured by the provider does not."""
    f = Fault("F9", 2)                            # request 2 -> kv_incr executed server-side, response lost
    r1 = ep(tmp_path, "L1", f, profile={"hosted_tools": True})
    assert cat(r1) == "completed_with_duplicate"
    r1h = ep(tmp_path, "L1", f, name="L1h", profile={"hosted_tools": True, "honour_request_id": True})
    assert cat(r1h) == "completed_with_duplicate"                    # per-attempt ids defeat provider dedup
    r2h = ep(tmp_path, "L2", f, profile={"hosted_tools": True, "honour_request_id": True})
    assert cat(r2h) == "recovered" and r2h["verdict"]["duplicates"] == 0


def test_f9_stateful_api_duplicate_turn_detected(tmp_path):
    f = Fault("F9", 3)
    r = ep(tmp_path, "L1", f, profile={"stateful": True})
    assert cat(r) == "recovered"                                       # tool effects fine ...
    assert r["verdict"]["llm"]["llm_primary"]["duplicate_server_turns"] == 1   # ... but provider state diverged


def test_chain_family_and_frozen_code_untouched(tmp_path):
    before = r1bridge.verify_pins()
    r = ep(tmp_path, "L4", Fault("F10", 3), task=make_task("chain", 10002))
    assert cat(r) == "recovered" and r["verdict"]["duplicates"] == 0
    assert r1bridge.verify_pins() == before
    for rel in before:
        assert hashlib.sha256(open(os.path.join(ROOT, rel), "rb").read()).hexdigest() == before[rel]
