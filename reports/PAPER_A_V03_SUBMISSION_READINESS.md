# Paper A v0.3: Submission Readiness Report

> **STATUS (2026-12-26): ARCHIVED / NOT SUBMITTED.** The project lead closed Paper A v0.3 without submission (D32). The manuscript, figures, bibliography and reproducibility package are preserved unchanged as the final record. No EuroMLSys submission is being prepared, and no typesetting tools were installed.

**Date:** 2026-12-26. **For:** the project lead. **Target venue:** EuroMLSys 2027 (paper deadline 10 Feb 2027, 23:59 AoE).

## Recommendation: READY FOR PROJECT-LEAD REVIEW

**Not submission-ready.** Before submission:
- the project lead must decide authors, the AI-use disclosure, the artifact link and the arXiv timing;
- the page limit and template, which the 2027 workshop page does not state, must be confirmed;
- the paper must be typeset, since no PDF could be built here.

**Scientific status.** The v0.3 manuscript is defensible within its stated scope after an adversarial review round. Its contribution is modest. My judgement is that it is plausible for a workshop and not competitive for a main-track venue. The deep prior-art review found **no prior work that makes our experimental claims**, so I do not recommend NOT COMPETITIVE. Two weaknesses remain that only new experiments could remove (§6).

---

## 1. Selected title

**"Understanding Memory-Management Trade-offs for On-Device LLM Inference: A Case Study on Apple Silicon"**

| Candidate | Verdict |
|---|---|
| "Cache- and Resource-Aware Adaptive Memory Management for On-Device Personal LLMs" (filed working title) | Rejected: promises a successful adaptive system, and every adaptive design failed or never triggered |
| "Where On-Device LLM Memory Risk Comes From: A Pre-Registered Study …" (v0.2) | Rejected: "where risk comes from" overstates generality from two unmatched models, and "Pre-Registered" invites scrutiny that internal commits cannot fully bear (reviewer W5) |
| "Understanding Memory Management Trade-offs for On-Device LLM Inference" (the brief's candidate) | Close, but unqualified it implies generality across devices and runtimes |
| "Static Bounds Beat Adaptive Control …" | Rejected: overclaims, since the comparison is not tuning-matched (W3) and no in-process controller was built |
| **Selected:** the brief's candidate plus "A Case Study on Apple Silicon" | Finding-neutral, and scopes the single device honestly |

## 2. Word and page counts

| Part | Words |
|---|---|
| Abstract | 264 |
| Main text, §1–§7, excluding tables | **4,327** |
| Tables (models, policies, thresholds, Table 1) | 249 |
| Total from abstract to conclusion | 4,840 |
| Figures | 4 (two double-width) |
| References | 51 |

**Pages: UNKNOWN, because no PDF could be compiled** (no LaTeX, pandoc, tectonic or typst installed; installing needs approval).
- My estimate in an ACM-style two-column 10 pt layout is about 7–7.5 pages before references. This is an estimate, not a measurement.
- The main text is about 8% above the ~4,000-word target. The review round added necessary caveats (W1–W7), and I chose not to cut them to hit the number.

**If the limit turns out to be 6 pages** (unverified; earlier years must not be assumed), cut about 700 words:
1. Compress Table 1 into a sentence.
2. Merge the models and policies tables.
3. Compress the §4.3 per-design paragraphs into one table.
4. Shorten §6 to the closest work plus one line per area.
5. Drop Fig. 1. The 9× KV-per-token difference is stated in the text and the models table.

Limitations and disclosed events must stay in the body.

## 3. Verified EuroMLSys 2027 requirements

Source: https://euromlsys.eu/, read 2026-12-26. Full table in `paper/submission/SUBMISSION_COMPLIANCE_CHECKLIST.md`.

| Requirement | Status |
|---|---|
| Deadline | **VERIFIED:** 10 Feb 2027, 23:59 AoE. Notification 2 Mar; final paper 20 Mar; workshop 19 Apr 2027, Rabat |
| AI-use disclosure | **VERIFIED:** "any use of AI tools (such as ChatGPT) in preparing a manuscript must be appropriately disclosed in the submission". Format not stated |
| Proceedings | **VERIFIED:** ACM Digital Library, with optional opt-out |
| In-person presentation | **VERIFIED:** one author must attend and present for inclusion in the proceedings |
| Policies | **VERIFIED (general):** follows EuroSys and ACM policies on authorship, peer review, plagiarism and conflicts of interest |
| Page limit | **UNVERIFIED** |
| Template | **UNVERIFIED** |
| Anonymous or double-blind review | **UNVERIFIED.** The manuscript is prepared anonymised as a precaution |
| Abstract registration | **UNVERIFIED** |
| Submission system | **UNVERIFIED** (no link on the page) |
| Artifact requirements | **UNVERIFIED** |
| Dual-submission policy | **UNVERIFIED** |

The EuroSys main-conference rules (12 pages, SIGPLAN template, double-blind) are **not** assumed to apply to the workshop.

## 4. Deep prior-art findings

Full review: `reports/PAPER_A_DEEP_PRIOR_ART_REVIEW.md`. Read in full text: mzCache, LLMS, KVSwap and SiliconBench. KVSwap's appendix tail and SiliconBench's appendices were seen only in summary.

| Work | What it is | Overlap with our claims |
|---|---|---|
| **mzCache** (MobiCom '26) | Android/llama.cpp: evicts and restores weights and KV under app switching, triggered by `onTrimMemory`, swap only; observes **real LMK kills** | High on motivation, low on claims. Our pressure was self-inflicted; theirs is external |
| **LLMS** (arXiv technical report) | OS-service KV with lossy compression and a pipelined swap/recompute; fixed budget | Moderate on the problem. Our restore-beats-recompute result is a replication |
| **KVSwap** (arXiv; **MobiSys 2026 is not stated**, so the earlier note is corrected) | Full KV on disk, predicted-group loading, Jetson | Low |
| **SiliconBench** (arXiv) | Apple Silicon engine benchmark: budgets do not equal headroom; MLX buffer retention and the cache limit mentioned but **not tested**; adaptation not evaluated | Pre-empts the *qualitative* allocator message; not our experiments |

**Not measured by any of the four:**
- framework allocator pools under intervention;
- static versus adaptive control;
- the memory cost of recompute;
- pressure-signal blindness to in-process growth;
- restore verification;
- offload write volume.

## 5. Defensible novelty

**Contributions in v0.3, revised after the full-text review:**
1. **An interventional comparison of static and adaptive memory management on a unified-memory laptop.** It validates a static cache limit and reports negative results for the adaptive designs built: two acted and lost, and two never triggered.
2. **Observability limits.** External pressure signals detect co-tenants but not the process's own allocator or KV growth. Projection-based safety rules become part of the measurement instrument.
3. **Recovery and offload costs on unified memory.** Recompute is slower and coincides with lower headroom minima. Offload writes scale with KV per token. Stored KV arrays carry no integrity check, so restores must be verified.

**Removed or demoted:**
- "causal decomposition of memory risk" becomes "interventional comparison";
- allocator retention is stated as known [PyTorchMem, MLX3350, Zhang26SB];
- restore beating recompute is a replication;
- verification is reframed as a requirement backed by **injected** faults;
- the architecture "reversal" becomes a model difference relative to a margin, not an attention-architecture effect;
- "pre-registered" is dropped from the title.

**Is it sufficient for EuroMLSys?** Plausibly, as a workshop paper on characterisation and negative results, a topic the CFP names. It is not sufficient for a main-track venue. The most likely rejection is "the solid result is 'set MLX's cache limit before load' on one device".

## 6. Remaining reviewer risks

Full assessment: `reports/PAPER_A_REVIEWER_RISK_ASSESSMENT.md`. The independent review scored v0.3, before fixes, 3/5: "weak reject as submitted, acceptable after the wording fixes". All the wording fixes were applied. Residual risks:

| Risk | Residual | Removable without new experiments? |
|---|---|---|
| W1: every Qwen verdict rests on the stricter projection rule; under the guard alone no Qwen run tripped (minimum 4,720 MiB) | **High** | No. Needs a guard-matched Qwen rerun |
| W3: static versus adaptive is not tuning-matched; no in-process-signal controller was built | **High** | No. Needs that controller |
| Single device; capacity-relative results | High | No. Needs a second device |
| W4: two unmatched models | Medium | No. Needs a matched pair |
| W6: 3 seeds; CIs treat seeds as fixed | Medium | No. Needs more seeds |
| W7: synthetic co-tenants of at most 3 GiB; no observed OS OOM | Medium | No (by safety design) |
| Page limit and template unknown | Medium | Yes, once the venue publishes them |

## 7. Manuscript changes, v0.2 → v0.3

**Structure.**
- Five RQs organised as the brief asked: model dependence; allocator and KV pressure; static versus dynamic; recovery and offload; observability.
- Internal phase IDs replaced by S0–S6. The mapping is in the claim matrix.
- Jargon removed: W1/W2r2, C512, Δ5, "materiality bar", "entry rule".

**Event types.**
- §2 separates observed OS events, guard trips, projected trips, interventions and recommendations.
- A three-threshold table was added.
- The abstract says "risk to a safety margin, not failure".

**Corrections found this sprint:**
- The Δ5 gap to the 4,608 MiB margin is about **1.3 GiB**, not 1.4: 1,362 MiB = 1.33 GiB. **Erratum** for v0.2 and for `reports/PAPER_A_REVISION_REPORT.md` C5 and §5, which said 1.4 GiB. The 1.8 GiB gap to the guard stands.
- Qwen's "36 MiB + 144 KiB/token" mixed two measures. Logical KV is 144 KiB/token; the 36 MiB is an allocation step (256-token steps). The reviewer caught this in the Fig. 1 data.
- S0–S1 were a library harness with parts simulated, not "a local server".
- Seeds were fixed, not randomised, and balanced order applied from S4.
- The S4 latency non-inferiority criterion was pre-registered (ratio ≤ 1.10, CI upper bound ≤ 1.20). A draft sentence saying otherwise was caught before commit.

**Review-driven fixes:** W1–W7 and the minor issues, as listed in the risk assessment.

**Figures.**
- Fig. 2 axis relabelled MiB, and its redundant legend dropped.
- Internal labels in all four images replaced with study IDs and plain terms.
- Figures numbered in paper order.

**Length.** The v0.2 body was 6,012 words for the whole file. The v0.3 main text is 4,327 words.

## 8. Submission package contents

All under `paper/`:

| File | Contents |
|---|---|
| `paper_a_v03.md` | Manuscript, anonymised, with placeholders for authors, artifact URL and AI disclosure |
| `submission/refs.bib` | Bibliography: 51 cited entries |
| `submission/figures/fig1…fig4` | Figures in paper order |
| `submission/CLAIM_EVIDENCE_MATRIX.md` | Every claim mapped to evidence and event type |
| `submission/REPRODUCIBILITY_CHECKLIST.md` | Reproducibility checklist |
| `submission/SUBMISSION_COMPLIANCE_CHECKLIST.md` | Venue compliance, verified versus UNVERIFIED |
| `submission/AI_USE_DISCLOSURE_DRAFT.md` | AI-use disclosure draft |
| `submission/README.md` | Package README |

**Not included:**
- **PDF:** no toolchain is installed.
- **Authors, affiliations, funding and copyright:** placeholders only.
- **Public artifact or release:** not created.

## 9. Validation results

| Check | Result |
|---|---|
| Numerical consistency | Every number in v0.3 appears in the verified v0.2, or is new and traced. The new numbers: 1.3 GiB (derived); 4,720 MiB, 75–80 s, 1.10 and 1.20 (sources in the claim matrix); the 24% Wilson bound (derived). Matrix source files confirmed to exist. D2R headroom figures confirmed in `results/p4d6/analysis_final.json` |
| Reference completeness | 51 cited keys, 0 missing |
| Figure generation | `build_paper_a.py` regenerates; a second run is byte-identical; `claims.json` unchanged |
| Hash pins | 42/42 P4-D freeze pins match |
| Tests | `pytest tests/`: **533 passed** |
| Frozen evidence | 0 files changed since the sprint start in `results/p4d*`, `results/r1`, `results/r2`, `results/lfr`, `docs/` and `reports/P4*` |
| Privacy | Staged-file scan clean for every commit. Package and manuscript scan for home paths, user names, e-mail, keys and tokens: clean |
| Release dry run | `make_release.py --profile paper-a` to the scratchpad: 1,974 files, 0 leaks. The paper-a profile does not include `paper/`, so the manuscript is not in the artifact snapshot |
| Formatting | Markdown only; typesetting not possible here |

**Git status:** clean after the final commit. Nothing pushed.

## 10. Local commits (this sprint, not pushed)

| Commit | Contents |
|---|---|
| `3b8928f` | Deep prior-art review; Fig. 2 relabel |
| `6053d8e` | v0.3 manuscript (condensed, revised contributions); KVSwap bib entry |
| `b1f6628` | v0.3 revised after the adversarial review; figure de-jargoning; package start |
| `adca33d` | Reviewer risk assessment; package checklists |
| (this report) | Readiness report; hash in the final message |

## 11. Decisions requiring approval

1. **Go or no-go on submitting to EuroMLSys 2027**, given a borderline, modest contribution.
2. **Title:** the selected title (§1), or an alternative.
3. **Authors, affiliations, funding acknowledgments, and the `LICENSE` copyright holder.**
4. **AI-use disclosure:** confirm or correct the draft's facts; read ACM's authorship policy (not fetched).
5. **Typesetting toolchain:** approve installing LaTeX or an equivalent, or typeset elsewhere, once the template is known.
6. **Length:** if the limit is 6 pages, approve the ~700-word cut plan in §2.
7. **Artifact:** publish an anonymised snapshot (via `make_release.py`, never the git history), and where.
8. **arXiv timing and ACM DL opt-in:** check the dual-submission policy first (UNVERIFIED).
9. **Travel:** who would present in person in Rabat on 19 Apr 2027.
10. **Optional new experiments**, which would address W1 and W3 and need separate authorisation:
    - a guard-matched Qwen rerun;
    - a controller driven by in-process memory signals.
