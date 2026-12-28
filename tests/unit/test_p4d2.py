"""P4-D2 unit tests: detectors, labelling and evaluation on synthetic sample streams (no MLX, no OS calls)."""
import importlib.util
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


DT = _load("p4d2_detect", "experiments/p4d2/detect.py")

SUS = {"signal": "external_mb", "win": 8, "skew_max": 64.0, "t_on": 800.0, "t_off": 400.0, "k_on": 6,
       "k_off": 8, "tau_s": 60.0, "floor": 0.25}


def stream(ext, held=None, seg="x", skew=0.0, pressure=1, headroom=None):
    rows = []
    for i, e in enumerate(ext):
        h = held[i] if held else 0.0
        rows.append({"t": 1000 + 0.25 * i, "external_mb": e, "headroom_mb": headroom[i] if headroom else 6000.0,
                     "anon_mb": e, "used_nr_mb": e, "swap_mb": 100.0, "pressure": pressure, "skew_mb": skew,
                     "co_held_mb": h, "co_target_mb": h, "seg": "warm" if i < 8 else seg})
    return rows


def test_sustained_ignores_single_spikes():
    ext = [5000.0] * 200
    for i in range(20, 200, 10):
        ext[i] = 6500.0                         # isolated 1.5 GB spikes: median filter removes them
    on, _, _ = DT.run_detector("sustained", SUS, stream(ext))
    assert not any(on)


def test_sustained_detects_and_recovers_with_hysteresis():
    ext = [5000.0] * 40 + [6500.0] * 80 + [5000.0] * 80
    held = [0.0] * 40 + [1536.0] * 80 + [0.0] * 80
    rows = stream(ext, held)
    on, fr, _ = DT.run_detector("sustained", SUS, rows)
    first = on.index(True)
    assert 40 <= first <= 40 + 6 + 8           # within k_on + median window
    assert all(on[first:120])                  # stays on for the whole hold (baseline frozen while on)
    assert not any(on[150:])                   # off after k_off samples below t_off
    r = DT.evaluate(rows, on, fr)
    assert r["event_tpr"] == 1.0 and r["false_episodes"] == 0


def test_sustained_absorbs_slow_drift():
    ext = [5000.0 + 2.0 * i for i in range(480)]   # +8 MB/s for 120 s (background drift), no co-tenant
    on, _, _ = DT.run_detector("sustained", {**SUS, "tau_s": 20.0}, stream(ext))
    assert not any(on)


def test_skewed_samples_are_dropped():
    ext = [5000.0] * 200
    rows = stream(ext)
    for i in range(30, 200, 2):
        rows[i]["external_mb"] = 7000.0
        rows[i]["skew_mb"] = 500.0             # our own footprint moved during these samples
    on, _, _ = DT.run_detector("sustained", SUS, rows)
    assert not any(on)


def test_d1_rule_matches_p4d1_formula():
    rows = stream([5000.0] * 8 + [6024.0] * 30)
    on, fr, _ = DT.run_detector("D1_external", None, rows)
    assert abs(fr[-1] - 0.5) < 1e-9            # loss 1024 / 2048 -> 0.5
    assert on[-1]


def test_headroom_hysteresis():
    hr = [6000.0] * 20 + [2500.0] * 10 + [3200.0] * 10 + [4200.0] * 10
    on, _, _ = DT.run_detector("headroom", {"h_on": 3000.0, "h_off": 4000.0}, stream([0.0] * 50, headroom=hr))
    assert not on[19] and on[20] and on[35] and not on[45]


def test_labels_exclude_release_tail():
    held = [0.0] * 20 + [2048.0] * 20 + [0.0] * 40
    rows = stream([0.0] * 80, held)
    lab = DT.labels(rows)
    assert lab[5] is None and lab[25] == 1 and lab[41] is None and lab[70] == 0


def test_combined_or_of_parts():
    rows = stream([5000.0] * 60, headroom=[6000.0] * 30 + [1000.0] * 30)
    p = {"sustained": SUS, "h_crit": 1500.0, "h_crit_off": 2000.0}
    on, _, _ = DT.run_detector("combined", p, rows)
    assert not any(on[:30]) and all(on[30:])


def test_relabel_interp_ramps_between_command_and_ack():
    rows = stream([0.0] * 40)
    for i, r in enumerate(rows):
        r["co_target_mb"] = 2048.0 if 10 <= i < 30 else 0.0
    t_cmd, t_ack = rows[10]["t"], rows[18]["t"]           # 2 s ramp
    ev = [{"event": "reached", "t": t_ack, "target_mb": 2048.0, "held_mb": 2048},
          {"event": "reached", "t": rows[34]["t"], "target_mb": 0.0, "held_mb": 0}]
    DT.relabel_interp(rows, ev)
    assert rows[9]["co_held_mb"] == 0.0
    assert abs(rows[14]["co_held_mb"] - 1024.0) < 1e-6    # halfway through the ramp
    assert rows[20]["co_held_mb"] == 2048.0
    assert 0.0 < rows[32]["co_held_mb"] < 2048.0 and rows[36]["co_held_mb"] == 0.0
