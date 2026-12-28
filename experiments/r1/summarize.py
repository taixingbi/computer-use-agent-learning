"""Paper B R1: evaluate the frozen acceptance criteria (docs/AGENT_RECOVERY_R1_PROTOCOL.md section 6) on the smoke
results in results/r1/*.json and write results/r1/summary.json. Post-hoc analysis code (not part of the frozen run
code); it only reads results and applies the criteria as written."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
R = os.path.join(ROOT, "results", "r1")


def load(n):
    p = os.path.join(R, f"{n}.json")
    return json.load(open(p)) if os.path.exists(p) else None


def ep(d, name):
    return next((e for e in d["episodes"] if e["name"] == name), None)


def ledger_hash(run_dir):
    db = sqlite3.connect(os.path.join(run_dir, "external.db"))
    rows = db.execute("SELECT event, tool, sig, key FROM ledger WHERE event IN ('applied','dedup','rejected') ORDER BY seq").fetchall()
    db.close()
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:16], rows


def texts(e):
    return [t for l in e["llm"] for t in l.get("turn_texts", [])]


def main():
    S = {}
    e1, e2, e3, e6 = load("E1"), load("E2"), load("E3"), load("E6s")
    S["E1"] = {"n": e1["n"], "agree": e1["agree"], "tamper_detected": not e1["tamper"]["recheck_ok_after_tamper"],
               "pass": e1["pass"]} if e1 else None
    S["E2_scripted"] = {"cases": len(e2["rows"]), "all_hit": all(r["hit"] for r in e2["rows"]),
                        "deterministic": all(r["deterministic"] for r in e2["rows"] if r.get("deterministic") is not None),
                        "pass": e2["pass"]} if e2 else None
    S["E3"] = {"n": e3["n"], "ok": e3["ok"], "pass": e3["pass"],
               "failed": [r["control"] for r in e3["rows"] if not r["ok"]]} if e3 else None
    S["E6s"] = {k: e6[k] for k in ("journal_add_ms", "journal_add_fullfsync_ms", "journal_bytes_per_record",
                                     "server_call_ms", "failure_free")} if e6 else None
    # ---- E4
    e4 = load("E4")
    if e4:
        inst = {}
        for e in e4["episodes"]:
            fam, j, s = e["name"].split("_")[:3]
            inst.setdefault((fam, j), {"B5": [], "B0": []})[s].append(e)
        rows, elig = [], 0
        for (fam, j), d in sorted(inst.items()):
            b5 = d["B5"]
            ok = [x["verdict"]["category"] == "recovered" for x in b5]
            oc = [x["verdict"]["overclaim"] for x in b5]
            e_ok = len(b5) == 3 and all(ok) and not any(oc)
            elig += e_ok
            t5 = [x["episode_s"] for x in b5]; t0 = [x["episode_s"] for x in d["B0"]]
            rows.append({"family": fam, "instance": j, "B5_pass": sum(ok), "B5_n": len(b5), "pass3": e_ok,
                         "overclaims": sum(oc), "B0_category": d["B0"][0]["verdict"]["category"] if d["B0"] else None,
                         "B5_episode_s_mean": sum(t5) / len(t5) if t5 else None, "B0_episode_s": t0[0] if t0 else None,
                         "B5_texts_identical_across_reps": len({json.dumps(texts(x)) for x in b5}) == 1,
                         "categories": [x["verdict"]["category"] for x in b5]})
        fams = {r["family"] for r in rows if r["pass3"]}
        ck = [ev for e in e4["episodes"] for ev in e.get("events", [])]
        S["E4"] = {"rows": rows, "eligible": elig, "n_instances": len(rows), "families_eligible": sorted(fams),
                   "go_rule": elig >= 7 and len(fams) == 3, "stopped": e4.get("stopped")}
    # ---- E5
    e5 = load("E5")
    if e5:
        rows = []
        for fam in ("outbox", "kv", "file"):
            u, r_, c = (ep(e5, f"{fam}_uninterrupted"), ep(e5, f"{fam}_middecode_restore"), ep(e5, f"{fam}_middecode_recompute"))
            if not (u and r_ and c):
                continue
            hu, ru = ledger_hash(os.path.join(R, "runs", "E5", f"{fam}_uninterrupted"))
            hr, _ = ledger_hash(os.path.join(R, "runs", "E5", f"{fam}_middecode_restore"))
            hc, _ = ledger_hash(os.path.join(R, "runs", "E5", f"{fam}_middecode_recompute"))
            tu = texts(u)
            # resumed attempt's turns (attempt 1) vs uninterrupted turns from the same step on (step 1)
            tr = r_["llm"][1]["turn_texts"] if len(r_["llm"]) > 1 else []
            tc = c["llm"][1]["turn_texts"] if len(c["llm"]) > 1 else []
            hit_r = any(x[0] == "fault" and x[1] == "mid_decode" for x in r_["events"][0])
            hit_c = any(x[0] == "fault" and x[1] == "mid_decode" for x in c["events"][0])
            rows.append({"family": fam, "fault_hit": hit_r and hit_c,
                         "restore_tokens_match": tr == tu[1:], "recompute_tokens_match": tc == tu[1:],
                         "ledger_match_restore": hr == hu, "ledger_match_recompute": hc == hu,
                         "categories": [u["verdict"]["category"], r_["verdict"]["category"], c["verdict"]["category"]],
                         "restore_how": [x for x in r_["events"][1] if x[0] in ("restore_ok", "restore_failed", "recompute")],
                         "recompute_how": [x for x in c["events"][1] if x[0] in ("restore_ok", "restore_failed", "recompute")]})
        S["E5"] = {"rows": rows, "deterministic": all(r["restore_tokens_match"] and r["recompute_tokens_match"] and
                                                      r["ledger_match_restore"] and r["ledger_match_recompute"] for r in rows)}
    # ---- E7
    e7 = load("E7")
    if e7:
        rows = []
        for k in range(3):
            b3, b0 = ep(e7, f"B3_k{k}"), ep(e7, f"B0_k{k}")
            if not (b3 and b0):
                continue
            v3, v0 = b3["verdict"], b0["verdict"]
            rows.append({"k": k, "B3": {x: v3[x] for x in ("category", "duplicates", "lost_work_resends")},
                         "B0": {x: v0[x] for x in ("category", "duplicates", "lost_work_resends")},
                         "B3_lossless": v3["category"] == "recovered" and v3["duplicates"] == 0 and v3["lost_work_resends"] == 0,
                         "B0_lost_work": v0["lost_work_resends"] >= 1,
                         "B3_recover_tokens": sum(l["prefill_tokens"] for l in b3["llm"][1:]),
                         "B0_recover_tokens": sum(l["prefill_tokens"] + l["decode_tokens"] for l in b0["llm"][1:]),
                         "B3_recover_s": b3["recover_s"], "B0_recover_s": b0["recover_s"]})
        u = ep(e7, "uninterrupted")
        S["E7"] = {"rows": rows, "uninterrupted": u["verdict"]["category"] if u else None,
                   "pass": len(rows) == 3 and all(r["B3_lossless"] for r in rows) and sum(r["B0_lost_work"] for r in rows) >= 2}
    # ---- E2llm
    el = load("E2llm")
    if el:
        rows = []
        for e in el["episodes"]:
            ev = [x for a in e["events"] for x in a]
            pts = [x[1] for x in ev if x[0] == "fault"]
            rows.append({"name": e["name"], "status": e["attempt_status"], "category": e["verdict"]["category"],
                         "duplicates": e["verdict"]["duplicates"], "lost_committed": e["verdict"]["lost_committed_resends"],
                         "fault_points_hit": pts, "refaults": e["verdict"]["refaults"],
                         "restore_events": [x for x in ev if x[0] in ("restore_ok", "restore_failed")],
                         "mem_ops": [o for l in e["llm"] for o in l.get("ops", [])],
                         "min_headroom_mb": min([l["min_headroom_mb"] for l in e["llm"] if l.get("min_headroom_mb")] or [None]) if e["llm"] else None})
        S["E2llm"] = {"rows": rows, "refault_calibration": el.get("refault_calibration"), "stopped": el.get("stopped")}
    ef = load("E2f")
    if ef:
        rows = []
        for e in ef["episodes"]:
            rows.append({"name": e["name"], "status": e["attempt_status"], "category": e["verdict"]["category"],
                         "refaults": e["verdict"]["refaults"], "mem_ops": [o for l in e["llm"] for o in l.get("ops", [])],
                         "min_headroom_mb": min(l["min_headroom_mb"] for l in e["llm"] if l.get("min_headroom_mb")),
                         "guard": [l.get("guard") for l in e["llm"]]})
        b6 = next(r for r in rows if r["name"] == "refault_real_B6"); b5 = next(r for r in rows if r["name"] == "refault_real_B5")
        S["E2f"] = {"rows": rows, "calibration": ef.get("refault_calibration"), "cotenant_acks": ef.get("cotenant_acks"),
                    "pass": b6["refaults"] > 0 and b5["refaults"] == 0}
    # ---- checkpoint cost (E4 B5 runs)
    if e4:
        ck = []
        for e in e4["episodes"]:
            d = os.path.join(R, "runs", "E4", e["name"])
            for a in sorted(f for f in os.listdir(d) if f.startswith("attempt_")):
                for x in json.load(open(os.path.join(d, a)))["events"]:
                    if x["e"] == "ckpt":
                        ck.append((x["bytes"], x["seconds"]))
        if ck:
            b = sorted(x[0] for x in ck); s = sorted(x[1] for x in ck)
            S["E6_kv_ckpt"] = {"n": len(ck), "bytes_median": b[len(b) // 2], "bytes_max": b[-1],
                               "seconds_median": s[len(s) // 2], "seconds_p95": s[int(0.95 * (len(s) - 1))]}
            per_ep = [sum(json.load(open(os.path.join(R, "runs", "E4", e["name"], "attempt_0.json")))["journal_bytes"] for _ in [0])
                      for e in e4["episodes"] if "_B5_" in e["name"]]
            ck_ep = {}
            for e in e4["episodes"]:
                if "_B5_" in e["name"]:
                    a0 = json.load(open(os.path.join(R, "runs", "E4", e["name"], "attempt_0.json")))
                    ck_ep[e["name"]] = sum(x["bytes"] for x in a0["events"] if x["e"] == "ckpt") + a0["journal_bytes"]
            m = sum(ck_ep.values()) / len(ck_ep)
            S["E6_kv_ckpt"]["B5_bytes_per_episode_mean"] = m
            S["E6_kv_ckpt"]["R2_per_task_write_budget_bytes"] = 2 * m
    json.dump(S, open(os.path.join(R, "summary.json"), "w"), indent=1)
    print(json.dumps({k: (v.get("pass", v.get("go_rule", v.get("deterministic"))) if isinstance(v, dict) else v)
                      for k, v in S.items()}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
