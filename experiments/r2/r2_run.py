"""Paper B R2: baseline evaluation runner (docs/AGENT_RECOVERY_R2_PREREGISTRATION.md, frozen 055b330).

The schedule (results/r2/schedule.json) is generated deterministically from the pre-registration and committed before
any R2 measurement:
  instances   3 families x 3 instances, seeds 3000 + 100*family_index + j (R2 primary namespace)
  eligibility each instance once failure-free under B5 (9 episodes); ineligible instances are excluded and reported
  kill        3 families x 8 points x 3 steps x 3 instances = 216 cells, each run under B0..B6 (1512 episodes)
  memory      3 families x 3 instances x 3 kinds (d, e, f) = 27 cells x 7 baselines (189 episodes); 3000-word context,
              per-step checkpoints, H_int = 6144 MB; for B0/B1/B3/B4/B6, (d) and (e) are a pressure stop at post_durable
              followed by recovery under the co-tenant (pre-registration section 5)
  controls    declared before data: B2u (damaged newest checkpoint) and B5nr (late commit), one per instance (18)
Order: within each cell the 7 baselines run in a rotated order (rotation = cell index mod 7); cells are shuffled with
a fixed seed and split into sessions; the first episode of every session is a discarded warm-up (calibration seed).
Episodes are never replaced: a session that stops is resumed at the next episode not yet recorded.

usage (engine Python, only through experiments/r2/run_r2.sh):  r2_run.py <out.json> --session <name>
       (repo venv)                                             r2_run.py --make-schedule
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
R1 = os.path.join(ROOT, "experiments", "r1")
sys.path.insert(0, R1)
from driver import episode  # noqa: E402
from r1_run import Safety, kill, pressure, slim  # noqa: E402
from tasks import FAMILIES, make_task  # noqa: E402

OUT = os.path.join(ROOT, "results", "r2")
RUNS = os.path.join(OUT, "runs")
EPISODES = os.path.join(OUT, "episodes.jsonl")
SCHEDULE = os.path.join(OUT, "schedule.json")
BASES = ("B0", "B1", "B2", "B3", "B4", "B5", "B6")
CKPT_BASES = ("B2", "B5")
POINTS = ("pre_intent", "pre_dispatch", "inflight", "post_effect_pre_ack", "post_ack_pre_durable", "post_durable",
          "mid_prefill", "mid_decode")
H_INT = 6144.0
PAD_WORDS = 3000
LATE = 3.0
MAX_ATTEMPTS = 4
ATTEMPT_TIMEOUT_S = 300
N_KILL_SESSIONS, N_MEM_SESSIONS = 6, 3
MIN_FREE_DISK_GB = 60.0


def seed_of(fi, j):
    return 3000 + 100 * fi + j


def make_schedule():
    inst = [(fam, j, seed_of(fi, j)) for fi, fam in enumerate(FAMILIES) for j in range(3)]
    kill_cells = [{"kind": "kill", "family": f, "inst": j, "seed": s, "point": p, "step": st}
                  for (f, j, s) in inst for p in POINTS for st in range(3)]
    mem_cells = [{"kind": "mem", "family": f, "inst": j, "seed": s, "mem": m} for (f, j, s) in inst for m in "def"]
    r = random.Random(20261225)
    r.shuffle(kill_cells); r.shuffle(mem_cells)
    for i, c in enumerate(kill_cells + mem_cells):
        c["cell"] = i
        k = i % 7
        c["order"] = list(BASES[k:] + BASES[:k])
    sess = {"ELIG": [{"kind": "elig", "family": f, "inst": j, "seed": s, "order": ["B5"], "cell": f"elig-{f}-{j}"}
                     for (f, j, s) in inst]}
    for k in range(N_KILL_SESSIONS):
        sess[f"K{k + 1}"] = kill_cells[k::N_KILL_SESSIONS]
    for k in range(N_MEM_SESSIONS):
        sess[f"M{k + 1}"] = mem_cells[k::N_MEM_SESSIONS]
    sess["CTRL"] = [{"kind": "ctrl", "family": f, "inst": j, "seed": s, "ctrl": c, "order": [b], "cell": f"ctrl-{c}-{f}-{j}"}
                    for (f, j, s) in inst for c, b in (("damaged", "B2u"), ("late", "B5nr"))]
    n = sum(len(c["order"]) for v in sess.values() for c in v)
    return {"preregistration": "docs/AGENT_RECOVERY_R2_PREREGISTRATION.md @ 055b330", "instances": inst,
            "sessions": sess, "n_episodes": n, "n_registered": 9 + 7 * 243,
            "constants": {"H_INT": H_INT, "PAD_WORDS": PAD_WORDS, "LATE_S": LATE, "MAX_ATTEMPTS": MAX_ATTEMPTS,
                          "ATTEMPT_TIMEOUT_S": ATTEMPT_TIMEOUT_S}}


def eid(c, b):
    if c["kind"] == "kill":
        return f"kill:{c['family']}:{c['inst']}:{c['point']}:{c['step']}:{b}"
    if c["kind"] == "mem":
        return f"mem:{c['family']}:{c['inst']}:{c['mem']}:{b}"
    if c["kind"] == "ctrl":
        return f"ctrl:{c['ctrl']}:{c['family']}:{c['inst']}:{b}"
    return f"elig:{c['family']}:{c['inst']}:{b}"


def done_ids():
    if not os.path.exists(EPISODES):
        return set()
    return {json.loads(l)["id"] for l in open(EPISODES) if l.strip()}


def eligible():
    ok = {}
    if os.path.exists(EPISODES):
        for l in open(EPISODES):
            r = json.loads(l)
            if r["kind"] == "elig":
                ok[(r["family"], r["inst"])] = r["verdict"]["category"] == "recovered" and not r["verdict"]["overclaim"]
    return ok


def spec(c, b):
    """(task, fault, server_cfg, cotenant, damage_before, interrupt_mb) for one episode, from the pre-registration."""
    t = dict(make_task(c["family"], c["seed"], allow="R2"))
    if c["kind"] == "elig":
        return t, None, None, False, None, 0.0
    if c["kind"] == "ctrl":
        if c["ctrl"] == "damaged":
            return t, kill("post_durable", 2), None, False, 1, 0.0
        return t, kill("inflight", 1), {"delay_effect_n": 2, "delay_s": LATE}, False, None, 0.0
    if c["kind"] == "kill":
        p, s = c["point"], c["step"]
        cfg = {"delay_effect_n": s + 1, "delay_s": LATE} if p == "inflight" else None
        return t, kill(p, s), cfg, False, None, 0.0
    t["context_pad_words"] = PAD_WORDS
    m = c["mem"]
    if m == "f":
        return t, kill("post_durable", 1), None, True, None, H_INT
    if b in CKPT_BASES:
        if m == "d":
            return t, pressure("ckpt_write"), None, False, None, H_INT
        return t, [kill("post_durable", 1), pressure("restore", attempt=1)], None, False, None, H_INT
    return t, pressure("post_durable", 1), None, True, None, H_INT


def strip_tensors(run_dir):
    n = 0
    for root, _, files in os.walk(run_dir):
        for f in files:
            if f.endswith(".safetensors") or ".tmp" in f:
                p = os.path.join(root, f); n += os.path.getsize(p); os.remove(p)
    return n


def calibrate(sess_dir, safety, log, k):
    """Co-tenant sizing on calibration seeds (2000-2999), same context; rule as R1 E2llm / E2f."""
    tl = dict(make_task("kv", 2000 + k, allow="R2cal")); tl["context_pad_words"] = PAD_WORDS
    cal = {"task": tl["id"]}
    r6 = episode(tl, "B6", os.path.join(sess_dir, "cal_B6"), mode="llm", fault=kill("post_durable", 1),
                 timeout_s=ATTEMPT_TIMEOUT_S)
    r5 = episode(tl, "B5", os.path.join(sess_dir, "cal_B5"), mode="llm", fault=kill("post_durable", 1),
                 timeout_s=ATTEMPT_TIMEOUT_S)
    strip_tensors(os.path.join(sess_dir, "cal_B5"))
    ops6 = [o for a in r6["attempts"][1:] for o in (a.get("llm") or {}).get("ops", [])]
    ops5 = [o for a in r5["attempts"][1:] for o in (a.get("llm") or {}).get("ops", []) if o["op"] == "restore"]
    if not ops6 or not ops5:
        cal["skipped"] = "calibration recovery did not run"; return cal
    h_rec = min(o["headroom_before_mb"] for o in ops6)
    r_c = max(o["peak_rise_mb"] for o in ops6 if o["op"] == "recompute"); r_r = max(o["peak_rise_mb"] for o in ops5)
    gap = r_c - r_r; target_h = H_INT + r_r + gap / 2.0; cot = h_rec - target_h
    cal.update({"headroom_before_recovery_mb": h_rec, "recompute_rise_mb": r_c, "restore_rise_mb": r_r,
                "interrupt_mb": H_INT, "cotenant_mb": cot, "target_headroom_mb": target_h})
    if gap < 400 or cot <= 0 or target_h - r_c < 4096 + 1024:
        cal["skipped"] = "separation too small or the co-tenant would bring headroom near the 4 GiB guard"
    return cal


def run_session(out, name):
    sched = json.load(open(SCHEDULE))
    cells = sched["sessions"][name]
    sess_dir = os.path.join(RUNS, name); os.makedirs(sess_dir, exist_ok=True)
    safety = Safety()
    done = done_ids(); elig = eligible()
    res = {"session": name, "t0": time.time(), "warmup": None, "calibration": None, "n_run": 0, "stopped": None}
    log = lambda *a: print(time.strftime("%H:%M:%S"), *a, flush=True)  # noqa: E731

    def save():
        json.dump(res, open(out, "w"), indent=1)
    # discarded warm-up (calibration namespace)
    wt = make_task("outbox", 2900 + list(sched["sessions"]).index(name), allow="R2cal")
    w = episode(wt, "B0", os.path.join(sess_dir, "warmup"), mode="llm", timeout_s=ATTEMPT_TIMEOUT_S)
    res["warmup"] = {"category": w["verdict"]["category"], "episode_s": w["episode_s"]}; save()
    cal = None
    if name.startswith("M"):
        cal = calibrate(sess_dir, safety, log, int(name[1:])); res["calibration"] = cal; save(); log("calibration", cal)
    sys.path.insert(0, os.path.join(ROOT, "src"))
    from adaptive_memory.runtime.mem_workload import BackgroundWorkload
    for c in cells:
        if c["kind"] != "elig" and elig.get((c["family"], c["inst"])) is False:
            excluded = True
        else:
            excluded = False
        for b in c["order"]:
            i = eid(c, b)
            if i in done:
                continue
            why, snap = safety.check()
            free_gb = shutil.disk_usage(ROOT).free / 1e9
            if not why and free_gb < MIN_FREE_DISK_GB:
                why = f"free disk {free_gb:.0f} GB < {MIN_FREE_DISK_GB:.0f}"
            if why:
                res["stopped"] = why; save(); log("STOP", why); return 10
            rec = {"id": i, "session": name, "kind": c["kind"], "cell": c["cell"], "family": c["family"], "inst": c["inst"],
                   "seed": c["seed"], "baseline": b, "point": c.get("point"), "step": c.get("step"), "mem": c.get("mem"),
                   "ctrl": c.get("ctrl"), "safety_before": snap, "free_disk_gb": free_gb}
            if excluded:
                rec.update({"status": "excluded_ineligible"})
                open(EPISODES, "a").write(json.dumps(rec) + "\n"); continue
            t, fault, cfg, cot, dmg, imb = spec(c, b)
            rd = os.path.join(sess_dir, i.replace(":", "_"))
            between, wl = None, None
            if cot:
                if cal is None or cal.get("skipped"):
                    rec.update({"status": "not_run_calibration_skip", "calibration": cal})
                    open(EPISODES, "a").write(json.dumps(rec) + "\n"); continue
                wl = BackgroundWorkload(log_path=os.path.join(sess_dir, f"cotenant_{i.replace(':', '_')}.jsonl"),
                                        python=os.path.join(ROOT, ".venv", "bin", "python"))

                def between(att, client, wl=wl, mb=cal["cotenant_mb"]):
                    if att == 1:
                        wl.start(); rec["cotenant_ack"] = wl.set_target(mb, wait_s=60)
            try:
                r = episode(t, b, rd, mode="llm", fault=fault, server_cfg=cfg, damage_before=dmg, between=between,
                            interrupt_mb=imb, max_attempts=MAX_ATTEMPTS, timeout_s=ATTEMPT_TIMEOUT_S)
            finally:
                if wl is not None:
                    wl.stop(); rec["cotenant_safety_events"] = wl.safety_events()
            rec["tensor_bytes_deleted"] = strip_tensors(rd)
            rec.update({"status": "run", **slim(r)})
            rec["attempt_times"] = [{"t_start": a.get("t_start"), "t_end": a.get("t_end"), "status": a.get("status"),
                                     "rc": a.get("rc"), "recover_s": a.get("recover_s"),
                                     "recover_end": next((e["t"] for e in a.get("events", []) if e["e"] == "recover_end"), None),
                                     "ckpt_bytes": sum(e.get("bytes", 0) for e in a.get("events", []) if e["e"] == "ckpt"),
                                     "journal_bytes": a.get("journal_bytes", 0)} for a in r["attempts"]]
            open(EPISODES, "a").write(json.dumps(rec) + "\n")
            res["n_run"] += 1; save()
            v = r["verdict"]
            log(i, r["attempt_status"], v["category"], f"dup={v['duplicates']} lc={v['lost_committed_resends']} "
                f"rf={v['refaults']} {r['episode_s']:.0f}s")
            if any(a.get("status") == "safety_stop" or a.get("rc") == 76 for a in r["attempts"]):
                res["stopped"] = "Paper A safety guard tripped (exit 76)"; save(); log("STOP guard"); return 11
    res["t1"] = time.time(); save()
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?"); ap.add_argument("--session"); ap.add_argument("--make-schedule", action="store_true")
    a = ap.parse_args()
    if a.make_schedule:
        os.makedirs(OUT, exist_ok=True)
        s = make_schedule(); json.dump(s, open(SCHEDULE, "w"), indent=1)
        print({k: len(v) for k, v in s["sessions"].items()}, s["n_episodes"], s["n_registered"]); return 0
    return run_session(a.out, a.session)


if __name__ == "__main__":
    sys.exit(main())
