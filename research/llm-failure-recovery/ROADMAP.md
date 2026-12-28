# Roadmap — baseline first

**Track status: NO-GO / Characterisation Complete (2026-12-26).** R0 and R1 (tiers M and L) are done; R2 is not entered. See `LFR_CLOSURE.md`.

The track has three stages. Each needs project-lead approval before it starts, except R0, which is authorized for design and CPU-only infrastructure.

## R0 — design and infrastructure (done)
| Deliverable | Status |
|---|---|
| Architecture, failure taxonomy F1–F10 | Done (`ARCHITECTURE.md`, `FAILURE_TAXONOMY.md`) |
| Literature review, prior-art matrix, gaps and novelty | Done at abstract / docs level (`LITERATURE_REVIEW.md`, `PRIOR_ART_MATRIX.md`, `RESEARCH_GAPS.md`) |
| CPU-only harness (`lfr/`) | Done in R0. It provides a mock endpoint with fault injection, a retry client, the baseline runtime L0–L6, ledger integration (read-only reuse of the R1 tool server and oracle), deterministic traces, and unit and smoke tests |
| R1 protocol (frozen draft) | Done (`R1_PROTOCOL.md`), **awaiting approval** |
| Full-text check of A11, A12, P1, P2, P3 and ReliabilityBench | **Done.** None injects model-request faults. But it found AgentChaos (ASE 2026) and AES (eScience 2026), which do, so G1 is narrowed (`LITERATURE_REVIEW.md` §8) |
| Full text of AgentChaos and AES; identify AgentChaosBench, MAS-FIRE and WAREX | **Done.** None measures side effects or compares recovery strategies; the narrowed C1 stands (`LITERATURE_REVIEW.md` §8) |
| SSCBench (arXiv 2610.11514) | **Done.** Tool-layer faults only |
| Optional before R1: full text of MAS-FIRE (abstract says semantic faults) | Not done; low risk |

## R1 — baseline characterisation
**Tier M: done 2026-12-25 (D29).** `R1_TIERM_RESULTS.md`: 18,240 episodes. Primary block: no residual; exit criteria (a)–(c) not met. Simulated hosted-tool residual (C3) only, predicted by construction. **Tier L (limited validation): done 2026-12-26 (D30).** `R1L_RESULTS.md`: 456 real-model episodes; mock reproduced 312/312; no decision divergence; fallback correct 36/36; Q2 NOT TESTABLE. **NO-GO: track closed.**

- **Tier M** (CPU-only mock): L0–L6 × F1–F10 on LFR-cal, then LFR-test, as in `R1_PROTOCOL.md`. Expected cost is small (CPU-only, kilobytes per episode).
- **Tier L** (local model behind the fault proxy): a separate server process; LM Studio's everyday configuration is untouched. It needs a choice of server and model, plus budgets.
- **Exit criteria:** R1 reports every cell. It proceeds to R2 only if R1 finds a **residual** that is non-trivial and not predicted by construction. Examples:
  - a cost gap of at least 20% between the cheapest correct baseline and another correct baseline on some failure class;
  - a correctness failure of every baseline on some class or interaction;
  - a material divergence rate for L5 or L6.

  Otherwise the track stops with a characterisation or negative result. These thresholds are proposals and are frozen at R1 approval.

## R2 — targeted study of the residual (not entered: frozen GO criteria not met)
- **What it is:** a study of whatever residual R1 finds. Examples are effectful model-call retries (C3) and continuation/fallback divergence (C4).
- **Allowed:** comparing existing mechanisms under the held-out seeds LFR-hold (13000–13999).
- **Not allowed:** no new recovery algorithm, no adaptive controller and no training without a separate approval and pre-registration.

## Constraints that hold throughout
- Separate from Paper A and Paper B. No memory-pressure experiments.
- No paid APIs or cloud. Synthetic tasks only.
- No change to frozen Paper B code or results (hashes are checked by the `lfr` tests).
- Local commits only. Never publish the git history; a release uses `scripts/release/make_release.py`.
