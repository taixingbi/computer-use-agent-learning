# Multi-agent failure detection, diagnosis and recovery

> **ARCHIVED 2026-12-29 (D40): NO-GO / complete.** Decisions D38 and D39 stand. Code, data, reports, negative results and reproduction steps are kept unchanged; no further experiments are planned. The active study is `../computer-use-agent-learning/`.

When one agent in a workflow makes a mistake, can the system find it and repair only what depended on it? This track tests that on simulated cross-application office tasks with a local 8B model.

**Two studies, both NO-GO.** Next steps are in `docs/ROADMAP.md`.
1. Selective recovery (D38): `docs/REPORT.md`, harness `mafr/`.
2. Cross-agent verification (D39): `docs/REPORT_VERIFICATION.md`, harness `cav/`. Can a check that sees other agents' work catch mistakes before they spread? It helped one of two verifier models, and not enough.

- `docs/REPORT.md`: results, limits, decision
- `docs/PHASE0_ASSET_AUDIT.md`: what existed already, with source commits
- `docs/LITERATURE_AUDIT.md`: prior art and novelty
- `docs/PHASE1_MYPCBENCH_FEASIBILITY.md`: why the official benchmark was not run
- `docs/PROTOCOL_VERIFICATION.md`, `docs/LITERATURE_VERIFICATION.md`: frozen protocol with amendments, and prior art, for the second study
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

## Reproduce the second study (cross-agent verification)
```bash
.venv/bin/python -m pytest -q tests/unit/test_cav.py             # from the repository root; no model
cd research/multi-agent-recovery
R=../../results/cav; P=../../.venv/bin/python; mkdir -p $R/rerun

# Analysis from the committed runs; no model
for v in qwen gemma; do
  $P -m cav.analyze     $R/rerun/summary_$v.json     $R/heldout_exec_qwen.jsonl $R/heldout_verify_qwen_$v.jsonl
  $P -m cav.sensitivity $R/rerun/sensitivity_$v.json $R/heldout_exec_qwen.jsonl $R/heldout_verify_qwen_$v.jsonl
done
$P -m cav.control $R/rerun/control.json $R/heldout_exec_qwen.jsonl $R/heldout_verify_qwen_qwen.jsonl $R/heldout_verify_qwen_gemma.jsonl

# New runs: LM Studio on localhost:1234, context 8192, parallel 4
$P -m cav.run exec   --split heldout --seeds 100:106 --out $R/rerun/exec_qwen.jsonl
$P -m cav.run verify --modes L,G,GS,GSDC,CLG,CL --runs $R/rerun/exec_qwen.jsonl --out $R/rerun/verify_qwen_qwen.jsonl
MAFR_MODEL=google/gemma-4-e4b $P -m cav.run verify --swap --no-whole --modes G,GS,CLG,CL --runs $R/rerun/exec_qwen.jsonl --out $R/rerun/verify_qwen_gemma.jsonl
```
`--swap` unloads Qwen, loads Gemma and restores Qwen at the end. `cav.run online` (retries) works but was not part of the results. The response cache is not committed, so new runs may differ.

Files in `results/cav/`: `heldout_exec_qwen` and `heldout_verify_*` (used), `heldout_summary_*`, `heldout_sensitivity_*`, `heldout_control` (analysis), `dev_*` and `dev_v1/` (development), `invalidated_v1/` (discarded, protocol section 10), `audit_d38_wrong_choices.json`.
