"""P2-G: cache-state estimators, runtime-log alignment and the cached-cost model (synthetic inputs only)."""
from pathlib import Path

import numpy as np

from adaptive_memory.runtime import lms_cache_log as L
from adaptive_memory.runtime.cache_state import (CHUNK, ChunkLRUEstimator, PrevRequestEstimator,
                                                 RecordLRUEstimator, chunk_keys, key_hex)
from adaptive_memory.runtime.cost_model import CachedCostModel


def ids(seed, n):
    rng = np.random.default_rng(seed)
    return rng.integers(10, 50_000, n).tolist()


def keys(x):
    return chunk_keys(x, (len(x) - 1) // CHUNK)


def test_chunk_keys_are_prefix_chained():
    a = ids(1, 2048)
    b = a[:1000] + ids(2, 1048)
    ka, kb = keys(a), keys(b)
    assert ka[:3] == kb[:3] and ka[3] != kb[3]     # chunk 3 (768..1024) contains the divergence at 1000
    assert len(key_hex(a)) == (2048 - 1) // CHUNK and len(key_hex(a)[0]) == 16


def test_prev_request_estimator():
    e = PrevRequestEstimator()
    a = ids(1, 1000)
    assert e.predict(a) == 0
    e.observe(a)
    assert e.predict(a[:600] + ids(3, 400)) == 600


def test_identical_prompt_restores_all_but_final_partial_chunk():
    for E in (RecordLRUEstimator(), ChunkLRUEstimator(32768)):
        a = ids(1, 8192)
        E.observe_keys(keys(a))
        assert E.predict_keys(keys(a)) == 7936      # (8192 - 1) // 256 chunks


def test_record_lru_multi_prefix_and_eviction_matches_p2f_pattern():
    """A (8K) then k other 8K contexts: survives k = 2, fully lost at k = 4 (P2-F E-F1, runtime-confirmed)."""
    for k, expect in ((2, 7936), (4, 0)):
        E = RecordLRUEstimator()
        a = ids(100, 8192)
        E.observe_keys(keys(a))
        E.observe_keys(keys(a))                          # P2-F primed, then measured
        for j in range(k):
            E.observe_keys(keys(ids(200 + j, 8192)))
        assert E.predict_keys(keys(a)) == expect


def test_record_lru_partial_restore_after_middle_rotating_records_age():
    """Restoring A fully touches only the last window's rotating records; after pressure from other contexts,
    a variant sharing a mid-prompt prefix restores less than its LCP (smoke-run pattern)."""
    E = RecordLRUEstimator()
    a = ids(7, 8192)
    E.observe_keys(keys(a))
    for j in range(5):                                   # 6 x 434 MiB > 1792 MiB budget
        E.observe_keys(keys(ids(300 + j, 8192)))
        E.observe_keys(keys(a))                          # re-touch A's chain
    v = a[:4004] + ids(8, 4188)
    assert E.predict_keys(keys(v)) == 0                # mid-prompt rotating records evicted; KV alone is not enough
    assert E.predict_keys(keys(a)) == 7936              # while A itself still restores fully


def test_chunk_lru_budget_evicts_oldest_suffix_first():
    E = ChunkLRUEstimator(budget_tokens=10 * CHUNK)
    a = ids(1, 8 * CHUNK + 1)
    b = ids(2, 4 * CHUNK + 1)
    E.observe_keys(keys(a))
    E.observe_keys(keys(b))                              # 12 chunks > 10: a loses its 2 suffix chunks
    assert E.predict_keys(keys(a)) == 6 * CHUNK


def test_log_parse_and_align(tmp_path: Path):
    d = tmp_path / "2026-12"
    d.mkdir()
    (d / "2026-12-17.1.log").write_text(
        "[2026-12-17 10:00:01][DEBUG][coordinator][INFO]: Prompt cache restore: cached_tokens=0 uncached_tokens=8191 lifetime_efficiency=1%\n"
        "[2026-12-17 10:00:09][DEBUG][coordinator][INFO]: Prompt cache restore: cached_tokens=7936 uncached_tokens=255 lifetime_efficiency=2%\n"
        "[2026-12-17 10:00:09][DEBUG][disk_budget][INFO]: VLM prompt cache disk budget: stage=final target_tokens=32,768 desired_gib=1.75 cap_gib=1.75 limiter=max_kv_size\n")
    from datetime import datetime
    t0 = datetime(2026, 12, 17, 8, 0, 1).timestamp()     # client clock 2 h behind the log clock
    rows = [{"wall_start": t0, "ttft_s": 6.0, "prompt_tokens": 8192},
            {"wall_start": t0 + 8, "ttft_s": 0.3, "prompt_tokens": 8192}]
    out, st = L.annotate(rows, log_dir=tmp_path)
    assert st["aligned"] == 2 and st["offset_h"] == 2.0
    assert [r["rt_cached"] for r in out] == [0, 7936]
    assert L.read_budgets(list(d.glob("*.log")))[0]["stage"] == "final"


def test_cached_cost_model_recovers_synthetic_coefficients():
    rng = np.random.default_rng(0)
    P = rng.integers(500, 16000, 200)
    C = (rng.random(200) * P // CHUNK * CHUNK).astype(int)
    y = 0.15 + 0.7e-3 * (P - C) + 0.02e-3 * C + 0.01e-6 * (P - C) * P
    m = CachedCostModel.fit("t", "attn", P, C, y)
    assert m.fit_rmse_s < 1e-9
    assert abs(m.predict(8000, 7936) - (0.15 + 0.7e-3 * 64 + 0.02e-3 * 7936 + 0.01e-6 * 64 * 8000)) < 1e-9
