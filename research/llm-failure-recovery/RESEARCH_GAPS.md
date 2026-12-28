# Research gaps and honest novelty assessment

## 1. Gaps confirmed by both literature halves
| Gap | Evidence | Status |
|---|---|---|
| **G1 (narrowed). Model-request faults have been injected (AgentChaos, AES), but never together with external side-effect correctness (duplicates, lost work) or a comparison of recovery baselines** | AgentChaos: pass@1 and failure modes only. AES: fault tolerance only (abstract). Side-effect studies A11 and P1 inject tool or process faults only (full text checked) | Narrowed 2026-12-25 after the full-text check. Second pass: AgentChaos and AES full texts confirm no side-effect or recovery-baseline evaluation; AgentChaosBench is diagnosis only; WAREX injects website failures; MAS-FIRE injects semantic faults; SSCBench injects tool-layer faults |
| **G2. Commit-point semantics for LLM calls are practice, not theory** | B3, B26, B33, B34; R0 C5 | Confirmed |
| **G3. Model calls can carry side effects** (hosted tools, server-side conversation state); retry duplication is unmeasured | B3, B16, A-T6, A11 Prop. 1 | Confirmed (vendor docs) |
| **G4. Task-level divergence after continuation or fallback is unmeasured** | A-T5, B34, A-X4/X5, B41, A-X12 | Confirmed |
| **G5. Retry layering amplification in agent stacks is unmeasured** | B2, B18, B24, B32 | Confirmed; the expected result is known in general |
| **G6. No in-flight LLM attempt record in durable engines** | B19, B1, B11; partly mitigated by provider background modes (A-T1) | Confirmed; a mechanism, so not authorized |
| **G7. Failure-model data is thin** | A-S13 / B36, B37 only, at incident level | Confirmed. This limits how realistic any fault schedule can claim to be |

## 2. Why prior work does not already solve each proposed contribution
- **C1 (model-request faults with a ledger oracle and baseline comparison).** Model-request fault injection already exists: AgentChaos (ASE 2026) and AES (eScience 2026). What they do not do is judge external side effects or compare recovery mechanisms. A11 and P1 judge side effects, but only under tool or process faults. **C1 is therefore the combination only.** That is weak novelty on its own: a reviewer can see it as AgentChaos plus A11's oracle. Its value depends on C3 (effectful model calls) and C4 (divergence) producing non-obvious findings.
- **C2 (baseline characterisation).** Durable engines document their semantics but publish no measurements. **However,** much of the correctness table is predictable by construction:
  - L1 duplicates under ambiguous tool completion;
  - L2 does not (under A1–A5);
  - L0 fails everything.
  
  Only the cost figures and the interaction effects are open. **Novelty: weak.**
- **C3 (effectful model calls).** Vendors warn about it (B3, A-T6) but nobody has measured it. **However,** a realistic test needs provider-side tools or stateful APIs. Without paid APIs, only a *simulated* profile on the mock endpoint is possible, and reviewers may discount simulated provider semantics. **Novelty: moderate, external validity: weak.**
- **C4 (continuation and fallback divergence).** No task-level measurement exists. A local tier with two installed models could measure it without paid APIs. **However,** it is model-based, so it needs approval, and the result may be model-specific. **Novelty: moderate.**
- **C5 and C6.** These are known in general (B24: 243×). The novelty is setting only. **Novelty: weak.**

## 3. Overall assessment
**There is no novel recovery algorithm here, and none is proposed.** Every mechanism in the baseline set is prior art (`PRIOR_ART_MATRIX.md` §1).

The defensible core would be an **empirical measurement paper** with four parts:
1. a model-request-layer fault-injection harness with an independent oracle (C1);
2. the cost side of the baseline characterisation (C2);
3. simulated effectful model calls (C3);
4. continuation and fallback divergence on local models (C4, if tier L is approved).

**Risks:**
- **Novelty risk: high.** This is a fast-moving 2026 preprint space; A11, P1, A12 and AgentFaultBench appeared within weeks of each other. The full-text check already found two model-request fault-injection papers (AgentChaos, AES) that both abstract-level reviews had missed, so more may exist.
- **External validity: limited.** The tier-M results come from a mock. Tier-L results come from one local runtime, and paid provider APIs are excluded by project rules.

**Recommendation:**
- The full-text read of A11, A12, P1, P2, P3 and ReliabilityBench is **done**, and it narrowed C1.
- The second pass (AgentChaos and AES full text; AgentChaosBench, MAS-FIRE and WAREX identified) found no paper that measures side effects under model-request faults. SSCBench (arXiv 2610.11514) was checked too: it injects tool-layer faults only. Because this is a fast-moving preprint space, repeat a short search right before any R1 run. Decide on tier L after tier M shows whether the cost and interaction effects are non-trivial. If tier M shows only by-construction outcomes, stop and record the result as a negative or replication finding.
