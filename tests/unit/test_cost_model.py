import numpy as np

from adaptive_memory.runtime.cost_model import CostModel, errors


def synth(a=0.3, b=6e-4, c=1e-8, n=60, noise=0.0, seed=0):
    rng = np.random.default_rng(seed)
    U = rng.integers(0, 16384, n)
    y = a + b * U + c * U ** 2 + rng.normal(0, noise, n)
    return U, y


def test_fit_recovers_parameters():
    U, y = synth()
    m = CostModel.fit("d", U, y)
    assert abs(m.a - 0.3) < 1e-6 and abs(m.b - 6e-4) < 1e-9 and abs(m.c - 1e-8) < 1e-12


def test_negative_curvature_clamped():
    U = np.array([0, 4000, 8000, 16000.0])
    y = 0.2 + 1e-3 * U - 1e-8 * U ** 2
    m = CostModel.fit("d", U, y)
    assert m.c == 0.0 and m.b > 0


def test_recalibration_fixes_scale():
    U, y = synth()
    src = CostModel.fit("src", U, y)
    U2, y2 = synth(a=0.5, b=12e-4, c=2e-8, seed=1)
    zero_shot = errors([src.predict(int(u)) for u in U2], y2)["mape"]
    rec = src.recalibrate("dst", U2[:6], y2[:6])
    recal = errors([rec.predict(int(u)) for u in U2], y2)["mape"]
    assert recal < 0.01 < zero_shot


def test_budget_and_prefix():
    m = CostModel("d", 0.3, 6e-4, 0.0, 1, 0.0)
    assert m.predict(16384, 16384) == 0.3
    assert abs(m.predict(16384, 8192) - (0.3 + 6e-4 * 8192)) < 1e-9
    assert m.feasible_uncached_budget(2.0) == int(1.7 / 6e-4)
    assert m.feasible_uncached_budget(0.1) == 0


def test_drift_uses_only_large_recent_requests():
    m = CostModel("d", 0.3, 6e-4, 0.0, 1, 0.0)
    assert m.drift_from([(16384, 0, 0.3 + 1.5 * 6e-4 * 16384), (100, 0, 5.0)]) == 1.5
    assert m.drift_from([(100, 0, 9.0)]) == 1.0


def test_estimate_risk():
    m = CostModel("d", 0.3, 6e-4, 0.0, 1, 0.0)
    e = m.estimate(prompt_tokens=16384, common_prefix_tokens=0, memory_tokens=4000, pressure_level=2)
    assert e["risk"] == "high"
    e = m.estimate(prompt_tokens=16384, common_prefix_tokens=0, memory_tokens=4000, ttft_target_s=2.0)
    assert e["risk"] == "medium" and e["feasible_uncached_budget"] < 16384
    e = m.estimate(prompt_tokens=2000, common_prefix_tokens=1500, memory_tokens=300)
    assert e["risk"] == "low"


def test_degenerate_design_rejected():
    import pytest
    with pytest.raises(ValueError):
        CostModel.fit("d", [16384] * 10, [9.0] * 10)
