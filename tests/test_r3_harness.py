"""Paper B R3: CPU-only checks of the event-triggered recovery harness (no model load; small real allocations)."""
import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
R3 = ROOT / "experiments" / "r3"
R1 = ROOT / "experiments" / "r1"
sys.path.insert(0, str(R3))
sys.path.insert(0, str(R1))
import r3_run as R  # noqa: E402


# ---------------------------------------------------------------- trigger arithmetic and schedule
def test_next_target_moves_by_headroom_error_in_64_mib_steps():
    tgt, d = R.next_target(1000.0, R.T_SET + 1000.0)
    assert d == 1000.0 and tgt == R.round64(2000.0)
    tgt, d = R.next_target(1000.0, R.T_SET - 300.0)
    assert d == -300.0 and tgt == R.round64(700.0)
    assert R.next_target(100.0, R.T_SET - 5000.0)[0] == 0.0           # never negative
    assert R.next_target(R.CAP, R.T_SET + 5000.0)[0] == R.CAP           # never above the cap
    assert all(R.next_target(h, x)[0] % 64 == 0 for h in (0, 100, 1000) for x in (7000, 9000, 11111))


def test_band():
    assert R.in_band(R.T_LO) and R.in_band(R.T_HI) and R.in_band(R.T_SET)
    assert not R.in_band(R.T_LO - 1) and not R.in_band(R.T_HI + 1)
    assert R.T_LO - 1698 > R.GUARD          # predicted recompute low stays above the 4 GiB guard at the band floor


def test_schedule_is_deterministic_paired_and_namespaced():
    a, b = R.make_schedule(), R.make_schedule()
    assert json.dumps(a) == json.dumps(b)
    cells = a["confirm"]
    assert len(cells) == 18 and a["n_confirm_episodes"] == 72
    for c in cells:
        assert sorted(map(tuple, c["order"])) == sorted(R.RUNS)          # every cell: B5/B6 x CTRL/CON once
        assert 5000 <= c["seed"] <= 5899
        assert c["point"] in R.POINTS
    pos = {tuple(r): [0] * 4 for r in R.RUNS}
    for c in cells:
        for i, r in enumerate(c["order"]):
            pos[tuple(r)][i] += 1
    assert all(min(v) >= 4 and max(v) <= 5 for v in pos.values())     # order balanced over positions
    assert {(c["family"], c["seed"]) for c in cells} == {(e["family"], e["seed"]) for e in a["eligibility"]}
    assert all(5900 <= c["seed"] <= 5999 for c in a["pilot"]) and 5900 <= a["warmup"]["seed"] <= 5999


def test_tasks_namespace_extension_does_not_open_reserved_ranges():
    import tasks as TK
    with pytest.raises(ValueError):
        TK.make_task("kv", 4000, allow="R3")
    with pytest.raises(ValueError):
        TK.make_task("kv", 3000, allow="R3")
    t = R.make_task("kv", 5001, "R3")
    assert t["context_pad_words"] == 3000 and t["seed"] == 5001


def _rec(att, aborted=None, bnd=None):
    return {"attempts": att, "aborted": aborted, "boundary": bnd}


def test_classify():
    ok_b = {"trigger_ok": True}
    k0 = {"status": "killed", "rc": -9}
    fin = {"status": "finished", "rc": 0}
    assert R.classify(_rec([k0, fin], bnd=ok_b)) == "valid"
    assert R.classify(_rec([k0, fin], bnd={"trigger_ok": False})) == "invalid_trigger"
    assert R.classify(_rec([k0, {"status": "safety_stop", "rc": 76}], bnd=ok_b)) == "safety_limited"
    assert R.classify(_rec([k0, fin], aborted="headroom 4000 < guard 4096", bnd=ok_b)) == "safety_limited"
    assert R.classify(_rec([k0, fin], aborted="thermal level 2", bnd=ok_b)) == "aborted"
    r = _rec([k0, fin], aborted="stressor exited unexpectedly (rc 3)", bnd=ok_b)
    r["min_headroom_after_ready_mb"] = 4300.0
    assert R.classify(r) == "safety_limited"                                    # stressor self-release near the floor
    r["min_headroom_after_ready_mb"] = 6000.0
    assert R.classify(r) == "aborted"                                           # an anomaly, not memory
    assert R.classify(_rec([fin], bnd=None)) == "invalid_harness"                # fault did not interrupt attempt 0
    assert R.classify(_rec([k0, {"status": "barrier_timeout", "rc": 77}], bnd=ok_b)) == "invalid_harness"
    assert R.classify(_rec([k0, fin], bnd=None)) == "invalid_harness"
    assert R.classify(_rec([fin]), kind="elig") == "ran"


# ---------------------------------------------------------------- agent3 barrier
BARRIER_SCRIPT = textwrap.dedent("""
    import json, os, sys, time
    sys.path.insert(0, {r3!r}); sys.path.insert(0, {r1!r})
    import agent3
    class Mx:
        def get_active_memory(self): return 5 * 2**30
    class S:
        @staticmethod
        def sample(mx=None): return {{"headroom_mb": 9876.0}}
    class P: mx, S = Mx(), S
    class Ag:
        attempt = 1
        def __init__(self): self.evs = []
        def ev(self, n, **k): self.evs.append(n)
        def write_rec(self, s): open(os.path.join({d!r}, "status"), "w").write(s)
    a = Ag()
    go = agent3.barrier(P(), a, {d!r}, float(sys.argv[1]))
    print(json.dumps({{"go": go, "evs": a.evs}}))
""")


def _barrier_proc(tmp_path, timeout):
    script = tmp_path / "b.py"
    script.write_text(BARRIER_SCRIPT.format(r3=str(R3), r1=str(R1), d=str(tmp_path)))
    return subprocess.Popen([sys.executable, str(script), str(timeout)], stdout=subprocess.PIPE, text=True)


def test_barrier_waits_for_go(tmp_path):
    p = _barrier_proc(tmp_path, 20)
    ready = tmp_path / "ready.json"
    for _ in range(200):
        if ready.exists():
            break
        time.sleep(0.05)
    r = json.loads(ready.read_text())
    assert r["headroom_mb"] == 9876.0 and r["attempt"] == 1
    time.sleep(0.5)
    assert p.poll() is None                                   # still waiting
    (tmp_path / "go.json").write_text(json.dumps({"t": time.time(), "condition": "CON", "trigger_ok": True}))
    out, _ = p.communicate(timeout=10)
    d = json.loads(out)
    assert d["go"]["condition"] == "CON" and d["evs"] == ["r3_boundary_ready", "r3_go"]


def test_barrier_timeout_exits_77(tmp_path):
    p = _barrier_proc(tmp_path, 0.5)
    p.communicate(timeout=10)
    assert p.returncode == 77 and (tmp_path / "status").read_text() == "barrier_timeout"


def test_install_runs_barrier_once_then_original(monkeypatch, tmp_path):
    import agent3
    agent3.install(); agent3.install()                        # idempotent
    import llm_policy as LP
    calls = []
    monkeypatch.setattr(agent3, "barrier", lambda pol, ag, d, t: calls.append(d))

    class Mx:
        def reset_peak_memory(self): calls.append("reset")
        def get_active_memory(self): return 0
    pol = LP.LLMPolicy.__new__(LP.LLMPolicy)
    pol.mx = Mx()
    pol.S = type("S", (), {"sample": staticmethod(lambda mx=None: {"headroom_mb": 1.0})})
    pol._r3 = {"agent": None, "dir": str(tmp_path), "pending": True, "timeout": 1}
    pol.mem_before_op(); pol.mem_before_op()
    assert calls == [str(tmp_path), "reset", "reset"]          # barrier only before the first operation


def test_recover_sets_barrier_only_with_env(monkeypatch):
    import agent3
    agent3.install()
    import agent as A
    seen = {}

    class Fake:
        llm = type("L", (), {})()
    f = Fake()
    monkeypatch.delenv("R3_BARRIER_DIR", raising=False)
    monkeypatch.setattr(A.Agent, "recover", A.Agent.recover)   # patched wrapper; stop before the original body
    try:
        A.Agent.recover(f)
    except Exception:  # noqa: BLE001  (the original body needs a full agent)
        pass
    seen["without"] = hasattr(f.llm, "_r3")
    monkeypatch.setenv("R3_BARRIER_DIR", "/x")
    try:
        A.Agent.recover(f)
    except Exception:  # noqa: BLE001
        pass
    assert seen["without"] is False and f.llm._r3["pending"] is True and f.llm._r3["dir"] == "/x"


# ---------------------------------------------------------------- frozen recovery invariants (scripted, no model)
@pytest.mark.parametrize("strategy", ["B5", "B6"])
@pytest.mark.parametrize("point", ["post_durable", "post_effect_pre_ack"])
@pytest.mark.parametrize("family", ["outbox", "kv", "file"])
def test_b5_b6_recover_without_duplicates_at_r3_points(tmp_path, strategy, point, family):
    from driver import episode
    import tasks as TK
    t = TK.make_task(family, 1900)
    r = episode(t, strategy, str(tmp_path / "ep"), fault=R.kill_fault(point))
    v = r["verdict"]
    assert r["attempt_status"][0][1] == -9                    # the fault interrupted attempt 0
    assert v["category"] == "recovered" and v["duplicates"] == 0 and v["lost_committed_resends"] == 0


def test_positive_control_no_keys_duplicates(tmp_path):
    from driver import episode
    import tasks as TK
    t = TK.make_task("outbox", 1901)
    r = episode(t, "B4", str(tmp_path / "ep"), fault=R.kill_fault("post_effect_pre_ack"))
    assert r["verdict"]["duplicates"] >= 1                     # the judge sees duplicates when they happen


# ---------------------------------------------------------------- series safety paths (small real allocations)
@pytest.fixture
def series(tmp_path, monkeypatch):
    S = R.Series(str(tmp_path), "test")
    yield S
    S.release(); S.halt.set()


def test_unexpected_stressor_exit_aborts(series, tmp_path):
    series.start_stressor(str(tmp_path))
    assert series.alive() and series.abort_reason is None
    os.kill(series.stressor.pid, 9)
    for _ in range(40):
        if series.abort_reason:
            break
        time.sleep(0.1)
    assert "stressor exited unexpectedly" in (series.abort_reason or "")


def test_release_is_not_an_abort(series, tmp_path):
    series.start_stressor(str(tmp_path))
    series.send(target_mb=128)
    for _ in range(50):
        if series.held >= 128:
            break
        time.sleep(0.1)
    assert series.held == 128, [e for e in series.ep_events if e.get("event") != "status"][-6:]
    r = series.release()
    time.sleep(0.6)
    assert r["rc"] == 0 and r["stressor_pid_alive_after"] is False and series.abort_reason is None


def test_ctrl_boundary_needs_stable_samples(series, tmp_path):
    t = time.time()
    b = series.boundary("CTRL", str(tmp_path))
    assert b["trigger_ok"] and len(b["window_mb"]) == R.STABLE_N and b["wait_s"] >= 0.75
    assert time.time() - t < 5


def test_con_boundary_reaches_band_with_small_allocation(series, tmp_path, monkeypatch):
    time.sleep(1.5)
    h = series.samples_since(0)[-1]["headroom_mb"]
    monkeypatch.setattr(R, "T_SET", h - 512.0); monkeypatch.setattr(R, "T_LO", h - 768.0)
    monkeypatch.setattr(R, "T_HI", h - 256.0)                    # current headroom is above the band
    b = series.boundary("CON", str(tmp_path))
    assert b["trigger_ok"], b
    assert 128 <= b["held_go_mb"] <= 1088 and all(R.T_LO <= x <= R.T_HI for x in b["window_mb"])
    r = series.release()
    assert r["rc"] == 0 and series.abort_reason is None


# ---------------------------------------------------------------- frozen analysis rules
def test_analysis_rules():
    import analyze_r3 as AN
    assert AN.wilson(0, 18)[3] == 0.0 and AN.wilson(18, 18)[2] == 1.0
    b = AN.boot_median_ratio([1.5] * 10)
    assert abs(b["median"] - 1.5) < 1e-9 and abs(b["ci"][0] - 1.5) < 1e-9
    assert AN.material(b) and not AN.material(AN.boot_median_ratio([1.0, 1.02, 0.98, 1.01, 0.99]))
    assert AN.material(AN.boot_median_ratio([0.5] * 6))                       # mirror image counts
    assert AN.boot_median_ratio([1.3, 1.4])["ci"] is None                     # fewer than 3 cells: no CI
    a = AN.boot_median_ratio([1.1, 1.3, 1.25, 1.4, 1.22]); b2 = AN.boot_median_ratio([1.1, 1.3, 1.25, 1.4, 1.22])
    assert a == b2                                                             # deterministic bootstrap
