"""P4-B safety guards: every guard stops the runner through the real code path (Amendment 3 section 4).

The real Session.one / verify_cell / reset_cache, the real P4-B Guards, the real Runner.checks() of the P3-L runner
and the real monitor.SafetyGuard are used. Only the OS readers (pressure, memory, swap, power, thermal), the
LM Studio CLI and the request dispatch are replaced by fakes. No model is loaded and no request is sent.
"""
import importlib.util
import json
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


RB = _load("p4b_run_guards_t", ROOT / "experiments/p4b/run.py")
P4A, TS = RB._live()
DEV = P4A.DEV
mon = DEV.mon
SAFETY = {"max_pressure_level": 2, "abort_on_sustained_warn_s": 30, "min_available_fraction": 0.10, "max_swap_growth_mb": 2048}


class World:
    """Fake OS state read by the real guards."""
    def __init__(self):
        self.pressure, self.avail_frac, self.swap_mb = 1, 0.5, 1000.0
        self.power, self.battery = "AC Power", 100
        self.thermal = 0
        self.lms_ps = [dict(x) for x in RB.EXPECTED_RUNTIME]
        self.dispatched = 0


@pytest.fixture
def S(monkeypatch, tmp_path):
    w = World()
    monkeypatch.setattr(mon, "pressure_level", lambda: w.pressure)
    monkeypatch.setattr(mon, "swap_used_mb", lambda: w.swap_mb)
    monkeypatch.setattr(mon.psutil, "virtual_memory", lambda: types.SimpleNamespace(available=w.avail_frac * 100, total=100))
    monkeypatch.setattr(mon, "power_state", lambda: {"power_source": w.power, "battery_pct": w.battery})
    monkeypatch.setattr(mon, "adapter_watts", lambda: None)
    monkeypatch.setattr(mon, "low_power_mode", lambda: 0)
    monkeypatch.setattr(RB, "lms_json", lambda: w.lms_ps)
    monkeypatch.setattr(RB.time, "sleep", lambda s: None)

    marks = []
    run = types.SimpleNamespace(power0="AC Power", save=lambda *a, **k: None, guard=mon.SafetyGuard(SAFETY),
                                sampler=types.SimpleNamespace(state={"inflight": 0}), tok=None,
                                raw_path=tmp_path / "raw.jsonl", rows=[])
    run.checks = types.MethodType(DEV.Runner.checks, run)          # the real Runner.checks()

    def probe(content, m):
        w.dispatched += 1
        t = time.time()
        return {"ttft_probe_s": 0.3, "e2e_s": 0.3, "wall_start": t, "wall_end": t + 0.3, "prompt_tokens": 10,
                "local_prompt_tokens": 10, "prompt_token_match": True}
    run.probe = probe
    run.send = lambda content, m: (probe(content, m), None)
    run.write = lambda row: run.rows.append(row)
    RUNfake = types.SimpleNamespace(
        P3R=types.SimpleNamespace(render=lambda tok, c: [1] * 10, LCL=types.SimpleNamespace(annotate=None)),
        lms=lambda *a: "ok", MODEL=P4A.MODEL, CTX=P4A.CTX)
    s = RB.Session.__new__(RB.Session)
    s.RUN, s.run, s.out = RUNfake, run, tmp_path
    s.ph = types.SimpleNamespace(mark=lambda *a, **k: marks.append((a, k)))
    s.clk = TS.Clock()
    s.block, s.block_t0, s.n_req, s.require_runtime = 0, time.time(), 0, True
    clock = {"now": time.time()}
    s.g = RB.Guards(s.ph.mark, 45 * 60, thermal=lambda: w.thermal, swap=lambda: w.swap_mb, now=lambda: clock["now"],
                    extra=run.checks)
    s.w, s.marks, s.clock = w, marks, clock
    return s


def _stops(S, match):
    with pytest.raises(SystemExit, match=match):
        S.one("session", "x", {"cell": "L4K-N8-RR", "rep": 1, "mode": "dev-cb"})
    assert S.w.dispatched == 0                                      # stopped before the request was sent


def test_baseline_request_passes_all_guards(S):
    row, _ = S.one("session", "x", {})
    assert row is not None and S.w.dispatched == 1 and S.g.n_extra == S.g.n_checks == 1


def test_memory_pressure_stops(S):
    S.w.pressure = 4
    _stops(S, "SAFETY ABORT: memory pressure level 4")


def test_available_memory_stops(S):
    S.w.avail_frac = 0.05
    _stops(S, "SAFETY ABORT: available memory")


def test_swap_growth_stops_safetyguard(S):
    S.g.swap = None                                                 # isolate the SafetyGuard limit (2048 MB)
    S.w.swap_mb += 3000
    _stops(S, "SAFETY ABORT: swap grew")


def test_swap_growth_stops_p4b_guard(S):
    S.w.swap_mb += 600                                              # > 512 MB P4-B limit, < 2048 MB SafetyGuard limit
    _stops(S, "swap_growth")


def test_power_source_change_stops(S):
    S.w.power, S.w.battery = "Battery Power", 90
    _stops(S, "PAUSED: power source changed")


def test_battery_policy_stops(S):
    S.run.power0 = "Battery Power"                                  # a run that started on battery
    S.w.power, S.w.battery = "Battery Power", 5
    _stops(S, "PAUSED: battery 5%")


def test_thermal_critical_stops(S):
    S.w.thermal = 3
    _stops(S, "thermal_critical")


def test_thermal_serious_twice_stops(S):
    S.w.thermal = 2
    S.one("session", "x", {})                                       # first serious reading: allowed
    with pytest.raises(SystemExit, match="thermal_serious_twice"):
        S.one("session", "x", {})


def test_duration_limit_stops(S):
    S.clock["now"] += 45 * 60 + 1
    _stops(S, "elapsed_cap")


def test_system_sleep_stops(S):
    orig = S.run.probe

    def slept(content, m):
        r = orig(content, m); r["wall_end"] = r["wall_start"] + 60; return r
    S.run.probe = slept
    with pytest.raises(SystemExit, match="system_sleep"):
        S.one("session", "x", {})


def _cell_rows(S, aligned=True):
    S.run.raw_path.write_text("\n".join(json.dumps({"cell": "L4K-N8-RR", "rep": 1, "mode": "dev-cb", "kind": "session",
                                                    "req_n": i, "wall_start": time.time() + i, "prompt_token_match": True})
                                        for i in range(4)) + "\n")
    S.RUN.P3R.LCL.annotate = lambda rows: ([{**r, "rt_cached": (0 if aligned or i < 3 else None)} for i, r in enumerate(rows)],
                                           {"offset_h": 0.0})


def test_model_configuration_stops_after_cell(S):
    _cell_rows(S)
    S.w.lms_ps = [{**S.w.lms_ps[0], "contextLength": 8192}, S.w.lms_ps[1]]
    with pytest.raises(SystemExit, match="unexpected_runtime"):
        S.verify_cell({"cell": "L4K-N8-RR", "rep": 1, "mode": "dev-cb"})


def test_model_configuration_stops_after_reset(S):
    S.w.lms_ps = [{"identifier": "qwen/qwen3-vl-8b", "modelKey": "qwen/qwen3-vl-8b", "type": "llm", "contextLength": 8192, "parallel": 4}]
    with pytest.raises(SystemExit, match="unexpected_runtime"):
        S.reset_cache()


def test_server_log_matching_stops(S):
    _cell_rows(S, aligned=False)
    with pytest.raises(SystemExit, match="log_match_failed"):
        S.verify_cell({"cell": "L4K-N8-RR", "rep": 1, "mode": "dev-cb"})
    ck = json.loads((S.out / "checkpoint.json").read_text())
    assert ck[-1]["verified"] is False and ck[-1]["failed_req_n"] == [3]


def test_verified_cell_is_checkpointed(S):
    _cell_rows(S)
    S.verify_cell({"cell": "L4K-N8-RR", "rep": 1, "mode": "dev-cb"})
    ck = json.loads((S.out / "checkpoint.json").read_text())
    assert ck[-1]["verified"] is True and ck[-1]["aligned"] == 4


@pytest.mark.parametrize("sentinel_on", [True, False])
def test_end_of_block_sentinel_sequence(S, monkeypatch, sentinel_on):
    """Amendment 3: per block, warm-up -> measured session requests -> sentinel (ON only); no sentinel before them."""
    S.sentinel_pos, S.cool_pk, S.block_t0 = "end", 0.5, None
    S.RUN.O = types.SimpleNamespace(thermal_state=lambda: S.w.thermal, display_asleep=lambda: False)
    S.first_pending = False
    S.warmup_prompt = lambda: "w"; S.sentinel_prompt = lambda: "s"
    S.session_prefix = lambda sid, L, k: f"p{k}"; S.turn_prompt = lambda prefix, L: prefix + "q"
    t = {"now": 0.0}
    monkeypatch.setattr(RB.time, "time", lambda: t["now"])
    orig = S.one

    def one(kind, content, meta, stream=False):
        t["now"] += 7.0                                            # each request advances the clock: 50 s blocks -> several blocks
        return orig(kind, content, meta, stream)
    S.one = one
    S.run_cell((4096, 8, "RR"), 1, "dev-cb", force_new_block=True, sentinel_on=sentinel_on, close_block=True)
    kinds = [r["kind"] for r in S.run.rows]
    blocks = {}
    for r in S.run.rows:
        blocks.setdefault(r["block"], []).append(r["kind"])
    assert len(blocks) >= 2 and kinds.count("session") == 32
    for b, ks in blocks.items():
        assert ks[0] == "warmup"
        if sentinel_on:
            assert ks[-1] == "sentinel" and ks.count("sentinel") == 1 and set(ks[1:-1]) == {"session"}
        else:
            assert "sentinel" not in ks and set(ks[1:]) == {"session"}
    assert all(r.get("sentinel_pos") == "end" for r in S.run.rows if r["kind"] == "sentinel")
