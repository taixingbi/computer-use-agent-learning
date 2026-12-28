# Paper A: revision report, draft v0.1 → v0.2

**Date:** 2026-12-26.
**Manuscript:** `paper/paper_a_draft.md`. Its v0.2 replaces v0.1, which is preserved in git at `aceb26c`.
**New bibliography:** `paper/paper_a_refs.bib`.
**Scope:** text only. No experiment was run, and no frozen result or phase report was edited.

## 1. How v0.1 was verified
Every quantitative claim in v0.1 was traced to the source artifacts, not to README summaries:
- **Generated tables:** `reports/paper_a/CLAIMS_TABLE.md` and `results/paper_a/claims.json`.
- **Phase records:** the final decisions `reports/P4D0–P4D6_final_decision.md` and their sub-reports, `reports/P4_CLAIM_EVIDENCE_MATRIX.md`, and decisions D16–D27.
- **Raw data,** where needed: for example `results/p4d6/analysis_final.json`.
- **Code,** for the memory units: `experiments/p4d6/env6.py`, `experiments/p4d2/sensors.py` and `src/adaptive_memory/runtime/resource_monitor.py`.

**Outcome:**
- **Verified:** about 40 claims.
- **Corrected:** 15 errors and overstatements (§3).
- **Added:** 10 omitted caveats (§4).

The build script regenerates every claim and figure byte-identically and re-verifies 42 frozen hashes (§7).

## 2. Title
- **As filed:** "Cache- and Resource-Aware Adaptive Memory Management for On-Device Personal LLMs".
- **Recommendation:** keep the v0.1/v0.2 title, *Where On-Device LLM Memory Risk Comes From: A Pre-Registered Study of Static Bounds and Adaptive Control on Apple Silicon*.
- **Why not the filed title:** "Adaptive Memory Management" in a title reads as a claim that an adaptive manager works. The evidence says the opposite: every adaptive component failed its gate or was not needed (Table 1). Reviewers penalise title-versus-result mismatches.
- **If the filed wording must stay,** use *Cache- and Resource-Aware Memory Management for On-Device Personal LLMs: What Adaptive Control Does and Does Not Buy*.

**Project-lead decision needed.**

## 3. Corrections (errors and overstatements fixed in v0.2)
| # | v0.1 | Problem | v0.2 |
|---|---|---|---|
| C1 | Abstract: the pool grew to 3–5.6 GB "within seconds" | Imprecise | "3.0–5.6 GiB within 15–38 s" |
| C2 | "stopped", "KV growth alone ended the run" (abstract, §1, §4, §5, §6) | Qwen stops were **projected trips** (Δ5 refusals), not observed guard trips. There were 0 guard trips and 0 swap in P4-D6 | Every stop is now labelled a guard trip (gemma) or a projected trip (Qwen). §2 defines both and states that no result is an OS out-of-memory event |
| C3 | C512 P95 1.01 and throughput 1.01, implicitly on W1 | They come from matched **W2r2** requests (n = 281), where the default also had 0/3 trips | Context stated |
| C4 | Qwen C512 cache "stayed at 519–822 MB" | Those are maxima | "held at about its limit, maximum 519–822 MiB (limit + one buffer)" |
| C5 | Δ5 "effective stop line about 5.97 GB, roughly 1.4 GB stricter than the 4,096 MiB guard" | 5,970 MiB − 4,096 MiB = 1,874 MiB, so about **1.8 GiB** stricter than the guard. 1.4 GiB is the gap to the 4,608 MiB *margin* | "5,970 MiB … about 1.8 GiB stricter than the guard and about 1.4 GiB stricter than the margin". The same wording appears in frozen `reports/P4D6_final_decision.md` §6 item 1; see the erratum in §5 |
| C6 | ±1.5 GB footprint swing attributed to P4-D1 | It is a P4-D2 finding | Attributed to P4-D2 |
| C7 | P4-D1 prediction "+0.8–0.9% … gate ≥ 3%" | Omits that it met the cost gate only at λ = 8 s/GB, where it failed the missed-reuse gate | Added |
| C8 | Budget "at its floor for 55–68% of the time" | The source says "of steps outside the co-tenant window" | Corrected |
| C9 | P95 1.35 [1.01, 1.68] vs the fixed budget | The FIXED arm had 2 seeds. The Statistics paragraph said "3 seeds" and "paired block bootstrap" for every phase (P4-D1 used a cluster bootstrap over devices) | "(2 seeds)" added; the Statistics paragraph is scoped |
| C10 | Live KV "0.77–0.99 GB at every run's headroom minimum" (gemma) | 0.77–0.99 is the UNB range. Away from the minima, live KV reached 1.26 GiB (WL) and 1.67 GiB (Phase B) | Corrected, with both numbers added |
| C11 | "a static KV budget … was sufficient" (gemma) | Static was CONDITIONAL GO. OFF512 tripped once in Phase E (a 12K prefill), and non-inferiority was not shown | "passed the static gate conditionally", with the trip disclosed |
| C12 | Recompute "unsafe", "less safe" | The evidence is lower headroom minima and one CAP6 guard trip inside a re-prefill | "slow, and lowers headroom minima" |
| C13 | Recompute drift caused "the only swap event of the programme" | Contradicted by the draft's own §9: the P4-D3 audit (+2.8 GiB) and P4-D3 Phase B seed 31 (+720 MiB) | "the only swap event in any controller-evaluation run" |
| C14 | "Every phase" used a warm-up and thermal stops; "every run" had the same guards; "each gate's code SHA-256 was re-verified"; contribution (vi) "complete, hash-verified" | Thermal controls started at P4-D4 (Amendment 1). Hash re-verification covers P4-D2 to P4-D6; P4-D0/D1 were frozen by commit and model hash | Scoped |
| C15 | "two instrument defects" (only one named); two safety events | The second defect is the P4-D4 tracker crash (Amendment 1). There is a third swap event (P4-D3 seed 31) | Both defects and all three events listed |

**One verification finding was checked and rejected.** The reviewer proposed changing v0.1's "no run came within 1.2 GB of the 4 GiB guard" to 1.0 GB, on the assumption that headroom is reported in decimal MB. The code (`resource_monitor.py`: `TOTAL_MB = hw.memsize / MiB`; every `_mb` field divides by 2^20) shows that all "MB" values are MiB. So 5,342 − 4,096 = 1,246 MiB ≈ 1.2 GiB, and v0.1 was right. v0.2 states the unit convention explicitly.

## 4. Omitted caveats now included
1. P4-D2 recovery reads NO-GO as coded, because unserved requests counted as failures. P4-D5 recovery reads INCONCLUSIVE as coded, because of an instrument defect. Both are in Table 1 and §7.
2. P4-D6's overall continuation reads INCONCLUSIVE as coded (Table 1).
3. Recompute changed outputs in the workload: agreement against UNB was 0.915 (CAP6) and 0.919 (LRU512), with every mismatch following a recompute (§7). The bit-identical claim is scoped to the microbenchmarks.
4. C1024 missed the 4,608 MiB margin in 2 of 3 seeds (§5).
5. Gemma's live KV exceeded 1 GiB away from the headroom minima (§6).
6. P4-D0's controller did beat recompute-based LRU (P95 0.682), but a purely reactive policy matched it (0.664), so prediction added nothing (§4).
7. The earlier cache-aware scheduling result did not replicate (pooled 0.925×) (§9).
8. The P4-D3 allocator characterisation was CONDITIONAL GO, because the co-tenant never reached 2 GiB held (§5).
9. Qwen's matched latency ratios were not estimable (n = 16–18) (§6).
10. The allocator audit read the upstream source at v0.32.5, not the shipped binary (§2).

## 5. Erratum to a frozen report (recorded here; the report is not edited)
- **Location:** `reports/P4D6_final_decision.md` §6 item 1 and `reports/P4D6_allocator_transfer.md`.
- **The statement:** they describe Δ5 as "stricter than the P4-D4 guard by about 1.4 GB".
- **The correction:** the stop line is 5,970 MiB of headroom plus predicted growth. That is 1,874 MiB (about 1.8 GiB) above the 4,096 MiB guard; 1.4 GiB is the gap to the 4,608 MiB margin.
- **Effect:** no verdict changes. A1 stays NO-GO as coded, and the post-hoc gemma check is unaffected.

## 6. Section-by-section changes (Phase 1 tasks)
| Task | Change |
|---|---|
| 1. Abstract and introduction | Abstract rewritten with C1, C2 and C11. It now states that every stop was raised by the harness, and that none is an OS out-of-memory event. The introduction adds the regime contrast |
| 2. Research questions and contributions | Explicit RQ1–RQ4. Contributions are mapped to evidence, and the replicated parts are labelled as replications |
| 3. Observations vs mechanisms | The introduction separates **observations** (measured) from **mechanisms and recommendations** (validated configurations, not new algorithms) |
| 4. Related work | The placeholder §10 is replaced by a condensed section built from the checked review: 54 cited keys, all in `paper_a_refs.bib`. mzCache and LLMS are cited as the closest work. KVSwap is **not** cited, because it has no checked entry (see §9) |
| 5. Methodology | §2 defines guard trips, projected trips and headroom, and states the unit convention. Statistics and hash verification are scoped per phase. §3 says that verdicts are reported as coded, with both readings where they diverge |
| 6. Figures, tables and statistics | Table 1 now gives the coded verdicts. Figures reviewed (§8). CIs are given with n; not-estimable cases are stated |
| 7. Limitations | Expanded: allocator audit scope, chunked prefill untested, lossy KV reduction out of scope, sample sizes, the scheduling non-replication. The disclosed-events list is corrected |
| 8. Practical implications | §9 now gives six concrete, scoped recommendations, including the SSD-write budget and "do not rely on OS pressure signals" |
| 9. Reproducibility | New Appendix A: environment, models, protocols and freezes, the regeneration command (byte-identical check), tests, seeds and data, release |

## 7. Validation of v0.2
- **Build:** `.venv/bin/python experiments/paper_a/build_paper_a.py` regenerated the claim table, `claims.json`, and four PNGs and CSVs byte-identically. Hashes: p4d4 7/7, p4d5 8/8 and p4d6 27/27 match.
- **Citations:** every bracketed key in the manuscript resolves in `paper/paper_a_refs.bib`; 54 keys, 0 missing.
- **Tests:** the full suite passes (533 tests).

## 8. Figure review
- **Fig. 1** (allocator cache, default vs C512): clear. Its footnote already separates observed guard stops (gemma) from projected stops (Qwen). Keep it.
- **Fig. 2** (KV per state): its y-axis says "MB", but the values are MiB, matching the manuscript convention. It also has both a legend and end-of-line labels; drop the legend. **Task:** relabel in `build_paper_a.py`. This is a figure-generation change only, and the data is unchanged.
- **Fig. 3** (restore vs recompute, log scale): clear. Consider annotating the speed-up range on each panel.
- **Fig. 4** (share of requests served): clear. Its footnote states the Δ5 caveat. Keep it.
- **Missing:** a compact table of verification positive controls (unverified: silently wrong; verified: recovered) per phase. It would make contribution (v) scannable. All the numbers are in §7.

## 9. Remaining revision tasks, before any submission
1. **Read in full** mzCache [Yu26mz], LLMS [Yin24] and KVSwap. KVSwap is only mentioned in a review comment: verify it and add an entry, or keep it uncited. These bear on contributions (iii) and (v).
2. **Final arXiv sweep** for late-2026 Apple Silicon and on-device KV preprints.
3. **Condense to the target venue's limit.** EuroMLSys 2026 allowed 6 pages plus references; the 2027 limit is not yet published. Suggested cuts:
   - move Table 1 detail and §8 into an appendix;
   - shorten §4 to one paragraph per design;
   - merge §9 recommendations into a box.
4. **Citation details:**
   - verify the [MLX3350] maintainer quotes on GitHub, or cite the issue only (v0.2 cites only the issue);
   - re-check the Jiang23 author list;
   - cite the measured 16 KiB/token rather than asserting Gemma 4's KV-sharing mechanism, which is documented only in a secondary source (v0.2 does this).
5. **Fig. 2 relabel and the controls table** (§8).
6. **Convert** to the venue's LaTeX template (EuroMLSys used SIGPLAN in 2026). Add author information and the ACM CCS.
7. **Final pass** on the copyright-holder line in `LICENSE` (an open item since D24).
