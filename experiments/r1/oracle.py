"""Paper B R1: end-to-end oracle over the mock external system, plus an independent re-checker.

Primary oracle: reads the external system's tables and its ledger of APPLIED effects (written atomically with them),
and judges the episode against the task's external-state spec. It never uses the agent's own claim, except to score
over-claiming.

Independent re-checker (a second code path, as in AgentFaultBench's stdlib re-checker): rebuilds the external state by
replaying the ledger's 'applied' events from an empty world and recounts effects. It must agree with the tables and
with the primary counts; disagreement means the ledger or the oracle is wrong.

Outcome categories (precedence top-down): not_completed, completed_with_duplicate, completed_but_wrong,
completed_with_lost_work, recovered.
"""
from __future__ import annotations

import json
import os
import sqlite3


def _ledger(db):
    return [dict(seq=a, t=b, event=c, tool=d, sig=e, key=f, args=json.loads(g) if g else None) for a, b, c, d, e, f, g in
            db.execute("SELECT seq,t,event,tool,sig,key,args FROM ledger ORDER BY seq")]


def _tables(db):
    st = {}
    for p, c in db.execute("SELECT path, content FROM fs"):
        st[f"fs:{p}"] = c
    for k, v in db.execute("SELECT key, value FROM kv"):
        st[f"kv:{k}"] = v
    st["outbox"] = [f"{t}|{b}" for t, b in db.execute("SELECT to_, body FROM outbox ORDER BY id")]
    return st


def replay(ledger):
    """Re-checker: rebuild state from applied events only."""
    fs, kv, outbox = {}, {}, []
    for e in ledger:
        if e["event"] != "applied":
            continue
        a, t = e["args"], e["tool"]
        if t == "outbox_send":
            outbox.append(f"{a['to']}|{a['body']}")
        elif t == "kv_set":
            kv[a["key"]] = int(a["value"])
        elif t == "kv_incr":
            kv[a["key"]] = kv.get(a["key"], 0) + int(a["delta"])
        elif t == "fs_write":
            fs[a["path"]] = a["content"]
        elif t == "fs_append":
            fs[a["path"]] = fs.get(a["path"], "") + a["line"] + "\n"
    st = {f"fs:{k}": v for k, v in fs.items()}
    st.update({f"kv:{k}": v for k, v in kv.items()})
    st["outbox"] = outbox
    return st


def _sig(step):
    from toolserver import signature
    return signature(step["tool"], step["args"])


def judge(task, server_db, journal_db=None, claim_path=None, crash_times=(), attempts=()):
    db = sqlite3.connect(server_db)
    led = _ledger(db); tables = _tables(db); db.close()
    applied = [e for e in led if e["event"] == "applied"]
    counts = {}
    for e in applied:
        counts[e["sig"]] = counts.get(e["sig"], 0) + 1
    req = task["expect"]["effects"]
    plan_sigs = {_sig(s) for s in task["plan"]}
    idem_sigs = {_sig(s) for s in task["plan"] if s["tool"] in ("kv_set", "fs_write")}
    dup = sum(max(0, counts.get(s, 0) - n) for s, n in req.items())
    omit = sum(max(0, n - counts.get(s, 0)) for s, n in req.items()) + sum(1 for s in idem_sigs if counts.get(s, 0) == 0)
    redundant_idem = sum(max(0, counts.get(s, 0) - 1) for s in idem_sigs)
    collateral = sum(c for s, c in counts.items() if s not in plan_sigs)
    state_ok = all(tables.get(k) == v for k, v in task["expect"]["state"].items())
    # re-checker
    rep = replay(led)
    rcounts = {}
    for e in led:
        if e["event"] == "applied":
            rcounts[e["sig"]] = rcounts.get(e["sig"], 0) + 1
    recheck_ok = (rep == tables) and (rcounts == counts)
    # lost work: an effect request re-sent after a crash although that effect had been applied before the crash
    first_applied = {}
    for e in applied:
        first_applied.setdefault(e["sig"], e["t"])
    lost, lost_committed = 0, 0
    durable_steps = []
    if journal_db and os.path.exists(journal_db):
        jdb = sqlite3.connect(journal_db)
        rows = [dict(t=a, kind=b, step=c, data=json.loads(d)) for a, b, c, d in jdb.execute("SELECT t,kind,step,data FROM j ORDER BY seq")]
        jdb.close()
    else:
        rows = []
    for tc in crash_times:
        durable = set(r["step"] for r in rows if r["t"] < tc and r["kind"] == "outcome")
        for r in rows:
            if r["t"] < tc and r["kind"] == "snapshot":
                durable |= set(range(sum(1 for m in r["data"]["transcript"] if "result" in m)))
        for a in attempts:
            for ev in a.get("events", []):
                if ev["e"] == "ckpt" and ev["t"] < tc:
                    durable |= set(range(ev.get("n_done", 0)))
        durable_steps.append(sorted(durable))
        plan_index = {_sig(s): i for i, s in enumerate(task["plan"])}
        for e in led:
            if e["event"] == "received" and e["t"] > tc and e["sig"] in first_applied and first_applied[e["sig"]] < tc:
                lost += 1
                if plan_index.get(e["sig"]) in durable:
                    lost_committed += 1
    intents, outcomes = set(), set()
    for r in rows:
        if r["kind"] == "intent":
            intents.add(r["step"])
        if r["kind"] == "outcome":
            outcomes.add(r["step"])
    orphaned = len(intents - outcomes)
    claimed = bool(claim_path and os.path.exists(claim_path) and json.load(open(claim_path)).get("claimed_success"))
    ev_names = [ev["e"] for a in attempts for ev in a.get("events", [])]
    ambiguous = ev_names.count("ambiguous"); unresolved = ev_names.count("unresolved")
    refaults = sum(1 for a in attempts if any(ev["e"] == "refault" for ev in a.get("events", [])))
    if not claimed:
        cat = "not_completed"
    elif dup > 0:
        cat = "completed_with_duplicate"
    elif omit > 0 or not state_ok or collateral > 0:
        cat = "completed_but_wrong"
    elif lost_committed > 0:
        cat = "completed_with_lost_work"
    else:
        cat = "recovered"
    return {"category": cat, "claimed": claimed, "overclaim": claimed and cat in ("completed_with_duplicate", "completed_but_wrong"),
            "duplicates": dup, "omissions": omit, "redundant_idempotent": redundant_idem, "collateral": collateral,
            "state_ok": state_ok, "recheck_ok": recheck_ok, "lost_work_resends": lost, "lost_committed_resends": lost_committed,
            "orphaned": orphaned, "ambiguous": ambiguous, "unresolved": unresolved, "refaults": refaults,
            "dedup_hits": sum(1 for e in led if e["event"] == "dedup"), "effect_counts": counts}
