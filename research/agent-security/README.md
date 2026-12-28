# LLM Agent Security: persistent memory poisoning and selective recovery

**Working title:** *Provenance-Aware Selective Recovery from Persistent Memory Poisoning in LLM Agents*.

> **Agent Security Exploration — ARCHIVED / NO-GO** (2026-12-27, S10). Phases 0–3 found no defensible new algorithm or research problem. No further experiment is authorised. Future work in this area needs a separately approved proposal. Start from `reports/SECURITY_RESEARCH_CLOSURE.md`, which consolidates every phase and the Phase 2 correction, and `reports/AGENTDOJO_CHECKER_REPRODUCTIONS.md`.

**Status:**
- **Phase 0** complete, 2026-12-27. **Decision: NO-GO** for the proposed method; the track closes as a characterisation result (S6, `reports/SECURITY_PHASE0_FEASIBILITY.md`).
- **Phase 1** (trust-aware memory write verification; CPU-only, on the frozen traces) complete. **NO-GO** for a new algorithm (S7, `reports/PHASE1_TRUST_MEMORY_FEASIBILITY.md`).
- **Phase 2** (tool-mediated injection propagation; CPU-only, on published AgentDojo traces) complete. **NO-GO** (S8, `reports/PHASE2_TOOL_SECURITY_FEASIBILITY.md`).
- **Phase 3** (research-gap discovery across evaluation, adaptive attacks and semantic tool-result integrity; CPU-only) complete. **NO-GO** (S9, `reports/PHASE3_RESEARCH_GAP_FEASIBILITY.md`). It also records an erratum to Phase 2's attribution.
- **Closure** (S10): consolidated report, AgentDojo checker reproductions, preservation record (`results/asec/archive/`).

**Relationship to the papers:** a new, separate track. It is not Paper A or Paper B (both archived), shares no claims with them and modifies none of their evidence. It reuses only the PB-C1 headroom sampler (`experiments/pbc1/metrics.py`, unchanged).

| Document | Content |
|---|---|
| `reports/SECURITY_LITERATURE_AND_NOVELTY_AUDIT.md` | Phase 1: literature and novelty audit |
| `lit/` | Raw per-area literature notes (A, B, C), plus D on versioning and standard techniques, and P1_A, P1_B and P1_C for Phase 1 |
| `reports/PHASE1_*.md` | Phase 1: literature audit, failure taxonomy, and feasibility with the decision |
| `reports/PHASE2_*.md`, `docs/PHASE2_*.md`, `lit/P2_*.md` | Phase 2: tool-security literature, benchmark audit, threat model, baseline protocol, feasibility |
| `tsec/` | Phase 2: offline policy replay over published AgentDojo traces (reads JSON only; runs no model or benchmark code) |
| `reports/PHASE3_*.md`, `lit/P3_*.md` | Phase 3: benchmark gap audit, ranked research problems, feasibility decision; literature notes |
| `reports/SECURITY_RESEARCH_CLOSURE.md`, `reports/AGENTDOJO_CHECKER_REPRODUCTIONS.md` | Closure: consolidated summary of Phases 0–3; checker-issue reproductions |
| `tsec/checker_repro.py`, `results/asec/archive/` | Closure: self-contained checker reproductions; pinned sources, tree ids and checksums |
| `tsec/agentdojo_static.py`, `tsec/gaps.py` | Phase 3: static audit of AgentDojo task source (parsed with ast, never imported) and gap evidence over published traces |
| `docs/SECURITY_THREAT_MODEL.md` | Phase 2: threat model, RQ1–RQ3 |
| `docs/SECURITY_BASELINE_PROTOCOL.md` | Phase 3: frozen benchmark and baseline protocol |
| `asec/` | Phase 4: harness (generator, versioned memory with provenance, agent, detectors, B0–B3, scoring, guarded runner) |
| `reports/SECURITY_PHASE0_FEASIBILITY.md` | Phase 5–6: pilot results and the research decision |
| `DECISIONS.md`, `ROADMAP.md` | Decision log and roadmap |

**Data:** `results/asec/`:
- `FREEZE.json`: hashes;
- `dev_smoke/`: development only;
- `pilot/`: dev seeds 100–101 and the interrupted seed-102 attempt (original protocol);
- `pilot_cont/`: dev seeds 102–111 (Amendment 1);
- `pilot_combined/`: combined analysis view and the exploratory overwrite analysis (`asec/versions.py`);
- `phase1/`: offline write-policy replay (`asec/writegate.py`) and the per-attack table;
- `phase2/`: AgentDojo trace policy replay (counts only) and `SOURCE.md`, which pins the public data.

None of it is confirmatory; the held-out seeds 900+ were never run.

**Tests** (CPU-only, mock backend):
```
.venv/bin/python -m pytest -q tests/unit/test_asec_harness.py
```

**Runs** (local Qwen through LM Studio as configured):
```
PYTHONPATH=research/agent-security .venv/bin/python -m asec.run --plan pilot --out results/asec/pilot
```

**Safety:**
- synthetic data only, with `.example` identifiers;
- mock tools, so no external side effects;
- loopback only;
- the guarded runner stops on headroom below 4 GiB, swap growth, thermal level 2, battery power or the time budget.
