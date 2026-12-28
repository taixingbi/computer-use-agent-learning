"""P4-A: resource probing and observability workloads W0-W6 (development data only).

  python experiments/p4a/run.py smoke     # minutes: every phase with tiny sizes
  python experiments/p4a/run.py dev       # the P4-A development run (docs/P4A_PROTOCOL.md section 4)

Phases, in one process, in this order:
  W0a  idle, no model loaded                                   (standalone sampler)
  LC   model load/unload cycles: LLM x3, embedder x3           (standalone sampler)
  W0b  idle, LLM + embedder loaded
  EMB  embedding micro-benchmark (fresh single queries, 64-text batches)
  W1   LLM only: prompt lengths 1K-8K x reps; cold streamed, cached streamed repeat, cold max_tokens=1 probe
       (16K is excluded: the frozen P3-C dispatch guard caps prompts at 10,000 tokens)
  OV   monitoring overhead A/B (sampler running vs paused; paired, alternating order)
  W2   LLM + long-term memory (no document store)
  W3   LLM + document RAG (no personal memory)
  W4   full pipeline: STM + LTM + document RAG (P3-K baseline: retrieve / 4096 / 25-75 / expanded doc query)
  W5   W4 with a controlled background allocation held at fixed levels
  W6   W4 with gradual and sudden background-allocation changes inside the session
  END  embedder and LLM unload, release check; then LM Studio is restored by the chain script

Every request goes through the P3-L Runner (dispatch guard, SafetyGuard, power-change pause, sleep guard, server-log
alignment of cached tokens). Each W2-W6 session starts with a unique session line, so no session reuses the prompt
cache of another (the cross-arm carry-over found in P3-K k6gen); reuse inside a session is unaffected.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments" / "p3k"))
sys.path.insert(0, str(ROOT / "experiments" / "p3l"))

import k45 as K  # noqa: E402  (imports p3l/dev.py as DEV)

from adaptive_memory.datasets import synth_kmem as KM  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime import observability as O  # noqa: E402
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402
from adaptive_memory.runtime.cache_state import key_hex  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402
from adaptive_memory.policies import knowledge_context as KC  # noqa: E402

DEV, P3R, P3C = K.DEV, K.DEV.P3R, K.DEV.P3C
OUT = ROOT / "results" / "p4a"
DEV.OUT = OUT
K.NORMALISE, K.SEED_IDS = True, True        # P3-K adopted scorer; reproducible LTM labels
LMS = P3R.LMS
MODEL, EMB = P3R.MODEL, P3C.EMB
CTX = 32768
BASE_CFG = {"policy": "retrieve", "budget": 4096, "mem_frac": 0.25}   # P3-K baseline (arm A)

PLANS = {
    "smoke": {"idle_none_s": 6, "idle_loaded_s": 8, "lc_llm": 1, "lc_emb": 1, "settle_s": 4, "emb_q": 3, "emb_b": 1,
              "w1_lengths": [1024, 4096], "w1_reps": 1, "ov_pairs": 2, "ov_len": 1024, "users": [0], "q_limit": 4,
              "w5_users": [0], "w5_levels": [512], "w6_users": [0], "gap_s": 3, "release_s": 6},
    "dev": {"idle_none_s": 30, "idle_loaded_s": 60, "lc_llm": 3, "lc_emb": 3, "settle_s": 8, "emb_q": 20, "emb_b": 5,
            "w1_lengths": [1024, 2048, 4096, 8192], "w1_reps": 3, "ov_pairs": 12, "ov_len": 2048,
            "users": [0, 1, 2, 3], "q_limit": None, "w5_users": [0, 1], "w5_levels": [1024, 2048], "w6_users": [2, 3],
            "gap_s": 10, "release_s": 20},
}
# Allocator limits: the P3-R safe range (2048 MiB on this machine) and its own safety exits
ALLOC_LIMITS = {"max_mb": 2048, "floor_available_mb": 2600.0, "stop_grow_available_mb": 3400.0,
                "max_swap_growth_mb": 1024.0, "warn_hold_s": 5.0}
W6_RAMP_STEP_MB, W6_LEVEL_MB = 256, 2048


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def lms(*args, timeout=600):
    t0 = time.time()
    r = subprocess.run([LMS, *args], capture_output=True, text=True, timeout=timeout)
    return {"rc": r.returncode, "wall_s": time.time() - t0}


# ------------------------------------------------------------------ phase log
class Phases:
    def __init__(self, out: Path):
        self.path = out / "phases.jsonl"
        self.fh = open(self.path, "a")
        self.sampler = None

    def mark(self, phase, kind="start", **kw):
        d = {"t": time.time(), "time": now(), "phase": phase, "kind": kind, **kw}
        self.fh.write(json.dumps(d) + "\n"); self.fh.flush()
        if self.sampler is not None:
            self.sampler.state["phase"] = phase if kind == "start" else None
        print(f"[{d['time']}] {phase} {kind} {json.dumps(kw)[:160] if kw else ''}", flush=True)
        return d


def idle(seconds):
    time.sleep(seconds)


# ------------------------------------------------------------------ pre-runner phases (no Runner yet)
def pre_phases(out: Path, P: dict, ph: Phases):
    """W0a and the load/unload cycles. Ends with the LLM and the embedder loaded (Runner preflight)."""
    s = O.ObservabilitySampler(0.25, path=out / "samples_pre.jsonl").start()
    ph.sampler = s
    res = {"llm_cycles": [], "emb_cycles": []}
    try:
        lms("unload", "--all")
        idle(P["settle_s"])
        ph.mark("W0a"); idle(P["idle_none_s"]); ph.mark("W0a", "end")
        ph.mark("LC")
        for i in range(P["lc_llm"]):
            c0 = O.component_snapshot(); a0 = R.vm_stats()["available_mb"]
            ld = lms("load", MODEL, "-c", str(CTX), "--parallel", "1", "-y"); idle(P["settle_s"])
            c1 = O.component_snapshot(); a1 = R.vm_stats()["available_mb"]; g1 = O.gpu_stats()
            ul = lms("unload", MODEL); idle(P["settle_s"])
            c2 = O.component_snapshot(); a2 = R.vm_stats()["available_mb"]; g2 = O.gpu_stats()
            res["llm_cycles"].append({"i": i, "load": ld, "unload": ul, "before": c0, "loaded": c1, "after": c2,
                                      "avail_before": a0, "avail_loaded": a1, "avail_after": a2,
                                      "gpu_in_use_loaded": g1.get("gpu_in_use_mb"), "gpu_in_use_after": g2.get("gpu_in_use_mb"),
                                      "gpu_alloc_loaded": g1.get("gpu_alloc_mb"), "gpu_alloc_after": g2.get("gpu_alloc_mb")})
            ph.mark("LC", "cycle", comp="llm", i=i, load_s=ld["wall_s"], unload_s=ul["wall_s"])
        ld = lms("load", MODEL, "-c", str(CTX), "--parallel", "1", "-y"); idle(P["settle_s"])
        res["llm_final_load"] = ld
        for i in range(P["lc_emb"]):
            c0 = O.component_snapshot(); a0 = R.vm_stats()["available_mb"]
            ld = lms("load", EMB, "-y"); idle(P["settle_s"])
            c1 = O.component_snapshot(); a1 = R.vm_stats()["available_mb"]
            ul = lms("unload", EMB); idle(P["settle_s"])
            c2 = O.component_snapshot(); a2 = R.vm_stats()["available_mb"]
            res["emb_cycles"].append({"i": i, "load": ld, "unload": ul, "before": c0, "loaded": c1, "after": c2,
                                      "avail_before": a0, "avail_loaded": a1, "avail_after": a2})
            ph.mark("LC", "cycle", comp="emb", i=i, load_s=ld["wall_s"], unload_s=ul["wall_s"])
        res["emb_final_load"] = lms("load", EMB, "-y"); idle(P["settle_s"])
        ph.mark("LC", "end")
    finally:
        res["sampler_overhead"] = s.stop()
        ph.sampler = None
    (out / "load_cycles.json").write_text(json.dumps(res, indent=1))
    return res


# ------------------------------------------------------------------ Runner with the observability sampler
class P4Runner(DEV.Runner):
    MAX_RETRIES = 1

    def __init__(self, tag, out_name):
        super().__init__(out_name, need_load=False, fresh=False)
        self.sampler.stop()                                      # replace the P3-R sampler (same rate, 4 Hz)
        self.sampler = O.ObservabilitySampler(0.25, path=self.out / f"samples_{out_name}.jsonl", keep_in_memory=True).start()
        self.tag = out_name
        self.n_retries = 0
        self.emb_calls: list[dict] = []
        real = self.client.embed

        def timed_embed(model, texts):                           # embedding latency, per call
            texts = list(texts)
            t0 = time.perf_counter()
            v = real(model, texts)
            self.emb_calls.append({"t": time.time(), "n": len(texts), "s": time.perf_counter() - t0})
            return v
        self.client.embed = timed_embed
        self.emb.c = self.client

    def send(self, content, meta):
        """Streamed request with at most one retry on a request error. Adds before/during/after resource windows."""
        tries = 0
        while True:
            res, ids = super().send(content, meta)
            if res is None or not res.get("error") or tries >= self.MAX_RETRIES:
                break
            tries += 1
            self.n_retries += 1
            self.save(event="retry", error=res.get("error"), **{k: meta.get(k) for k in ("wl", "user", "turn")})
            time.sleep(3)
        if res is not None:
            time.sleep(1.05)                                      # let the 'after' window fill
            res["res3"] = self.sampler.window3(res["wall_start"], res["wall_end"])
            res["retries"] = tries
            res["ttft_stream_s"] = res.get("ttft_s")
        return res, ids

    def probe(self, content, meta):
        """Non-streamed max_tokens=1 request: TTFT without the stream holdback (P2-F rule)."""
        ids = P3R.render(self.tok, content)
        avail = R.vm_stats()["available_mb"]
        if not self.limits.fits(len(ids), avail):
            return None
        self.sampler.state["inflight"] = 1
        t0 = time.time()
        try:
            r = self.client.chat(MODEL, [{"role": "user", "content": content}],
                                 **{**P3R.PARAMS, "max_tokens": 1}).to_dict()
            err = None
        except Exception as e:  # noqa: BLE001  (LLMError and transport errors are both recorded)
            r, err = {"prompt_tokens": None, "e2e_s": None, "content": ""}, str(e)[:300]
        t1 = time.time()
        self.sampler.state["inflight"] = 0
        time.sleep(1.05)
        return {"answer": r.get("content"), "ttft_s": r.get("e2e_s"), "ttft_probe_s": r.get("e2e_s"), "e2e_s": r.get("e2e_s"),
                "prompt_tokens": r.get("prompt_tokens"), "completion_tokens": r.get("completion_tokens"), "error": err,
                "wall_start": t0, "wall_end": t1, "local_prompt_tokens": len(ids),
                "prompt_token_match": r.get("prompt_tokens") == len(ids), "probe": True, "ck": key_hex(ids),
                "res3": self.sampler.window3(t0, t1), "available_before_mb": avail, **mon.power_record()}


# ------------------------------------------------------------------ W1: LLM only
def filler(meta_docs_dir: Path) -> str:
    texts = [p.read_text(errors="ignore") for p in sorted(meta_docs_dir.rglob("*")) if p.suffix in (".md", ".txt")]
    return "\n\n".join(texts)


def make_prompt(run, base: str, n_tokens: int, nonce: str) -> str:
    head = f"[request {nonce}]\nRead the notes below, then answer the question at the end in one sentence.\n\n"
    tail = "\n\nQuestion: Which product is described first in the notes, and what is it for?"
    budget = n_tokens - run.ntok(head + tail) - 8
    ids = run.tok.tok.encode(base, add_special_tokens=False).ids
    while len(ids) < budget:
        ids = ids + ids
    body = run.tok.tok.decode(ids[:budget])
    return head + body + tail


def w1(run, P, ph, base):
    ph.mark("W1")
    rng = random.Random(4101)
    for rep in range(P["w1_reps"]):
        lengths = list(P["w1_lengths"]); rng.shuffle(lengths)
        for L in lengths:
            n1, n2 = os.urandom(6).hex(), os.urandom(6).hex()
            p1 = make_prompt(run, base, L, n1)
            for kind, prompt in (("cold", p1), ("cached", p1)):
                run.checks()
                meta = {"tag": run.tag, "wl": "W1", "kind": kind, "length": L, "rep": rep, "session": f"W1-{n1}"}
                res, ids = run.send(prompt, meta)
                run.write({**meta, **(res or {"skipped": "dispatch_guard"})})
                time.sleep(1)
            run.checks()
            meta = {"tag": run.tag, "wl": "W1", "kind": "probe_cold", "length": L, "rep": rep, "session": f"W1-{n2}"}
            r = run.probe(make_prompt(run, base, L, n2), meta)
            run.write({**meta, **(r or {"skipped": "dispatch_guard"})})
            time.sleep(1)
    ph.mark("W1", "end")


# ------------------------------------------------------------------ OV: monitoring overhead A/B
def ov(run, P, ph, base):
    """Pairs of cold requests at one length; in each pair one request runs with the sampler paused. Order alternates
    (on-off, off-on, ...). Paused requests have no resource windows by construction."""
    ph.mark("OV")
    cpu = []
    for i in range(P["ov_pairs"]):
        order = ("on", "off") if i % 2 == 0 else ("off", "on")
        for arm in order:
            run.checks()
            if arm == "off":
                run.sampler.pause()
            t0c = os.times(); t0 = time.time()
            meta = {"tag": run.tag, "wl": "OV", "arm": arm, "pair": i, "length": P["ov_len"], "session": f"OV-{i}-{arm}"}
            res, ids = DEV.Runner.send(run, make_prompt(run, base, P["ov_len"], os.urandom(6).hex()), meta)
            t1c = os.times(); t1 = time.time()
            run.sampler.resume()
            # process CPU including reaped children (the ioreg subprocesses)
            c = (t1c.user + t1c.system + t1c.children_user + t1c.children_system) - (t0c.user + t0c.system + t0c.children_user + t0c.children_system)
            cpu.append({"pair": i, "arm": arm, "proc_cpu_s": c, "wall_s": t1 - t0})
            run.write({**meta, **(res or {"skipped": "dispatch_guard"}), "proc_cpu_s": c})
            time.sleep(1.5)
    # idle cost: 30 s with the sampler running, 30 s paused (process CPU including children)
    idle_cost = {}
    for arm in ("on", "off"):
        if arm == "off":
            run.sampler.pause()
        a = os.times(); time.sleep(30 if P["ov_pairs"] > 2 else 5); b = os.times()
        run.sampler.resume()
        wall = 30 if P["ov_pairs"] > 2 else 5
        idle_cost[arm] = {"proc_cpu_s": (b.user + b.system + b.children_user + b.children_system)
                                        - (a.user + a.system + a.children_user + a.children_system), "wall_s": wall}
    (run.out / "overhead.json").write_text(json.dumps({"requests": cpu, "idle": idle_cost}, indent=1))
    ph.mark("OV", "end")


# ------------------------------------------------------------------ W2-W6: pipeline sessions
class TimedSources(KC.Sources):
    """KC.Sources with per-stage timers and switchable layers (use_mem / use_docs)."""
    def __init__(self, *a, use_mem=True, **kw):
        super().__init__(*a, **kw)
        self.use_mem = use_mem
        self.timer = {}

    def _add(self, k, dt):
        self.timer[k] = self.timer.get(k, 0.0) + dt

    def memory(self):
        if not self.use_mem:
            return []
        t0 = time.perf_counter(); r = super().memory(); self._add("ltm_read_s", time.perf_counter() - t0)
        return r

    def raw(self):
        if not self.use_mem:
            return []
        t0 = time.perf_counter(); r = super().raw(); self._add("ltm_read_s", time.perf_counter() - t0)
        return r

    def rank(self, items, qv):
        t0 = time.perf_counter(); r = super().rank(items, qv); self._add("ltm_rank_s", time.perf_counter() - t0)
        return r

    def docs(self, query, qv):
        t0 = time.perf_counter(); r = super().docs(query, qv); self._add("doc_search_s", time.perf_counter() - t0)
        return r


def file_bytes(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def session(run, wl, user, ks, mode, use_mem, use_docs, use_stm, q_limit, hook=None, sid=None):
    uid = user["uid"]
    sid = sid or f"{wl}-{uid}-{os.urandom(4).hex()}"
    run.emb.cache.clear(); run.emb.qcache.clear()     # every session starts cold: no embedding reuse across workloads
    dbp = run.out / "stores" / f"{sid}.db"
    f0 = (R.proc_mem(os.getpid()) or {}).get("footprint_mb")
    t0 = time.perf_counter()
    ltm = K.build_ltm(dbp, user) if use_mem else K.build_ltm(dbp, {**user, "events": []})
    ltm_build_s = time.perf_counter() - t0
    f1 = (R.proc_mem(os.getpid()) or {}).get("footprint_mb")
    timed_q = lambda q: run.emb.query(q)
    src = TimedSources(ltm, uid, ks if use_docs else None, run.emb.docs, timed_q, run.ntok, ks_mode=mode, use_mem=use_mem)
    dq = "expand" if (use_mem and use_docs) else "plain"
    b = KC.ContextBuilder(BASE_CFG["policy"], src, BASE_CFG["budget"], BASE_CFG["mem_frac"], routing="both", doc_query=dq)
    stm, prev_ids, n_ev, nq = [], None, len(user["events"]), 0
    run.write({"tag": run.tag, "wl": wl, "session": sid, "user": uid, "event": "session_start", "ltm_build_s": ltm_build_s,
               "self_footprint_before_mb": f0, "self_footprint_after_ltm_mb": f1, "ltm_db_bytes": file_bytes(dbp),
               "use_mem": use_mem, "use_docs": use_docs, "use_stm": use_stm, "doc_query": dq})
    for t, it in enumerate(user["session"]):
        run.checks()
        if hook:
            hook(t, nq)
        if "event" in it:
            if use_mem:
                f, kind = K.apply_mem_event(ltm, uid, it["event"], n_ev + t)
                b.on_memory_update(f)
            continue
        if "q" not in it:
            continue
        if q_limit is not None and nq >= q_limit:
            break
        q = it["q"]
        src.timer = {}
        e0 = len(run.emb_calls)
        fresh = q["q"] not in run.emb.qcache
        a = time.perf_counter(); qv = run.emb.query(q["q"]); b1 = time.perf_counter()
        hist = [(x, c) for x, c, *_ in stm[-2:]] if use_stm else []
        ctx = b.build(q["q"], qv, hist, user["today"], q)
        c1 = time.perf_counter()
        prompt = f"[session {sid}]\n" + ctx.prompt
        total = run.ntok(prompt)
        calls = run.emb_calls[e0:]
        meta = {"tag": run.tag, "wl": wl, "session": sid, "user": uid, "turn": t, "qid": q["id"], "cat": q["cat"],
                "use_mem": use_mem, "use_docs": use_docs, "use_stm": use_stm, "doc_query": dq,
                "query_embed_s": (b1 - a) if fresh else None, "build_s": c1 - b1, "retrieval_s": c1 - a,
                **{k: v for k, v in src.timer.items()}, "embed_calls": len(calls), "embed_texts": sum(x["n"] for x in calls),
                "embed_s": sum(x["s"] for x in calls), "sections": ctx.sections, "stm_turns": len(hist),
                "stm_tokens": ctx.sections.get("stm", 0), "prompt_tokens_local": total, "n_mem": sum(i.kind == "mem" for i in ctx.personal),
                "n_docs": len(ctx.docs), "alloc_target_mb": run.sampler.state.get("alloc_target_mb", 0)}
        if total + K.OUT_RESERVE > K.CAP:
            run.write({**meta, "skipped": "over_cap"}); continue
        res, ids = run.send(prompt, meta)
        if res is None:
            run.write({**meta, "skipped": "dispatch_guard"}); continue
        ans = res.get("answer") or ""
        reuse = DEV.LC.common_prefix(prev_ids, ids) if prev_ids is not None else 0
        prev_ids = ids
        run.write({**meta, **res, **K.score_answer(q, ans), "pred_reusable_prefix": reuse})
        stm.append((q["q"], ans[:300], [], {"qid": q["id"], "turn": t}))
        nq += 1
    ltm.close()
    return sid


def release_window(run, ph, P, name):
    ph.mark(name, "release"); time.sleep(P["release_s"]); ph.mark(name, "release_end")


def run_dev(tag: str):
    P = PLANS[tag]
    out = OUT / tag
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    pf = P3C.preflight(DEV.P3R.clients()[1])
    if pf["battery_policy"] is not None or pf["pressure"] > 1:
        raise SystemExit(f"preflight failed: {pf}")
    (out / "preflight_pre.json").write_text(json.dumps(pf, indent=1))
    ph = Phases(out)
    ph.mark("RUN", tag=tag, power=mon.power_record())
    pre_phases(out, P, ph)

    run = P4Runner(tag, tag)                  # preflight: Gemma 32K + Nomic loaded
    ph.sampler = run.sampler
    alloc = None
    try:
        work = out / "work"
        meta = KM.make_corpus(work / "kcorpus")
        base = filler(work / "kcorpus")
        ph.mark("W0b"); time.sleep(P["idle_loaded_s"]); ph.mark("W0b", "end")

        # EMB micro-benchmark (fresh strings so nothing is cached)
        ph.mark("EMB")
        em = {"single": [], "batch64": []}
        for i in range(P["emb_q"]):
            t0 = time.perf_counter(); run.client.embed(EMB, [f"search_query: probe {os.urandom(8).hex()} question {i}"])
            em["single"].append(time.perf_counter() - t0)
        chunks = [base[i * 900:(i + 1) * 900] for i in range(64)]
        for i in range(P["emb_b"]):
            t0 = time.perf_counter(); run.client.embed(EMB, [f"search_document: {os.urandom(4).hex()} {c}" for c in chunks])
            em["batch64"].append(time.perf_counter() - t0)
        em["emb_footprint_mb"] = O.component_snapshot()["emb_footprint_mb"]
        (out / "embedding.json").write_text(json.dumps(em, indent=1))
        ph.mark("EMB", "end")

        # document store (component cost: build time, footprint delta, on-disk bytes)
        ph.mark("KS")
        f0 = (R.proc_mem(os.getpid()) or {}).get("footprint_mb"); t0 = time.perf_counter()
        ks = K.make_ks(run, work / "kcorpus", work / "ks_shared")
        ks_s = time.perf_counter() - t0; f1 = (R.proc_mem(os.getpid()) or {}).get("footprint_mb")
        n_vec = len(ks._live)
        ks_info = {"build_s": ks_s, "self_footprint_before_mb": f0, "self_footprint_after_mb": f1,
                   "delta_mb": (f1 - f0) if (f0 and f1) else None, "n_live_chunks": n_vec,
                   "faiss_vectors_bytes_inferred": n_vec * K.MCFG["embedding_dim"] * 4,
                   "disk_bytes": {p.name: file_bytes(p) for p in (work / "ks_shared").iterdir()}}
        (out / "knowledge_store.json").write_text(json.dumps(ks_info, indent=1))
        mode = K.ks_mode()
        ph.mark("KS", "end", **{k: v for k, v in ks_info.items() if not isinstance(v, dict)})

        w1(run, P, ph, base); release_window(run, ph, P, "W1")
        ov(run, P, ph, base)

        users = {u: KM.make_user(u, meta) for u in sorted(set(P["users"]) | set(P["w5_users"]) | set(P["w6_users"]))}
        specs = {"W2": (True, False, False), "W3": (False, True, False), "W4": (True, True, True)}
        for k, u in enumerate(P["users"]):                       # rotated order per user
            order = ["W2", "W3", "W4"][k % 3:] + ["W2", "W3", "W4"][:k % 3]
            for wl in order:
                ph.mark(wl, user=users[u]["uid"])
                session(run, wl, users[u], ks, mode, *specs[wl], P["q_limit"])
                ph.mark(wl, "end", user=users[u]["uid"])
                time.sleep(P["gap_s"])
        release_window(run, ph, P, "W2-W4")

        # W5: fixed background allocation levels
        alloc = BackgroundWorkload(ALLOC_LIMITS, log_path=out / "alloc_events.jsonl").start()
        run.sampler.set_alloc_pid(alloc.pid)
        for u in P["w5_users"]:
            for lv in P["w5_levels"]:
                avail = R.vm_stats()["available_mb"]
                target = min(lv, max(0.0, avail - ALLOC_LIMITS["stop_grow_available_mb"] - 256))
                ph.mark("W5", user=users[u]["uid"], level=lv, target=target, avail=avail)
                alloc.set_target(target, 0, wait_s=60); run.sampler.state["alloc_target_mb"] = target
                time.sleep(3)
                session(run, "W5", users[u], ks, mode, True, True, True, P["q_limit"], sid=f"W5-{users[u]['uid']}-{lv}-{os.urandom(3).hex()}")
                alloc.set_target(0, 0, wait_s=60); run.sampler.state["alloc_target_mb"] = 0
                ph.mark("W5", "end", user=users[u]["uid"], level=lv)
                time.sleep(P["gap_s"])
        release_window(run, ph, P, "W5")

        # W6: dynamic plan by question index: idle -> gradual ramp -> release -> sudden step during a request -> hold -> release
        for u in P["w6_users"]:
            nqs = sum("q" in it for it in users[u]["session"])
            if P["q_limit"]:
                nqs = min(nqs, P["q_limit"])
            ramp = range(max(1, nqs // 4), max(2, nqs // 2))
            step_q = max(ramp.stop + 2, (3 * nqs) // 4)

            def hook(t, nq, ramp=ramp, step_q=step_q, uid=users[u]["uid"]):
                if not alloc.alive():
                    return
                state = run.sampler.state
                if nq in ramp:
                    tgt = min(W6_LEVEL_MB, (nq - ramp.start + 1) * W6_RAMP_STEP_MB)
                    if state.get("alloc_target_mb") != tgt and state.get("_w6_last") != (nq, "r"):
                        alloc.set_target(tgt, 64, wait_s=None); state["alloc_target_mb"] = tgt; state["_w6_last"] = (nq, "r")
                        ph.mark("W6", "ramp", user=uid, q=nq, target=tgt)
                elif nq == ramp.stop and state.get("_w6_last") != (nq, "rel"):
                    alloc.set_target(0, 0, wait_s=30); state["alloc_target_mb"] = 0; state["_w6_last"] = (nq, "rel")
                    ph.mark("W6", "release", user=uid, q=nq)
                elif nq == step_q and state.get("_w6_last") != (nq, "step"):
                    avail = R.vm_stats()["available_mb"]
                    tgt = min(W6_LEVEL_MB, max(0.0, avail - ALLOC_LIMITS["stop_grow_available_mb"] - 256))
                    # sudden: no wait; the allocation happens while the next request runs
                    alloc.set_target(tgt, 0, wait_s=None); state["alloc_target_mb"] = tgt; state["_w6_last"] = (nq, "step")
                    ph.mark("W6", "step", user=uid, q=nq, target=tgt)
                elif nq == step_q + 3 and state.get("_w6_last") != (nq, "rel2"):
                    alloc.set_target(0, 0, wait_s=None); state["alloc_target_mb"] = 0; state["_w6_last"] = (nq, "rel2")
                    ph.mark("W6", "release_during", user=uid, q=nq)
            ph.mark("W6", user=users[u]["uid"], ramp=[ramp.start, ramp.stop], step_q=step_q)
            session(run, "W6", users[u], ks, mode, True, True, True, P["q_limit"], hook=hook)
            alloc.set_target(0, 0, wait_s=60); run.sampler.state["alloc_target_mb"] = 0
            ph.mark("W6", "end", user=users[u]["uid"])
            time.sleep(P["gap_s"])
        rc = alloc.stop(); run.sampler.set_alloc_pid(None)
        (out / "alloc_summary.json").write_text(json.dumps({"rc": rc, "safety_events": alloc.safety_events(),
                                                             "n_events": len(alloc.events)}, indent=1))
        alloc = None
        release_window(run, ph, P, "W6")
        ks.close() if hasattr(ks, "close") else None

        # END: unload and release
        ph.mark("END")
        c0 = O.component_snapshot(); a0 = R.vm_stats()["available_mb"]
        ue = lms("unload", EMB); time.sleep(P["settle_s"]); c1 = O.component_snapshot(); a1 = R.vm_stats()["available_mb"]
        ul = lms("unload", MODEL); time.sleep(P["release_s"]); c2 = O.component_snapshot(); a2 = R.vm_stats()["available_mb"]
        (out / "release.json").write_text(json.dumps({"before": c0, "after_emb_unload": c1, "after_llm_unload": c2,
                                                      "avail": [a0, a1, a2], "unload_emb": ue, "unload_llm": ul}, indent=1))
        ph.mark("END", "end")
    finally:
        if alloc is not None:
            alloc.stop()
        run.save(event="retries", n=run.n_retries)
        run.finish()
        ov_ = run.sampler.overhead, run.sampler.slow_overhead
        (out / "sampler_overhead.json").write_text(json.dumps({"fast": ov_[0], "slow": ov_[1]}, indent=1))
        shutil.rmtree(out / "work", ignore_errors=True)
        ph.mark("RUN", "end")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag", choices=list(PLANS))
    a = ap.parse_args()
    run_dev(a.tag)


if __name__ == "__main__":
    main()
