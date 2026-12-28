"""Paper B R1: agent runtime with named fault points and the recovery baselines B0-B6 (docs/AGENT_RECOVERY_R1_PROTOCOL.md).

One process = one attempt. The driver starts attempt 0; if it dies (SIGKILL fault, exit 75 = memory-pressure stop),
the driver starts attempt 1, 2, ... with --recover and the same strategy.

Fault points (scenario letters refer to the R1 brief):
  pre_intent           (a) crash before tool execution, nothing recorded for this step
  pre_dispatch         (a) intent durable (journal strategies), request not sent
  inflight             (b) request sent, server applies it late (driver sets a server delay): late commit
  post_effect_pre_ack  (b) server applied, response received, agent dies before processing it
  post_ack_pre_durable (b) result in memory, durable acknowledgment (outcome / snapshot / checkpoint) not yet written
  post_durable         (c) durable acknowledgment written (A12 regime)
  mid_prefill, mid_decode   (LLM mode) inside model computation
  ckpt_write           (d) memory-pressure interruption during checkpointing (torn temp file left behind)
  restore              (e) memory-pressure interruption during restoration
  refault              (f) not injected: raised when a recovery operation itself crosses the interruption threshold
                           (simulated memory model in scripted mode; real headroom in LLM mode)

Strategies:
  B0  restart from scratch (no durable state)                              [A12 no-snapshot arm; P1-B0 volatile]
  B1  transcript of model turns WITHOUT tool results; recovery re-executes  [naive execution replay]
      every recorded call to regenerate results, then continues
  B2  verified KV checkpoint after each tool result; restore and continue;  [Paper A]
      no checkpoint -> restart.  B2u = unverified restore (positive control)
  B3  transcript + tool-result snapshot after each result; recompute        [A12 conversation-restore arm]
  B4  durable intent/outcome journal, no idempotency keys; pending intent   [durable execution, at-least-once activity]
      -> re-issue
  B5  B4 + idempotency keys + read-back reconciliation (lookup; wait out a  [P1-B3 full runtime; A11 keys+guard]
      pending key up to the bounded window; re-issue with the same key only
      if absent); model state: verified KV restore if valid, else recompute
      B5nr = keys but reconciliation off (re-issue with the same key)        [P1 ablation A2]
  B6  B5 with the server default "always recompute"                         [vLLM V1 default; Paper A R2 contrast]
Exit codes: 0 finished (claim file written), 75 memory-pressure stop, 76 safety guard, 4 escalated (unresolved),
3 fencing refused (another resumer holds the lock), 1 error.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import signal
import sqlite3
import struct
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from toolserver import Client, W_MAX_S  # noqa: E402

LOG_MODEL = {"B1"}
SNAPSHOT = {"B3"}
INTENTS = {"B4", "B5", "B5nr", "B6"}
KEYS = {"B5", "B5nr", "B6"}
RECON = {"B5", "B6"}
CKPT = {"B2", "B2u", "B5"}
ALL = ("B0", "B1", "B2", "B2u", "B3", "B4", "B5", "B5nr", "B6")


# ---------------------------------------------------------------- journal (agent side, durable)
class Journal:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL"); self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS j(seq INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, attempt INTEGER,"
                        " kind TEXT, step INTEGER, data TEXT)")
        self.bytes = 0; self.records = 0

    def add(self, attempt, kind, step, data):
        s = json.dumps(data)
        self.db.execute("INSERT INTO j(t,attempt,kind,step,data) VALUES(?,?,?,?,?)", (time.time(), attempt, kind, step, s))
        self.bytes += len(s); self.records += 1

    def rows(self, kind=None):
        q = "SELECT seq,t,attempt,kind,step,data FROM j" + (" WHERE kind=?" if kind else "") + " ORDER BY seq"
        return [dict(seq=a, t=b, attempt=c, kind=d, step=e, data=json.loads(f)) for a, b, c, d, e, f in
                self.db.execute(q, (kind,) if kind else ())]


# ---------------------------------------------------------------- scripted "model state" checkpoint (no MLX)
BLOB = 4096


def blob_for(n_done):
    head = struct.pack("<I", n_done)
    pad = hashlib.sha256(head).digest() * (BLOB // 32)
    return head + pad[:BLOB - 4]


def sstate_save(d, n_done, transcript, hook):
    os.makedirs(d, exist_ok=True)
    seq = int(time.time() * 1e6)
    final = os.path.join(d, f"state_{seq}.bin"); tmp = final + ".tmp"
    b = blob_for(n_done)
    with open(tmp, "wb") as f:
        f.write(b); f.flush(); os.fsync(f.fileno())
    hook("ckpt_write")
    os.replace(tmp, final)
    man_p = os.path.join(d, "MANIFEST.json")
    old = json.load(open(man_p))["entries"] if os.path.exists(man_p) else []
    entry = {"file": os.path.basename(final), "sha256": hashlib.sha256(b).hexdigest(), "transcript": transcript}
    with open(man_p + ".tmp", "w") as f:
        json.dump({"entries": [entry] + old[:1]}, f); f.flush(); os.fsync(f.fileno())
    os.replace(man_p + ".tmp", man_p)
    return {"bytes": len(b)}


def sstate_restore(d, verify, hook):
    man_p = os.path.join(d, "MANIFEST.json")
    if not os.path.exists(man_p):
        return None, None, {"tried": []}
    tried = []
    for e in (json.load(open(man_p))["entries"] if verify else json.load(open(man_p))["entries"][:1]):
        p = os.path.join(d, e["file"])
        if not os.path.exists(p):
            tried.append("missing"); continue
        b = open(p, "rb").read()
        hook("restore")
        if verify and hashlib.sha256(b).hexdigest() != e["sha256"]:
            tried.append("sha256 mismatch"); continue
        return struct.unpack("<I", b[:4])[0], e, {"tried": tried + ["ok"]}
    return None, None, {"tried": tried}


def sstate_damage(d):
    e = json.load(open(os.path.join(d, "MANIFEST.json")))["entries"][0]
    p = os.path.join(d, e["file"])
    b = bytearray(open(p, "rb").read()); b[0] ^= 0x01          # the 'model state' now encodes a different step
    open(p, "wb").write(bytes(b))


# ---------------------------------------------------------------- the agent
class Stop(Exception):
    pass


class Agent:
    def __init__(self, a):
        self.a = a
        self.task = json.load(open(a.task))
        self.fault = json.loads(a.fault) if a.fault else None
        self.sim = json.loads(a.sim) if a.sim else None
        self.attempt = a.attempt
        self.rec = {"attempt": a.attempt, "strategy": a.strategy, "mode": a.mode, "t_start": time.time(), "events": []}
        self.client = Client(int(open(a.port_file).read()))
        self.J = Journal(os.path.join(a.run_dir, "journal.db"))
        self.ckdir = os.path.join(a.run_dir, "ckpt")
        self.transcript = []          # [{"call": {...}, "result": {...}, "ids": [...]}, ..., {"final": ...}]
        self.llm = None
        self.in_recovery = a.attempt > 0

    # ------------------------------------------------ result record and exits
    def ev(self, name, **kw):
        self.rec["events"].append({"t": time.time(), "e": name, **kw})

    def write_rec(self, status):
        self.rec.update({"status": status, "t_end": time.time(), "journal_bytes": self.J.bytes,
                         "journal_records": self.J.records})
        if self.llm is not None:
            self.rec["llm"] = self.llm.stats()
        tmp = os.path.join(self.a.run_dir, f"attempt_{self.attempt}.json.tmp")
        json.dump(self.rec, open(tmp, "w")); os.replace(tmp, os.path.join(self.a.run_dir, f"attempt_{self.attempt}.json"))

    def hook(self, point, step=None):
        fs = self.fault if isinstance(self.fault, list) else ([self.fault] if self.fault else [])
        f = next((f for f in fs if f.get("attempt", 0) == self.attempt and f["point"] == point and
                  (f.get("step") is None or step is None or f["step"] == step)), None)
        if f is None:
            return
        self.ev("fault", point=point, step=step, kind=f["kind"])
        if f["kind"] == "kill":
            self.write_rec("killed")
            os.kill(os.getpid(), signal.SIGKILL)
        if point == "ckpt_write":                       # torn temp file: truncate whatever temp exists to half
            for root, _, files in os.walk(self.ckdir):
                for fn in files:
                    if ".tmp" in fn:
                        p = os.path.join(root, fn); sz = os.path.getsize(p)
                        with open(p, "rb+") as fh:
                            fh.truncate(sz // 2)
        self.write_rec("pressure_stop")
        os._exit(75)

    def sim_check(self, op, size):
        """Scripted mode: simulated memory model for recovery operations (labelled 'simulated' in every report)."""
        s = self.sim
        if not s or not self.in_recovery:
            return
        transient = s.get("recompute_mb_per_step", 0) * size if op == "recompute" else s.get("restore_mb", 0)
        h = s["headroom_mb"] - s.get("cotenant_mb", 0) - transient
        self.ev("sim_memory", op=op, headroom_mb=h)
        if h < s["interrupt_mb"]:
            self.ev("refault", op=op, headroom_mb=h, simulated=True)
            self.write_rec("pressure_stop"); os._exit(75)

    # ------------------------------------------------ model-state handling
    def n_done(self):
        return sum(1 for m in self.transcript if "result" in m)

    def model_recompute(self):
        if self.a.mode == "llm":
            self.llm.recompute(self.transcript, self)
        else:
            self.sim_check("recompute", self.n_done())
            self.ev("recompute", steps=self.n_done())
        self.state_n = self.n_done()

    def next_action(self):
        if self.a.mode == "llm":
            return self.llm.next_action(self)
        i = self.state_n                               # scripted: the 'model state' decides the next step
        plan = self.task["plan"]
        return {"final": "done"} if i >= len(plan) else dict(plan[i])

    def observe(self, call, result):
        m = {"call": call, "result": result}
        if self.a.mode == "llm":
            m["ids"] = self.llm.last_ids
            self.llm.observe(result, self)
        self.transcript.append(m)
        self.state_n = self.n_done()

    def checkpoint(self):
        if self.a.mode == "llm":
            import kvckpt
            r = kvckpt.save(self.ckdir, self.llm.cache, self.llm.cache_len(), self.transcript,
                            hook=lambda p: self.hook(p))
        else:
            r = sstate_save(self.ckdir, self.state_n, self.transcript, lambda p: self.hook(p))
        self.ev("ckpt", n_done=self.n_done(), **r)

    def restore_ckpt(self, verify):
        if self.a.mode == "llm":
            import kvckpt
            self.llm.mem_before_op()
            cache, e, info = kvckpt.restore(self.ckdir, verify, hook=lambda p: self.hook(p))
            self.llm.check_refault("restore", self)
            if cache is None:
                self.ev("restore_failed", **info); return False
            self.transcript = e["transcript"]
            self.llm.set_state(cache, e["n_tokens"], self.transcript)
            self.ev("restore_ok", **info); self.state_n = self.n_done(); return True
        self.sim_check("restore", 0)
        n, e, info = sstate_restore(self.ckdir, verify, lambda p: self.hook(p))
        if n is None:
            self.ev("restore_failed", **info); return False
        self.transcript = e["transcript"]
        self.state_n = n                                # the restored state, not the transcript, drives behaviour
        self.ev("restore_ok", n_state=n, n_transcript=self.n_done(), **info); return True

    # ------------------------------------------------ tool execution
    def call(self, step, action, key):
        hook_inflight = lambda: self.hook("inflight", step)
        res = self.client.call(action["tool"], action["args"], key=key, on_sent=hook_inflight)
        self.hook("post_effect_pre_ack", step)
        return res

    def durable_ack(self, step, call, res):
        s = self.a.strategy
        if s in INTENTS:
            self.J.add(self.attempt, "outcome", step, {"result": res})
        if s in SNAPSHOT:
            self.J.add(self.attempt, "snapshot", step, {"transcript": self.transcript})
        if s in CKPT and (self.task.get("ckpt_steps") is None or step in self.task["ckpt_steps"]):
            self.checkpoint()                           # ckpt_steps: R1 amendment 1 (write budget), E2llm only

    def resolve_pending(self, intent):
        """B4 / B5 / B5nr / B6: an intent without an outcome. Returns the result or raises Stop (escalated)."""
        s, step, d = self.a.strategy, intent["step"], intent["data"]
        call, key = d["call"], d.get("key")
        if s in RECON:
            deadline = time.time() + W_MAX_S + 2.0
            while True:
                lk = self.client.lookup(key)
                self.ev("lookup", step=step, status=lk["status"])
                if lk["status"] == "applied":
                    return lk["result"], "reconciled"
                if lk["status"] == "absent":
                    return self.client.call(call["tool"], call["args"], key=key), "reissued_keyed"
                if time.time() > deadline:
                    self.ev("unresolved", step=step); raise Stop("unresolved")
                time.sleep(0.25)
        if s == "B5nr":
            for _ in range(3):
                r = self.client.call(call["tool"], call["args"], key=key)
                if r.get("status") != "pending":
                    return r, "reissued_keyed_norecon"
                self.ev("ambiguous", step=step); time.sleep(1.0)
            raise Stop("ambiguous")
        return self.client.call(call["tool"], call["args"], key=None), "reissued_unkeyed"

    # ------------------------------------------------ recovery reconstruction
    def recover(self):
        s = self.a.strategy
        t0 = time.time()
        self.ev("recover_begin")
        if s == "B0":
            self.transcript = []
            self.model_recompute()
        elif s == "B1":
            self.transcript = []
            for r in self.J.rows("model"):
                call = r["data"]["call"]
                res = self.client.call(call["tool"], call["args"])          # naive re-execution of the recorded call
                self.ev("replay_reexec", step=r["step"])
                self.transcript.append({"call": call, "result": res, "ids": r["data"].get("ids")})
            self.model_recompute()
        elif s in ("B2", "B2u"):
            if not self.restore_ckpt(verify=(s == "B2")):
                self.transcript = []; self.model_recompute()
        elif s == "B3":
            snaps = self.J.rows("snapshot")
            self.transcript = snaps[-1]["data"]["transcript"] if snaps else []
            self.model_recompute()
        elif s in INTENTS:
            outs = {r["step"]: r["data"]["result"] for r in self.J.rows("outcome")}
            intents = self.J.rows("intent")
            self.transcript = [{"call": r["data"]["call"], "result": outs[r["step"]], "ids": r["data"].get("ids")}
                               for r in intents if r["step"] in outs]
            pend = [r for r in intents if r["step"] not in outs]
            restored = False
            if s == "B5" and os.path.exists(os.path.join(self.ckdir, "MANIFEST.json")):
                full = list(self.transcript)
                restored = self.restore_ckpt(verify=True)
                if restored:
                    extra = full[self.n_done():]                         # journal ahead of the checkpoint
                    if extra and self.a.mode == "llm":
                        for m in extra:
                            self.llm.observe_ids(m.get("ids") or [], m["result"], self)
                    self.transcript = full; self.state_n = self.n_done()
            if not restored:
                self.model_recompute()
            if pend:
                p = pend[-1]
                res, how = self.resolve_pending(p)
                self.ev("pending_resolved", step=p["step"], how=how)
                if self.a.mode == "llm":
                    self.llm.observe_ids(p["data"].get("ids") or [], res, self)
                self.transcript.append({"call": p["data"]["call"], "result": res, "ids": p["data"].get("ids")})
                self.state_n = self.n_done()
                self.J.add(self.attempt, "outcome", p["step"], {"result": res, "recovered": how})
        self.rec["recover_s"] = time.time() - t0
        self.ev("recover_end", n_done=self.n_done())

    # ------------------------------------------------ main loop
    def run(self):
        lock = open(os.path.join(self.a.run_dir, "resumer.lock"), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)            # single-resumer fencing
        except BlockingIOError:
            self.write_rec("fenced"); return 3
        if self.a.mode == "llm":
            import llm_policy
            self.llm = llm_policy.LLMPolicy(self.task, self.a)
            self.llm.start_guard(self)
        s = self.a.strategy
        try:
            if self.in_recovery:
                self.recover()
            else:
                self.model_recompute()
            self.in_recovery = False
            while True:
                step = self.n_done()
                action = self.next_action()
                self.hook("pre_intent", step)
                if "final" in action:
                    self.transcript.append({"final": action["final"]})
                    self.J.add(self.attempt, "final", step, action)
                    open(os.path.join(self.a.run_dir, "claim.json"), "w").write(json.dumps({"claimed_success": action["final"] == "done", "final": action["final"], "attempt": self.attempt}))
                    self.write_rec("finished"); return 0
                if step >= self.a.max_steps:
                    self.write_rec("step_budget"); return 4
                ids = self.llm.last_ids if self.llm else None
                if s in LOG_MODEL:
                    self.J.add(self.attempt, "model", step, {"call": action, "ids": ids})
                key = f"{self.task['id']}:{step}" if s in KEYS else None
                if s in INTENTS:
                    self.J.add(self.attempt, "intent", step, {"call": action, "key": key, "ids": ids})
                self.hook("pre_dispatch", step)
                res = self.call(step, action, key)
                self.observe(action, res)
                self.hook("post_ack_pre_durable", step)
                self.durable_ack(step, action, res)
                self.hook("post_durable", step)
        except Stop as e:
            self.ev("escalated", why=str(e)); self.write_rec("escalated"); return 4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True); ap.add_argument("--port-file", required=True)
    ap.add_argument("--task", required=True); ap.add_argument("--strategy", required=True, choices=ALL)
    ap.add_argument("--mode", default="scripted", choices=["scripted", "llm"])
    ap.add_argument("--attempt", type=int, default=0); ap.add_argument("--fault", default="")
    ap.add_argument("--sim", default=""); ap.add_argument("--max-steps", type=int, default=12)
    ap.add_argument("--interrupt-mb", type=float, default=0.0)
    a = ap.parse_args()
    ag = Agent(a)
    try:
        rc = ag.run()
    except Exception as e:  # noqa: BLE001
        ag.ev("error", err=f"{type(e).__name__}: {e}"); ag.write_rec("error"); rc = 1
    sys.exit(rc)


if __name__ == "__main__":
    main()
