# Multi-agent failure detection, diagnosis and recovery

When one agent in a workflow makes a mistake, can the system find it and repair only what depended on it? This track tests that on simulated cross-application office tasks with a local 8B model.

**Result: NO-GO** for selective recovery as a contribution. See `docs/REPORT.md`; next steps are in `docs/ROADMAP.md`.

- `docs/REPORT.md`: results, limits, decision
- `docs/PHASE0_ASSET_AUDIT.md`: what existed already, with source commits
- `docs/LITERATURE_AUDIT.md`: prior art and novelty
- `docs/PHASE1_MYPCBENCH_FEASIBILITY.md`: why the official benchmark was not run
- `docs/PROTOCOL.md`: questions, arms, metrics and decision rule
- `mafr/`: harness. `world` (applications), `tasks`, `engine` (agents, faults, recovery, scoring), `detect`, `run`, `structural` (CPU-only study), `mock` (perfect scripted agent)

## Reproduce
```bash
.venv/bin/python -m pytest -q tests/unit/test_mafr.py            # from the repository root; no model
cd research/multi-agent-recovery
../../.venv/bin/python -m mafr.structural ../../results/mafr/structural.json     # CPU only, about 15 s

# Analysis from the committed runs; no model
../../.venv/bin/python -m mafr.analyze ../../results/mafr/natural_summary.json ../../results/mafr/heldout_clean.jsonl
../../.venv/bin/python -m mafr.analyze ../../results/mafr/injected_summary.json ../../results/mafr/heldout_inject.jsonl

# New runs: LM Studio on localhost:1234 with qwen/qwen3-vl-8b, context 8192, parallel 4.
# Write to a new folder: finished ids in an existing file are skipped.
mkdir -p ../../results/mafr/rerun
../../.venv/bin/python -m mafr.run clean  --split heldout --seeds 900:908 --single --out ../../results/mafr/rerun/heldout_clean.jsonl
../../.venv/bin/python -m mafr.run inject --split heldout --seeds 900:908 --single --out ../../results/mafr/rerun/heldout_inject.jsonl
../../.venv/bin/python -m mafr.extra ../../results/mafr/rerun/natural_fullfb.json ../../results/mafr/rerun/heldout_clean.jsonl heldout
```
Expect several hours at about 30 model calls per minute on this machine. The response cache is not committed, and re-executions sample at temperature 0.7, so new runs will not match exactly.

Files in `results/mafr/`: `heldout_*` (used), `*_fullfb.json` (post-hoc control), `structural.json` (no model), `dev_inject.jsonl` and `pilot_no_thought/` (development), `invalid_first_heldout/` (discarded, see PROTOCOL section 9).
