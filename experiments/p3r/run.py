"""P3-R runner: dynamic resource pressure and cache interaction (MacBook Air M5, Gemma 4 E4B, LM Studio).

Stages (all under `caffeinate -i -s`; only Gemma is loaded; the background allocator is always cleaned up):
  overhead   P3-R1  monitoring overhead: sampler cost + paired A/B latency with the sampler on/off
  calibrate  P3-R2  safe background-allocation levels (dev): step the allocator up until a stop rule fires
  design     write the trial design (blocks, user groups, condition order, workload levels) for a split
  r3         P3-R3  loaded context length x prompt length vs physical memory, cold and cached
  r4         P3-R4  multi-session cache/latency under background-memory workloads W0-W6, chron vs rel

python experiments/p3r/run.py overhead
python experiments/p3r/run.py calibrate --tag cal1
python experiments/p3r/run.py design --split dev|heldout
python experiments/p3r/run.py r3 --split dev|heldout [--smoke]
python experiments/p3r/run.py r4 --split dev|heldout [--smoke]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
import time
import uuid
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.llm.client import LLMError, LMStudioClient  # noqa: E402
from adaptive_memory.runtime import lms_cache_log as LCL  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402
from adaptive_memory.runtime.cache_state import key_hex  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402
from adaptive_memory.runtime.prompts import PromptBuilder  # noqa: E402

OUT = ROOT / "results" / "p3r"
DS = ROOT / "datasets" / "p3r"
MODEL = "google/gemma-4-e4b"
LMS = str(Path("~/.lmstudio/bin/lms").expanduser())
PARAMS = {"temperature": 0.0, "seed": 1234, "max_tokens": 128, "reasoning_effort": "none"}
WORKLOADS = ["W0", "W1", "W2", "W3", "W4", "W5", "W6"]
ORDERINGS = ["chron", "rel"]
N_USERS, N_Q = 4, 3          # users per block (interleaved sessions), queries per user
SETTLE_S, COOLDOWN_S = 10.0, 15.0


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def clients():
    rcfg = load_config("runtime.yaml")
    c = LMStudioClient(rcfg["server"]["base_url"], rcfg["server"]["rest_base_url"], rcfg["server"]["timeout_s"])
    tok = PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0)
    return rcfg, c, tok


def render(tok, content):
    return tok.tok.encode("<bos><|turn>user\n" + content + "<turn|>\n<|turn>model\n", add_special_tokens=False).ids


# ------------------------------------------------------------------ model control
def load_model(ctx: int, wait_s: float = 5.0) -> dict:
    """Fresh load (also empties the prompt cache, a temp file that lives as long as the model is loaded)."""
    subprocess.run([LMS, "unload", "--all"], capture_output=True, text=True, timeout=120)
    t0 = time.time()
    r = subprocess.run([LMS, "load", MODEL, "-c", str(ctx), "--parallel", "1", "-y"], capture_output=True,
                       text=True, timeout=600)
    load_s = time.time() - t0
    time.sleep(wait_s)
    pid = R.find_llm_pid()
    return {"ctx": ctx, "load_rc": r.returncode, "load_s": load_s, "llm_pid": pid, "t_loaded": time.time(),
            "mem_after_load": R.snapshot(pid)}


def cache_file(pid) -> dict:
    """Logical size of the engine's prompt-cache temp file. The file is unlinked after creation (no path to stat)
    and psutil does not list it, so the size comes from lsof (`-Fsn`), called outside timed regions."""
    try:
        out = subprocess.run(["lsof", "-p", str(pid), "-Fsn"], capture_output=True, text=True, timeout=10).stdout
        size = None
        for l in out.splitlines():
            if l.startswith("s"):
                size = int(l[1:])
            elif l.startswith("n") and "/tmp/tmp" in l and size is not None:
                return {"cache_file_mb": size / R.MiB}
            elif l.startswith("f"):
                size = None
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {"cache_file_mb": None}


def preflight(client, ctx_min=32768, allow_embed=False):
    det = client.model_details()
    loaded = [m for m in det if m.get("state") == "loaded"]
    llms = [m["id"] for m in loaded if m.get("type") in ("llm", "vlm")]
    embs = [m["id"] for m in loaded if m.get("type") == "embeddings"]
    pf = {"time": now(), "loaded_llms": llms, "loaded_embeddings": embs,
          "ctx": {m["id"]: m.get("loaded_context_length") for m in loaded}, "pressure": R.pressure_level(),
          **R.swap(), "available_mb": R.vm_stats()["available_mb"], "power": mon.power_record(),
          "battery_policy": mon.battery_policy(True)}
    pf["ok"] = (llms == [MODEL] and (allow_embed or not embs) and pf["pressure"] <= 1 and pf["battery_policy"] is None
                and (pf["ctx"].get(MODEL) or 0) >= ctx_min)
    return pf


def request(client, tok, content, sampler=None):
    ids = render(tok, content)
    if sampler:
        sampler.state["inflight"] = 1
    t0 = time.time()
    try:
        res = client.chat_stream(MODEL, [{"role": "user", "content": content}], **PARAMS)
        rd, err = res.to_dict(), None
    except LLMError as e:
        rd, err = {"content": "", "prompt_tokens": None}, str(e)[:300]
    t1 = time.time()
    if sampler:
        sampler.state["inflight"] = 0
    ct = rd.get("completion_tokens") or 0
    tpot = (rd["e2e_s"] - rd["ttft_s"]) / (ct - 1) if (ct > 1 and rd.get("ttft_s") is not None) else None
    return {"answer": rd.get("content"), "ttft_s": rd.get("ttft_s"), "e2e_s": rd.get("e2e_s"), "tpot_s": tpot,
            "prompt_tokens": rd.get("prompt_tokens"), "completion_tokens": rd.get("completion_tokens"),
            "finish_reason": rd.get("finish_reason"), "error": err, "wall_start": t0, "wall_end": t1,
            "local_prompt_tokens": len(ids), "prompt_token_match": rd.get("prompt_tokens") == len(ids),
            "ck": key_hex(ids)}


def status_io(out):
    p = out / "status.json"
    st = json.loads(p.read_text()) if p.exists() else {"state": "new", "events": []}
    def save(state=None, **ev):
        if state:
            st["state"] = state
        if ev:
            st["events"].append({"time": now(), **ev})
        p.write_text(json.dumps(st, indent=1))
    return st, save


def annotate(out, tag, raw_name):
    rows = [json.loads(l) for l in open(out / raw_name)]
    ann, stt = LCL.annotate(rows)
    files = [LCL.LOG_DIR / f[:7] / f for f in stt.get("files", [])]
    stt["budgets"] = LCL.read_budgets(files) if files else []
    with open(out / f"annotated_{tag}.jsonl", "w") as f:
        for r in ann:
            f.write(json.dumps(r) + "\n")
    (out / f"alignment_{tag}.json").write_text(json.dumps(stt, indent=1))
    print("aligned", stt["aligned"], "/", stt["n"])


# ------------------------------------------------------------------ R1 overhead
def overhead(n_pairs=10):
    rcfg, client, tok = clients()
    out = OUT / "r1_overhead"
    out.mkdir(parents=True, exist_ok=True)
    pf = preflight(client)
    if not pf["ok"]:
        raise SystemExit(f"preflight failed: {pf}")
    pid = R.find_llm_pid()
    # (a) sampler cost in isolation, 60 s at 2 Hz and 10 Hz
    micro = {}
    for hz in (2, 10):
        s = R.ResourceSampler(1 / hz, llm_pid=pid, keep_in_memory=False).start()
        cpu0 = psutil.Process().cpu_times()
        time.sleep(30)
        cpu1 = psutil.Process().cpu_times()
        o = s.stop()
        micro[f"{hz}hz"] = {**o, "mean_ms": o["wall_s"] / max(1, o["n"]) * 1e3,
                            "process_cpu_pct": ((cpu1.user + cpu1.system) - (cpu0.user + cpu0.system)) / 30 * 100}
    # (b) paired A/B: identical cold 4K prompts (fresh nonce each), sampler at 10 Hz vs off, alternating order
    body = json.loads((DS / "ctx_bank.json").read_text())["4096"]
    rows = []
    for i in range(n_pairs):
        for arm in (("on", "off") if i % 2 == 0 else ("off", "on")):
            content = f"Request {uuid.uuid4().hex}\n\n{body}\n\nQuestion: Summarize the text above in one sentence."
            s = R.ResourceSampler(0.1, llm_pid=pid, keep_in_memory=False).start() if arm == "on" else None
            r = request(client, tok, content)
            if s:
                s.stop()
            rows.append({"pair": i, "arm": arm, **{k: r[k] for k in ("ttft_s", "e2e_s", "tpot_s", "prompt_tokens",
                                                                      "completion_tokens", "error", "wall_start")}})
            time.sleep(1.0)
    res = {"preflight": pf, "micro": micro, "ab": rows}
    (out / "overhead.json").write_text(json.dumps(res, indent=1))
    import numpy as np
    for k in ("ttft_s", "e2e_s"):
        d = [next(r[k] for r in rows if r["pair"] == i and r["arm"] == "on") -
             next(r[k] for r in rows if r["pair"] == i and r["arm"] == "off") for i in range(n_pairs)]
        print(k, "on-off mean", np.mean(d), "sd", np.std(d, ddof=1))
    print(json.dumps(micro, indent=1))


# ------------------------------------------------------------------ R2 calibration
CAL_RULES = {"step_mb": 512, "max_mb": 8192, "hold_s": 6.0, "rate_mb_s": 1024,
             "stop_available_mb": 3686.4,      # 15% of 24 GiB: stricter than the 10% SafetyGuard floor
             "stop_pressure": 2, "stop_swap_growth_mb": 256, "probe_prompt": "8192"}


def calibrate(tag):
    """Step the allocator up with Gemma loaded; at every step hold, then run one cold 8K request (inference
    transient) and record the minimum available memory, pressure and swap growth. Stop at the first step that
    violates a rule; the safe limit is the last step that did not."""
    rcfg, client, tok = clients()
    out = OUT / "calibration"
    out.mkdir(parents=True, exist_ok=True)
    pf = preflight(client)
    if not pf["ok"]:
        raise SystemExit(f"preflight failed: {pf}")
    pid = R.find_llm_pid()
    body = json.loads((DS / "ctx_bank.json").read_text())[CAL_RULES["probe_prompt"]]
    s = R.ResourceSampler(0.25, path=out / f"samples_{tag}.jsonl", llm_pid=pid).start()
    swap0 = R.swap()["swap_used_mb"]
    steps, stop_reason = [], None
    lim = {"max_mb": CAL_RULES["max_mb"] + 64, "stop_grow_available_mb": 3000.0, "floor_available_mb": 2600.0,
           "max_swap_growth_mb": 1024.0}
    with BackgroundWorkload(lim, log_path=out / f"alloc_{tag}.jsonl") as w:
        s.set_alloc_pid(w.pid)
        level = 0
        while level <= CAL_RULES["max_mb"]:
            t0 = time.time()
            w.set_target(level, CAL_RULES["rate_mb_s"], wait_s=60)
            s.state["alloc_target_mb"] = level
            time.sleep(CAL_RULES["hold_s"])
            content = f"Request {uuid.uuid4().hex}\n\n{body}\n\nQuestion: Summarize the text above in one sentence."
            r = request(client, tok, content, s)
            time.sleep(2.0)
            win = s.window(t0, time.time())
            step = {"level_mb": level, "alloc_footprint_mb": (R.proc_mem(w.pid) or {}).get("footprint_mb"),
                    "ttft_s": r["ttft_s"], "e2e_s": r["e2e_s"], "error": r["error"], **win,
                    "swap_growth_mb": R.swap()["swap_used_mb"] - swap0, "alloc_alive": w.alive(),
                    "alloc_safety": w.safety_events()[-1:] if w.safety_events() else []}
            steps.append(step)
            print(json.dumps({k: step[k] for k in ("level_mb", "alloc_footprint_mb", "pressure_max", "available_mb_min",
                                                   "compressed_mb_max", "swap_growth_mb", "ttft_s")}), flush=True)
            if not w.alive() or step["alloc_safety"]:
                stop_reason = f"allocator safety event at {level} MiB: {step['alloc_safety']}"
            elif (win.get("pressure_max") or 1) >= CAL_RULES["stop_pressure"]:
                stop_reason = f"pressure {win['pressure_max']} at {level} MiB"
            elif (win.get("available_mb_min") or 0) < CAL_RULES["stop_available_mb"]:
                stop_reason = f"available {win['available_mb_min']:.0f} MiB < {CAL_RULES['stop_available_mb']:.0f} at {level} MiB"
            elif step["swap_growth_mb"] > CAL_RULES["stop_swap_growth_mb"]:
                stop_reason = f"swap growth {step['swap_growth_mb']:.0f} MiB at {level} MiB"
            if stop_reason:
                break
            level += CAL_RULES["step_mb"]
        w.set_target(0, 0, wait_s=30)
        t_rel = time.time()
        time.sleep(30)            # recovery trace after release
    s.stop()
    good = [x["level_mb"] for x in steps if x is not steps[-1] or not stop_reason]
    res = {"tag": tag, "time": now(), "rules": CAL_RULES, "preflight": pf, "steps": steps, "stop_reason": stop_reason,
           "safe_limit_mb": max(good) if good else 0, "t_release": t_rel}
    (out / f"calibration_{tag}.json").write_text(json.dumps(res, indent=1))
    print("stop:", stop_reason, "safe limit:", res["safe_limit_mb"])


# ------------------------------------------------------------------ design
def design(split):
    """Blocks of N_USERS users; in each block every (workload, ordering) condition once, in a seeded random order.
    Levels come from the frozen calibration summary (datasets/p3r/levels.json)."""
    lv = json.loads((DS / "levels.json").read_text())
    bank = [json.loads(l) for l in open(DS / f"bank_{split}.jsonl")]
    size = {}
    for r in bank:
        if r["ordering"] == "chron":
            size.setdefault(r["user"], []).append(r["n_tokens"])
    elig = sorted(u for u, v in size.items() if 5500 <= sum(v) / len(v) <= 10000)
    rng = random.Random(4101 if split == "dev" else 4201)
    rng.shuffle(elig)
    n_blocks = {"dev": 4, "heldout": 8}[split]
    blocks = []
    for b in range(n_blocks):
        users = elig[b * N_USERS:(b + 1) * N_USERS]
        conds = [f"{w}:{o}" for w in WORKLOADS for o in ORDERINGS]
        rng.shuffle(conds)
        w6 = [rng.choice(["0", "low", "mid", "high"]) for _ in range(N_USERS * N_Q)]
        blocks.append({"block": b, "users": users, "condition_order": conds, "w6_levels": w6})
    d = {"split": split, "levels_mb": lv["levels_mb"], "levels_sha256": hashlib.sha256((DS / "levels.json").read_bytes()).hexdigest(),
         "bank_sha256": hashlib.sha256((DS / f"bank_{split}.jsonl").read_bytes()).hexdigest(),
         "eligible_users": len(elig), "blocks": blocks, "params": PARAMS, "settle_s": SETTLE_S,
         "cooldown_s": COOLDOWN_S, "trace": "round-robin over the block's users: u1q1 u2q1 u3q1 u4q1 u1q2 ...",
         "allocator_limits": lv["allocator_limits"]}
    p = DS / f"design_{split}.json"
    p.write_text(json.dumps(d, indent=1))
    print(p, hashlib.sha256(p.read_bytes()).hexdigest(), "eligible", len(elig))


def workload_plan(w, i, n, lv, w6):
    """(target_mb, rate_mb_s, wait) to apply right before request i of n, or None to leave the allocator alone.
    'pre' targets are applied before the trial (with settle)."""
    H, M, Lo = lv["high"], lv["mid"], lv["low"]
    half = n // 2
    if w == "W0":
        return None
    if w == "W1":
        return None                                   # held at mid from before the trial
    if w == "W2":
        return (H * i / (n - 1), 512, False)           # gradual ramp, overlaps the request
    if w == "W3":
        return (H, 0, False) if i == half else None   # sudden, as fast as possible, during request `half`
    if w == "W4":
        return ((H if i % 2 == 0 else 0), 0, False)   # repeated allocate / release
    if w == "W5":
        return (0, 0, False) if i == half else None   # release of the pre-trial high level (recovery)
    if w == "W6":
        return ({"0": 0, "low": Lo, "mid": M, "high": H}[w6[i]], 0, False)
    raise ValueError(w)


def pre_level(w, lv):
    return {"W1": lv["mid"], "W5": lv["high"]}.get(w, 0)


# ------------------------------------------------------------------ R4
def r4(split, smoke):
    rcfg, client, tok = clients()
    dp = DS / f"design_{split}.json"
    D = json.loads(dp.read_text())
    sha = hashlib.sha256(dp.read_bytes()).hexdigest()
    if split == "heldout":
        man = json.loads((DS / "MANIFEST.json").read_text())
        if man.get("design_heldout", {}).get("sha256") != sha:
            raise SystemExit("held-out design does not match its frozen manifest")
    tag = f"{split}_smoke" if smoke else split
    out = OUT / f"r4_{tag}"
    out.mkdir(parents=True, exist_ok=True)
    st, save = status_io(out)
    if st["state"] == "complete":
        raise SystemExit(f"{tag} already complete (run once)")
    raw_path = out / f"raw_{tag}.jsonl"
    done = set()
    if raw_path.exists():                             # trials are atomic: keep only complete ones
        rows = [json.loads(l) for l in open(raw_path)]
        cnt = {}
        for r in rows:
            cnt[(r["block"], r["cond"])] = cnt.get((r["block"], r["cond"]), 0) + 1
        need = (2 if smoke else N_USERS) * N_Q
        done = {k for k, v in cnt.items() if v == need}
        part = [r for r in rows if (r["block"], r["cond"]) not in done]
        if part:
            with open(out / f"partial_{tag}.jsonl", "a") as f:
                f.writelines(json.dumps(r) + "\n" for r in part)
            with open(raw_path, "w") as f:
                f.writelines(json.dumps(r) + "\n" for r in rows if (r["block"], r["cond"]) in done)
    lv = D["levels_mb"]
    bank = {(r["qid"], r["user"], r["ordering"]): r for r in map(json.loads, open(DS / f"bank_{split}.jsonl"))}
    users_q = {}
    for (qid, u, o), r in bank.items():
        users_q.setdefault(u, {})[r["pos"]] = qid
    if not done:                                       # fresh model = empty prompt cache, so the estimator replay
        li = load_model(32768)                         # starts from a known state
        save(event="model_loaded", **{k: li[k] for k in ("ctx", "load_rc", "load_s", "llm_pid")})
    pf = preflight(client)
    (out / f"preflight_{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(json.dumps(pf, indent=1))
    if not pf["ok"]:
        raise SystemExit(f"preflight failed: {pf}")
    pid = R.find_llm_pid()
    guard = mon.SafetyGuard(rcfg["safety"])
    sampler = R.ResourceSampler(0.25, path=out / f"samples_{tag}.jsonl", llm_pid=pid).start()
    save("running", event="start" if not done else "resume", completed_trials=len(done), power=pf["power"])
    log = open(raw_path, "a")
    blocks = D["blocks"][:1] if smoke else D["blocks"]
    try:
        for blk in blocks:
            b = blk["block"]
            users = blk["users"][:2] if smoke else blk["users"]
            conds = ["W0:chron", "W3:rel", "W5:chron", "W4:chron"] if smoke else blk["condition_order"]
            trace = [(users[k % len(users)], k // len(users)) for k in range(len(users) * N_Q)]
            for cond in conds:
                if (b, cond) in done:
                    continue
                if (r := mon.battery_policy(False)):
                    save("paused", event="pause", reason=r)
                    raise SystemExit(f"PAUSED (checkpointed): {r}")
                wname, ordering = cond.split(":")
                nonce = uuid.uuid4().hex[:12]
                with BackgroundWorkload(D["allocator_limits"], log_path=out / f"alloc_{tag}.jsonl") as w:
                    sampler.set_alloc_pid(w.pid)
                    sampler.state.update({"trial": f"{b}:{cond}", "alloc_target_mb": 0.0})
                    pre = pre_level(wname, lv)
                    t_trial = time.time()
                    if pre:
                        w.set_target(pre, 1024, wait_s=60)
                        sampler.state["alloc_target_mb"] = pre
                    time.sleep(SETTLE_S)
                    n = len(trace)
                    for i, (u, pos) in enumerate(trace):
                        if (r := guard.check()):
                            raise SystemExit(f"SAFETY ABORT: {r}")
                        qid = users_q[u][pos]
                        item = bank[(qid, u, ordering)]
                        plan = workload_plan(wname, i, n, lv, blk["w6_levels"])
                        if plan:
                            w.set_target(plan[0], plan[1], wait_s=(30 if plan[2] else None))
                            sampler.state["alloc_target_mb"] = plan[0]
                        held_before = (R.proc_mem(w.pid) or {}).get("footprint_mb")
                        pw = mon.power_record() if i % 4 == 0 else pw
                        content = f"Conversation {nonce}\n\n" + item["content"]
                        r = request(client, tok, content, sampler)
                        held_after = (R.proc_mem(w.pid) or {}).get("footprint_mb")
                        row = {"split": split, "block": b, "cond": cond, "workload": wname, "ordering": ordering,
                               "nonce": nonce, "i": i, "user": u, "qid": qid, "pos": pos, "graded": item["graded"],
                               "design_sha": sha, **r, "alloc_target_mb": sampler.state["alloc_target_mb"],
                               "alloc_fp_before_mb": held_before, "alloc_fp_after_mb": held_after,
                               "alloc_alive": w.alive(), "res": sampler.window(r["wall_start"], r["wall_end"]),
                               **cache_file(pid), **pw}
                        log.write(json.dumps(row) + "\n"); log.flush()
                    t_end = time.time()
                    w.set_target(0, 0, wait_s=30)
                    sampler.state["alloc_target_mb"] = 0.0
                    rc = w.stop()
                    ev = {"time": now(), "block": b, "cond": cond, "t_start": t_trial, "t_end": t_end,
                          "alloc_rc": rc, "alloc_safety": w.safety_events()}
                    with open(out / f"trials_{tag}.jsonl", "a") as f:
                        f.write(json.dumps(ev) + "\n")
                sampler.set_alloc_pid(None)
                time.sleep(COOLDOWN_S)
                print(f"[block {b}] {cond:9s} done ({time.time() - t_trial:.0f}s)"
                      + (f" SAFETY {ev['alloc_safety']}" if ev["alloc_safety"] else ""), flush=True)
    except SystemExit as e:
        if st["state"] != "paused":
            save("aborted", event="abort", reason=str(e))
        raise
    finally:
        ov = sampler.stop()
        log.close()
        save(event="sampler_overhead", **ov)
    save("complete", event="complete")
    time.sleep(3)
    annotate(out, tag, raw_path.name)


# ------------------------------------------------------------------ R3
R3_CTX = {"dev": [2048, 4096, 8192, 16384, 32768], "heldout": [2048, 4096, 8192, 16384, 32768]}
R3_REPS = {"dev": 2, "heldout": 3}


def r3(split, smoke):
    rcfg, client, tok = clients()
    bank = json.loads((DS / ("ctx_bank.json" if split == "dev" else "ctx_bank_heldout.json")).read_text())
    tag = f"{split}_smoke" if smoke else split
    out = OUT / f"r3_{tag}"
    out.mkdir(parents=True, exist_ok=True)
    st, save = status_io(out)
    if st["state"] == "complete":
        raise SystemExit(f"{tag} already complete (run once)")
    raw_path = out / f"raw_{tag}.jsonl"
    if raw_path.exists():
        raw_path.rename(out / f"partial_{tag}_{time.strftime('%H%M%S')}.jsonl")   # r3 restarts whole (kept)
    guard = mon.SafetyGuard(rcfg["safety"])
    ctxs = [4096, 32768] if smoke else R3_CTX[split]
    reps = 1 if smoke else R3_REPS[split]
    save("running", event="start", power=mon.power_record())
    log = open(raw_path, "a")
    try:
        for c in ctxs:
            if (r := mon.battery_policy(False)):
                save("paused", event="pause", reason=r)
                raise SystemExit(f"PAUSED: {r}")
            li = load_model(c, wait_s=8.0)
            pid = li["llm_pid"]
            pf = preflight(client, ctx_min=c)
            if not pf["ok"]:
                raise SystemExit(f"preflight failed at ctx {c}: {pf}")
            s = R.ResourceSampler(0.1, path=out / f"samples_{tag}.jsonl", llm_pid=pid).start()
            s.state["ctx"] = c
            time.sleep(3)
            idle = R.snapshot(pid)
            log.write(json.dumps({"kind": "load", "ctx": c, **{k: li[k] for k in ("load_s", "load_rc", "llm_pid")},
                                  "idle": idle, **cache_file(pid)}) + "\n")
            lengths = [L for L in (1024, 2048, 4096, 8192, 16384) if int(L) + 200 <= c]
            seq = []
            for rep in range(reps):
                seq += [(rep, L, "asc") for L in lengths]
            seq += [(reps, L, "desc") for L in reversed(lengths)]   # does the footprint come down again?
            for rep, L, direction in seq:
                content = (f"Request {uuid.uuid4().hex}\n\n" + bank[str(L)] +
                           "\n\nQuestion: Summarize the text above in one sentence.")
                for phase in ("cold", "cached"):
                    if (r := guard.check()):
                        raise SystemExit(f"SAFETY ABORT: {r}")
                    pre = R.snapshot(pid)
                    r = request(client, tok, content, s)
                    time.sleep(2.0)
                    post = R.snapshot(pid)
                    row = {"kind": "req", "split": split, "ctx": c, "rep": rep, "dir": direction, "L": L,
                           "phase": phase, **r, "pre": {k: pre.get(k) for k in ("llm_footprint_mb", "llm_resident_mb",
                                                                               "available_mb", "swap_used_mb", "compressed_mb", "pressure")},
                           "post": {k: post.get(k) for k in ("llm_footprint_mb", "llm_resident_mb", "available_mb",
                                                             "swap_used_mb", "compressed_mb", "pressure")},
                           "win": s.window(r["wall_start"], r["wall_end"]), **cache_file(pid), **mon.power_record()}
                    log.write(json.dumps(row) + "\n"); log.flush()
                    print(f"ctx {c:5d} L {L:5d} {phase:6s} ttft {r['ttft_s']:.2f} fp {pre['llm_footprint_mb']:.0f}->"
                          f"{row['win'].get('llm_footprint_mb_max', 0):.0f}->{post['llm_footprint_mb']:.0f}", flush=True)
            s.stop()
    except SystemExit as e:
        if st["state"] != "paused":
            save("aborted", event="abort", reason=str(e))
        raise
    finally:
        log.close()
    save("complete", event="complete")
    time.sleep(3)
    rows = [json.loads(l) for l in open(raw_path)]
    req = [r for r in rows if r["kind"] == "req"]
    ann, stt = LCL.annotate(req)
    files = [LCL.LOG_DIR / f[:7] / f for f in stt.get("files", [])]
    stt["budgets"] = LCL.read_budgets(files) if files else []
    with open(out / f"annotated_{tag}.jsonl", "w") as f:
        for r in [r for r in rows if r["kind"] != "req"] + ann:
            f.write(json.dumps(r) + "\n")
    (out / f"alignment_{tag}.json").write_text(json.dumps(stt, indent=1))
    print("aligned", stt["aligned"], "/", stt["n"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["overhead", "calibrate", "design", "r3", "r4"])
    ap.add_argument("--split", choices=["dev", "heldout"], default="dev")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--tag", default="cal1")
    a = ap.parse_args()
    try:
        if a.stage == "overhead":
            overhead()
        elif a.stage == "calibrate":
            calibrate(a.tag)
        elif a.stage == "design":
            design(a.split)
        elif a.stage == "r3":
            r3(a.split, a.smoke)
        else:
            r4(a.split, a.smoke)
    finally:
        from adaptive_memory.runtime.mem_workload import _kill_all
        _kill_all()


if __name__ == "__main__":
    main()
