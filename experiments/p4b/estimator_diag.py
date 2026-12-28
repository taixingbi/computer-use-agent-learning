"""P4-B estimator diagnostic (development data only; no parameter is fitted or changed).

Replays the frozen P2-G record-LRU estimator on every P4-B development session (one replay per model load) and
compares predicted with server-reported cached tokens. A post hoc counterfactual replay with the source-derived
budget (1792 MiB, the estimator's documented pre-fit value, equal to the runtime-reported cap) is reported only to
locate the cause of the mismatch; it is not a validation and is not used by any P4-B decision.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import analyze as A  # noqa: E402
from adaptive_memory.runtime.cache_state import CHUNK, RecordLRUEstimator  # noqa: E402

DEV = ("smoke", "smoke2", "sentinel_dev")


def replay(rows, est):
    """Predictions per row; the replay restarts at every model reload (the store lifetime is the model load)."""
    out = {}
    for r in sorted([r for r in rows if r.get("ck") is not None], key=lambda r: r["wall_start"]):
        if r.get("_reload_before"):
            est = type(est)(kv_mib=est.size["kv"], rot_mib=est.size["rot"], budget_mib=est.budget, window_chunks=est.w)
        out[id(r)] = est.predict_keys(r["ck"])
        est.observe_keys(r["ck"])
    return out


def main():
    frozen = A.frozen_estimator()
    res = {"sessions": {}, "by_L": {}, "by_cell": {}, "counterfactual_1792_post_hoc": {}}
    pooled = defaultdict(list)
    for name in DEV:
        d, rows, raw, S, ph, al = A.load(name)
        rl = [p["t"] for p in ph if p["phase"] == "RELOAD" and p["kind"] == "end"]
        for r in rows:
            r["_reload_before"] = False
        for t in rl:                                    # first request after each reload starts a fresh replay
            nxt = min((r for r in rows if r["wall_start"] >= t), key=lambda r: r["wall_start"], default=None)
            if nxt is not None:
                nxt["_reload_before"] = True
        p_f = replay(rows, frozen)
        p_c = replay(rows, RecordLRUEstimator(kv_mib=4.0, rot_mib=10.0, budget_mib=1792.0, window_chunks=2))
        for r in rows:
            if r.get("kind") != "session" or r.get("rt_cached") is None or not r.get("prompt_token_match") or id(r) not in p_f:
                continue
            pooled[r["L"]].append({"src": name, "cell": r["cell"], "sent": r.get("sentinel_cond"), "revisit": bool(r.get("revisit")),
                                   "obs": r["rt_cached"], "pred": p_f[id(r)], "pred1792": p_c[id(r)], "E": r.get("expected_reusable", 0)})
    agree = lambda v, k: sum(x["obs"] // CHUNK == x[k] // CHUNK for x in v) / len(v) if v else None
    for L, v in sorted(pooled.items()):
        rv = [x for x in v if x["revisit"]]
        res["by_L"][L] = {"n": len(v), "n_revisits": len(rv), "chunk_agreement": agree(v, "pred"),
                          "exact_agreement": sum(x["obs"] == x["pred"] for x in v) / len(v),
                          "obs_cached_sum": sum(x["obs"] for x in rv), "pred_cached_sum": sum(x["pred"] for x in rv),
                          "E_sum": sum(x["E"] for x in rv),
                          "over_predicted": sum(x["pred"] > x["obs"] for x in v), "under_predicted": sum(x["pred"] < x["obs"] for x in v),
                          "sources": sorted({x["src"] for x in v})}
        res["counterfactual_1792_post_hoc"][L] = {"chunk_agreement": agree(v, "pred1792")}
    cells = defaultdict(list)
    for L, v in pooled.items():
        for x in v:
            cells[(x["src"], x["cell"], x["sent"])].append(x)
    for (src, cell, sent), v in sorted(cells.items(), key=lambda kv: str(kv[0])):
        rv = [x for x in v if x["revisit"] and x["E"]]
        den = sum(x["E"] for x in rv)
        res["by_cell"][f"{src}|{cell}|{sent}"] = {"n": len(v), "R_obs": sum(x["obs"] for x in rv) / den if den else None,
                                                   "R_pred": sum(x["pred"] for x in rv) / den if den else None,
                                                   "R_pred_1792": sum(x["pred1792"] for x in rv) / den if den else None,
                                                   "chunk_agreement": agree(v, "pred"), "chunk_agreement_1792": agree(v, "pred1792")}
    # prediction only: the primary plan (seed 11) replayed under the frozen budget and the source-derived budget
    import importlib.util
    spec = importlib.util.spec_from_file_location("p4b_feas_diag", HERE / "feasibility.py")
    F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
    import run as RB
    TEMPLATE = 4                                        # chat-template tokens of a rendered prompt (observed: 4096 -> 4100)
    base_cr = F.cell_requests

    def cell_requests_rendered(L, n, pat, tok):
        out = base_cr(L, n, pat, tok)
        tail = {}
        for r in out:                                    # the template's closing tokens are identical on every request
            r["ids"] = r["ids"] + tail.setdefault("t", tok.ids(TEMPLATE))
        return out
    F.cell_requests = cell_requests_rendered
    plan_pred = {}
    for budget in (1600.0, 1792.0):
        F.P2G = {**F.P2G, "budget_mib": budget}
        per = defaultdict(list)
        for k, sess in enumerate(RB.plan_primary(), 1):
            cells = [tuple(x["cell"]) for x in sess]
            res_, _ = F.simulate(cells, seed=k)
            for c in cells:
                rv = [r for r in res_ if (r["L"], r["N"], r["pat"]) == c and r["revisit"]]
            for r in res_:
                if r["revisit"]:
                    per[RB.cell_tag((r["L"], r["N"], r["pat"]))].append(r)
        plan_pred[str(int(budget))] = {c: sum(r["cached"] for r in v) / sum(r["expected"] for r in v) for c, v in sorted(per.items())}
    res["primary_plan_predicted_R"] = plan_pred
    res["primary_cells_budget_sensitive"] = sorted(c for c in plan_pred["1600"] if abs(plan_pred["1600"][c] - plan_pred["1792"][c]) >= 0.05)
    res["frozen"] = A.FROZEN
    (ROOT / "results/p4b/estimator_diag.json").write_text(json.dumps(res, indent=1, default=str))
    return res


if __name__ == "__main__":
    r = main()
    print(json.dumps({"by_L": r["by_L"], "cf": r["counterfactual_1792_post_hoc"]}, indent=1))
    for k, v in r["by_cell"].items():
        print(k, v)
    for c in r["primary_plan_predicted_R"]["1600"]:
        print(c, round(r["primary_plan_predicted_R"]["1600"][c], 3), round(r["primary_plan_predicted_R"]["1792"][c], 3))
    print("budget-sensitive:", r["primary_cells_budget_sensitive"])
