"""P4-D2 signal characterisation on a probe trace: per segment, level and noise of every candidate signal.

  .venv/bin/python experiments/p4d2/analyze_signals.py results/p4d2/dev/probe_dev.json
"""
import json
import statistics as st
import sys

SIG = ["external_mb", "headroom_mb", "anon_mb", "wired_mb", "comp_mb", "used_nr_mb", "fp_mb", "avail_mb",
       "mx_active_mb", "mx_cache_mb", "skew_mb"]


def seg_rows(rows):
    out, cur = [], None
    for r in rows:
        key = (r.get("seg"), r.get("co_target_mb"), r.get("cpu"))
        if cur is None or cur["key"] != key:
            cur = {"key": key, "rows": []}; out.append(cur)
        cur["rows"].append(r)
    return out


def main(path):
    d = json.load(open(path))
    rows = d["samples"]
    print("samples", len(rows), "requests", len(d["requests"]), "abort", d["abort"], "high_stop", d["high_stop"])
    late = sorted(r["late_s"] for r in rows)
    print("sampler lateness p50/p99/max s", late[len(late) // 2], late[int(.99 * (len(late) - 1))], late[-1])
    for g in seg_rows(rows):
        rs = g["rows"]
        if len(rs) < 8:
            continue
        held = [r.get("co_held_mb") or 0 for r in rs]
        line = f"{str(g['key']):32s} n={len(rs):4d} held={min(held):5.0f}-{max(held):5.0f} "
        for k in ("external_mb", "headroom_mb", "anon_mb", "wired_mb", "fp_mb", "mx_active_mb", "skew_mb"):
            xs = [r[k] for r in rs if r.get(k) is not None]
            line += f"{k[:-3]}={st.median(xs):7.0f}±{st.pstdev(xs):5.0f} "
        line += f"p={max(r['pressure'] for r in rs)} swap+={rs[-1]['swap_mb'] - rows[0]['swap_mb']:.0f}"
        print(line)


if __name__ == "__main__":
    main(sys.argv[1])
