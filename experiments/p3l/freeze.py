"""P3-L held-out freeze: sha256 of the protocol, every code file the held-out runs and analysis use, the held-out
designs and the LongMemEval allocation, recorded in datasets/p3l/MANIFEST.json under "frozen". Held-out runners
refuse to start unless every hash matches.

  python experiments/p3l/freeze.py freeze     (once, after the dev checks; then commit)
  python experiments/p3l/freeze.py check
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAN = ROOT / "datasets/p3l/MANIFEST.json"
FROZEN_FILES = {
    "protocol": "docs/P3L_PROTOCOL.md",
    "heldout_design": "datasets/p3l/heldout_design.json",
    "lme_heldout": "datasets/p3l/lme_heldout.json",
    "freeze": "experiments/p3l/freeze.py",
    "heldout": "experiments/p3l/heldout.py",
    "lme": "experiments/p3l/lme.py",
    "dev": "experiments/p3l/dev.py",
    "dev2": "experiments/p3l/dev2.py",
    "analyze_heldout": "experiments/p3l/analyze_heldout.py",
    "synth_lifecycle": "src/adaptive_memory/datasets/synth_lifecycle.py",
    "longmemeval": "src/adaptive_memory/datasets/longmemeval.py",
    "lifecycle": "src/adaptive_memory/memory/lifecycle.py",
    "deletion_cascade": "src/adaptive_memory/memory/deletion_cascade.py",
    "pipeline": "src/adaptive_memory/memory/pipeline.py",
    "p2_methods": "src/adaptive_memory/memory/p2_methods.py",
    "lifecycle_context": "src/adaptive_memory/policies/lifecycle_context.py",
    "retention": "src/adaptive_memory/policies/retention.py",
    "temporal": "src/adaptive_memory/policies/temporal.py",
    "lifecycle_scoring": "src/adaptive_memory/eval/lifecycle_scoring.py",
    "facts": "src/adaptive_memory/eval/facts.py",
    "memory_config": "configs/memory.yaml",
    "calibration_limits": "results/p3c/calibration.json",
}


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def check() -> None:
    man = json.loads(MAN.read_text()) if MAN.exists() else {}
    fz = man.get("frozen") or {}
    bad = [k for k, rel in FROZEN_FILES.items() if fz.get(k) != sha(ROOT / rel)]
    if bad:
        raise SystemExit(f"held-out refused: not frozen or changed: {bad}")


def freeze() -> None:
    man = json.loads(MAN.read_text()) if MAN.exists() else {}
    if man.get("frozen"):
        raise SystemExit("already frozen; a re-freeze must be a recorded protocol change")
    man["frozen"] = {"frozen_at": datetime.now().isoformat(timespec="seconds"),
                     **{k: sha(ROOT / rel) for k, rel in FROZEN_FILES.items()}}
    MAN.write_text(json.dumps(man, indent=1))
    print(json.dumps(man["frozen"], indent=1))


if __name__ == "__main__":
    {"freeze": freeze, "check": check}[sys.argv[1]]()
    print("ok")
