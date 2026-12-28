"""P4-B runner: multi-session prefix-cache contention (docs/P4B_PROTOCOL.md + docs/P4B_AMENDMENT_1.md).

  python experiments/p4b/run.py smoke                  # implementation smoke gates S1-S7 (dev only)
  python experiments/p4b/run.py sentinel_dev           # amendment 1 section 3: sentinel on/off near the cache boundary (dev only)
  python experiments/p4b/run.py primary --session K    # primary experiment session K (1-3); requires review approval
  python experiments/p4b/run.py plan                   # print the primary plan

Expects Gemma (32K, parallel 1) and the Nomic embedder loaded (the chain script does this; the Runner preflight checks).
One request in flight at a time. Session requests: non-streamed max_tokens=1; every 4th session request of a cell is
streamed with max_tokens=64. Each block: warm-up (<=200 tokens, writes no cache chunk), sentinel (2,048-token cold
prompt, unless off), then cell requests until 50 s of block time, then 60 s idle.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


FEAS = _load("p4b_feasibility", HERE / "feasibility.py")

LENGTHS = [2048, 4096, 8192]
PRIMARY_N = [2, 4, 8]
PRIMARY_PATTERNS = ["RR", "ZIPF"]
K_ISO = 8
SUFFIX_TOKENS = 128
WARMUP_MAX_TOKENS = 200
SENTINEL_TOKENS = 2048
STREAM_EVERY, STREAM_MAX_TOKENS = 4, 64
BLOCK_ACTIVE_S, GAP_S = 50.0, 60.0
SESSION_MEASURE_BUDGET_S = 38 * 60           # 45 min minus about 7 min of session overhead
PLAN_SEED = 11
FAIL_RATE_MAX, FAIL_RATE_MIN_N = 0.02, 50


# ------------------------------------------------------------------ pure helpers (unit-tested, no LM Studio needed)
def primary_cells():
    cells = [(L, 1, "ISO") for L in LENGTHS]
    cells += [(L, n, p) for L in LENGTHS for n in PRIMARY_N for p in PRIMARY_PATTERNS]
    return cells


def cell_tag(cell):
    L, n, p = cell
    return f"L{L // 1024}K-N{n}-{p}"


def visits(cell):
    L, n, p = cell
    return [0] * K_ISO if p == "ISO" else FEAS.pattern(p, n)


def est_cell_s(cell):
    """Rough measurement wall time of one cell-run from the feasibility time model (cell run on its own)."""
    _, t = FEAS.simulate([cell], seed=5)
    return t["wall_s"]


def plan_primary(seed=PLAN_SEED, n_sessions=3, budget_s=SESSION_MEASURE_BUDGET_S, est=est_cell_s):
    """Rep 1 in a seeded random order, rep 2 in exactly the reverse order; the 42 cell-runs in that sequence are split
    into n_sessions contiguous experiment sessions with balanced estimated time; no cell-run straddles a boundary."""
    cells = primary_cells()
    rng = random.Random(seed)
    r1 = cells[:]
    rng.shuffle(r1)
    seq = [{"cell": c, "rep": 1} for c in r1] + [{"cell": c, "rep": 2} for c in r1[::-1]]
    d = [est(x["cell"]) for x in seq]
    total = sum(d)
    sessions, cur, acc, k = [], [], 0.0, 1
    for x, dt in zip(seq, d):
        if cur and k < n_sessions and acc + dt / 2 > total * k / n_sessions:
            sessions.append(cur); cur = []; k += 1
        cur.append({**x, "est_s": dt}); acc += dt
    sessions.append(cur)
    for s in sessions:
        if sum(x["est_s"] for x in s) > budget_s:
            raise ValueError("an experiment session exceeds the measurement budget")
    return sessions


def expected_reusable(prev_ids, ids, chunk=256):
    """Reusable prefix of a revisit from the prompts alone: LCP with the session's previous prompt, capped at
    len(ids) - 1, floored to whole chunks. Independent of any cache model."""
    if prev_ids is None:
        return 0
    n = 0
    for a, b in zip(prev_ids, ids):
        if a != b:
            break
        n += 1
    return (min(n, len(ids) - 1) // chunk) * chunk


def is_stream(idx_in_cell):
    return idx_in_cell % STREAM_EVERY == STREAM_EVERY - 1


class Guards:
    """Stopping rules (protocol section 9). Readers are injectable for tests."""
    def __init__(self, mark, max_elapsed_s, thermal=None, swap=None, now=time.time, extra=None):
        self.mark, self.max_elapsed_s, self.now = mark, max_elapsed_s, now
        self.extra = extra                               # existing Runner.checks(): SafetyGuard, power change, battery policy
        self.thermal = thermal
        self.swap = swap
        self.swap0 = swap() if swap else 0.0
        self.serious_prev, self.errors, self.n = False, 0, 0
        self.t0 = now()
        self.n_checks = 0
        self.n_extra = 0

    def check(self):
        self.n_checks += 1
        if self.extra:
            self.n_extra += 1
            self.extra()
        th = self.thermal() if self.thermal else None
        if th is not None and th >= 3:
            self.stop("thermal_critical", th=th)
        if th is not None and th >= 2 and self.serious_prev:
            self.stop("thermal_serious_twice", th=th)
        self.serious_prev = th is not None and th >= 2
        if self.swap and self.swap() - self.swap0 > 512:
            self.stop("swap_growth")
        if self.errors >= 3:
            self.stop("errors", n=self.errors)
        if self.n >= FAIL_RATE_MIN_N and self.errors / self.n > FAIL_RATE_MAX:
            self.stop("failure_rate", n=self.n, errors=self.errors)
        if self.now() - self.t0 > self.max_elapsed_s:
            self.stop("elapsed_cap")
        return th

    def record(self, failed):
        self.n += 1
        self.errors += bool(failed)

    def stop(self, reason, **kw):
        self.mark("STOP", reason=reason, **kw)
        raise Stop(f"STOP: {reason} {kw}")


class Stop(SystemExit):
    pass


EXPECTED_RUNTIME = [
    {"identifier": "google/gemma-4-e4b", "modelKey": "google/gemma-4-e4b", "type": "llm", "contextLength": 32768, "parallel": 1},
    {"identifier": "text-embedding-nomic-embed-text-v1.5", "modelKey": "text-embedding-nomic-embed-text-v1.5", "type": "embedding",
     "contextLength": 2048, "parallel": None}]


def runtime_ok(ps):
    """The loaded models are exactly the approved P4-B configuration (order-insensitive)."""
    if not isinstance(ps, list):
        return False
    key = lambda d: json.dumps(d, sort_keys=True)
    return sorted(map(key, ps)) == sorted(map(key, EXPECTED_RUNTIME))


def cell_verification(rows, tag, rep, mode):
    """Per-cell server-log check on annotated rows: every request of the cell (its block warm-ups and sentinels
    included) is error-free, token-count matched and aligned to exactly one server-log cache restore."""
    rr = [r for r in rows if r.get("cell") == tag and r.get("rep") == rep and r.get("mode") == mode]
    bad = [r.get("req_n") for r in rr if r.get("skipped") or r.get("error") or not r.get("prompt_token_match")
           or r.get("rt_cached") is None]
    n_sess = sum(r.get("kind") == "session" for r in rr)
    return {"cell": tag, "rep": rep, "n_rows": len(rr), "n_session": n_sess, "aligned": len(rr) - len(bad),
            "failed_req_n": bad, "verified": bool(rr) and not bad}


# ------------------------------------------------------------------ live part
def _live():
    RUN = _load("p4a_run", HERE.parent / "p4a" / "run.py")
    TS = _load("p4a_thermal_soak", HERE.parent / "p4a" / "thermal_soak.py")
    return RUN, TS


def lms_json():
    r = subprocess.run([str(Path("~/.lmstudio/bin/lms").expanduser()), "ps", "--json"], capture_output=True, text=True, timeout=60)
    try:
        return [{k: x.get(k) for k in ("identifier", "modelKey", "type", "contextLength", "parallel")} for x in json.loads(r.stdout)]
    except json.JSONDecodeError:
        return {"error": r.stdout[:300]}


def lms_version():
    import re
    r = subprocess.run([str(Path("~/.lmstudio/bin/lms").expanduser()), "version"], capture_output=True, text=True, timeout=60)
    txt = re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)
    lines = [l.strip() for l in txt.splitlines() if re.search(r"(?i)(version|commit|v\d+\.\d+)", l)]
    return " | ".join(lines)[:300] or None


class Session:
    """One experiment session: runner, guards, clock, blocks and request dispatch."""
    def __init__(self, out_name, max_elapsed_s=50 * 60, sentinel_on=True, fresh_only=False, require_runtime=False, base="p4b"):
        self.RUN, self.TS = _live()
        RUN = self.RUN
        self.out = RUN.OUT.parent / base / out_name
        if self.out.exists():
            if fresh_only:                               # primary: never overwrite or silently rerun a session
                raise SystemExit(f"refusing to overwrite existing {out_name}")
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        RUN.DEV.OUT = self.out.parent               # Runner writes to results/p4b/<out_name>
        pf = RUN.P3C.preflight(RUN.DEV.P3R.clients()[1])
        if pf["battery_policy"] is not None or pf["pressure"] > 1 or pf["power"].get("power_source") != "AC Power":
            raise SystemExit(f"preflight failed: {pf}")
        (self.out / "preflight_pre.json").write_text(json.dumps(pf, indent=1))
        ps = lms_json()
        (self.out / "runtime.json").write_text(json.dumps({"lms_ps": ps, "lms_version": lms_version()}, indent=1))
        self.require_runtime = require_runtime
        if require_runtime and not runtime_ok(ps):
            raise SystemExit(f"unexpected runtime configuration: {ps}")
        self.ph = RUN.Phases(self.out)
        RUN.P3R.PARAMS["max_tokens"] = STREAM_MAX_TOKENS      # streamed session requests (probe overrides to 1)
        self.run = RUN.P4Runner(out_name, out_name)
        self.ph.sampler = self.run.sampler
        self.g = Guards(self.ph.mark, max_elapsed_s, thermal=RUN.O.thermal_state, swap=lambda: RUN.R.swap()["swap_used_mb"],
                        extra=self.run.checks)
        self.clk = self.TS.Clock()
        self.sentinel_on = sentinel_on
        self.sentinel_pos = "start"                      # "end": Amendment 3 end-of-block sentinel
        self.block, self.block_t0 = -1, None
        self.cool_pk = None
        work = self.out / "work"
        meta = RUN.KM.make_corpus(work / "kcorpus")
        self.base = RUN.filler(work / "kcorpus")
        self.base_ids = self.run.tok.tok.encode(self.base, add_special_tokens=False).ids
        self.n_req = 0

    # ---- prompts
    def text(self, n_tokens, offset=0):
        ids = self.base_ids
        while len(ids) < offset + n_tokens:
            ids = ids + self.base_ids
        return self.run.tok.tok.decode(ids[offset:offset + n_tokens])

    def warmup_prompt(self):
        return f"[warmup {os.urandom(6).hex()}] Reply with OK."

    def sentinel_prompt(self):
        return self.RUN.make_prompt(self.run, self.base, SENTINEL_TOKENS, os.urandom(6).hex())

    def session_prefix(self, sid, L, k):
        head = f"[session {sid}]\nYou help a user with the notes below. Answer briefly.\n\n"
        return head + self.text(L - SUFFIX_TOKENS - self.run.ntok(head), offset=(k * 997) % 5000)

    def turn_prompt(self, prefix, L):
        q = f"\n\n[turn {os.urandom(6).hex()}] Question: which topic in the notes matters most here, and why?\n"
        pad = max(0, L - self.run.ntok(prefix) - self.run.ntok(q) - 4)
        return prefix + q + self.text(pad, offset=7000)

    # ---- dispatch
    def one(self, kind, content, meta, stream=False):
        RUN = self.RUN
        th0 = self.g.check()
        inflight = self.run.sampler.state.get("inflight", 0)
        t = self.clk.before(time.time())
        ids = RUN.P3R.render(self.run.tok, content)
        m = {**meta, **t, "kind": kind, "req_n": self.n_req, "block": self.block, "thermal_before": th0,
             "inflight_at_dispatch": inflight, "local_ids_n": len(ids)}
        self.n_req += 1
        if stream:
            res, _ = self.run.send(content, m)
        else:
            res = self.run.probe(content, m)
        if res is None:
            self.run.write({**m, "skipped": "dispatch_guard"}); self.g.record(kind != "s7_overcap"); return None, ids
        if (res["wall_end"] - res["wall_start"]) - (res.get("e2e_s") or 0) > 20 and not stream:
            self.run.write({**m, **res, "invalid": "system_sleep"})
            self.g.stop("system_sleep", slept_s=(res["wall_end"] - res["wall_start"]) - (res.get("e2e_s") or 0))
        self.clk.after(res["wall_start"], res["wall_end"])
        self.g.record(bool(res.get("error")))
        row = {**m, **res, "streamed": stream}
        self.run.write(row)
        return row, ids

    def new_block(self, cell_meta, gap=True):
        if gap and self.block_t0 is not None:
            self.ph.mark("GAP", block=self.block + 1); time.sleep(GAP_S); self.ph.mark("GAP", "end")
        self.block += 1
        self.block_t0 = time.time()
        self.first_pending = True
        self.ph.mark("BLOCK", block=self.block, sentinel_on=self.sentinel_on, thermal=self.RUN.O.thermal_state(),
                     display_asleep=self.RUN.O.display_asleep(), **cell_meta)
        self.one("warmup", self.warmup_prompt(), {"wl": "P4B", **cell_meta})
        if self.sentinel_on and self.sentinel_pos == "start":
            row, _ = self.one("sentinel", self.sentinel_prompt(), {"wl": "P4B", **cell_meta})
            if row and row.get("ttft_probe_s") and row.get("local_prompt_tokens") and self.cool_pk:
                pk = row["ttft_probe_s"] / row["local_prompt_tokens"] * 1000
                self.ph.mark("SENTINEL", block=self.block, pk=pk, ratio=pk / self.cool_pk, flag=pk > 1.05 * self.cool_pk)

    def end_block(self, cell_meta):
        """Amendment 3: the sentinel closes the block, after its last measured request and before the idle gap."""
        if self.block_t0 is None:
            return
        if self.sentinel_on and self.sentinel_pos == "end":
            row, _ = self.one("sentinel", self.sentinel_prompt(), {"wl": "P4B", **cell_meta, "sentinel_pos": "end"})
            if row and row.get("ttft_probe_s") and row.get("local_prompt_tokens") and self.cool_pk:
                pk = row["ttft_probe_s"] / row["local_prompt_tokens"] * 1000
                self.ph.mark("SENTINEL", block=self.block, pk=pk, ratio=pk / self.cool_pk, flag=pk > 1.05 * self.cool_pk, pos="end")
        self.ph.mark("BLOCK", "end", block=self.block)

    def reset_cache(self):
        """Amendment 3: reload Gemma with identical settings (empties the prompt cache), then check the runtime."""
        RUN = self.RUN
        self.ph.mark("RESET")
        r1 = RUN.lms("unload", RUN.MODEL)
        r2 = RUN.lms("load", RUN.MODEL, "-c", str(RUN.CTX), "--parallel", "1", "-y")
        time.sleep(10)
        ps = lms_json()
        self.ph.mark("RESET", "end", unload=r1, load=r2, runtime=ps)
        if not runtime_ok(ps):
            self.g.stop("unexpected_runtime", lms_ps=ps, at="reset")

    def cool_start(self, P):
        self.TS.cool_start(self.ph, P)
        pks = []
        for i in range(3):                                        # cool baseline: warm-up + sentinel, 20 s apart (Amendment 2 P4)
            self.one("baseline_warmup", self.warmup_prompt(), {"wl": "P4B", "i": i})
            row, _ = self.one("baseline_sentinel", self.sentinel_prompt(), {"wl": "P4B", "i": i})
            if row and row.get("ttft_probe_s"):
                pks.append(row["ttft_probe_s"] / row["local_prompt_tokens"] * 1000)
            time.sleep(20)
        self.cool_pk = sorted(pks)[len(pks) // 2] if pks else None
        self.ph.mark("COOL_BASELINE", pk=self.cool_pk, pks=pks)
        self.ph.mark("IDLE0"); time.sleep(P["idle_s"]); self.ph.mark("IDLE0", "end")

    def run_cell(self, cell, rep, mode, force_new_block=False, sentinel_on=None, close_block=False):
        L, n, p = cell
        if sentinel_on is not None:
            self.sentinel_on = sentinel_on
        cm = {"cell": cell_tag(cell), "L": L, "N": n, "pattern": p, "rep": rep, "mode": mode,
              "sentinel_cond": "ON" if self.sentinel_on else "OFF"}
        self.ph.mark("CELL", **cm)
        if force_new_block or self.block_t0 is None:
            self.new_block(cm)
        sids = [f"{mode}-{cell_tag(cell)}-r{rep}-s{k}-{os.urandom(3).hex()}" for k in range(n)]
        prefixes = {k: self.session_prefix(sids[k], L, k) for k in range(n)}
        prev = {}
        seen = set()
        for i, k in enumerate(visits(cell)):
            if time.time() - self.block_t0 >= BLOCK_ACTIVE_S:
                if self.sentinel_pos == "end":
                    self.end_block(cm)
                self.new_block(cm)
            content = self.turn_prompt(prefixes[k], L)
            meta = {"wl": "P4B", **cm, "session": sids[k], "lsess": k, "visit_i": i, "revisit": k in seen}
            ids = self.RUN.P3R.render(self.run.tok, content)
            meta["expected_reusable"] = expected_reusable(prev.get(k), ids)
            meta["first_session_req_in_block"] = getattr(self, "first_pending", False)
            self.first_pending = False
            row, _ = self.one("session", content, meta, stream=is_stream(i))
            prev[k] = ids
            seen.add(k)
        if close_block:
            self.end_block(cm)
        self.ph.mark("CELL", "end", **cm)
        return cm

    def verify_cell(self, cm):
        """After each completed cell: runtime unchanged, every request aligned to the server log; checkpoint."""
        time.sleep(3)                                    # let the server log flush
        ps = lms_json()
        if self.require_runtime and not runtime_ok(ps):
            self.g.stop("unexpected_runtime", lms_ps=ps)
        rows = [json.loads(l) for l in open(self.run.raw_path)]
        rows = [r for r in rows if "wall_start" in r or r.get("skipped")]
        ann, st = self.RUN.P3R.LCL.annotate([r for r in rows if "wall_start" in r])
        ann += [r for r in rows if "wall_start" not in r]
        v = cell_verification(ann, cm["cell"], cm["rep"], cm["mode"])
        v["offset_h"] = st.get("offset_h")
        ck = self.out / "checkpoint.json"
        done = json.loads(ck.read_text()) if ck.exists() else []
        done.append({**v, "t": time.time()})
        ck.write_text(json.dumps(done, indent=1))
        self.ph.mark("VERIFY", **{k: v[k] for k in ("cell", "rep", "n_rows", "aligned", "verified")})
        if not v["verified"]:
            self.g.stop("log_match_failed", cell=cm["cell"], rep=cm["rep"], failed=v["failed_req_n"])

    def finish(self, ok):
        RUN = self.RUN
        if ok:
            self.ph.mark("RUN_OK")
        self.run.save(event="retries", n=self.run.n_retries)
        self.run.finish()
        shutil.rmtree(self.out / "work", ignore_errors=True)
        shutil.rmtree(self.out / "stores", ignore_errors=True)
        self.ph.mark("RUN", "end", power=RUN.mon.power_record())


COOL = {"cool_min_s": 120, "cool_max_s": 600, "idle_s": 120}
COOL_SMOKE = {"cool_min_s": 20, "cool_max_s": 300, "idle_s": 20}


def smoke(out="smoke"):
    S = Session(out, max_elapsed_s=40 * 60)
    RUN = S.RUN
    ok = False
    try:
        S.ph.mark("RUN", mode="smoke", runtime=lms_json())
        S.cool_start(COOL_SMOKE)
        S.block_t0 = time.time(); S.block = 0
        pre = {"wl": "P4B", "mode": "smoke_pre"}
        X = S.RUN.make_prompt(S.run, S.base, 2048, "probeX-" + os.urandom(4).hex())
        # S1a: identical warm-up twice
        W = S.warmup_prompt()
        S.one("s1_warmup_a", W, pre); S.one("s1_warmup_b", W, pre)
        # S1b: X cached, then warm-ups, then X again
        S.one("s1_x_cold", X, pre); S.one("s1_x_before", X, pre)
        for _ in range(3):
            S.one("s1_warmup_c", S.warmup_prompt(), pre)
        S.one("s1_x_after", X, pre)
        # S2: reload with identical settings, then X again
        S.ph.mark("RELOAD")
        r1 = RUN.lms("unload", RUN.MODEL)
        r2 = RUN.lms("load", RUN.MODEL, "-c", str(RUN.CTX), "--parallel", "1", "-y")
        time.sleep(10)
        S.ph.mark("RELOAD", "end", unload=r1, load=r2, runtime=lms_json())
        S.one("s2_x_after_reload", X, pre)
        # S3: fresh sentinel, then the identical sentinel again
        Sn = S.sentinel_prompt()
        S.one("s3_sentinel", Sn, pre); S.one("s3_sentinel_repeat", Sn, pre)
        # S7b: dispatch guard refuses an over-cap prompt (never reaches the server)
        big = S.RUN.make_prompt(S.run, S.base, 11000, "overcap-" + os.urandom(4).hex())
        row, ids = S.one("s7_overcap", big, pre)
        S.ph.mark("OVERCAP", sent=row is not None, local_tokens=len(ids))
        # S6b + S5b: mini plan through the real block runner (2 reps, rep 2 reversed), plus an 8K cell
        mini = [(2048, 1, "ISO"), (2048, 2, "RR"), (2048, 2, "ZIPF")]
        planned = [(c, 1) for c in mini] + [(c, 2) for c in mini[::-1]] + [((8192, 2, "RR"), 1)]
        (S.out / "planned_order.json").write_text(json.dumps([[cell_tag(c), r] for c, r in planned]))
        S.block_t0 = None
        for c, r in planned:
            S.run_cell(c, r, "dev-smoke")
        ok = True
    except Stop as e:
        print(e, flush=True); S.run.save("aborted", event="p4b_stop", reason=str(e))
    finally:
        (S.out / "guard_checks.json").write_text(json.dumps({"n_checks": S.g.n_checks, "n_requests": S.n_req}))
        S.finish(ok)


SENTINEL_DEV_ORDER = [((8192, 4, "RR"), ["ON", "OFF"]), ((8192, 6, "RR"), ["OFF", "ON"]), ((4096, 8, "RR"), ["ON", "OFF"]),
                      ((8192, 1, "ISO"), ["OFF", "ON"]), ((4096, 1, "ISO"), ["ON", "OFF"])]


def sentinel_dev():
    S = Session("sentinel_dev", max_elapsed_s=50 * 60)
    ok = False
    try:
        S.ph.mark("RUN", mode="sentinel_dev", runtime=lms_json())
        S.cool_start(COOL)
        planned = []
        for cell, conds in SENTINEL_DEV_ORDER:
            for c in conds:
                planned.append([cell_tag(cell), c])
                S.run_cell(cell, 1, "dev-sent", force_new_block=True, sentinel_on=(c == "ON"))
        (S.out / "planned_order.json").write_text(json.dumps(planned))
        ok = True
    except Stop as e:
        print(e, flush=True); S.run.save("aborted", event="p4b_stop", reason=str(e))
    finally:
        (S.out / "guard_checks.json").write_text(json.dumps({"n_checks": S.g.n_checks, "n_requests": S.n_req}))
        S.finish(ok)


CB_ORDER = {1: [((4096, 1, "ISO"), 1, "ON"), ((4096, 1, "ISO"), 1, "OFF"),
                 ((4096, 8, "RR"), 1, "ON"), ((4096, 8, "RR"), 1, "OFF"), ((4096, 8, "RR"), 2, "OFF"), ((4096, 8, "RR"), 2, "ON")],
            2: [((4096, 1, "ISO"), 2, "OFF"), ((4096, 1, "ISO"), 2, "ON"),
                 ((4096, 8, "RR"), 3, "OFF"), ((4096, 8, "RR"), 3, "ON"), ((4096, 8, "RR"), 4, "ON"), ((4096, 8, "RR"), 4, "OFF")]}


def sentinel_cb(k):
    """Amendment 3 counterbalanced dev check: end-of-block sentinel, cache reset before every run."""
    out = f"sentinel_cb{k}"
    S = Session(out, max_elapsed_s=45 * 60, fresh_only=True, require_runtime=True)
    S.sentinel_pos = "end"
    ok = False
    try:
        S.ph.mark("RUN", mode="sentinel_cb", session=k, runtime=lms_json(),
                  plan=[[cell_tag(c), r, sc] for c, r, sc in CB_ORDER[k]])
        S.cool_start(COOL)
        (S.out / "planned_order.json").write_text(json.dumps([[cell_tag(c), r, sc] for c, r, sc in CB_ORDER[k]]))
        for cell, r, sc in CB_ORDER[k]:
            S.reset_cache()
            S.ph.mark("GAP", block=S.block + 1); time.sleep(GAP_S); S.ph.mark("GAP", "end")
            S.block_t0 = None                                  # the gap above is the run's idle gap
            S.verify_cell(S.run_cell(cell, r, "dev-cb", force_new_block=True, sentinel_on=(sc == "ON"), close_block=True))
        ok = True
    except Stop as e:
        print(e, flush=True); S.run.save("aborted", event="p4b_stop", reason=str(e))
    finally:
        (S.out / "guard_checks.json").write_text(json.dumps({"n_checks": S.g.n_checks, "n_runner_checks": S.g.n_extra,
                                                             "n_requests": S.n_req}))
        S.finish(ok)


def primary(k):
    if os.environ.get("P4B_PRIMARY_APPROVED") != "1":
        raise SystemExit("primary run requires review approval (set P4B_PRIMARY_APPROVED=1 only after approval)")
    plan = plan_primary()[k - 1]
    S = Session(f"primary_s{k}", max_elapsed_s=45 * 60, fresh_only=True, require_runtime=True)
    S.sentinel_pos = "end"                                 # Amendment 3 (adopted only if its dev check is not material)
    ok = False
    try:
        S.ph.mark("RUN", mode="primary", session=k, runtime=lms_json(), plan=[[cell_tag(x["cell"]), x["rep"]] for x in plan])
        S.cool_start(COOL)
        t_start = time.time()
        cm = None
        for x in plan:
            if time.time() - t_start + x["est_s"] > 45 * 60 - 7 * 60:
                S.ph.mark("SKIP_CELL", reason="would exceed 45 min", cell=cell_tag(x["cell"]), rep=x["rep"]); continue
            cm = S.run_cell(tuple(x["cell"]), x["rep"], "prim")
            S.verify_cell(cm)
        if cm is not None:
            S.end_block(cm)                                # Amendment 3: the last block also ends with its sentinel
        ok = True
    except Stop as e:
        print(e, flush=True); S.run.save("aborted", event="p4b_stop", reason=str(e))
    finally:
        (S.out / "guard_checks.json").write_text(json.dumps({"n_checks": S.g.n_checks, "n_runner_checks": S.g.n_extra,
                                                             "n_requests": S.n_req}))
        S.finish(ok)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["smoke", "sentinel_dev", "sentinel_cb", "primary", "plan"])
    ap.add_argument("--session", type=int, default=1)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.mode == "plan":
        for i, s in enumerate(plan_primary(), 1):
            print(f"session {i}: {len(s)} cell-runs, est {sum(x['est_s'] for x in s) / 60:.1f} min")
            for x in s:
                print("   ", cell_tag(x["cell"]), "rep", x["rep"], f"{x['est_s']:.0f} s")
    elif a.mode == "smoke":
        smoke(a.out or "smoke")
    elif a.mode == "sentinel_dev":
        sentinel_dev()
    elif a.mode == "sentinel_cb":
        sentinel_cb(a.session)
    else:
        primary(a.session)


if __name__ == "__main__":
    main()
