"""LFR track (research/llm-failure-recovery): component tests. CPU-only, loopback, no model."""
import hashlib
import json
import os
import socket
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "research", "llm-failure-recovery"))

from lfr import r1bridge  # noqa: E402
from lfr.client import LLMClient, LLMError, RetryBudget, RetryPolicy  # noqa: E402
from lfr.faults import CLASSES, Fault, schedule  # noqa: E402
from lfr.mock_llm import MockLLMServer, read_log, reference_output  # noqa: E402
from lfr.tasks import FAMILIES, make_task  # noqa: E402

MSG = [{"role": "user", "content": "go"}]


def _srv(tmp_path, faults=(), plan=None, **kw):
    plan = plan or make_task("kv", 10001)["plan"]
    cfg = {"plan": plan, "faults": [f.to_dict() for f in faults], "logdir": str(tmp_path / "llm"), **kw}
    return MockLLMServer(cfg).start()


# ---- frozen Paper B code is pinned, never modified -----------------------------------------------------------------
def test_bridge_verifies_pinned_hashes():
    got = r1bridge.verify_pins()
    pins = json.load(open(os.path.join(ROOT, "results", "r2", "prerun_hashes.json")))["sha256"]
    for rel, h in got.items():
        assert h == pins[rel] == hashlib.sha256(open(os.path.join(ROOT, rel), "rb").read()).hexdigest()


def test_bridge_refuses_changed_code(monkeypatch):
    monkeypatch.setattr(r1bridge, "sha256", lambda p: "0" * 64)
    with pytest.raises(r1bridge.FrozenCodeChanged):
        r1bridge.verify_pins()


# ---- tasks and fault schedule ----------------------------------------------------------------------------------------
def test_task_namespaces_disjoint_from_paper_b():
    for fam in FAMILIES:
        make_task(fam, 10000)
    for bad in (1000, 2500, 3999, 4999, 9999):
        with pytest.raises(ValueError):
            make_task("kv", bad)
    with pytest.raises(ValueError):
        make_task("kv", 12000)                    # LFR-test is closed unless explicitly allowed
    make_task("kv", 12000, allow="LFR-test")


def test_tasks_deterministic_and_oracle_schema():
    for fam in FAMILIES:
        a, b = make_task(fam, 10007), make_task(fam, 10007)
        assert a == b and a["plan"] and set(a["expect"]) == {"effects", "state"}
        sigs = {r1bridge.toolserver.signature(s["tool"], s["args"]) for s in a["plan"]}
        assert set(a["expect"]["effects"]) <= sigs


def test_schedule_deterministic_and_in_range():
    for cls in list(CLASSES) + ["F9t"]:
        for seed in range(30):
            f = schedule(4, cls, seed)
            assert f == schedule(4, cls, seed)
            if cls in ("F10", "F9t"):
                assert 0 <= f.at < 4
            elif cls in ("F5", "F8"):
                assert 1 <= f.at <= 4
            else:
                assert 1 <= f.at <= 5
    assert Fault.from_dict(schedule(4, "F3", 1).to_dict()) == schedule(4, "F3", 1)


# ---- retry primitives -------------------------------------------------------------------------------------------------
def test_full_jitter_bounds_determinism_and_retry_after():
    p1, p2 = RetryPolicy(base_s=0.1, cap_s=0.4, seed=5), RetryPolicy(base_s=0.1, cap_s=0.4, seed=5)
    d1 = [p1.delay(i) for i in range(8)]
    assert d1 == [p2.delay(i) for i in range(8)]
    for i, d in enumerate(d1):
        assert 0 <= d <= min(0.4, 0.1 * 2 ** i)
    assert RetryPolicy(seed=1).delay(0, retry_after_s=0.3) >= 0.3
    assert RetryPolicy(seed=1, max_retry_after_s=1.0).delay(0, retry_after_s=60) <= 1.0


def test_retry_budget_throttles():
    b = RetryBudget(max_tokens=10, ratio=0.5)
    for _ in range(5):
        b.on_failure()
    assert not b.allow()
    b.on_success(); b.on_success()
    assert b.allow()


# ---- mock endpoint + client symptom classification -------------------------------------------------------------------
@pytest.mark.parametrize("stream", [True, False])
def test_fault_free_completion(tmp_path, stream):
    plan = make_task("kv", 10001)["plan"]
    s = _srv(tmp_path, plan=plan)
    try:
        c = LLMClient(s.url, stream=stream).complete(MSG, "r1")
        assert c.text == reference_output(plan, 0) and c.finish_reason == "stop" and c.usage["completion_tokens"] > 0
    finally:
        s.stop()


@pytest.mark.parametrize("cls,params,symptom", [
    ("F1", {}, "reset"), ("F2", {"hang_s": 0.6}, "timeout"), ("F3", {"retry_after_ms": 70}, "http429"),
    ("F4", {"status": 500}, "http5xx"), ("F4", {"status": 502, "upstream_done": True}, "http5xx"),
    ("F5", {"chunks": 2}, "partial"), ("F7", {"loading_s": 0.2}, "loading"), ("F9", {}, "reset")])
def test_symptoms(tmp_path, cls, params, symptom):
    s = _srv(tmp_path, [Fault(cls, 1, 1, params)])
    try:
        with pytest.raises(LLMError) as e:
            LLMClient(s.url, read_timeout_s=0.3).complete(MSG, "r1")
        assert e.value.symptom == symptom
        if cls == "F3":
            assert abs(e.value.retry_after_s - 0.07) < 1e-9
        if cls == "F5":
            assert e.value.partial_text == reference_output(s.cfg["plan"], 0)[:16]
        # second request is fault-free (one-shot), except while 'loading' lasts
        if cls != "F7":
            assert LLMClient(s.url).complete(MSG, "r2").finish_reason == "stop"
        log = read_log(str(tmp_path / "llm"))
        assert log[0]["fault"] == cls
        # ground truth the client cannot see: F9, F5 and gateway-502-after-upstream generated; F1/F2/F3 did not
        assert log[0]["generated"] == (cls in ("F9", "F5") or params.get("upstream_done", False))
    finally:
        s.stop()


def test_truncated_json_and_partial_body(tmp_path):
    s = _srv(tmp_path, [Fault("F8", 1), Fault("F5", 2)])
    try:
        c = LLMClient(s.url).complete(MSG)
        assert c.finish_reason == "length"
        with pytest.raises(ValueError):
            json.loads(c.text)
        with pytest.raises(LLMError) as e:
            LLMClient(s.url, stream=False).complete(MSG)
        assert e.value.symptom == "partial"
    finally:
        s.stop()


def test_refused_when_service_down():
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    with pytest.raises(LLMError) as e:
        LLMClient(f"http://127.0.0.1:{port}").complete(MSG)
    assert e.value.symptom == "refused"


def test_continuation_prefix(tmp_path):
    plan = make_task("kv", 10001)["plan"]
    s = _srv(tmp_path, plan=plan)
    try:
        full = reference_output(plan, 0)
        c = LLMClient(s.url).complete(MSG + [{"role": "assistant", "content": full[:10], "prefix": True}])
        assert full[:10] + c.text == full
    finally:
        s.stop()


def test_profile_request_id_and_stateful_turns(tmp_path):
    s = _srv(tmp_path, profile={"honour_request_id": True, "stateful": True})
    try:
        LLMClient(s.url).complete(MSG, "same"); LLMClient(s.url).complete(MSG, "same"); LLMClient(s.url).complete(MSG, "other")
        log = read_log(str(tmp_path / "llm"))
        assert [r["generated"] for r in log] == [True, False, True]
        conv = read_log(str(tmp_path / "llm"), "llm_conversation.jsonl")
        assert len(conv) == 2                             # the replayed request did not add a server-side turn
    finally:
        s.stop()


def test_health_reports_loading(tmp_path):
    import urllib.error
    import urllib.request
    s = _srv(tmp_path, loading_s_on_start=5)
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(s.url + "/health", timeout=1)
        assert e.value.code == 503
    finally:
        s.stop()


def test_proxy_injects_faults_in_front_of_upstream(tmp_path):
    from lfr.proxy import make_proxy
    plan = make_task("kv", 10001)["plan"]
    up = _srv(tmp_path, plan=plan)
    px = make_proxy(up.url, [Fault("F3", 1, 1, {"retry_after_ms": 10}).to_dict()], str(tmp_path / "px")).start()
    try:
        with pytest.raises(LLMError) as e:
            LLMClient(px.url).complete(MSG)
        assert e.value.symptom == "http429"
        c = LLMClient(px.url).complete(MSG)
        assert c.text == reference_output(plan, 0) and c.finish_reason == "stop"
        assert [r["outcome"] for r in read_log(str(tmp_path / "px"))] == ["429", "ok"]
        assert len(read_log(str(tmp_path / "llm"))) == 1        # the 429 never reached the upstream
    finally:
        px.stop(); up.stop()
