# Stateful LLM Agent Recovery Under Model and Service Failures (working title)

**Status: NO-GO / Characterisation Complete (2026-12-26; D30, `LFR_CLOSURE.md`).** No further experiment is authorized.

A **new, separate research track** (decision D28). It is not Paper B and not a continuation of the Memory Recovery study. It does not merge with their experiments or claims.

| Document | Content |
|---|---|
| `ARCHITECTURE.md` | Pipeline, components, recovery-action ladder, harness reuse, non-assumptions |
| `FAILURE_TAXONOMY.md` | F1–F10: symptoms, retry safety, checkpoint needs, recovery semantics |
| `LITERATURE_REVIEW.md`, `PRIOR_ART_MATRIX.md`, `RESEARCH_GAPS.md` | R0 literature and honest novelty assessment |
| `ROADMAP.md` | R0 / R1 / R2 plan (baseline-first) |
| `R1_PROTOCOL.md`, `R1_FREEZE.json` | R1 protocol and freeze (approved; Amendment 1 hashes in `R1_FREEZE.json`) |
| `lit/` | Raw notes of the two literature reviews (per-item tables) |
| `R1_TIERM_RESULTS.md` | **R1 tier M results** (mock, CPU-only; D29) |
| `LFR_CLOSURE.md` | **Track closure: NO-GO / Characterisation Complete** (what was sufficient, tested, untested; why GO was not met) |
| `R1L_PROTOCOL.md`, `R1L_FREEZE.json`, `R1L_RESULTS.md` | **R1 tier L** limited real-model validation: frozen protocol and results (D30; NO-GO) |
| `lfr/` | CPU-only infrastructure: mock LLM endpoint, fault injection, retry client, ledger integration, checker |

**Authorization status:**
- R0 design and CPU-only infrastructure: authorized and done.
- R1 tier M (mock, CPU-only): approved and done (D29). Similar CPU-only mock blocks are pre-approved.
- Tier L limited validation: approved and done (D30). Result NO-GO; the track is closed as a characterisation result.
- R2, further model-based runs, any new recovery algorithm, adaptive controllers and training: **not authorized**; each needs project-lead approval.

**Tests:**
```
.venv/bin/python -m pytest -q tests/unit/test_lfr_*.py
```
They run CPU-only, on loopback, deterministically, and need no model: 46 tests in about 8 s. They are harness validations (positive and negative controls), **not** a baseline comparison.
