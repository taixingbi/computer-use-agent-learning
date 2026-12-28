"""P4-D2 Phase F analysis (docs/P4D2_PROTOCOL.md section 9): gates F1-F4.

  .venv/bin/python experiments/p4d2/analyze_faults.py <out.json> <faults.json>
"""
import json
import sys


def main():
    out, path = sys.argv[1], sys.argv[2]
    d = json.load(open(path))
    log = d["log"]
    ver = [r for r in log if r.get("verify", True)]
    unv = [r for r in log if r.get("verify") is False]
    by = {}
    for r in ver:
        by.setdefault(r["case"], []).append(r)
    table = {c: {"n": len(rs), "success": sum(bool(r.get("success")) for r in rs),
                 "silent_wrong": sum(bool(r.get("silent_wrong")) for r in rs),
                 "paths": {p: sum(1 for r in rs if r.get("path") == p) for p in ("restore", "partial", "recompute")},
                 "restore_s_med": sorted(r.get("restore_s", 0) for r in rs)[len(rs) // 2] if rs else None,
                 "serve_s_med": sorted(r.get("serve_s", 0) for r in rs if "serve_s" in r)[len(rs) // 2] if rs and "serve_s" in rs[0] else None}
             for c, rs in by.items()}
    ctrl = {"n": len(unv), "silent_wrong": sum(bool(r.get("silent_wrong")) for r in unv),
            "paths": {p: sum(1 for r in unv if r.get("path") == p) for p in ("restore", "partial", "recompute")}}
    pr = by.get("press_restore", [])
    pg = by.get("press_gone_offload", [])
    g = {"F1_no_silent_wrong": all(not r.get("silent_wrong") for r in ver),
         "F2_all_correct": all(r.get("success") for r in ver),
         "F3_positive_control": ctrl["silent_wrong"] >= 1 if unv else None,
         "F4_press_restore": bool(pr) and all(r.get("success") and r.get("active_still_resident") and r.get("detected")
                                              and (r.get("fp_release_mb") or 0) > 0 for r in pr),
         "F4_press_gone_offload": bool(pg) and all(r.get("detected") and all(r.get("restores_verified_match") or [False])
                                                   and r.get("cooldown_respected") for r in pg)}
    if g["F3_positive_control"] is not True:
        g["oracle"] = "INCONCLUSIVE (positive control did not show a silent wrong)"
    if g["F1_no_silent_wrong"] and g["F2_all_correct"] and g["F4_press_restore"] and g["F4_press_gone_offload"] \
            and g["F3_positive_control"]:
        g["phase_f"] = "PASS"
    elif g["F1_no_silent_wrong"]:
        g["phase_f"] = "PARTIAL (no silent wrong)"
    else:
        g["phase_f"] = "FAIL"
    res = {"cases": table, "positive_control": ctrl, "press_restore": pr, "press_gone_offload": pg, "gates": g,
           "guard": d.get("guard"), "cotenant_safety": d.get("cotenant_safety"),
           "store_bytes_written": d.get("store_bytes_written")}
    json.dump(res, open(out, "w"), indent=1, default=str)
    for c, t in table.items():
        print(f"{c:20s} n={t['n']} success={t['success']} silent={t['silent_wrong']} paths={t['paths']}")
    print("control", ctrl)
    for r in pr:
        print("press_restore", {k: r.get(k) for k in ("detected", "active_still_resident", "fp_release_mb", "shed_sessions", "path")})
    for r in pg:
        print("press_gone", {k: r.get(k) for k in ("detected", "t_off_after_release_s", "rise_after_off_s", "cooldown_respected", "restores_verified_match")})
    print(json.dumps(g))


if __name__ == "__main__":
    main()
