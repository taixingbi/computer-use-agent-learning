"""Summarise P0 raw JSONL into CSV and figures (static PNG)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
P0 = ROOT / "results" / "p0"
FIG = ROOT / "results" / "p0" / "figures"
COL = {"unique_prefix": "#257de0", "warm_prefix": "#f47230"}  # validated categorical slots 1-2 (light)
LBL = {"unique_prefix": "unique prefix (no reuse)", "warm_prefix": "warm prefix (repeated)"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"


def load(phase):
    rows = [json.loads(l) for l in open(P0 / f"raw_{phase}.jsonl")]
    df = pd.json_normalize(rows)
    return df


def q(p):
    return lambda s: s.quantile(p)


def summarise(df):
    m = df[(df.kind == "measure") & df.error.isna()]
    g = m.groupby(["target_tokens", "condition"])
    agg = g.agg(n=("rep", "count"),
                prompt_tokens_min=("prompt_tokens", "min"), prompt_tokens_max=("prompt_tokens", "max"),
                completion_tokens_median=("completion_tokens", "median"),
                completion_tokens_min=("completion_tokens", "min"),
                finish_length_frac=("finish_reason", lambda s: (s == "length").mean()),
                ttft_median_s=("ttft_s", "median"), ttft_p10_s=("ttft_s", q(.1)), ttft_p90_s=("ttft_s", q(.9)),
                ttft_mean_s=("ttft_s", "mean"), ttft_std_s=("ttft_s", "std"),
                tpot_median_ms=("tpot_s", lambda s: 1000 * s.median()),
                tpot_p10_ms=("tpot_s", lambda s: 1000 * s.quantile(.1)),
                tpot_p90_ms=("tpot_s", lambda s: 1000 * s.quantile(.9)),
                e2e_median_s=("e2e_s", "median"), e2e_p90_s=("e2e_s", q(.9)),
                prefill_tps_median=("prefill_tps", "median"), decode_tps_median=("decode_tps", "median"),
                pressure_level_max=("resources.pressure_level_max", "max"),
                available_mb_min=("resources.available_mb_min", "min"),
                swap_used_mb_max=("resources.swap_used_mb_max", "max"),
                wired_mb_max=("resources.wired_mb_max", "max"),
                compressed_mb_max=("resources.compressed_mb_max", "max"),
                cpu_percent_mean=("resources.cpu_percent_mean", "mean"),
                lmstudio_rss_mb_max=("resources.lmstudio_rss_mb_max", "max"),
                power_source=("power_source", lambda s: "/".join(sorted(set(s)))),
                battery_pct_min=("battery_pct", "min"))
    errs = df[df.error.notna()].groupby(["target_tokens", "condition"]).size().rename("n_errors")
    return agg.join(errs).fillna({"n_errors": 0}).reset_index()


def style(ax, ylabel, title):
    ax.set_xscale("log", base=2)
    ax.set_xlabel("input prompt tokens (server-reported)", color=INK2)
    ax.set_ylabel(ylabel, color=INK2)
    ax.set_title(title, color=INK, loc="left", fontsize=12)
    ax.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
    for s in ("top", "right"): ax.spines[s].set_visible(False)
    for s in ("left", "bottom"): ax.spines[s].set_color("#bdbdbd")
    ax.tick_params(colors=INK2)


def line_fig(s, ycol, lo, hi, ylabel, title, fname, conds=("unique_prefix", "warm_prefix"), scale=1.0):
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
    for c in conds:
        d = s[s.condition == c].sort_values("target_tokens")
        if d.empty: continue
        x, y = d.target_tokens, d[ycol] * scale
        if lo and hi:
            ax.fill_between(x, d[lo] * scale, d[hi] * scale, color=COL[c], alpha=0.15, lw=0)
        ax.plot(x, y, color=COL[c], lw=2, marker="o", ms=5, label=LBL[c])
        ax.annotate(LBL[c], (x.iloc[-1], y.iloc[-1]), xytext=(6, 0), textcoords="offset points",
                    color=INK, fontsize=8, va="center")
    xt = sorted(s.target_tokens.unique())
    style(ax, ylabel, title)
    ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.set_xticks(xt); ax.set_xticklabels([str(v) for v in xt])
    ax.set_xlim(min(xt) / 1.3, max(xt) * 3.2)
    n = f"n={int(s.n.min())}" + ("" if s.n.min() == s.n.max() else f"-{int(s.n.max())}")
    fig.text(0.01, 0.01, (f"line = median, band = p10-p90, {n} per point" if lo else f"median, {n} per point")
             + "; lines are direct-labelled", fontsize=7, color=INK2)
    fig.tight_layout(); fig.savefig(FIG / fname); plt.close(fig)


def monitor_fig(phase):
    p = P0 / f"monitor_{phase}.jsonl"
    rows = [json.loads(l) for l in open(p) if l.strip()]
    if not rows: return
    m = pd.DataFrame(rows); m["t"] -= m.t.min()
    fig, axs = plt.subplots(3, 1, figsize=(7, 6), dpi=150, sharex=True)
    for ax, col, lab in zip(axs, ["available_mb", "compressed_mb", "pressure_level"],
                            ["available memory (MB)", "compressor memory (MB)", "pressure level (1 normal, 2 warn, 4 crit)"]):
        ax.plot(m.t / 60, m[col], color=COL["unique_prefix"], lw=1.2)
        ax.set_ylabel(lab, color=INK2, fontsize=8); ax.grid(True, color=GRID, lw=0.8)
        for s in ("top", "right"): ax.spines[s].set_visible(False)
        ax.tick_params(colors=INK2, labelsize=8)
    axs[2].set_yticks([1, 2, 4]); axs[2].set_xlabel("minutes since start of run", color=INK2)
    axs[0].set_title(f"System memory during P0 {phase} run (non-root sampling, 0.25 s)", loc="left", color=INK, fontsize=11)
    fig.tight_layout(); fig.savefig(FIG / f"system_memory_{phase}.png"); plt.close(fig)


def main(phase):
    FIG.mkdir(parents=True, exist_ok=True)
    df = load(phase)
    s = summarise(df)
    s.to_csv(P0 / f"summary_{phase}.csv", index=False)
    line_fig(s, "ttft_median_s", "ttft_p10_s", "ttft_p90_s", "time to first token (s)",
             "TTFT vs input length - Gemma 4 E4B (MLX 4-bit), M5 24 GB", f"ttft_{phase}.png")
    line_fig(s, "tpot_median_ms", "tpot_p10_ms", "tpot_p90_ms", "time per output token (ms)",
             "TPOT vs input length", f"tpot_{phase}.png")
    line_fig(s, "e2e_median_s", None, None, "end-to-end latency (s), 128 max output tokens",
             "End-to-end latency vs input length", f"e2e_{phase}.png")
    line_fig(s, "prefill_tps_median", None, None, "prompt tokens / TTFT (tok/s)",
             "Effective prefill throughput (unique prefix only)", f"prefill_{phase}.png", conds=("unique_prefix",))
    monitor_fig(phase)
    pd.set_option("display.width", 250)
    print(s[["target_tokens", "condition", "n", "n_errors", "prompt_tokens_min", "prompt_tokens_max",
             "completion_tokens_median", "finish_length_frac", "ttft_median_s", "ttft_p90_s", "tpot_median_ms",
             "e2e_median_s", "prefill_tps_median", "decode_tps_median", "pressure_level_max", "available_mb_min",
             "power_source"]].to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "full")
