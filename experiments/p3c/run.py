"""P3-C runner: adaptive vs fixed context strategies on persona workloads (Gemma 4 E4B 32K + Nomic, LM Studio).

python experiments/p3c/run.py --split dev [--smoke]
python experiments/p3c/run.py --split heldout          (refuses unless the frozen manifest matches)

Every (unit, strategy) runs as one session with a fresh nonce. Before every request: the SafetyGuard, the battery
policy, and the fixed dispatch guard (prompt cap + headroom rule from results/p3c/calibration.json). Rows record
the context actually sent, timing, retrieval/selection overhead, the LLM footprint during the request and, for the
adaptive controller, its full decision table. Gold labels are attached only after the answer is produced.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.datasets import longmemeval as L  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE  # noqa: E402
from adaptive_memory.memory.store import SQLiteStore  # noqa: E402
from adaptive_memory.memory.vector import LanceIndex  # noqa: E402
from adaptive_memory.policies import context_selection as CS  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402
from adaptive_memory.runtime.cache_state import RecordLRUEstimator, chunk_keys, key_hex  # noqa: E402
from adaptive_memory.runtime.cost_model import CachedCostModel, CorrectedTTFT  # noqa: E402

DS = ROOT / "datasets" / "p3c"
OUT = ROOT / "results" / "p3c"
_spec = importlib.util.spec_from_file_location("p3r_run", ROOT / "experiments/p3r/run.py")
P3R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P3R)
MODEL, CTX = P3R.MODEL, 32768
EMB = "text-embedding-nomic-embed-text-v1.5"
PARAMS = {"temperature": 0.0, "seed": 1234, "max_tokens": 128, "reasoning_effort": "none"}
ROUND_TOKENS, MAX_MEM_PER_USER = 400, 60
COOLDOWN_S = 3.0


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def frozen_settings():
    """Controller settings: calibration + dev-chosen parameters (results/p3c/controller_settings.json)."""
    cal = json.loads((OUT / "calibration.json").read_text())
    p = OUT / "controller_settings.json"
    st = json.loads(p.read_text()) if p.exists() else {"k": 10, "r": 5, "tie_eps": 0.0, "history_reserve": 1600, "drift": True}
    return cal, st


class Persona:
    """One person's long-term memory pooled from 4 LongMemEval users. Items carry no gold labels."""

    def __init__(self, members, S, ix_dir, tok):
        self.members = members
        self.tok = tok
        store = SQLiteStore(ix_dir / "struct.sqlite")
        self.ix = LanceIndex(ix_dir / "lance", 768, table="raw_reduced")
        self.mems, self.raws, self.by_id, self.gold = [], [], {}, {}
        for u in members:
            q = S[u]
            for m in sorted(store.list(u), key=lambda m: (m.created_at, m.id))[:MAX_MEM_PER_USER]:
                d = m.created_at[:10].replace("-", "/")
                self.mems.append(CS.Item(f"m:{m.id}", "mem", u, d, f"[{m.created_at[:10]}] {m.text}", (d, u, m.id)))
            rr = L.rounds(q, L.reduced_haystack(q))
            self.gold[u] = {f"r:{u}|{r['round']}" for r in rr if r["has_answer"]}       # evaluation only
            for r in rr:
                it = CS.Item(f"r:{u}|{r['round']}", "raw", u, r["date"][:10], f"[{r['date']}] {self.trunc(r['text'])}",
                             (r["date"], u, r["round"]))
                self.raws.append(it)
                self.by_id[it.id] = it

    def trunc(self, text):
        ids = self.tok.tok.encode(text, add_special_tokens=False).ids
        return text if len(ids) <= ROUND_TOKENS else self.tok.tok.decode(ids[:ROUND_TOKENS]) + " …"

    def rank(self, qv, k):
        hits = []
        for u in self.members:
            hits += self.ix.search(u, qv, k)
        hits.sort(key=lambda x: -x[1])
        return [self.by_id["r:" + i] for i, _ in hits[:k]], [s for _, s in hits[:k]]


def preflight(client):
    det = client.model_details()
    loaded = [m for m in det if m.get("state") == "loaded"]
    llms = [m["id"] for m in loaded if m.get("type") in ("llm", "vlm")]
    embs = [m["id"] for m in loaded if m.get("type") == "embeddings"]
    pf = {"time": P3R.now(), "loaded_llms": llms, "loaded_embeddings": embs,
          "ctx": {m["id"]: m.get("loaded_context_length") for m in loaded}, "pressure": R.pressure_level(), **R.swap(),
          "available_mb": R.vm_stats()["available_mb"], "power": mon.power_record(), "battery_policy": mon.battery_policy(True)}
    return pf


def load_models():
    import subprocess
    ld = P3R.load_model(CTX)
    r = subprocess.run([P3R.LMS, "load", EMB, "-y"], capture_output=True, text=True, timeout=300)
    time.sleep(3)
    ld["emb_rc"] = r.returncode
    return ld


def run(split, smoke, tag_suffix="", strategies=None, settings_path=None):
    design_p = DS / f"design_{split}.json"
    man = json.loads((DS / "MANIFEST.json").read_text())
    if split == "heldout":
        fz = man.get("frozen") or {}
        need = {"design_heldout": design_p, "calibration": OUT / "calibration.json",
                "controller_settings": OUT / "controller_settings.json", "analyze": ROOT / "experiments/p3c/analyze.py",
                "run": ROOT / "experiments/p3c/run.py", "context_selection": ROOT / "src/adaptive_memory/policies/context_selection.py",
                "protocol": ROOT / "docs/P3C_PROTOCOL.md",
                "cost_model": ROOT / "src/adaptive_memory/runtime/cost_model.py",
                "prepare": ROOT / "experiments/p3c/prepare.py"}
        bad = [k for k, p in need.items() if fz.get(k) != sha(p)]
        if bad:
            raise SystemExit(f"held-out refused: not frozen or changed: {bad}")
    D = json.loads(design_p.read_text())
    cal, cs = frozen_settings()
    lim = cal["limits"]
    limits = CS.Limits(lim["max_prompt_tokens"], lim["transient_mb"]["intercept"], lim["transient_mb"]["slope_per_1k"],
                       lim["floor_available_mb"], lim["safety_factor"])
    budget = cal["capacity"]["per_ctx"][str(CTX)]["budget_mib"]
    P2G = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())
    base = CachedCostModel("p2g", tuple(P2G["cost_model"]["features"]), tuple(P2G["cost_model"]["coef"]), 0, 0)

    if split == "heldout" and (tag_suffix or strategies or settings_path):
        raise SystemExit("held-out runs use the frozen defaults only")
    if settings_path:
        cs = json.loads(Path(settings_path).read_text())
    tag = (f"{split}_smoke" if smoke else split) + tag_suffix
    out = OUT / tag
    out.mkdir(parents=True, exist_ok=True)
    raw_path = out / f"raw_{tag}.jsonl"
    st_, save = P3R.status_io(out)
    if st_["state"] == "complete":
        raise SystemExit(f"{tag} already complete (run once)")
    rows = [json.loads(l) for l in open(raw_path)] if raw_path.exists() else []
    units = D["units"]
    if smoke:
        units = [next(u for u in units if u["mode"] == "single"), next(u for u in units if u["mode"] == "interleaved")]
        for u in units:
            u["strategy_order"] = ["adaptive", "topk"]
    if strategies:
        units = [{**u, "strategy_order": [x for x in u["strategy_order"] if x in strategies]} for u in units]
    n_req = lambda u: 10 * len(u["personas"])
    done = set()
    by = {}
    skp = out / f"skipped_{tag}.jsonl"
    for r in rows + ([json.loads(l) for l in open(skp)] if skp.exists() else []):
        by.setdefault((r["unit"], r["strategy"]), []).append(r)
    keep = []
    for k, v in by.items():
        u = next(x for x in units if x["unit"] == k[0])
        if len(v) == n_req(u):
            done.add(k); keep += [r for r in v if not r.get("skipped")]
        else:
            with open(out / f"partial_{tag}.jsonl", "a") as f:
                for r in v:
                    f.write(json.dumps(r) + "\n")
    with open(raw_path, "w") as f:
        for r in keep:
            f.write(json.dumps(r) + "\n")

    rcfg, client, tok = P3R.clients()
    if not done:
        save("loading", event="load", **load_models())
    pf = preflight(client)
    (out / f"preflight_{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(json.dumps(pf, indent=1))
    ok = (pf["loaded_llms"] == [MODEL] and pf["loaded_embeddings"] == [EMB] and pf["pressure"] <= 1
          and pf["battery_policy"] is None and (pf["ctx"].get(MODEL) or 0) >= CTX
          and pf["available_mb"] >= lim["preflight_min_available_mb"])
    if not ok:
        save("aborted", event="preflight_failed", pf=pf)
        raise SystemExit(f"preflight failed: {json.dumps(pf)[:800]}")
    S = L.load(ROOT / "data/longmemeval/longmemeval_s_cleaned.json")
    ix_dir = ROOT / D["index_dir"]
    personas = {p["id"]: p for p in D["personas"]}
    PM = {}
    guard = mon.SafetyGuard(rcfg["safety"])
    sampler = R.ResourceSampler(0.25, path=out / f"samples_{tag}.jsonl", llm_pid=R.find_llm_pid(), keep_in_memory=True).start()
    save("running", event="start", completed=len(done), power=pf["power"])
    log = open(raw_path, "a")

    def ids_of(content):
        return P3R.render(tok, content)

    try:
        for unit in units:
            for strategy in unit["strategy_order"]:
                if (unit["unit"], strategy) in done:
                    continue
                if (r := mon.battery_policy(False)):
                    save("paused", event="pause", reason=r)
                    raise SystemExit(f"PAUSED: {r}")
                nonce = uuid.uuid4().hex[:12]
                prefix = f"Session {nonce}\n\n"
                n_tokens = lambda c: len(ids_of(prefix + c))

                def keys(c):
                    ids = ids_of(prefix + c)
                    return len(ids), chunk_keys(ids, max(0, (len(ids) - 1) // 256))

                est = RecordLRUEstimator(budget_mib=budget)
                ttft = CorrectedTTFT(base, cal["cost_correction"]["d"], drift=cs["drift"])
                ses = {}
                for pid in unit["personas"]:
                    if pid not in PM:
                        PM[pid] = Persona(personas[pid]["members"], S, ix_dir, tok)
                    pm = PM[pid]
                    b = CS.Builder(pm.mems, pm.raws, n_tokens, limits, k=cs["k"], r=cs["r"], history_reserve=cs["history_reserve"])
                    ctrl = CS.AdaptiveController(b, est, ttft, keys, tie_eps=cs["tie_eps"], lookahead=cs.get("lookahead", False))
                    ses[pid] = (pm, b, ctrl, CS.SessionState())
                order = [(pid, t) for t in range(len(D["script"])) for pid in unit["personas"]]
                for pid, t in order:
                    pm, b, ctrl, st = ses[pid]
                    mi, kind = D["script"][t]
                    u = personas[pid]["members"][mi]
                    q = S[u]
                    if (r := guard.check()):
                        save("aborted", event="safety_abort", reason=r)
                        raise SystemExit(f"SAFETY ABORT: {r}")
                    t_r = time.perf_counter()
                    if strategy in ("full", "compact"):
                        ranked, scores, emb_s = [], [], 0.0
                    else:
                        t_e = time.perf_counter()
                        qv = client.embed(EMB, [f"search_query: {q['question']}"])[0]
                        emb_s = time.perf_counter() - t_e
                        ranked, scores = pm.rank(qv, max(cs["k"], cs["r"]))
                    retr_s = time.perf_counter() - t_r
                    turn = CS.Turn(q["question"], q["question_date"], ranked)
                    t_s = time.perf_counter()
                    decision, scored, skipped, waits = None, None, False, 0
                    while True:
                        avail = R.vm_stats()["available_mb"]
                        if strategy == "adaptive":
                            ctx, decision, scored = ctrl.choose(st, turn, avail)
                            n = decision["P"] if decision else None
                        else:
                            ctx, n, _ = b.fixed(strategy, st, turn, avail)
                            if not limits.fits(n, avail):
                                ctx = None
                        if ctx is not None:
                            break
                        if waits >= 3:
                            skipped = True
                            break
                        waits += 1
                        time.sleep(5)
                    sel_s = time.perf_counter() - t_s
                    base_row = {"split": split, "unit": unit["unit"], "mode": unit["mode"], "strategy": strategy,
                                "persona": pid, "turn": t, "kind": kind, "member": mi, "qid": u, "nonce": nonce,
                                "design_sha": sha(design_p), "settings": cs, "available_before_mb": avail, "guard_waits": waits,
                                "retrieval_s": retr_s, "embed_s": emb_s, "select_s": sel_s, **mon.power_record()}
                    if skipped:
                        row = {**base_row, "skipped": True, "decision": decision, "scored": scored}
                        with open(out / f"skipped_{tag}.jsonl", "a") as fs:      # kept apart: no request was sent
                            fs.write(json.dumps(row) + "\n")

                        CS.commit(st, CS.Context("none", [], [], []), q["question"], "", turn, cs["r"])
                        continue
                    content = prefix + CS.render(ctx, st.history, turn.date, turn.question)
                    integ = CS.integrity_violations(ctx, set(pm.members), q["question_date"][:10])
                    res = P3R.request(client, tok, content, sampler=sampler)
                    win = sampler.window(res["wall_start"], res["wall_end"])
                    ids = ids_of(content)
                    est.observe_keys(chunk_keys(ids, max(0, (len(ids) - 1) // 256)))
                    CS.commit(st, ctx, q["question"], res["answer"] or "", turn, cs["r"])
                    if decision:
                        decision["drift_scale"] = ttft.scale
                        ttft.observe(decision["P"], None, decision["C_pred"], res["ttft_s"])
                    raw_ids = ctx.raw_ids()
                    row = {**base_row, "skipped": False, "ctx_strategy": ctx.strategy, "variant": ctx.variant,
                           "n_mem": len(ctx.mem), "stable_ids": [i.id for i in ctx.stable], "query_ids": [i.id for i in ctx.query],
                           "n_raw": len(raw_ids), "ranked_ids": [i.id for i in ranked], "ranked_scores": scores,
                           "decision": decision, "scored": scored, "integrity": integ, "over_cap": res["local_prompt_tokens"] > limits.max_prompt_tokens,
                           **res, "res": win,
                           # evaluation only (after the answer exists):
                           "qtype": q["question_type"], "gold": str(q["answer"]),
                           "coverage": (len(pm.gold[u] & raw_ids) / len(pm.gold[u])) if pm.gold[u] else None,
                           **L.score_lme(res["answer"] or "", q, ABSTAIN_RE),
                           "normalized": L.score_normalized(res["answer"] or "", q, ABSTAIN_RE)}
                    log.write(json.dumps(row) + "\n"); log.flush()
                print(f"{unit['unit']} {unit['mode']:11s} {strategy:8s} done", flush=True)
                time.sleep(COOLDOWN_S)
    except SystemExit:
        raise
    finally:
        sampler.stop()
        log.close()
    save("complete", event="complete")
    time.sleep(3)
    P3R.annotate(out, tag, raw_path.name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=["dev", "heldout"])
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--tag-suffix", default="", help="dev only: e.g. _v2")
    ap.add_argument("--strategies", default="", help="dev only: comma list")
    ap.add_argument("--settings", default="", help="dev only: controller settings json")
    a = ap.parse_args()
    run(a.split, a.smoke, a.tag_suffix, [x for x in a.strategies.split(",") if x] or None, a.settings or None)


if __name__ == "__main__":
    main()
