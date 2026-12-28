"""Unit tests for the P4-B design-time simulator (no LLM requests)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("p4b_feas", ROOT / "experiments" / "p4b" / "feasibility.py")
F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)


def test_patterns():
    assert F.pattern("SEQ", 2) == [0, 0, 0, 0, 1, 1, 1, 1]
    assert F.pattern("RR", 2) == [0, 1, 0, 1, 0, 1, 0, 1]
    assert F.pattern("BURST", 2) == [0, 0, 1, 1, 0, 0, 1, 1]
    z = F.pattern("ZIPF", 4)
    assert len(z) == 16 and z == F.pattern("ZIPF", 4)          # deterministic, N*K draws


def test_iso_and_small_cells_fully_resident():
    res, t = F.simulate([(2048, 1, "ISO"), (2048, 2, "RR")])
    rv = [r for r in res if r["revisit"]]
    assert rv and all(r["cached"] == r["expected"] == 1792 for r in rv)
    assert t["n_blocks"] >= 1 and t["wall_s"] >= t["active_s"]


def test_rr_cliff_at_8k():
    res, _ = F.simulate([(8192, 16, "RR")])
    rv = [r for r in res if r["revisit"]]
    assert all(r["cached"] == 0 for r in rv)                    # working set far beyond the frozen budget
