"""Tier M R1 runner (R1_PROTOCOL.md section 13, Amendment 1). CPU-only, loopback, mock endpoint.

Blocks: P (primary, one-shot faults, default profile), S1 (persistent F3/F4/F7, repeat 6), S2 (simulated provider
profiles x {F9, F4g}). Every episode record goes to <out>/<phase>/episodes.w<k>.jsonl (resumable by id).

usage (from research/llm-failure-recovery):
  python -m lfr.r1m --phase test --blocks P,S1,S2 --workers 3 --out ../../results/lfr/r1m
  python -m lfr.r1m --phase test --repro 0.02 --out ../../results/lfr/r1m
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import multiprocessing as mp
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

from lfr.episode import run_episode
from lfr.faults import DEFAULT_PARAMS, Fault
from lfr.tasks import FAMILIES, make_task

CLASS_ORDER = ["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F9t", "F4g"]
BASELINE_ORDER = ["L0", "L1", "L2", "L3", "L3k", "L4", "L5", "L6"]
PROFILES = {"default": {}, "hosted": {"hosted_tools": True},
            "hosted_dedup": {"hosted_tools": True, "honour_request_id": True}, "stateful": {"stateful": True}}
SEEDS = {"cal": range(11000, 11015), "test": range(12000, 12015)}
NAMESPACE = {"cal": "LFR-cal", "test": "LFR-test"}
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
CAL_PATH = os.path.join(REPO, "results", "lfr", "r1_calibration.json")


def point_range(n_steps: int, cls: str):
    if cls in ("F10", "F9t"):
        return list(range(n_steps))
    if cls in ("F5", "F8"):
        return list(range(1, n_steps + 1))
    return list(range(1, n_steps + 2))


def points(n_steps: int, cls: str, seed: int):
    """Two distinct injection points per (task, class) (Amendment 1 item 2)."""
    return random.Random(f"lfr-pts|{cls}|{seed}|{n_steps}").sample(point_range(n_steps, cls), 2)


def make_fault(cls: str, at: int, repeat: int = 1) -> Fault:
    if cls == "F4g":
        return Fault("F4", at, repeat, {"status": 502, "upstream_done": True})
    p = dict(DEFAULT_PARAMS.get(cls, {}))
    if cls == "F6":
        p["load_s"] = 0.2
    return Fault(cls, at, repeat, p)


def triples(phase: str, blocks):
    """Each triple: (task, fault-or-None, profile) -> run under all baselines."""
    out = []
    for fam in FAMILIES:
        for seed in SEEDS[phase]:
            task = make_task(fam, seed, allow=NAMESPACE[phase])
            n = len(task["plan"])
            base = {"phase": phase, "family": fam, "seed": seed}
            if "P" in blocks:
                out.append({**base, "block": "P", "cls": None, "point": None, "profile": "default", "repeat": 1})
                for cls in CLASS_ORDER[:11]:
                    for k, at in enumerate(points(n, cls, seed)):
                        out.append({**base, "block": "P", "cls": cls, "point": k, "at": at, "profile": "default", "repeat": 1})
            if "S1" in blocks:
                for cls in ("F3", "F4", "F7"):
                    for k, at in enumerate(points(n, cls, seed)):
                        out.append({**base, "block": "S1", "cls": cls, "point": k, "at": at, "profile": "default", "repeat": 6})
            if "S2" in blocks:
                for prof in ("hosted", "hosted_dedup", "stateful"):
                    out.append({**base, "block": "S2", "cls": None, "point": None, "profile": prof, "repeat": 1})
                    for cls in ("F9", "F4g"):
                        at = points(n, cls, seed)[0]
                        out.append({**base, "block": "S2", "cls": cls, "point": 0, "at": at, "profile": prof, "repeat": 1})
    for t in out:
        t["triple"] = f"{t['block']}|{t['family']}-{t['seed']}|{t['cls']}|p{t['point']}|{t['profile']}"
        ci = CLASS_ORDER.index(t["cls"]) if t["cls"] else 99
        t["jitter_seed"] = t["seed"] * 1000 + ci * 10 + (t["point"] or 0)
    random.Random(f"lfr-order|{phase}|{','.join(sorted(blocks))}").shuffle(out)
    return out


def recovery_latency(events, timing):
    """Amendment 1 item 8: first fault symptom -> first later successful response of the affected work."""
    onset = None
    for e, t in zip(events, timing):
        if onset is None and e["kind"] in ("llm_err", "tool_err", "agent_crash"):
            onset = t["t"]
            continue
        if onset is not None and (e["kind"] in ("llm_ok", "tool_ok", "tool_hosted")
                                  or (e["kind"] == "reconcile" and e.get("status") == "applied")):
            return round(t["t"] - onset, 6)
    return None


def run_one(t: dict, baseline: str, timeouts: dict, scratch: str) -> tuple[dict, dict]:
    task = make_task(t["family"], t["seed"], allow=NAMESPACE[t["phase"]])
    fault = make_fault(t["cls"], t["at"], t["repeat"]) if t["cls"] else None
    wd = tempfile.mkdtemp(prefix="ep_", dir=scratch)
    rid = f"{t['triple']}|{baseline}"
    rec = {"id": rid, **{k: t[k] for k in ("block", "phase", "family", "seed", "cls", "point", "profile", "repeat", "triple")},
           "at": t.get("at"), "baseline": baseline}
    t0 = time.monotonic()
    try:
        r = run_episode(task, baseline, fault, wd, seed=t["jitter_seed"], profile=PROFILES[t["profile"]], timeouts=timeouts)
        v = r["verdict"]
        rec.update(status=r["status"], category=v["category"], verdict=v, trace_digest=r["trace_digest"],
                   service_restarts=r["service_restarts"], latency_s=recovery_latency(r["trace"], r["timing"]),
                   symptoms=sorted({e["symptom"] for e in r["trace"] if e["kind"] == "llm_err"}),
                   fallback="fallback" in {e["kind"] for e in r["trace"]},
                   continued=any(e["kind"] == "llm_ok" and e.get("continued") for e in r["trace"]))
        trace = {"id": rid, "events": r["trace"], "timing": [x["t"] for x in r["timing"]]}
    except Exception as e:  # noqa: BLE001  (harness error: counted as failure, listed)
        rec.update(status="harness_error", category="harness_error", error=f"{type(e).__name__}: {e}",
                   tb=traceback.format_exc()[-800:])
        trace = {"id": rid, "events": [], "timing": []}
    rec["elapsed_s"] = round(time.monotonic() - t0, 4)
    shutil.rmtree(wd, ignore_errors=True)
    return rec, trace


def _worker(k: int, shard: list, out_dir: str, timeouts: dict):
    scratch = tempfile.mkdtemp(prefix=f"lfr_r1m_w{k}_")
    ep_path = os.path.join(out_dir, f"episodes.w{k}.jsonl")
    done = set()
    if os.path.exists(ep_path):
        done = {json.loads(x)["id"] for x in open(ep_path)}
    run_episode(make_task("kv", 10000), "L4", None, os.path.join(scratch, "warmup"), timeouts=timeouts)  # unscored
    with open(ep_path, "a") as ef, gzip.open(os.path.join(out_dir, f"traces.w{k}.jsonl.gz"), "at") as tf:
        for t in shard:
            for b in BASELINE_ORDER:
                if f"{t['triple']}|{b}" in done:
                    continue
                rec, trace = run_one(t, b, timeouts, scratch)
                ef.write(json.dumps(rec, sort_keys=True) + "\n"); ef.flush()
                tf.write(json.dumps(trace, sort_keys=True) + "\n")
    shutil.rmtree(scratch, ignore_errors=True)


def load_calibration(phase: str) -> dict:
    if phase == "cal":
        return json.load(open(CAL_PATH))["timeouts"] if os.path.exists(CAL_PATH) else {}
    if not os.path.exists(CAL_PATH):
        sys.exit("refusing: LFR-test needs the frozen calibration results/lfr/r1_calibration.json")
    rel = os.path.relpath(CAL_PATH, REPO)
    tracked = subprocess.run(["git", "-C", REPO, "ls-files", "--error-unmatch", rel], capture_output=True).returncode == 0
    clean = subprocess.run(["git", "-C", REPO, "diff", "--quiet", "HEAD", "--", rel]).returncode == 0
    if not (tracked and clean):
        sys.exit("refusing: calibration file must be committed and unchanged before LFR-test opens")
    return json.load(open(CAL_PATH))["timeouts"]


def repro(out_dir: str, frac: float, timeouts: dict):
    """Amendment 1 item 9: deterministic subsample re-run; canonical trace digests must match."""
    recs = [json.loads(x) for f in sorted(os.listdir(out_dir)) if f.startswith("episodes.w") for x in open(os.path.join(out_dir, f))]
    pick = [r for r in recs if r["block"] == "P" and r.get("trace_digest")
            and int(hashlib.sha256(r["id"].encode()).hexdigest(), 16) % 10000 < frac * 10000]
    scratch = tempfile.mkdtemp(prefix="lfr_repro_")
    res = []
    for r in pick:
        t = {**{k: r[k] for k in ("block", "phase", "family", "seed", "cls", "point", "profile", "repeat", "triple")}, "at": r["at"]}
        ci = CLASS_ORDER.index(t["cls"]) if t["cls"] else 99
        t["jitter_seed"] = t["seed"] * 1000 + ci * 10 + (t["point"] or 0)
        rec, _ = run_one(t, r["baseline"], timeouts, scratch)
        res.append({"id": r["id"], "match": rec.get("trace_digest") == r["trace_digest"], "category_match": rec.get("category") == r["category"]})
    shutil.rmtree(scratch, ignore_errors=True)
    summary = {"n": len(res), "digest_matches": sum(x["match"] for x in res),
               "category_matches": sum(x["category_match"] for x in res), "mismatches": [x for x in res if not x["match"]]}
    json.dump(summary, open(os.path.join(out_dir, "repro.json"), "w"), indent=1)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["cal", "test"], required=True)
    ap.add_argument("--blocks", default="P,S1,S2")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--out", required=True)
    ap.add_argument("--repro", type=float, default=None)
    ap.add_argument("--limit", type=int, default=None, help="first N triples only (smoke)")
    a = ap.parse_args()
    timeouts = load_calibration(a.phase)
    out_dir = os.path.join(a.out, a.phase)
    os.makedirs(out_dir, exist_ok=True)
    if a.repro is not None:
        print(json.dumps(repro(out_dir, a.repro, timeouts)))
        return
    tr = triples(a.phase, set(a.blocks.split(",")))[: a.limit]
    json.dump({"phase": a.phase, "blocks": a.blocks, "n_triples": len(tr), "n_episodes": len(tr) * len(BASELINE_ORDER),
               "timeouts": timeouts, "workers": a.workers, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")},
              open(os.path.join(out_dir, f"run_meta_{a.blocks.replace(',', '')}.json"), "w"), indent=1)
    procs = [mp.Process(target=_worker, args=(k, tr[k::a.workers], out_dir, timeouts)) for k in range(a.workers)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    print(json.dumps({"done": True, "exitcodes": [p.exitcode for p in procs]}))


if __name__ == "__main__":
    main()
