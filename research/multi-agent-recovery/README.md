# Multi-agent failure detection, diagnosis and recovery

When one agent in a workflow makes a mistake, can the system find it and repair only what depended on it? This track tests that on simulated cross-application office tasks with a local 8B model.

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
```
