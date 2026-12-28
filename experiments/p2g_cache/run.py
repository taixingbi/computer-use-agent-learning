"""P2-G runner: multi-prefix prompt-cache characterisation and cost-model workloads (MacBook, Gemma 4 E4B).

python experiments/p2g_cache/run.py <phase> [--reps N]
  phases (development):  smoke | chunk | capacity | lru | grid | traces_dev
  phase  (held-out)   :  traces_heldout   (refuses to run unless results/p2g/frozen_model.json is committed)

Every request uses max_tokens = 1 (holdback-free TTFT, P2-C §5), goes through the P2-C Bench (memory / swap /
pressure SafetyGuard and power guard checked before every request) and records the prefix-chained 256-token chunk
keys of the locally rendered prompt, so cache-state estimators can be replayed offline. After each phase the rows
are aligned with the runtime-reported cache restores in the LM Studio server log (annotated_*.jsonl); raw files
are never modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments" / "p2f_cross_device"))
from common import load_script, client  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime import lms_cache_log as LCL  # noqa: E402
from adaptive_memory.runtime.cache_state import key_hex  # noqa: E402

p2c = load_script("p2c_prefix")
p2c.MEASURE_TOKENS = 1
OUT = ROOT / "results" / "p2g"
MODEL = "google/gemma-4-e4b"
SEED0 = 5_000_000          # disjoint from all earlier seeds (P2-C/P2-F use < 1e6)


def preflight(phase: str) -> dict:
    c = client()
    det = c.model_details()
    loaded = [m for m in det if m.get("state") == "loaded"]
    llms = [m["id"] for m in loaded if m.get("type") in ("llm", "vlm")]
    pf = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "phase": phase, "loaded_llms": llms,
          "loaded_context": {m["id"]: m.get("loaded_context_length") for m in loaded},
          "pressure_level": mon.pressure_level(), "swap_mb": mon.swap_used_mb(), "power": mon.power_state(),
          "adapter_watts": mon.adapter_watts(), "power_guard": mon.power_guard()}
    pf["ok"] = (llms == [MODEL] and pf["pressure_level"] <= 1 and pf["power_guard"] is None
                and (pf["loaded_context"].get(MODEL) or 0) >= 32768)
    d = OUT / phase
    d.mkdir(parents=True, exist_ok=True)
    (d / f"preflight_{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(json.dumps(pf, indent=1))
    c.close()
    return pf


class G(p2c.Bench):
    """Bench with chunk keys recorded per request."""

    def __init__(self, phase):
        p2c.OUT = OUT / phase
        super().__init__(phase, "")
        self._filler = {}

    def fill(self, seed, n):
        k = (seed, n)
        if k not in self._filler:
            self._filler[k] = self.filler_ids(n, seed)
        return self._filler[k]

    def ids_of(self, segs):
        out = []
        for s, n in segs:
            out += self.fill(SEED0 + s, n)
        return out

    def go(self, ids, *, cond, rep=0, kind="measure", extra=None):
        rend = self.tok.rendered(self.tok.dec(ids))
        ex = {"ck": key_hex(rend), "rend_sha": hashlib.sha256(json.dumps(rend).encode()).hexdigest()[:16],
              **(extra or {})}
        return self.send(ids, cond=cond, rep=rep, kind=kind, max_tokens=1, extra=ex)


# ------------------------------------------------------------------ development characterisation
def chunk(b: G, reps: int):
    """Chunk granularity: X (8K) then variants sharing X's first o content tokens."""
    offs = [1000, 1019, 1020, 1021, 1100, 1276, 1277, 1532, 4000, 7900]
    for rep in range(reps):
        X = b.fill(SEED0 + 10_000 + rep, 8000)
        for o in offs:
            b.go(X, cond="chunk", rep=rep, kind="prime", extra={"offset": o})
            V = X[:o] + b.fill(SEED0 + 11_000 + rep * 100 + o, 8000 - o)
            b.go(V, cond="chunk", rep=rep, extra={"offset": o})


CAPACITY = [  # (A tokens, other tokens, k values) chosen to straddle full / partial / no survival
    (8192, 2048, [10, 12, 13, 14, 15, 16, 18]),
    (2048, 8192, [3, 4, 5]),
    (8192, 16384, [1, 2]),
    (4096, 4096, [6, 7, 8, 9]),
]


def capacity(b: G, reps: int):
    for rep in range(reps):
        for ci, (la, lo, ks) in enumerate(CAPACITY):
            for k in ks:
                base = 20_000 + rep * 10_000 + ci * 1000 + k * 20
                A = b.fill(SEED0 + base, la - 9)
                cond = f"cap_A{la}_o{lo}_k{k}"
                b.go(A, cond=cond, rep=rep, kind="prime")
                for j in range(k):
                    b.go(b.fill(SEED0 + base + 1 + j, lo - 9), cond=cond, rep=rep, kind="other")
                b.go(A, cond=cond, rep=rep, extra={"k": k, "A": la, "other": lo})


def lru(b: G, reps: int):
    """LRU vs FIFO and prefix-only touch. A, others 8K."""
    for rep in range(reps):
        base = 60_000 + rep * 1000
        for ci, cond in enumerate(("no_touch", "touch_full", "touch_prefix")):
            s = base + ci * 100
            A = b.fill(SEED0 + s, 8183)
            b.go(A, cond=cond, rep=rep, kind="prime")
            b.go(b.fill(SEED0 + s + 1, 8183), cond=cond, rep=rep, kind="other")
            b.go(b.fill(SEED0 + s + 2, 8183), cond=cond, rep=rep, kind="other")
            if cond == "touch_full":
                b.go(A, cond=cond, rep=rep, kind="touch")
            elif cond == "touch_prefix":
                b.go(A[:4000] + b.fill(SEED0 + s + 9, 4183), cond=cond, rep=rep, kind="touch")
            b.go(b.fill(SEED0 + s + 3, 8183), cond=cond, rep=rep, kind="other")
            b.go(b.fill(SEED0 + s + 4, 8183), cond=cond, rep=rep, kind="other")
            b.go(A, cond=cond, rep=rep)


def grid(b: G, reps: int):
    """TTFT over (cached C, uncached U). Cached prefixes are chunk-aligned in rendered tokens (4 template tokens)."""
    for rep in range(reps):
        for C in (0, 2048, 4096, 8192, 12288, 16384):
            base = b.fill(SEED0 + 80_000 + rep * 100 + C // 1024, max(C, 256) + 4200)
            if C:
                b.go(base, cond="grid", rep=rep, kind="prime", extra={"C_target": C})
            for U in (256, 1024, 2048, 4096):
                head = base[:C - 4] if C else []
                V = head + b.fill(SEED0 + 90_000 + rep * 1000 + C // 256 + U, U)
                b.go(V, cond="grid", rep=rep, extra={"C_target": C, "U_target": U})
            if C:
                b.go(base[:C + 1000], cond="grid", rep=rep, kind="repeat_prefix", extra={"C_target": C})


def traces(b: G, which: str):
    spec = json.loads((ROOT / "datasets" / "p2g" / f"{which}_traces.json").read_text())
    man = json.loads((ROOT / "datasets" / "p2g" / f"{which}_MANIFEST.json").read_text())
    sha = hashlib.sha256((ROOT / "datasets" / "p2g" / f"{which}_traces.json").read_bytes()).hexdigest()
    if sha != man["sha256"]:
        raise SystemExit(f"{which} traces do not match the frozen manifest")
    for tid, steps in spec["traces"].items():
        for st in steps:
            b.go(b.ids_of(st["segs"]), cond=tid, rep=st["step"], kind=st["kind"],
                 extra={"trace": tid, "step": st["step"], "session": st["session"], "event": st["event"],
                        "traces_sha": sha})


def heldout_guard():
    f = ROOT / "results" / "p2g" / "frozen_model.json"
    if not f.exists():
        raise SystemExit("held-out run refused: results/p2g/frozen_model.json missing (fit and freeze on dev first)")
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", str(f)], cwd=ROOT, capture_output=True).returncode == 0
    clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(f)], cwd=ROOT).returncode == 0
    if not (tracked and clean):
        raise SystemExit("held-out run refused: frozen_model.json must be committed and unchanged")
    if (OUT / "traces_heldout" / "raw_traces_heldout.jsonl").exists():
        raise SystemExit("held-out run refused: it has already been run once")


def annotate(phase: str):
    d = OUT / phase
    raw = d / f"raw_{phase}.jsonl"
    rows = [json.loads(l) for l in open(raw)]
    ann, st = LCL.annotate(rows)
    with open(d / f"annotated_{phase}.jsonl", "w") as f:
        for r in ann:
            f.write(json.dumps(r) + "\n")
    files = LCL.log_files(rows[0]["wall_start"], rows[-1]["wall_start"], st.get("offset_h", 0) * 3600)
    st["budgets"] = LCL.read_budgets(files)
    (d / f"alignment_{phase}.json").write_text(json.dumps(st, indent=1))
    print("aligned", st["aligned"], "/", st["n"], "offset_h", st["offset_h"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["smoke", "chunk", "capacity", "lru", "grid", "traces_dev", "traces_heldout", "annotate"])
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--target", default=None, help="phase to annotate (annotate only)")
    a = ap.parse_args()
    if a.phase == "annotate":
        return annotate(a.target)
    if a.phase == "traces_heldout":
        heldout_guard()
    pf = preflight(a.phase)
    if not pf["ok"]:
        raise SystemExit(f"preflight failed: {json.dumps(pf)[:600]}")
    b = G(a.phase)
    try:
        if a.phase == "smoke":       # 1 rep of the chunk experiment, separate output directory
            chunk(b, 1)
        elif a.phase == "chunk":
            chunk(b, a.reps)
        elif a.phase == "capacity":
            capacity(b, a.reps)
        elif a.phase == "lru":
            lru(b, a.reps)
        elif a.phase == "grid":
            grid(b, a.reps)
        elif a.phase == "traces_dev":
            traces(b, "dev")
        elif a.phase == "traces_heldout":
            traces(b, "heldout")
    finally:
        b.close()
    time.sleep(3)   # let the server flush its log
    annotate(a.phase)


if __name__ == "__main__":
    main()
