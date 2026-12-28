"""P4-B primary: post hoc descriptive checks (not pre-registered; no decision depends on them).

1. T per cell and rep against the ISO cell of the same L and the same rep (order/time-in-session sensitivity).
2. Revisit TTFT over time within each experiment session, with the block sentinel ratios.
3. Residency-only agreement: observed R band vs predicted R band (>= 0.95, 0.90-0.95, <= 0.90), ignoring T.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze as A  # noqa: E402


def band(R):
    return None if R is None else ("resident" if R >= 0.95 else "lost" if R <= 0.90 else "between")


def main():
    rows = []
    timeline = {}
    for n in A.PRIMARY_SESSIONS:
        d, rr, raw, S, ph, al = A.load(n)
        for r in rr:
            r["exp_session"] = n
        rows += rr
        sent = {p["block"]: p["ratio"] for p in ph if p["phase"] == "SENTINEL"}
        t0 = rr[0]["wall_start"]
        tl = []
        for r in rr:
            if r.get("kind") == "session" and r.get("revisit") and not r.get("streamed") and (r.get("rt_cached") or 0) > 0:
                if not tl or tl[-1]["cell"] != r["cell"] or tl[-1]["rep"] != r["rep"]:
                    tl.append({"cell": r["cell"], "rep": r["rep"], "t_min": (r["wall_start"] - t0) / 60, "v": [], "blocks": set()})
                tl[-1]["v"].append(r["ttft_probe_s"]); tl[-1]["blocks"].add(r["block"])
        timeline[n] = [{"cell": x["cell"], "rep": x["rep"], "t_min": round(x["t_min"], 1), "revisit_ttft_gm": A.gm(x["v"]),
                        "sentinel_ratios": [sent.get(b) for b in sorted(x["blocks"])]} for x in tl]
    prim = [r for r in rows if r.get("mode") == "prim"]
    rv = A.ttft_rows(A.revisits(prim))
    per_rep = {}
    for c in sorted({r["cell"] for r in rv}):
        v = [r for r in rv if r["cell"] == c]
        L = v[0]["L"]
        per_rep[c] = {}
        for rep in (1, 2):
            a = [r for r in v if r["rep"] == rep]
            i = [r for r in rv if r["pattern"] == "ISO" and r["L"] == L and r["rep"] == rep]
            per_rep[c][rep] = {"session": sorted({r["exp_session"] for r in a}), "revisit_ttft_gm": A.gm([r["ttft_probe_s"] for r in a]),
                               "T_same_rep_iso": A.t_ratio(a, i)}
    pa = json.loads((A.ROOT / "results/p4b/primary_analysis.json").read_text())
    cells = [t for t in pa["cells"] if t["pattern"] != "ISO"]
    agree = [band(t["R_obs"]) == band(t["R_pred"]) for t in cells]
    out = {"per_rep_T": per_rep, "timeline": timeline,
           "residency_band_agreement": {"n": len(agree), "agree": sum(agree),
                                        "disagree": [(t["cell"], t["R_obs"], t["R_pred"]) for t, a in zip(cells, agree) if not a]}}
    (A.ROOT / "results/p4b/primary_posthoc.json").write_text(json.dumps(out, indent=1, default=str))
    return out


if __name__ == "__main__":
    o = main()
    for c, v in o["per_rep_T"].items():
        print(c, {k: (x["session"], round(x["revisit_ttft_gm"], 3), round(x["T_same_rep_iso"], 3) if x["T_same_rep_iso"] else None) for k, x in v.items()})
    print(o["residency_band_agreement"])
