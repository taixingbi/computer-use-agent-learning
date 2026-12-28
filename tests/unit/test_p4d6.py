"""P4-D6 pure-Python pieces (no MLX): the frozen D2 / D3 rules (env6.fit_params), the D5 projection, the D7 version
bump (on a stand-in store), the widened gap grid and OFF-H in the calibration (sim6), and the claim-verdict map."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for d in ("p4d6", "p4d5", "p4d4", "p4d3"):
    sys.path.insert(0, os.path.join(HERE, "..", "..", "experiments", d))

import env6  # noqa: E402


def audit(points, t2k=1361.5, h0=9238.95):
    return {"kv_vs_length": [{"L": L, "kv_alloc_after_1_decode_mb": y} for L, y in points],
            "t2k_mb": t2k, "after_load": {"headroom_mb": h0}, "batched_ok": True}


def test_fit_rule_exact_and_rounding():
    p = env6.fit_params(audit([(512, 108.0), (1024, 180.0), (2048, 324.0), (4096, 612.0)]))
    assert (p["kv_a_mb"], p["kv_b_kib"]) == (36, 144)
    p2 = env6.fit_params(audit([(512, 108.3), (1024, 180.2), (2048, 324.1), (4096, 612.4)]))
    assert p2["kv_b_kib"] >= 144 and p2["kv_a_mb"] >= 36          # rounded up
    assert env6.kv_mb_est(8192, p) == 36 + 8192 * 144 / 1024


def test_budget_rule():
    p = env6.fit_params(audit([(512, 108.0), (1024, 180.0), (2048, 324.0), (4096, 612.0)]))
    assert p["b_h_mb"] == 1024 and p["off_h_runs"]
    # the P4-D5 gemma numbers (H0 ~ 8,490 MiB, T2k ~ 1,650 MiB) give 512: the rule reproduces D21's budget
    g = env6.fit_params(audit([(512, 32.0), (1024, 40.0), (2048, 56.0), (4096, 88.0)], t2k=1650.0, h0=8490.0))
    assert g["b_h_mb"] == 512 and not g["off_h_runs"]


def test_projection():
    assert env6.projected_ok(10000.0, 1000.0, 1361.5)
    assert not env6.projected_ok(6000.0, 100.0, 1361.5)              # 6000 - 1461.5 < 4608
    assert env6.projected_ok(5970.0, -500.0, 1361.5)                 # negative growth counts as 0


def test_recompute_bumps_version():
    class X:
        def __init__(self):
            self.version = 3

    class Base:
        def __init__(self):
            self.s = {"a": X()}

        def recompute(self, sid):
            return 0.5

    class FakeC5:
        Store5 = Base
    S6 = env6.make_store6(FakeC5)
    st = S6()
    assert st.recompute("a") == 0.5 and st.s["a"].version == 4
    assert env6.make_store6(type("F", (), {"Store5": S6})) is S6     # idempotent


def test_sim6_grid_and_offh():
    import sim6
    import sim5
    pols = sim6.install({"kv_a_mb": 36, "kv_b_kib": 144, "b_h_mb": 1024, "off_h_runs": True})
    assert sim5.GAPS[-1] == 12.0 and 8.0 in sim5.GAPS and "OFFH" in pols and sim5.POLS["OFFH"] == (None, 1024.0, True)


def test_verdict_map():
    import analyze6 as A
    G = {"kv_scaling": "GO", "static": "CONDITIONAL GO", "phase_d_entered": True,
         "offload_beats_recompute": {"result": False, "p95_hi_lt_1": True, "miss_mean_le_half": True,
                                     "restores_verified": True, "writes_le_3GB": False},
         "recovery_checks": {"R1": True, "R2": True}}
    v = A.verdicts("GO", G, {"ran": True, "result": "NO-GO"})
    assert v["C1/C2 allocator bound"] == "replicates"
    assert v["C4 KV not material under the bound"] == "reverses"
    assert v["C5 offload beats recompute"].startswith("partial")
    assert v["C6 verification necessary and sufficient"] == "replicates"
    assert v["C3 static is enough"] == "replicates"
    v2 = A.verdicts("NO-GO", dict(G, kv_scaling="NO-GO", phase_d_entered=False, static="NO-GO"), {"ran": False})
    assert v2["C1/C2 allocator bound"] == "reverses" and v2["C4 KV not material under the bound"] == "replicates"
    assert v2["C3 static is enough"] == "inconclusive"
    v3 = A.verdicts("GO", G, {"ran": False})
    assert v3["C3 static is enough"].startswith("inconclusive")
