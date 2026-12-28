"""LFR tier M runner: design checks (Amendment 1) and a tiny end-to-end run on LFR-cal seeds. CPU-only."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "research", "llm-failure-recovery"))

from lfr import r1m  # noqa: E402


def test_points_distinct_deterministic_in_range():
    for cls in r1m.CLASS_ORDER:
        for n in (3, 4, 6):
            for seed in range(12000, 12015):
                p = r1m.points(n, cls, seed)
                assert p == r1m.points(n, cls, seed) and len(set(p)) == 2
                assert set(p) <= set(r1m.point_range(n, cls))


def test_block_sizes_match_protocol():
    tr = r1m.triples("test", {"P", "S1", "S2"})
    by = {b: [t for t in tr if t["block"] == b] for b in ("P", "S1", "S2")}
    nb = len(r1m.BASELINE_ORDER)
    assert len(by["P"]) * nb == 10560 + 480
    assert len(by["S1"]) * nb == 2880
    assert len(by["S2"]) * nb == 2880 + 1440
    assert len({t["triple"] for t in tr}) == len(tr)
    assert all(12000 <= t["seed"] <= 12014 for t in tr)
    assert r1m.triples("test", {"P"}) == r1m.triples("test", {"P"})          # fixed shuffled order


def test_faults_for_blocks():
    f = r1m.make_fault("F4g", 2)
    assert f.cls == "F4" and f.params == {"status": 502, "upstream_done": True}
    assert r1m.make_fault("F6", 1).params["load_s"] == 0.2
    assert r1m.make_fault("F3", 1, 6).repeat == 6


def test_recovery_latency_definition():
    ev = [{"kind": "start"}, {"kind": "llm_ok"}, {"kind": "llm_err"}, {"kind": "backoff"}, {"kind": "llm_ok"}]
    tm = [{"t": 0.0}, {"t": 0.1}, {"t": 0.2}, {"t": 0.25}, {"t": 0.5}]
    assert abs(r1m.recovery_latency(ev, tm) - 0.3) < 1e-9
    ev2 = [{"kind": "agent_crash"}, {"kind": "reconcile", "status": "absent"}, {"kind": "reconcile", "status": "applied"}]
    assert abs(r1m.recovery_latency(ev2, [{"t": 1.0}, {"t": 1.5}, {"t": 2.0}]) - 1.0) < 1e-9
    assert r1m.recovery_latency([{"kind": "llm_ok"}], [{"t": 0}]) is None


def test_tiny_end_to_end_run(tmp_path):
    tr = [t for t in r1m.triples("cal", {"P", "S2"}) if t["cls"] in ("F9t", "F4g")][:2]
    r1m._worker(0, tr, str(tmp_path), {"connect_timeout_s": 0.5, "read_timeout_s": 0.4})
    recs = [json.loads(x) for x in open(tmp_path / "episodes.w0.jsonl")]
    assert len(recs) == 2 * len(r1m.BASELINE_ORDER)
    assert all(r["status"] != "harness_error" for r in recs)
    assert {r["baseline"] for r in recs} == set(r1m.BASELINE_ORDER)
    # resumable: a second call adds nothing
    r1m._worker(0, tr, str(tmp_path), {"connect_timeout_s": 0.5, "read_timeout_s": 0.4})
    assert len(open(tmp_path / "episodes.w0.jsonl").readlines()) == len(recs)
