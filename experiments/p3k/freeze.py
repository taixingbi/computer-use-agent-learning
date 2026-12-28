"""P3-K held-out freeze: sha256 of the protocol, the held-out design, every code file the held-out runs and analysis
use, the dataset manifest, and a digest of the regenerated held-out synthetic workload; recorded in
datasets/p3k/MANIFEST.json under "frozen". Held-out runners refuse to start unless every hash matches.

  python experiments/p3k/freeze.py freeze     (once; then commit)
  python experiments/p3k/freeze.py check
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAN = ROOT / "datasets/p3k/MANIFEST.json"
FROZEN_FILES = {
    "protocol": "docs/P3K_PROTOCOL.md",
    "heldout_design": "datasets/p3k/heldout_design.json",
    "scifact_manifest": "datasets/p3k/scifact_manifest.json",
    "freeze": "experiments/p3k/freeze.py",
    "heldout": "experiments/p3k/heldout.py",
    "analyze_heldout": "experiments/p3k/analyze_heldout.py",
    "analyze_k45": "experiments/p3k/analyze_k45.py",
    "k45": "experiments/p3k/k45.py",
    "k3": "experiments/p3k/k3.py",
    "k6": "experiments/p3k/k6.py",
    "smoke": "experiments/p3k/smoke.py",
    "run_heldout_chain": "experiments/p3k/run_heldout_chain.sh",
    "p3l_dev_runner": "experiments/p3l/dev.py",
    "p3c_run": "experiments/p3c/run.py",
    "runtime_monitor": "src/adaptive_memory/runtime/monitor.py",
    "runtime_resource_monitor": "src/adaptive_memory/runtime/resource_monitor.py",
    "scifact": "src/adaptive_memory/datasets/scifact.py",
    "synth_kmem": "src/adaptive_memory/datasets/synth_kmem.py",
    "synth_docs": "src/adaptive_memory/datasets/synth_docs.py",
    "knowledge_context": "src/adaptive_memory/policies/knowledge_context.py",
    "history_invalidation": "src/adaptive_memory/policies/history_invalidation.py",
    "knowledge_store": "src/adaptive_memory/knowledge/store.py",
    "knowledge_vectors": "src/adaptive_memory/knowledge/vectors.py",
    "knowledge_chunk": "src/adaptive_memory/knowledge/chunk.py",
    "knowledge_extract": "src/adaptive_memory/knowledge/extract.py",
    "knowledge_lexical": "src/adaptive_memory/knowledge/lexical.py",
    "knowledge_pdfgen": "src/adaptive_memory/knowledge/pdfgen.py",
    "lifecycle": "src/adaptive_memory/memory/lifecycle.py",
    "memory_store": "src/adaptive_memory/memory/store.py",
    "lifecycle_scoring": "src/adaptive_memory/eval/lifecycle_scoring.py",
    "memory_config": "configs/memory.yaml",
    "calibration_limits": "results/p3c/calibration.json",
}


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _digest() -> str:
    spec = importlib.util.spec_from_file_location("p3k_heldout", ROOT / "experiments/p3k/heldout.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.workload_digest()


def current() -> dict:
    return {k: sha(ROOT / rel) for k, rel in FROZEN_FILES.items() if (ROOT / rel).exists()}


def check() -> None:
    man = json.loads(MAN.read_text()) if MAN.exists() else {}
    fz = man.get("frozen") or {}
    cur = current()
    bad = [k for k in FROZEN_FILES if fz.get(k) != cur.get(k)]
    if not bad and fz.get("workload_digest") != _digest():
        bad = ["workload_digest"]
    if bad:
        raise SystemExit(f"held-out refused: not frozen or changed: {bad}")


def freeze() -> None:
    man = json.loads(MAN.read_text()) if MAN.exists() else {}
    if man.get("frozen"):
        raise SystemExit("already frozen; a re-freeze must be a recorded protocol change")
    missing = [rel for rel in FROZEN_FILES.values() if not (ROOT / rel).exists()]
    if missing:
        raise SystemExit(f"cannot freeze, missing: {missing}")
    man["frozen"] = {"frozen_at": datetime.now().isoformat(timespec="seconds"), **current(), "workload_digest": _digest()}
    MAN.write_text(json.dumps(man, indent=1))
    print(json.dumps(man["frozen"], indent=1))


if __name__ == "__main__":
    {"freeze": freeze, "check": check}[sys.argv[1]]()
    print("ok")
