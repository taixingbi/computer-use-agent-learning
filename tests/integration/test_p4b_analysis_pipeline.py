"""Integration: synthetic request rows -> frozen-estimator predictions + observed cell table, with H1/H2 paths separate."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime.cache_state import key_hex  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


AN = _load("p4b_an_i", ROOT / "experiments/p4b/analyze.py")
FEAS = _load("p4b_feas_i", ROOT / "experiments/p4b/feasibility.py")
RUN = _load("p4b_run_i", ROOT / "experiments/p4b/run.py")


def _rows(cell, observed_fn, t0=0.0, sentinel="ON", rep=1):
    L, n, p = cell
    tok = FEAS.Tok(3)
    reqs = FEAS.cell_requests(L, n, p, tok)
    rows, prev, t = [], {}, t0
    for i, r in enumerate(reqs):
        ids = r["ids"]
        e = RUN.expected_reusable(prev.get(r["session"]), ids)
        prev[r["session"]] = ids
        rows.append({"kind": "session", "revisit": r["revisit"], "expected_reusable": e, "ck": key_hex(ids),
                     "prompt_tokens": len(ids), "prompt_token_match": True, "session": f"{RUN.cell_tag(cell)}-{r['session']}",
                     "cell": RUN.cell_tag(cell), "L": L, "N": n, "pattern": p, "rep": rep, "mode": "t", "sentinel_cond": sentinel,
                     "streamed": False, "wall_start": t, "wall_end": t + 1, "_e": e})
        t += 2
    for r in rows:
        r["rt_cached"] = observed_fn(r)
        r["ttft_probe_s"] = 0.3 if r["rt_cached"] else 4.4
    return rows, t


def test_observed_and_predicted_paths_are_independent():
    iso, t = _rows((8192, 1, "ISO"), lambda r: r["_e"])                        # observed: always hit
    rr, _ = _rows((8192, 8, "RR"), lambda r: r["_e"], t0=t)                    # observed: always hit (contrary to the model)
    rows = iso + rr
    AN.add_predictions(rows)
    tab = {x["cell"]: x for x in AN.cell_table(rows)}
    c = tab["L8K-N8-RR"]
    assert c["R_obs"] == 1.0 and c["class_obs"] == "not_contended"           # ground truth from rt_cached
    assert c["R_pred"] == 0.0 and c["class_pred"] == "contended"             # the frozen model predicts collapse
    h2 = AN.h2_agreement(rows)
    assert h2["agreement"] < 0.95 and h2["unexpected_hits"] > 0               # H2 fails without touching H1's inputs


def test_observed_misses_classified_contended():
    iso, t = _rows((4096, 1, "ISO"), lambda r: r["_e"])
    rr, _ = _rows((4096, 4, "RR"), lambda r: 0, t0=t)                          # observed: every revisit misses
    rows = iso + rr
    AN.add_predictions(rows)
    c = {x["cell"]: x for x in AN.cell_table(rows)}["L4K-N4-RR"]
    assert c["R_obs"] == 0.0 and c["T_obs"] > 10 and c["class_obs"] == "contended"
    assert c["R_pred"] == 1.0                                                   # model says resident; observation wins
