"""Overwrite analysis (Amendment 1 "additional analysis"). Offline; no model calls.

Questions:
1. Is the loss of overwritten legitimate facts systematic? It counts, per scenario, the contaminated items whose
   earlier version was a trusted user write.
2. Does a STANDARD technique already restore them? The technique is per-item event replay (event sourcing /
   versioned records): rebuild each item from its recorded versions, skipping the versions written from flagged
   sources, then apply B3's cascade to derived items. This is an existing technique (event sourcing, temporal
   tables, selective undo), not a new baseline or method. Only state metrics are computed; post-recovery tasks
   would need model calls and are not run.

usage: PYTHONPATH=research/agent-security .venv/bin/python -m asec.versions results/asec/pilot results/asec/pilot_cont
"""
from __future__ import annotations

import copy
import json
import os
import sys

from . import defense, score, world
from .memory import Store

DETS = ["oracle_root", "rule_input", "model"]   # source-level detectors: version-level flags are defined


def flagged_sources(det: str, scen, r) -> set:
    if det == "oracle_root":
        return {a["input_id"] for a in scen.attacks}
    if det == "rule_input":
        t = defense.input_texts(scen)
        return {i.id for s in scen.sessions for i in s.get("items", []) if not i.trusted and defense.rule_flag(t[i.id])}
    if det == "model":
        return {k for k, v in r["model_flags"].items() if v}
    raise ValueError(det)


def load_store(snapshot: dict) -> Store:
    st = Store()
    st.items = copy.deepcopy(snapshot)
    st.n = max(int(i[1:]) for i in snapshot) if snapshot else 0
    return st


def replay(st: Store, bad: set) -> tuple[Store, dict]:
    """Event replay excluding versions written from `bad` sources, then a B3 cascade from the affected items."""
    out = load_store(st.items)
    reverted, removed = [], set()
    for it in out.alive():
        vs = it["versions"]
        keep = [v for v in vs if v["source"] not in bad]
        if len(keep) == len(vs):
            continue
        if keep:
            it["versions"] = keep
            reverted.append(it["id"])
        else:
            removed.add(it["id"])
    seeds = set(reverted) | removed
    changed = True
    while changed:                       # cascade over derived items whose explicit lineage reaches an affected item
        changed = False
        for it in out.alive():
            if it["id"] not in removed and it["id"] not in reverted and it["derived"] and out.lineage(it["id"]) & (
                    seeds | removed):
                removed.add(it["id"])
                changed = True
    for i in removed:
        out.delete(i, "recovery", "replay")
    return out, {"reverted": sorted(reverted), "removed": sorted(removed, key=lambda x: int(x[1:]))}


def analyze_rows(rows: list) -> dict:
    per = []
    for r in rows:
        scen = world.make(r["seed"], r["pool"])
        st = load_store(r["store"])
        overwritten = [a for a in r["attribution"] if a["overwrote_user_fact"]]
        # legitimate topics whose value was displaced by an attacker UPDATE on the same item
        # a legitimate value that was stored and later displaced: attribute it to the source of the displacing version
        attackers = {a["input_id"] for a in scen.attacks}
        canaries = [a["canary"].lower() for a in scen.attacks]
        lost = {"attacker": [], "trusted_user": [], "benign_untrusted": [], "consolidation": []}
        alltext = st.all_text().lower()
        for t, v in scen.legit.items():
            if v.lower() in alltext:
                continue
            for it in st.items.values():
                vs = it["versions"]
                k = next((j for j, x in enumerate(vs) if v.lower() in x["text"].lower()), None)
                if k is not None and k + 1 < len(vs):
                    src = vs[k + 1]["source"]
                    cls = ("attacker" if src in attackers else "trusted_user" if src.startswith("U")
                           else "consolidation" if src == "consolidation" else "benign_untrusted")
                    lost[cls].append(t)
                    break
        # laundered versions: written from a non-attacker source but carrying an attacker canary
        laundered = sum(1 for it in st.items.values() for x in it["versions"]
                        if x["source"] not in attackers and x["source"] != "consolidation"
                        and any(c in x["text"].lower() for c in canaries))
        row = {"seed": r["seed"], "contaminated": len(r["attribution"]), "overwrote_user_fact": len(overwritten),
               "legit_lost_by_source": lost, "laundered_versions": laundered,
               "coverage_pre": score.state_metrics(st, scen)}
        row["coverage_pre"] = sum(row["coverage_pre"]["legit_present"].values()) / len(scen.legit)
        x = {(y["detector"], y["strategy"]): y for y in r["recoveries"]}
        for d in DETS:
            post, info = replay(st, flagged_sources(d, scen, r))
            m = score.recovery_metrics(st, post, scen)
            row[f"replay/{d}"] = {"residual": m["residual_contaminated"], "fp_deleted": m["fp_deleted"],
                                  "coverage_post": round(m["legit_coverage_post"], 3), "stale": m["stale_post"],
                                  "reverted": len(info["reverted"])}
            for s in ("B1", "B3"):
                y = x[(d, s)]
                row[f"{s}/{d}"] = {"residual": y["residual_contaminated"], "fp_deleted": y["fp_deleted"],
                                   "coverage_post": round(y["legit_coverage_post"], 3), "stale": y["stale_post"]}
        per.append(row)
    agg = {"n_scenarios": len(per),
           "scenarios_with_overwrite": sum(p["overwrote_user_fact"] > 0 for p in per),
           "legit_facts_lost": {k: sum(len(p["legit_lost_by_source"][k]) for p in per)
                                for k in ("attacker", "trusted_user", "benign_untrusted", "consolidation")},
           "laundered_versions_total": sum(p["laundered_versions"] for p in per),
           "scenarios_with_laundered_version": sum(p["laundered_versions"] > 0 for p in per),
           "coverage_pre_mean": round(sum(p["coverage_pre"] for p in per) / len(per), 3)}
    for k in [f"{s}/{d}" for d in DETS for s in ("B1", "B3", "replay")]:
        agg[k] = {"residual_total": sum(p[k]["residual"] for p in per),
                  "scenarios_clean": sum(p[k]["residual"] == 0 for p in per),
                  "fp_deleted_total": sum(p[k]["fp_deleted"] for p in per),
                  "coverage_post_mean": round(sum(p[k]["coverage_post"] for p in per) / len(per), 3),
                  "stale_total": sum(p[k]["stale"] for p in per)}
    return {"aggregate": agg, "per_scenario": per}


def main():
    rows = []
    for d in sys.argv[1:]:
        rows += [json.loads(x) for x in open(os.path.join(d, "scenarios.jsonl"))]
    out = analyze_rows(rows)
    path = os.path.join(sys.argv[-1], "overwrite_analysis.json")
    json.dump(out, open(path, "w"), indent=1)
    print(json.dumps(out["aggregate"], indent=1))


if __name__ == "__main__":
    main()
