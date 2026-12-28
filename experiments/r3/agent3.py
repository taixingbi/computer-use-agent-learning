"""Paper B R3: the R1/R2 agent (experiments/r1/agent.py, unchanged, hash-frozen in results/r1/frozen.json) with one
addition: a recovery-boundary barrier (docs/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_PROTOCOL.md section 3).

In a recovery attempt (attempt >= 1), immediately before the FIRST state-reconstruction operation (verified KV restore
for B5, recompute for B6; i.e. after process start, model load, journal read and before LLMPolicy.mem_before_op), the
agent:
  1. samples system headroom (experiments/p4d2/sensors.py, the R1/R2 definition) and writes <barrier>/ready.json
     atomically: {t, pid, attempt, headroom_mb, mlx_active_mb};
  2. waits for <barrier>/go.json written by the orchestrator (constrained: after the stressor has brought measured
     headroom into the trigger band; control: after the same stability check with no stressor);
  3. records the wait as event r3_go (wait_s) and continues with the unchanged R1/R2 recovery code.
If go.json does not appear within R3_BARRIER_TIMEOUT_S, the attempt ends with status barrier_timeout, exit 77.
The barrier is active only when R3_BARRIER_DIR is set; without it this file behaves exactly like agent.py.
The in-agent Paper A guard thread (exit 76 at headroom < 4,096 MiB, swap growth >= 64 MiB, ...) keeps running
during the wait. Run with the LM Studio engine Python, like agent.py.
"""
from __future__ import annotations

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
R1 = os.path.join(os.path.dirname(HERE), "r1")
sys.path.insert(0, R1)
import agent as A  # noqa: E402

EXIT_BARRIER_TIMEOUT = 77
POLL_S = 0.05


def _write_atomic(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def barrier(policy, agent, bdir, timeout_s):
    """Steps 1-3 above. Returns the go record."""
    os.makedirs(bdir, exist_ok=True)
    s = policy.S.sample(policy.mx)
    ready = {"t": time.time(), "pid": os.getpid(), "attempt": agent.attempt, "headroom_mb": s["headroom_mb"],
             "mlx_active_mb": policy.mx.get_active_memory() / A_MiB}
    agent.ev("r3_boundary_ready", headroom_mb=ready["headroom_mb"], mlx_active_mb=ready["mlx_active_mb"])
    _write_atomic(os.path.join(bdir, "ready.json"), ready)
    go_p = os.path.join(bdir, "go.json")
    t0 = time.time()
    while not os.path.exists(go_p):
        if time.time() - t0 > timeout_s:
            agent.ev("r3_barrier_timeout", wait_s=time.time() - t0)
            agent.write_rec("barrier_timeout"); os._exit(EXIT_BARRIER_TIMEOUT)
        time.sleep(POLL_S)
    try:
        go = json.load(open(go_p))
    except ValueError:
        time.sleep(0.1); go = json.load(open(go_p))
    agent.ev("r3_go", wait_s=time.time() - t0, t_ready=ready["t"], **{k: v for k, v in go.items() if k != "t"})
    return go


A_MiB = 1 << 20


def install():
    """Patch the two methods (class level, in this process only). Idempotent."""
    if getattr(A.Agent, "_r3_installed", False):
        return
    import llm_policy as LP                       # the same module object agent.py imports lazily (sys.path R1)
    orig_recover = A.Agent.recover
    orig_mbo = LP.LLMPolicy.mem_before_op

    def recover(self):
        bdir = os.environ.get("R3_BARRIER_DIR")
        if bdir and self.llm is not None:
            self.llm._r3 = {"agent": self, "dir": bdir, "pending": True,
                            "timeout": float(os.environ.get("R3_BARRIER_TIMEOUT_S", "180"))}
        return orig_recover(self)

    def mem_before_op(self):
        r3 = getattr(self, "_r3", None)
        if r3 and r3["pending"]:
            r3["pending"] = False                 # once per attempt: the first reconstruction operation only
            barrier(self, r3["agent"], r3["dir"], r3["timeout"])
        return orig_mbo(self)

    A.Agent.recover = recover
    LP.LLMPolicy.mem_before_op = mem_before_op
    A.Agent._r3_installed = True


if __name__ == "__main__":
    install()
    A.main()
