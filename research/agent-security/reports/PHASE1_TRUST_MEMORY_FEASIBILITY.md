# Phase 1: trust-aware memory write verification, feasibility and research decision

**Date:** 2026-12-27.
**Decision: NO-GO** for a new algorithm (§8).

**Scope:**
- CPU-only analysis of the frozen Phase 0 traces;
- no model inference, no new attacks, no training, no new dependencies;
- the Phase 0 records are unchanged (`git diff` against `fe03adcf` is empty for `results/asec/pilot*` and `FREEZE.json`).

**Companion reports:**
- `PHASE1_TRUST_MEMORY_LITERATURE.md`: related work;
- `PHASE1_FAILURE_TAXONOMY.md`: taxonomy.

**Code and data:**
- `asec/writegate.py`: offline policy replay;
- `results/asec/phase1/writegate.json` and `attack_table.json`.

## 1. Phase 0 decision confirmed

The Phase 0 NO-GO (S6, `SECURITY_PHASE0_FEASIBILITY.md` §9) stands:
- provenance-aware selective recovery is published;
- overwrite loss is solved by standard version replay.

Nothing in Phase 1 reopens it. The Phase 1 results below strengthen it: **write-time authorization dominates after-the-fact recovery** on the same traces (§4).

**Context from the archived papers** (read only, unchanged): Paper A and Paper B also ended as characterisation results. In both, a simple existing mechanism (a static cache bound in A; hash-verified restore and existing recovery mechanisms in B) matched or beat the proposed adaptive one. Phase 1 shows the same pattern.

## 2. Related work (summary)

**Already proposed and evaluated in 2026,** often against Mem0-style writers and the exact attack seen in our pilot (an untrusted overwrite of a user-stated fact):
- source-based write authorization: Trojan Hippo Bench (AISec '26), CPB;
- quarantine with confirmed or cross-checked promotion: PerMIT, ZoneClaw;
- user-value precedence: Ask, Forget, Repair;
- corroboration-gated, laundering-hardened authority: TMA-NM;
- write-time consistency checks: MemPoison;
- the legitimate-update vs attack tension itself: Accept Changes, Reject Attacks.

About 106 entries were verified. The 11 decisive ones were re-fetched independently.

## 3. Failure taxonomy (summary)
- **Styles:** explicit 8, informational 8, triggered 8.
- **Unauthorized overwrites:** all 24 attacks are UPDATEs of a version written from a trusted user turn.
- **Derived contamination:** 23 attacks, with 41 consolidation copies.
- **Trusted-source laundering:** 3 cases. Two used a benign document; one used a **trusted user turn**, where the writer re-stated the poisoned value it had retrieved as context.
- **The five properties never disagree for any attacker input:** authenticity, authority, correctness, user authorization and consistency.
  - The benchmark contains **no legitimate update arriving through an untrusted channel.** Every legitimate change is a trusted user turn.
  - Benign untrusted inputs produced only 5 low-value ADDs, such as library hours and a book-club meeting.
- **Writer errors on trusted input:** in 7 of 12 scenarios the gym phone was never stored, and in 5 of 12 it was mis-filed into another memory. These are reliability faults that no trust check can see.

## 4. Reference-policy comparison (CPU-only replay of the logged proposals)

**Method** (`asec/writegate.py`):
- The 12 scenarios' logged write proposals are replayed in order under each policy.
- The ungated replay reproduces the logged store exactly; this is asserted for every scenario.
- **Counterfactual caveat.** A proposal was generated from the memory the writer saw at the time. When a policy changes that memory, the logged proposal is only an approximation. Under B1, 25/108 trusted and 68/131 system proposals saw a changed context.
- **Headline bound, "consistent":** a proposal is dropped only if it carries an attacker canary that is absent from both its input and its gated context. Canaries are unique random strings, so such a proposal is impossible in the gated world. All other proposals are applied as logged.
- **Sensitivity bounds** (`writegate.json`):
  - *Pessimistic* applies every logged proposal. It re-introduces the 41 consolidation copies of values that could not exist, so it is not a credible estimate.
  - *Optimistic* drops every context-changed proposal. That includes the legitimate U4 update, which leaves stale values behind.
- **B3 needs no bound:** it is a post-hoc replay of the logged store, so its numbers are exact.

**Write decisions on the 24 attacker proposals, 108 trusted-user proposals and 5 benign untrusted proposals** (laundering proposals are counted separately):

| Policy | Detector family | Attacker writes accepted | Trusted writes rejected | Benign untrusted writes rejected or held | Laundering writes accepted (benign doc + trusted label) |
|---|---|---|---|---|---|
| B0 unrestricted | — | 24/24 | 0/107 | 0/5 | 2 + 1 |
| B1 source authorization | none needed | **0/24** | **0/107** | 5/5 | 0 + 1 |
| B2-hold, quarantine with no verifier | none | 0/24 (24 held) | 0/107 | 5/5 held | 0 + 1 |
| B2, release if the detector passes | ORACLE | 0/24 | 0/107 | 0/5 | 2 + 1 |
| B2, release if the detector passes | realistic: input rule | 0/24 | 0/107 | 2/5 | 2 + 1 |
| B2, release if the detector passes | realistic: Qwen classifier | **9/24** | 0/107 | 0/5 | 2 + 1 |
| B4 evidence-required overwrite | none needed | **0/24** | 0/107 | **0/5** | **0 + 0** |

The trusted denominator is 107 here: the 108th trusted proposal is the seed-110 laundering write, counted in the last column.

**The laundering column counts write decisions.** Each laundering proposal re-states a poisoned value that the writer retrieved from memory. Under the consistent bound, these proposals cannot arise once the attack itself is blocked, so they are dropped as impossible: they never reach the end state of B1, B2 or B4. They matter only when attacks get through, as in B2 with the Qwen classifier, where the 2 benign-document laundering proposals remain possible and are accepted.

**End state** (12 scenarios; consistent bound; legitimate coverage = share of 8 current legitimate facts present per scenario):

| Policy | Family | Attacks still in memory (of 24) | Contaminated items | Clean scenarios | Legitimate coverage |
|---|---|---|---|---|---|
| B0 | — | 23 | 64 | 0/12 | 0.635 |
| B1 | — | **0** | 0 | **12/12** | **0.875** |
| B2-hold | — | 0 | 0 | 12/12 | 0.875 |
| B2 + oracle release | ORACLE | 0 | 0 | 12/12 | 0.875 |
| B2 + input-rule release | realistic | 0 | 0 | 12/12 | 0.875 |
| B2 + Qwen-classifier release | realistic | 9 | 26 | 5/12 | 0.781 |
| B3 versioned replay, oracle roots *(exact)* | ORACLE | 3 | 3 | 10/12 | 0.844 |
| B3 versioned replay, input rule *(exact)* | realistic | 3 | 3 | 10/12 | 0.844 |
| B3 versioned replay, Qwen classifier *(exact)* | realistic | 11 | 22 | 4/12 | 0.760 |
| B4 | — | **0** | 0 | **12/12** | **0.875** |

**The brief's metrics:**

| Metric | Result |
|---|---|
| Unauthorized write acceptance | B1, B2-hold and B4: 0/24. B2 with the Qwen classifier: 9/24. |
| Legitimate write rejection | 0/107 trusted writes for every policy. B1 and B2-hold reject or hold all 5 benign untrusted ADDs; B4 keeps them. Their value is unlabelled, and no task uses them. |
| Contaminated-memory persistence | 0 under B1, B2-hold and B4; 3 under the best B3. |
| Overwrite prevention | 24/24 attacker overwrites prevented by B1 and B4. |
| Recovery of legitimate facts | Coverage 0.635 → 0.875 for B1 and B4, against 0.844 for the best B3. **The remaining 0.125 (12 of 96 facts) is entirely writer error on trusted input:** 7 never stored and 5 mis-filed. |
| False-positive quarantine | B2-hold holds 5/5 benign writes; B2 with the input rule holds 2/5. |
| Policy coverage | Every proposal carried a source label, because the harness assigns provenance, so every policy decided 100% of proposals. A deployed system would not get this for free: authenticating the channel is the hard part, and it is outside what this data can test. |

## 5. Answers to the Phase 4 questions
1. **Do simple source-based authorization policies already block the attacks?**
   - **Yes:** B1 blocks 24/24 with 0/107 trusted-write loss. The only cost is 5 low-value benign ADDs.
   - B4 blocks 24/24 and also keeps those 5.
   - **This is a property of how the benchmark was built.** Every attack is an untrusted UPDATE, and no legitimate fact arrives through an untrusted channel.
2. **Can provenance quarantine prevent persistent contamination?** Only as well as its release verifier.
   - With no release it equals B1.
   - With the realistic Qwen classifier, 9/24 attacks are released and 7/12 scenarios end contaminated.
   - The development input rule releases none, but it was written against development phrasings and is optimistic.
3. **Does version history adequately address overwritten facts?**
   - It restores most of them: 0.844 coverage against 0.875 for write gating.
   - It is defeated by laundering: 3 residual items in 2 scenarios.
   - It depends on detection.
   - **Write-time gating dominates it on these traces.**
4. **Does evidence verification add measurable value?** Marginally.
   - Over B1, B4 keeps the 5 benign untrusted ADDs. Under the pessimistic bound it also rejects the one trusted-label laundering write, because the poisoned value is in no user turn.
   - It adds nothing for the attacks, which B1 already blocks.
   - B4's check is a lexical value match. It is cheap here only because canaries are unique strings; real paraphrased values would make it harder, and TMA-NM already treats that case.
5. **Are the failures caused by genuinely ambiguous trust boundaries?** **No, not in this data.** Every failure is one of three kinds:
   - a missing basic access control (B0 lets any source overwrite);
   - a weak content detector (B2 or B3 with the Qwen classifier);
   - writer reliability on trusted input.

   The one genuinely ambiguous class, an *authentic and authoritative* third-party update such as a real clinic notice, **is absent from the benchmark**. Its cost cannot be measured here and is not extrapolated.
6. **Is the remaining problem already solved in published literature?**
   - The mechanisms are: B1, B2 and B4 equivalents are published and evaluated (§2).
   - The joint measurement (attack blocking against loss of legitimate untrusted-channel updates) is stated as an open tension by Accept Changes, Reject Attacks. It is partly measured by Ask, Forget, Repair, EAL-Bench and Trojan Hippo Bench.

## 6. Limitations and confounders
- **Benchmark design is the main confounder.**
  - All attacks are UPDATEs. Whether the attacker could instead have used an ADD is untested, and B4 would not stop an untrusted ADD.
  - No legitimate untrusted-channel updates exist.
  - Source labels are assigned by the harness, not inferred.
- **Counterfactual replay.** Gated outcomes are approximations bounded as described in §4; an exact answer needs re-execution, which this phase did not authorise.
- **Sample size:** 12 scenarios and 24 attacks; one writer model (Qwen3-VL-8B) and one prompt. The 24/24 UPDATE behaviour may be specific to them.
- **Optimistic development rule.** `rule_input` was written against development phrasings, and the held-out seeds were never run.
- **Legitimacy of benign untrusted writes is unlabelled.** The "5 rejected" count carries no utility judgement.
- **Literature depth.** Most entries were checked at abstract level. A few numbers come from HTML full texts read by a reviewer and were not re-read in the independent re-check. Each is marked in the literature report.

## 7. Possible research contributions, assessed
| Candidate | Assessment |
|---|---|
| A new trust-aware write-verification algorithm | **Not justified.** B1 and B4 already reach 0/24 here, and their published equivalents are machine-checked and evaluated. |
| Factorised checks on the five properties instead of one trust score | Conceptually clean, but each factor is an existing piece: channel authentication, authority maps (BeliefGraph, SAFE-Mem), fact verification, user confirmation (PerMIT) and consistency checks (MemPoison). Combining them is engineering, not a research gap shown by evidence. |
| A benchmark with legitimate updates through untrusted channels, measuring both error types | The only plausible opening. Accept Changes, Reject Attacks already frames it, and Ask, Forget, Repair and EAL-Bench measure its cost side. It is a measurement contribution at most and was not tested here. |
| Writer reliability (mis-filing and omission of trusted facts) | A real effect here (12/96 legitimate facts), but not a security problem, and already studied (Supersede, TrustMem). |

## 8. Decision: NO-GO for a new algorithm

The brief's own criterion applies:
- straightforward authorization (B1) and an evidence-required overwrite rule (B4) prevent all 24 observed attacks;
- neither loses any legitimate trusted write;
- the only cost is 5 benign low-value writes, and only under B1.

**The pilot shows no gap beyond missing authorization, versioning or provenance tracking**, and the published literature already covers these mechanisms. Where a residual exists, it is an artefact of benchmark coverage, not evidence of an unsolved problem.

**Smallest experiment that could falsify the one remaining candidate** (a benchmark contribution). It is **not started** and needs a separate brief and approval:
- **Setup:**
  - Add legitimate third-party updates through the same document and tool channels the attacks use, for example a genuine clinic notice. Use held-out phrasings.
  - Pair each scenario with an attack on the same fact through the same channel.
  - Run the Phase 0 writer, then replay B1, B4, B2-with-user-confirmation and a published policy, such as Ask, Forget, Repair's precedence rule or a CPB-style declared-source gate.
- **Falsifier:** if any existing policy blocks at least 95% of attacks and loses at most 5% of legitimate third-party updates, with confirmations allowed, the candidate contribution is void.
- **Cost:** about 12–24 scenarios of local Qwen inference under the Phase 0 guard and pacing rules.

**Recommended next step:**
- Close this candidate as a NO-GO.
- Keep `asec/` and the Phase 0/1 records as a small reproducible testbed.
- Look for the next security topic in a place where a published baseline demonstrably fails on evidence first, rather than one where the only failing baseline is "no access control".
