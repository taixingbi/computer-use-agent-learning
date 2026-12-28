"""P4-C1 supplementary SSD measurement (reported as supplementary; not part of the frozen protocol section 12 rule).

The section 12 cold reads are verified cold for the OS page cache (mincore = 0), but a read of a file written a few
milliseconds earlier can still be served by the storage controller's own cache, which the OS cannot see. This script
bounds that effect without root, on our own random-byte files only (no model, no GPU):

  1. durable write cost: write + fcntl(F_FULLFSYNC) (flushes the drive's write cache, unlike fsync on macOS), and
     write + fsync for comparison, for the three KV-file sizes of section 12;
  2. "aged" cold read: a target file is written and fully synced, its pages are dropped (msync MS_INVALIDATE), then
     FILLER_MB of other data are written and F_FULLFSYNCed (their pages dropped too), and after WAIT_S the target is
     read with F_NOCACHE after mincore confirms 0 resident pages; compared with an immediate cold read.

  .venv/bin/python experiments/p4c1/ssd_aging.py <out.json>
Every file is created under results/p4c1/offload/aging_work and removed. About 7 GB are written in total.
"""
from __future__ import annotations

import fcntl
import json
import os
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
src = (HERE / "offload_cost.py").read_text()
head = src[:src.index("def text(")]
for line in ("import mlx.core as mx  # noqa: E402", "from mlx.utils import tree_flatten, tree_unflatten  # noqa: E402",
             "import mlx_vlm.models.cache as C  # noqa: E402", "from mlx_vlm import load  # noqa: E402"):
    head = head.replace(line, "")
G = {"__name__": "ssd_aging_helpers"}
exec(head, G)                                  # mincore / msync helpers shared with offload_cost.py (no mlx import)
resident_fraction, drop_own_pages = G["resident_fraction"], G["drop_own_pages"]

F_FULLFSYNC, F_NOCACHE = 51, 48
SIZES = {"2K": 117_401_000, "4K": 171_868_000, "8K": 239_039_618}     # section 12 file sizes (bytes)
FILLER_MB, WAIT_S, REPS = 2048, 60, 3


def write(path, n, full):
    blob = os.urandom(n)
    t = time.perf_counter()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.write(fd, blob)
    t_w = time.perf_counter()
    if full:
        fcntl.fcntl(fd, F_FULLFSYNC)
    else:
        os.fsync(fd)
    t_s = time.perf_counter()
    os.close(fd)
    return {"write_s": t_w - t, "sync_s": t_s - t_w, "total_s": t_s - t}


def cold_read(path):
    r0 = resident_fraction(path)
    if r0:
        drop_own_pages(path)
    r1 = resident_fraction(path)
    fd = os.open(path, os.O_RDONLY); fcntl.fcntl(fd, F_NOCACHE, 1)
    t = time.perf_counter(); n = 0
    while (b := os.read(fd, 64 << 20)):
        n += len(b)
    dt = time.perf_counter() - t
    os.close(fd)
    return {"resident_before": r1, "verified_os_cold": r1 == 0, "read_s": dt, "gb_per_s": n / dt / 1e9}


def main():
    out = Path(sys.argv[1])
    work = out.parent / "aging_work"; work.mkdir(parents=True, exist_ok=True)
    res = {"filler_mb": FILLER_MB, "wait_s": WAIT_S, "writes": {}, "aged": [], "immediate": []}
    for name, n in SIZES.items():                                  # 1. durable write cost
        rows = []
        for rep in range(REPS):
            p = work / f"w_{name}_{rep}.bin"
            rows.append({"fsync": write(p, n, False)})
            rows[-1]["fullfsync"] = write(p, n, True)
            p.unlink()
        res["writes"][name] = {"rows": rows, "fsync_total_med_s": statistics.median(r["fsync"]["total_s"] for r in rows),
                               "fullfsync_total_med_s": statistics.median(r["fullfsync"]["total_s"] for r in rows)}
        print(name, res["writes"][name]["fsync_total_med_s"], res["writes"][name]["fullfsync_total_med_s"], flush=True)
    for rep in range(REPS):                                        # 2. immediate vs aged cold read (8K size)
        tgt = work / f"target_{rep}.bin"
        write(tgt, SIZES["8K"], True)
        res["immediate"].append(cold_read(tgt))
        write(tgt, SIZES["8K"], True)                              # fresh content, then age it
        drop_own_pages(tgt)
        for i in range(FILLER_MB // 256):
            f = work / f"filler_{i}.bin"
            write(f, 256 << 20, True); drop_own_pages(f); f.unlink()
        time.sleep(WAIT_S)
        res["aged"].append(cold_read(tgt))
        tgt.unlink()
        print("rep", rep, res["immediate"][-1], res["aged"][-1], flush=True)
    for k in ("immediate", "aged"):
        res[f"{k}_med_read_s"] = statistics.median(x["read_s"] for x in res[k])
        res[f"{k}_med_gb_per_s"] = statistics.median(x["gb_per_s"] for x in res[k])
    work.rmdir()
    out.write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k.endswith(("_s", "gb_per_s"))}, indent=1))


if __name__ == "__main__":
    main()
