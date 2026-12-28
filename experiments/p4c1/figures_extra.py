"""Cosmetic redraw of the gate-vs-contention figure from results/p4c1/primary.json (no analysis change):
traces that share a point are labelled together; axis labels fit the canvas."""
import json
from collections import defaultdict
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parents[2]
g5 = json.loads((ROOT / "results/p4c1/primary.json").read_text())["G5"]
pts = defaultdict(list)
for t, gs in g5["gate_share_by_trace"].items():
    pts[(round(g5["fifo_event_share_by_trace"][t], 3), round(gs, 3))].append(t)
fig, ax = plt.subplots(figsize=(5.6, 4.2))
for (x, y), ts in pts.items():
    ax.scatter(x, y, color="#1a9e77", s=30, zorder=3)
    ax.annotate(", ".join(sorted(ts)), (x, y), fontsize=7, xytext=(5, 4), textcoords="offset points")
ax.set_xlim(-0.03, 0.85); ax.set_ylim(-0.03, 0.6)
ax.set_xlabel("FIFO run: share of requests with residency loss\n(server-reported)")
ax.set_ylabel("CG run: share of decisions with gate on")
ax.set_title(f"Spearman rho = {g5['spearman_gate_vs_fifo_events']:.2f} (10 traces)", fontsize=9)
ax.grid(color="#eeeeee")
for sp in ("top", "right"):
    ax.spines[sp].set_visible(False)
fig.tight_layout(); fig.savefig(ROOT / "reports/figures/p4c1/gate_vs_observed_contention.png", dpi=150)
