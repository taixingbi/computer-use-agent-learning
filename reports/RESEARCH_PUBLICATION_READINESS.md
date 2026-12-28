# Research publication readiness: project-lead report

**Date:** 2026-12-26. Sprint "Autonomous Research Sprint — 8 Hours" (publication readiness). Decision record D31.

**Status update (2026-12-27, D37):** both papers are closed.
- **Paper A:** draft v0.3, ARCHIVED / NOT SUBMITTED (D32), unchanged.
- **Paper B:** **ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED.** See `reports/PAPER_B_FINAL_TECHNICAL_REPORT.md`.

The rest of this report is the 2026-12-26 assessment, kept as written.

**Bottom line:**
- **Paper A** is a corrected, fully sourced draft (v0.2). It is about 40% too long for its most realistic target, **EuroMLSys 2027 (paper due 10 Feb 2027, verified)**.
- **Paper B** supports a technical report, or at most a short workshop paper.
- **The LLM Failure Recovery track** is closed: **NO-GO / Characterisation Complete**.
- **No experiment, inference, training or LM Studio change** was made in this sprint. Nothing was submitted or pushed.

## 1. Paper A manuscript status
- **Draft v0.2:** `paper/paper_a_draft.md`. Bibliography: `paper/paper_a_refs.bib` (54 keys, all checked in the related-work review).
- **Verification.** Every number was traced to the generated claims table, the phase decision reports, the raw analysis JSON, and, for units, the instrument code.
  - **Corrected:** 15 errors and overstatements.
  - **Added:** 10 omitted caveats.
  - **Rejected:** one proposed correction, after checking it against the code.
  - Details: `reports/PAPER_A_REVISION_REPORT.md`.
- **The three most important fixes:**
  1. **Projected vs observed.** Every Qwen stop was a pre-registered projected refusal (Δ5), not an observed guard trip, and there was 0 swap. Gemma's stops were observed guard trips. The paper now defines both, and states that **no result is an OS out-of-memory event**.
  2. **No controller success is claimed.** Static KV on gemma is "CONDITIONAL GO" (one robustness-phase trip), not "sufficient". "Unsafe" recompute became "slow, and lowers headroom minima".
  3. **Units.** The instruments' "MB" is MiB. Δ5 is about 1.8 GiB stricter than the guard, not 1.4. An erratum to a frozen report is noted, but the report itself is not edited.
- **Structure added:**
  - research questions RQ1–RQ4;
  - an explicit split between *observations* and *mechanisms and recommendations*;
  - a condensed related-work section, replacing the placeholder;
  - six scoped practical recommendations;
  - Table 1 with verdicts as coded;
  - a reproducibility appendix.
- **Title:** I recommend keeping the finding-led title rather than the filed "…Adaptive Memory Management…". The adaptive components all failed or were unneeded (revision report §2). **Your decision.**

## 2. Paper A venue recommendations
Details: `reports/PAPER_A_VENUE_ASSESSMENT.md`.

| Rank | Venue | Deadline | Why |
|---|---|---|---|
| 1 | **EuroMLSys 2027** (EuroSys '27, Rabat, 19 Apr 2027) | **10 Feb 2027, 23:59 AoE** (verified on euromlsys.eu) | The CFP names "memory hierarchies, KV-cache management and state reuse" and "workload characterisation … reproducibility". The 2027 page limit is not yet stated; last year's was 6 pages, SIGPLAN, single-blind |
| 2 | **EMDL 2027** (MobiSys '27 workshop) | Not yet announced. MobiSys workshop-paper notification is 13 Apr 2027 | Best topical fit: EMDL 2026 listed KV-cache and memory management for on-device GenAI |
| — | HotMobile 2027 poster | 11 Jan 2027 (verified) | Optional; not archival |

- **Passed:** the MLSys, MobiSys main track, SenSys and OSDI 2027 deadlines.
- **Not yet published:** SIGOPS ATC 2027 and SEC 2027 calls.
- **No deadline in this report was estimated.**

## 3. Paper B publication potential
Details: `reports/PAPER_B_CHARACTERIZATION_OUTLINE.md`. The numbers were re-verified directly from `results/r2/analysis.json`, and the analysis regenerates byte-identically.

- **Supported:**
  - a **technical report**, which carries the lowest risk;
  - optionally a **4–6-page workshop paper** with a negative or characterisation result.
- **Not supported:** a standalone full paper. The resource-aware hypothesis was killed by its frozen criterion, B5 is prior art, and the intended stress regime was not reached.
- **Kept separate in the outline:**
  - **Recovery success:** B5 and B6 243/243; B2–B4 165–168; B0 and B1 84.
  - **Side-effect correctness:** B5 and B6 had 0 duplicates in 486 faults; B0–B4 duplicated in 75–159 episodes.
  - **Recovery latency:** 2.3–2.7 s on kill faults; restore 4.5 s vs recompute 15.4 s at about 4.5K tokens.
  - **Transient memory:** 679 vs 1,698 MiB.
  - **SSD cost:** 147,456 B/token; 204.49 GB over R2.
  - **Projected vs observed memory faults:** 3/1,722 projected, **0 observed**.
- **The insufficient-stress limitation** (the co-tenant displaced 1.1–1.8 GB against 2.72–2.87 GB planned) must appear in the abstract.
- **R3 and R4 stay closed.**

## 4. LLM Failure Recovery closure
Details: `research/llm-failure-recovery/LFR_CLOSURE.md`. Status: **NO-GO / Characterisation Complete**.

- **Sufficient:**
  - L4 (journal + keys + reconciliation + service restart), for every one-shot class tested;
  - L2 (retry + keys + lookup), except for service crash and agent failure;
  - L6 (fallback), for persistent primary outage: 36/36 correct on the real model.
- **Failed:**
  - L0 everywhere;
  - L1 duplicates on lost tool connections;
  - L3 (replay without keys) duplicates;
  - every client-side mechanism, against *simulated* provider-executed tools.
- **What real-model testing confirmed (tier L, 456 episodes):**
  - outcomes matched the mock in 312/312 matched episodes;
  - no tool-decision divergence after retry, resume, restart or fallback (0/242; fallback 36/36 identical).
- **Why GO was not met:**
  - tier M: no cost gap of at least 20%, no class failing every baseline, no divergence;
  - tier L: none of the four frozen GO conditions held.
- **Preserved explicitly:**
  1. Provider-executed tools were not validated on a real provider.
  2. The tested tasks specified exact tool actions.
  3. Zero decision divergence does not establish reliability for open-ended agents.
  4. The primary model was not actually crashed during tier L.

## 5. Scientific limitations and reviewer risks
| Area | Main limitation | Main reviewer risk |
|---|---|---|
| Paper A | One device, one MLX version, two 4-bit models. 3 seeds and wide CIs. Synthetic workloads. The Δ5 confound. No multiplicity correction | "Known in kind" (allocator pools, restore beating recompute) and "no generality". Mitigation: framed as replication plus a pre-registered decomposition |
| Paper B | The stress regime was not reached; mock tools (A1–A5); one model | "Known techniques work; so what?" |
| LFR | Scripted-plan tasks; injected faults; one local runtime; no real provider tools | Weak novelty (AgentChaos and AES already inject model-request faults) |

## 6. Files created or changed in this sprint
**Created:**
- `reports/PAPER_A_REVISION_REPORT.md`
- `reports/PAPER_A_VENUE_ASSESSMENT.md`
- `reports/PAPER_B_CHARACTERIZATION_OUTLINE.md`
- `reports/RESEARCH_PUBLICATION_READINESS.md` (this file)
- `paper/paper_a_refs.bib`
- `research/llm-failure-recovery/LFR_CLOSURE.md`

**Changed:**
- `paper/paper_a_draft.md` (v0.1 → v0.2)
- `README.md`
- `research/llm-failure-recovery/README.md`
- `research/llm-failure-recovery/ROADMAP.md`
- `docs/RESEARCH_DECISIONS.md` (D31 appended; no earlier decision edited)

**Not touched:**
- any frozen result, protocol or phase report;
- `experiments/`, `results/` and `paper` figures.

## 7. Test and validation results (CPU-only)
| Check | Result |
|---|---|
| Unit and integration tests (`pytest tests/`) | **533 passed** |
| Paper A build (`experiments/paper_a/build_paper_a.py`) | Claims table, `claims.json`, and 4 figures and CSVs regenerated **byte-identically**; frozen hashes p4d4 7/7, p4d5 8/8, p4d6 27/27 |
| Paper B analysis (`experiments/r2/analyze_r2.py`) | `analysis.json` regenerated **byte-identically** |
| Hash pins across the repository (9 freeze files, 107 entries) | **100 match.** The 7 that differ are all documented: LFR `R1_PROTOCOL.md` and `episode.py` match their Amendment 1 hashes; Paper B R1 `agent.py`, `r1_run.py` and the R1 protocol match the R1 amendment 1–2 hashes; `driver.py` and `llm_policy.py` changed before R2 ran, were declared in the R2 run log and are pinned by `results/r2/prerun_hashes.json`. **0 unexplained** |
| Bibliography consistency | All 54 manuscript keys resolve in `paper/paper_a_refs.bib` |
| Secret scan (API keys, tokens, private keys) | 0 hits in tracked files |
| Privacy scan of committed changes | Clean for every commit in this sprint |
| Privacy scan of the whole tracked tree | Pre-existing: 12 historical logs and records (P0–P2 and P4-A) contain absolute home paths, and two synthetic datasets match only through an ordinary English word in their text. These are frozen evidence and were not edited. The release builder rewrites them: the full-profile dry run gave **18,665 files, 12 rewritten, 0 leaks**. **Never publish the git history** |
| Git status | Clean after the final commit; nothing pushed |

## 8. Local commits (this sprint; none pushed)
| Hash | Content |
|---|---|
| `cc3abb1` | Paper B characterisation outline; LFR closure (NO-GO / Characterisation Complete) |
| `4c584da` | Paper A draft v0.2, bibliography and revision report |
| `5427e99` | Paper A venue assessment; LFR status in README and roadmap; D31 |
| (final commit) | This report |

The tier-L work just before this sprint was committed as `d532647` (protocol) and `bf64aca` (results).

## 9. Tasks requiring project-lead approval
1. **Paper A title:** the finding-led title (recommended) or the filed wording.
2. **Paper A target venue:** EuroMLSys 2027 (10 Feb 2027), with EMDL 2027 as the backup.
3. **Authors, affiliations, AI-use disclosure and the `LICENSE` copyright holder.**
4. **The condensation plan** to about 4,000 words (venue assessment §6), and the LaTeX conversion.
5. **Paper B form:** a technical report, a workshop paper, or neither.
6. **arXiv posting** of either paper, which needs an endorsement and a check of the venue's anonymity policy.
7. **Any submission.**
8. **Any new experiment.** Examples: a tighter-stress Paper B study under a new pre-registration, or re-opening LFR for provider-executed tools (which needs paid APIs or an LM Studio configuration change). None was started.
