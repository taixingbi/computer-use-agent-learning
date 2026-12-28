"""P2-F analysis: per-device summaries (CSV/JSON) and cross-device figures for E-F0..E-F3 (E-F4: ef4_costmodel.py).
Works with whichever devices have data. Writes results/p2f/comparison/.

python experiments/p2f_cross_device/analyze.py [--phase full|smoke]
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, DEVICE_DIRS  # noqa: E402

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

COMP = ROOT / "results/p2f/comparison"
DEV_COLOR = {"macbook_air_m5": "#2a7de1", "mac_mini": "#e8743b"}
DEV_LABEL = {"macbook_air_m5": "MacBook Air M5", "mac_mini": "Mac mini"}


def rows(p):
    return [json.loads(l) for l in open(p)] if p.exists() else []


def q(v, p):
    v = [x for x in v if x is not None]
    return float(np.quantile(v, p)) if v else None


def med(v):
    return q(v, 0.5)


def gaps(chunk_t):
    g = [(b - a) * 1000 for a, b in zip(chunk_t or [], (chunk_t or [])[1:])]
    nz = [x for x in g if x > 2]
    return (float(np.median(nz)) if nz else None), len(g) - len(nz)


def write_csv(path, recs):
    if not recs:
        return
    keys = list(dict.fromkeys(k for r in recs for k in r))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader(); w.writerows(recs)


def style(ax, title, xl, yl):
    ax.set_title(title, fontsize=10, loc="left")
    ax.set_xlabel(xl); ax.set_ylabel(yl)
    ax.grid(alpha=0.3, lw=0.6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


# ---------------- E-F0 ----------------
def ef0(devs, phase):
    out = []
    for d in devs:
        R = rows(ROOT / "results/p2f" / DEVICE_DIRS[d] / f"ef0/raw_{phase}.jsonl")
        g = defaultdict(list)
        for r in R:
            g[(r["target_tokens"], r["condition"], r["kind"])].append(r)
        for (L, cond, kind), rs in sorted(g.items()):
            if kind == "prime":
                continue
            okr = [r for r in rs if not r.get("error")]
            dec = [gaps((r.get("extra") or {}).get("chunk_t"))[0] for r in okr]
            rec = {"device": d, "target_tokens": L, "condition": cond, "kind": kind, "n": len(rs),
                   "failures": len(rs) - len(okr),
                   "prompt_tokens_med": med([r.get("prompt_tokens") for r in okr]),
                   "ttft_p50_s": med([r.get("ttft_s") for r in okr]), "ttft_p95_s": q([r.get("ttft_s") for r in okr], .95),
                   "e2e_p50_s": med([r.get("e2e_s") for r in okr]),
                   "client_tpot_ms": med([(r.get("tpot_s") or 0) * 1000 or None for r in okr]),
                   "decode_gap_ms": med(dec),
                   "decode_tps": (1000 / med(dec)) if med(dec) else None,
                   "completion_tokens_med": med([r.get("completion_tokens") for r in okr]),
                   "pressure_max": max([(r.get("resources") or {}).get("pressure_level_max") or 0 for r in okr] or [0]),
                   "swap_mb_max": max([(r.get("resources") or {}).get("swap_used_mb_max") or 0 for r in okr] or [0]),
                   "lmstudio_rss_mb_max": max([(r.get("resources") or {}).get("lmstudio_rss_mb_max") or 0 for r in okr] or [0]),
                   "power": sorted({r.get("power_source") for r in okr if r.get("power_source")})}
            if kind == "ttft_probe":
                rec["prefill_tps"] = (rec["prompt_tokens_med"] / rec["ttft_p50_s"]) if cond == "unique_prefix" and rec["ttft_p50_s"] else None
            out.append(rec)
    write_csv(COMP / f"ef0_summary{'' if phase == 'full' else '_smoke'}.csv", out)
    if out:
        fig, axs = plt.subplots(1, 2, figsize=(10, 3.8))
        for d in devs:
            for cond, ls in (("unique_prefix", "-"), ("warm_prefix", "--")):
                pts = sorted((r["target_tokens"], r["ttft_p50_s"]) for r in out
                             if r["device"] == d and r["condition"] == cond and r["kind"] == "ttft_probe")
                if pts:
                    axs[0].plot(*zip(*pts), ls, marker="o", ms=4, lw=2, color=DEV_COLOR[d],
                                label=f"{DEV_LABEL[d]}, {cond.replace('_', ' ')}")
            pts = sorted((r["target_tokens"], r["decode_gap_ms"]) for r in out
                         if r["device"] == d and r["condition"] == "unique_prefix" and r["kind"] == "measure"
                         and r["decode_gap_ms"])
            if pts:
                axs[1].plot(*zip(*pts), marker="o", ms=4, lw=2, color=DEV_COLOR[d], label=DEV_LABEL[d])
        axs[0].set_xscale("log", base=2); axs[1].set_xscale("log", base=2)
        style(axs[0], "TTFT (max_tokens=1 probe, median)", "prompt tokens", "seconds")
        style(axs[1], "Decode: median inter-chunk gap", "prompt tokens", "ms per token")
        axs[0].legend(fontsize=7, frameon=False); axs[1].legend(fontsize=7, frameon=False)
        fig.tight_layout(); fig.savefig(COMP / f"ef0_calibration{'' if phase == 'full' else '_smoke'}.png", dpi=150)
        plt.close(fig)
    return out


# ---------------- E-F1 ----------------
def ef1(devs, tag):
    res = {}
    fig, ax = plt.subplots(figsize=(6.5, 4))
    for d in devs:
        base = ROOT / "results/p2f" / DEVICE_DIRS[d] / "ef1"
        sw = [r for r in rows(base / f"raw_sweep{tag}.jsonl") if not r.get("error")]
        prim = {(r["cond"], r["rep"]): r for r in sw if r["kind"] == "prime"}
        by = defaultdict(list)
        for r in sw:
            if r["kind"] == "measure":
                p = prim.get((r["cond"], r["rep"]))
                by[r["cond"]].append({"ttft": r["ttft_s"], "lcp": r["common_prefix_tokens"],
                                      "ratio_vs_prime": r["ttft_s"] / p["ttft_s"] if p else None})
        res[d] = {"sweep": {c: {"n": len(v), "lcp_med": med([x["lcp"] for x in v]), "ttft_med_s": med([x["ttft"] for x in v]),
                                "ttft_p95_s": q([x["ttft"] for x in v], .95),
                                "measure_over_prime_med": med([x["ratio_vs_prime"] for x in v])} for c, v in sorted(by.items())}}
        if by:
            xs = [int(c.split("_")[1]) for c in sorted(by)]
            ax.plot(xs, [res[d]["sweep"][c]["ttft_med_s"] for c in sorted(by)], marker="o", lw=2, ms=5,
                    color=DEV_COLOR[d], label=DEV_LABEL[d])
        sc = defaultdict(list)
        for r in rows(base / f"raw_scenarios{tag}.jsonl"):
            if r["kind"] == "measure" and not r.get("error"):
                sc[r["cond"]].append(r)
        res[d]["scenarios"] = {c: {"n": len(v), "lcp_med": med([r["common_prefix_tokens"] for r in v]),
                                   "ttft_med_s": med([r["ttft_s"] for r in v])} for c, v in sorted(sc.items())}
        ev = defaultdict(list)
        evp = {}
        for r in rows(base / f"raw_eviction{tag}.jsonl"):
            if r.get("error"):
                continue
            if r["kind"] == "prime":
                evp[(r["cond"], r["rep"])] = r
            if r["kind"] == "measure":
                p = evp.get((r["cond"], r["rep"]))
                ev[r["cond"]].append({"ttft": r["ttft_s"], "ratio": r["ttft_s"] / p["ttft_s"] if p else None})
        res[d]["eviction"] = {c: {"n": len(v), "ttft_med_s": med([x["ttft"] for x in v]),
                                  "measure_over_cold_prime_med": med([x["ratio"] for x in v])}
                              for c, v in sorted(ev.items(), key=lambda kv: int(kv[0].split("k")[-1]))}
        for h in ("heldout_4k", "heldout_8k"):
            hb = defaultdict(list)
            for r in rows(base / f"raw_{h}{tag}.jsonl"):
                if r["kind"] == "measure" and not r.get("error"):
                    hb[r["cond"]].append(r["ttft_s"])
            res[d][h] = {c: {"n": len(v), "ttft_med_s": med(v)} for c, v in sorted(hb.items())}
    style(ax, "E-F1: TTFT vs shared prefix, 16K prompts (max_tokens=1, median)", "shared prefix (%)", "TTFT (s)")
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout(); fig.savefig(COMP / f"ef1_prefix_sweep{tag}.png", dpi=150); plt.close(fig)
    (COMP / f"ef1_summary{tag}.json").write_text(json.dumps(res, indent=1))
    return res


# ---------------- E-F2 ----------------
def ef2(devs, tag):
    res, fig = {}, None
    allrows = {}
    for d in devs:
        for p in sorted((ROOT / "results/p2f" / DEVICE_DIRS[d] / "ef2").glob(f"answers_*{tag}.jsonl")):
            if not tag and "_smoke" in p.name:
                continue
            R = rows(p)
            if not R:
                continue
            model = R[0]["model"]
            allrows[(d, model)] = R
            by = defaultdict(dict)
            for r in R:
                by[r["qid"]][r["cond"]] = r
            conds = {}
            for cond in ("struct", "rag", "oracle", "struct_fb"):
                sel = []
                for qid, cs in by.items():
                    if cond == "struct_fb":
                        s, g = cs.get("struct"), cs.get("rag")
                        if not s or not g:
                            continue
                        if s["abstained"]:
                            sel.append({**g, "e2e_s": (s["e2e_s"] or 0) + (g["e2e_s"] or 0),
                                        "ttft_s": (s["e2e_s"] or 0) + (g["ttft_s"] or 0), "fallback": True})
                        else:
                            sel.append({**s, "fallback": False})
                    elif cond in cs:
                        sel.append(cs[cond])
                ans = [r for r in sel if not r["abs"]]
                ab = [r for r in sel if r["abs"]]
                conds[cond] = {"n": len(sel), "answerable_strict": float(np.mean([r["strict"] for r in ans])) if ans else None,
                               "answerable_normalized": float(np.mean([r["normalized"] for r in ans])) if ans else None,
                               "abstention_acc": float(np.mean([r["abstained"] for r in ab])) if ab else None,
                               "incorrect_abstention": float(np.mean([r["abstained"] for r in ans])) if ans else None,
                               "ctx_tokens_med": med([r["ctx_tokens"] for r in sel]),
                               "e2e_med_s": med([r["e2e_s"] for r in sel]), "ttft_med_s": med([r["ttft_s"] for r in sel]),
                               "decode_gap_med_ms": med([gaps(r.get("chunk_t"))[0] for r in sel]),
                               "resource_violations": sum(bool(r.get("resource_violation")) for r in sel),
                               "fallback_rate": float(np.mean([r["fallback"] for r in sel])) if cond == "struct_fb" and sel else None}
            res[f"{d}|{model}"] = conds
    # cross-device answer identity (same frozen input, same decoding)
    keys = list(allrows)
    ident = {}
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a = {(r["qid"], r["cond"]): r["answer"] for r in allrows[keys[i]]}
            b = {(r["qid"], r["cond"]): r["answer"] for r in allrows[keys[j]]}
            common = set(a) & set(b)
            ident[f"{keys[i]} vs {keys[j]}"] = {"n": len(common),
                                                "identical_answer_rate": float(np.mean([a[k] == b[k] for k in common])) if common else None}
    res["_answer_identity"] = ident
    (COMP / f"ef2_summary{tag}.json").write_text(json.dumps(res, indent=1))
    pts = [(k, c, v) for k, cs in res.items() if not k.startswith("_") for c, v in cs.items() if v["answerable_strict"] is not None]
    if pts:
        fig, ax = plt.subplots(figsize=(6.5, 4))
        mk = {"struct": "s", "rag": "o", "oracle": "^", "struct_fb": "D"}
        for k, c, v in pts:
            d = k.split("|")[0]
            ax.scatter(v["e2e_med_s"], v["answerable_strict"], marker=mk[c], s=60, color=DEV_COLOR.get(d, "gray"),
                       edgecolor="white", linewidth=1.5, zorder=3)
            ax.annotate(c, (v["e2e_med_s"], v["answerable_strict"]), xytext=(5, 4), textcoords="offset points", fontsize=7)
        for d in devs:
            ax.scatter([], [], color=DEV_COLOR[d], label=DEV_LABEL[d])
        style(ax, "E-F2: quality vs latency (30 frozen questions; re-execution, not new evidence)",
              "median end-to-end latency (s)", "answerable accuracy (strict)")
        ax.legend(frameon=False, fontsize=8)
        fig.tight_layout(); fig.savefig(COMP / f"ef2_pareto{tag}.png", dpi=150); plt.close(fig)
    return res


# ---------------- E-F3 ----------------
def ef3(devs, tag):
    res = {}
    wls = ["W1", "W2", "W3", "W4"]
    fig, axs = plt.subplots(1, 4, figsize=(14, 3.4), sharey=False)
    for d in devs:
        W = rows(ROOT / "results/p2f" / DEVICE_DIRS[d] / f"ef3/windows{tag}.jsonl")
        st = ROOT / "results/p2f" / DEVICE_DIRS[d] / f"ef3/status{tag}.json"
        res[d] = {"status": json.loads(st.read_text()) if st.exists() else None}
        for i, wl in enumerate(wls):
            ws = [w for w in W if w["workload"] == wl and w["n"]]
            if not ws:
                continue
            t0 = ws[0]["w0"]
            xs = [(w["w0"] - t0) / 60 for w in ws]
            ys = [w["e2e_med_s"] for w in ws]
            axs[i].plot(xs, ys, marker="o", ms=3, lw=1.8, color=DEV_COLOR[d], label=DEV_LABEL[d])
            res[d][wl] = {"windows": len(ws), "requests": sum(w["n"] for w in ws),
                          "errors": sum(w["errors"] for w in ws),
                          "e2e_first_window_s": ys[0], "e2e_last_window_s": ys[-1],
                          "last_over_first": ys[-1] / ys[0] if ys[0] else None,
                          "decode_gap_first_ms": ws[0]["decode_gap_med_ms"], "decode_gap_last_ms": ws[-1]["decode_gap_med_ms"],
                          "pressure_max": max((w["resources"].get("pressure_level_max") or 0) for w in ws),
                          "thermal_notes": sorted({w["therm"] for w in ws})}
        w0 = [w for w in W if w["workload"] == "W0"]
        if w0:
            res[d]["W0"] = {"windows": len(w0), "pressure_max": max((w["resources"].get("pressure_level_max") or 0) for w in w0),
                            "lmstudio_rss_mb_max": max((w["resources"].get("lmstudio_rss_mb_max") or 0) for w in w0),
                            "available_mb_min": min((w["resources"].get("available_mb_min") or 1e12) for w in w0)}
    for i, wl in enumerate(wls):
        style(axs[i], f"E-F3 {wl}: median E2E per 60 s window", "minutes", "seconds")
        axs[i].legend(frameon=False, fontsize=7)
    fig.tight_layout(); fig.savefig(COMP / f"ef3_sustained{tag}.png", dpi=150); plt.close(fig)
    (COMP / f"ef3_summary{tag}.json").write_text(json.dumps(res, indent=1))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="full", choices=["full", "smoke"])
    ap.add_argument("--only", default="ef0,ef1,ef2,ef3")
    a = ap.parse_args()
    COMP.mkdir(parents=True, exist_ok=True)
    devs = [d for d, sub in DEVICE_DIRS.items() if (ROOT / "results/p2f" / sub).exists()
            and any((ROOT / "results/p2f" / sub).glob("ef*/raw_*.jsonl")) or
            any((ROOT / "results/p2f" / sub).glob("ef2/answers_*.jsonl"))]
    tag = "" if a.phase == "full" else "_smoke"
    out = {}
    for part in a.only.split(","):
        out[part] = {"ef0": lambda: ef0(devs, a.phase), "ef1": lambda: ef1(devs, tag),
                     "ef2": lambda: ef2(devs, tag), "ef3": lambda: ef3(devs, tag)}[part]()
    print(json.dumps({k: (v if k != "ef0" else f"{len(v)} rows") for k, v in out.items()}, indent=1, default=str)[:6000])


if __name__ == "__main__":
    main()
