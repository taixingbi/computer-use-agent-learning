"""P3-C workload preparation: personas, turn scripts, run design; held-out indexing.

python experiments/p3c/prepare.py design --split dev|heldout
python experiments/p3c/prepare.py index  --split heldout        (Gemma + Nomic embedder loaded; P2-B pipeline)

Persona = 4 LongMemEval-S users pooled into one person's long-term memory (their reduced haystacks + structured
memories). Grouping rule (no memory from the future): every session of every member is dated on or before every
member's question date. Each member's question is graded on the turns that ask it.

Pools (no overlap):
  dev      the 100 P3-A held-out users (already indexed; previously used as P3-A/P3-R test data, here development only)
  heldout  LongMemEval held-out ids never used before (not in P3-A, P3-R or any earlier phase), preference excluded

Turn script per persona (members A-D ordered by question date):
  A first, A repeat, B first (topic change), C first, A return, D first, B return, C return, D return, A return
Units: a single persona (10 requests) or an interleaved pair of personas (P1 Q1 P2 Q2 ..., 20 requests).
Each unit runs all 6 strategies, in a seeded random order, each with its own nonce (no cross-strategy reuse).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.datasets import longmemeval as L  # noqa: E402
from adaptive_memory.policies.context_selection import STRATEGIES  # noqa: E402

DS = ROOT / "datasets" / "p3c"
OUT = ROOT / "results" / "p3c"
SCRIPT = [(0, "first"), (0, "repeat"), (1, "first"), (2, "first"), (0, "return"), (3, "first"), (1, "return"),
          (2, "return"), (3, "return"), (0, "return")]
CFG = {"dev": {"n_personas": 16, "n_single": 8, "seed": 5101},
       "heldout": {"n_personas": 24, "n_single": 12, "seed": 5201}}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_S():
    return L.load(ROOT / "data/longmemeval/longmemeval_s_cleaned.json")


def pools(S):
    p3a = json.loads((ROOT / "datasets/p3a/heldout_protocol.json").read_text())
    dev = [s["user"] for s in p3a["sessions"]]
    used = set(dev)
    for f in ("datasets/p3a/dev_protocol.json",):
        used |= {s["user"] for s in json.loads((ROOT / f).read_text())["sessions"]}
    used |= set(json.loads((ROOT / "datasets/longmemeval/pilot_ids.json").read_text())["pilot"])
    h = json.loads((ROOT / "datasets/longmemeval/heldout_ids.json").read_text())["heldout"]
    held = [q for q in h if q not in used and S[q]["question_type"] != "single-session-preference" and not L.is_abs(S[q])]
    return dev, held


def dates(S, u):
    q = S[u]
    idx = L.reduced_haystack(q)
    return max(q["haystack_dates"][i][:10] for i in idx), q["question_date"][:10]


def group(S, users, k=4):
    """Deterministic greedy: walk users by question date, grow a group with compatible users (date rule)."""
    I = {u: dates(S, u) for u in users}
    ok = lambda c: max(I[x][0] for x in c) <= min(I[x][1] for x in c)
    left = sorted(users, key=lambda u: (I[u][1], u))
    out = []
    while True:
        found = None
        for i, u in enumerate(left):
            c = [u]
            for v in left[i + 1:]:
                if ok(c + [v]):
                    c.append(v)
                if len(c) == k:
                    break
            if len(c) == k:
                found = c
                break
        if not found:
            return out
        out.append(sorted(found, key=lambda x: (I[x][1], x)))
        left = [x for x in left if x not in found]


def design(split):
    S = load_S()
    dev, held = pools(S)
    pool = dev if split == "dev" else held
    cfg = CFG[split]
    groups = group(S, pool)
    rng = random.Random(cfg["seed"])
    if len(groups) < cfg["n_personas"]:
        raise SystemExit(f"only {len(groups)} personas possible")
    groups = rng.sample(groups, cfg["n_personas"])
    personas = [{"id": f"{split[0]}{i:02d}", "members": g,
                 "types": [S[u]["question_type"] for u in g],
                 "question_dates": [S[u]["question_date"] for u in g]} for i, g in enumerate(groups)]
    order = list(range(len(personas)))
    rng.shuffle(order)
    units = [{"unit": f"U{j:02d}", "mode": "single", "personas": [personas[i]["id"]]} for j, i in enumerate(order[:cfg["n_single"]])]
    rest = order[cfg["n_single"]:]
    for j in range(0, len(rest), 2):
        units.append({"unit": f"U{len(units):02d}", "mode": "interleaved", "personas": [personas[rest[j]]["id"], personas[rest[j + 1]]["id"]]})
    for u in units:
        u["strategy_order"] = rng.sample(list(STRATEGIES), len(STRATEGIES))
    rng.shuffle(units)
    d = {"split": split, "seed": cfg["seed"], "pool_size": len(pool), "n_groups_possible": len(group(S, pool)),
         "script": SCRIPT, "personas": personas, "units": units,
         "index_dir": "results/p3a/heldout_build/index" if split == "dev" else "results/p3c/heldout_build/index"}
    DS.mkdir(parents=True, exist_ok=True)
    p = DS / f"design_{split}.json"
    p.write_text(json.dumps(d, indent=1))
    man_p = DS / "MANIFEST.json"
    man = json.loads(man_p.read_text()) if man_p.exists() else {}
    man[f"design_{split}"] = {"file": p.name, "sha256": sha(p), "n_personas": len(personas), "n_units": len(units)}
    man_p.write_text(json.dumps(man, indent=1))
    from collections import Counter
    print(p, sha(p), "groups possible", d["n_groups_possible"], Counter(t for x in personas for t in x["types"]))


def index(split):
    if split != "heldout":
        raise SystemExit("dev reuses the P3-A held-out index")
    d = json.loads((DS / "design_heldout.json").read_text())
    man = json.loads((DS / "MANIFEST.json").read_text())
    if sha(DS / "design_heldout.json") != man["design_heldout"]["sha256"]:
        raise SystemExit("design_heldout does not match the manifest")
    spec = importlib.util.spec_from_file_location("p3a_run", ROOT / "experiments/p3a_ordering/run.py")
    P3A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(P3A)
    from adaptive_memory.config import load_config
    from adaptive_memory.llm.client import LMStudioClient
    from adaptive_memory.runtime import monitor as mon
    from adaptive_memory.runtime.prompts import PromptBuilder
    from common import load_script  # noqa: E402 (experiments/p2f_cross_device on sys.path via P3A)
    p2b = load_script("p2b_longmemeval")
    rcfg, mcfg = load_config("runtime.yaml"), load_config("memory.yaml")
    client = LMStudioClient(rcfg["server"]["base_url"], rcfg["server"]["rest_base_url"], rcfg["server"]["timeout_s"])
    pf = P3A.preflight(client)
    out = OUT / "heldout_build"
    out.mkdir(parents=True, exist_ok=True)
    (out / "preflight_index.json").write_text(json.dumps(pf, indent=1))
    if not pf["ok"]:
        raise SystemExit(f"preflight failed: {pf}")
    S = load_S()
    tok = PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0)
    for p in d["personas"]:
        for q in p["members"]:
            if (r := mon.battery_policy(False)):
                raise SystemExit(f"PAUSED indexing: {r}")
            p2b.index_stage([q], S, client, rcfg, mcfg, out, tok)
    print("indexed", sum(len(p["members"]) for p in d["personas"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["design", "index"])
    ap.add_argument("--split", required=True, choices=["dev", "heldout"])
    a = ap.parse_args()
    design(a.split) if a.stage == "design" else index(a.split)


if __name__ == "__main__":
    main()
