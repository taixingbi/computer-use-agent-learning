"""Pre-freeze pipeline smoke on DEV data only (dev user k-00 and the dev corpus; no held-out user, corpus or SciFact test
query is touched). Exercises the held-out code paths (normalised scorer, seeded ids, arms A-E, history rules R/RI/RF,
ground-truth logging) and runs the frozen analysis over the smoke outputs renamed into a scratch results root
(K3 and K6det parts use the dev K3 rows and dev K6 results). Not evidence.

  python experiments/p3k/prefreeze_smoke.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
import k45 as K  # noqa: E402

DESIGN = json.loads((ROOT / "datasets/p3k/heldout_design.json").read_text())
RES = ROOT / "results/p3k"
SM = RES / "prefreeze_smoke"


def gen():
    K.NORMALISE, K.SEED_IDS = True, True
    K.WORK.mkdir(parents=True, exist_ok=True)
    # K4/K5 arms, first 6 session items of dev user 0
    run = K.DEV.Runner("prefreeze_smoke_k45")
    try:
        corpus, meta, ks = K.setup(run)
        mode = "dense"
        gate = K.calibrate_gate(run, meta, ks, mode)
        (run.out / "gate.json").write_text(json.dumps(gate, indent=1))
        user = K.KM.make_user(0, meta)
        for arm, a in DESIGN["k45"]["arms"].items():
            K.session(run, f"k45{arm}", user, ks, {"policy": a["policy"], "budget": a["budget"], "mem_frac": a["mem_frac"]},
                      user["session"][:6], mode, gate=gate, routing=a["routing"], doc_query=a["doc_query"])
    finally:
        run.finish()
    run = K.DEV.Runner("prefreeze_smoke_k6gen")
    G = DESIGN["k6gen"]
    try:
        corpus, meta, _ = K.setup(run)
        user = K.KM.make_user(0, meta)
        for arm, a in G["arms"].items():
            d = K.WORK / "smoke_k6" / arm
            shutil.rmtree(d, ignore_errors=True)
            shutil.copytree(corpus, d / "corpus")
            ks = K.make_ks(run, d / "corpus", d / "store")
            K.session(run, f"k6{arm}", user, ks, {"policy": "retrieve", "budget": 4096, "mem_frac": 0.5},
                      user["k6_session"], "dense", rebuild=True, corpus=d / "corpus", doc_query="expand",
                      history_rule=a["history_rule"], corpus_meta=meta)
            ks.close()
    finally:
        run.finish()


def analysis():
    if SM.exists():
        shutil.rmtree(SM)
    SM.mkdir(parents=True)
    for src, dst in (("prefreeze_smoke_k45", "heldout_k45"), ("prefreeze_smoke_k6gen", "heldout_k6gen")):
        (SM / dst).mkdir()
        for p in (RES / src).iterdir():
            if p.is_file():
                shutil.copy(p, SM / dst / p.name.replace(src, dst))
    (SM / "heldout_k3").mkdir()
    for lv in ("full", "10000"):
        shutil.copy(RES / f"k3_dev/rows_{lv}.jsonl", SM / f"heldout_k3/rows_{lv}.jsonl")
    shutil.copy(RES / "k3_dev/results.json", SM / "heldout_k3/results.json")
    (SM / "heldout_k6det").mkdir()
    shutil.copy(RES / "k6_dev/results.json", SM / "heldout_k6det/results.json")
    import importlib.util
    spec = importlib.util.spec_from_file_location("p3k_analyze_heldout", ROOT / "experiments/p3k/analyze_heldout.py")
    AH = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(AH)
    AH.RES = SM
    AH.A.RES = SM
    AH.main()
    out = json.loads((SM / "heldout_analysis.json").read_text())
    (RES / "prefreeze_smoke_analysis.json").write_text(json.dumps(out, indent=1, default=str))
    shutil.rmtree(SM)


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] == "gen":
        gen()
    if len(sys.argv) < 2 or sys.argv[1] == "analysis":
        analysis()
