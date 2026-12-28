# Paper A readiness after P4-D6

**Date:** 2026-12-25. This document supersedes `reports/PAPER_READINESS.md` (P0–P4-D5), which is kept unchanged as the historical assessment.

**Inputs:**
- `reports/P4_RESEARCH_CLOSURE.md`;
- `reports/P4_CLAIM_EVIDENCE_MATRIX.md`;
- `reports/P4D6_final_decision.md`.

**Nature.** This is an assessment, not a decision. Choosing the paper's positioning and venue is the project lead's call. Nothing is submitted or published.

## 1. Verdict

| Option | Assessment |
|---|---|
| Ready for drafting | **Yes**, as an empirical systems study. The evidence for the core storyline is complete and pre-registered on two models |
| Requires narrowly scoped validation | **One optional item** (A1 survival on Qwen, §4) would strengthen claim C2. It is not needed to draft, and it does not change the storyline |
| Write as an empirical systems study | **Recommended positioning.** Not a controller paper |

**Paper A should be written as an empirical systems study with negative results.** The working title stays:

> *Cache- and Resource-Aware Memory Management for On-Device Personal LLMs*

A subtitle that states the finding fits it better. For example:

> *Where on-device memory risk comes from, and why static bounds beat the adaptive controllers we tested.*

## 2. Recommended storyline (revised for P4-D6)

1. **Setting.** Multi-session personal-LLM serving on a 24 GB fanless Apple Silicon laptop under MLX, with real co-tenants. The prompt-cache capacity model (C7a) and the contention setting come from P4-B → P4-C1-V.
2. **The adaptive controllers we built, and why each failed by its frozen gate** (P1, D1–D3, R1):
   - prediction too weak;
   - OS signals not specific;
   - a specific detector that is structurally blind to self-inflicted growth, shown for the allocator (gemma) and for KV (Qwen).
3. **The allocator finding** (A1, A2: both models) and **the static fix** (A3: survival at no cost, gemma).
4. **What remains once the allocator is bounded depends on the model's KV architecture.** This is the main new section from P4-D6:
   - KV-shared, sliding-window gemma: KV is immaterial, and a static budget with verified offload is enough (R3, R4).
   - Full-attention Qwen: KV is material and recompute is worse than offload (R2). But no KV policy, static or reactive, creates room for a co-tenant. The fixed footprint and the prefill reserve bind (S3).
5. **Verification is not optional** (K4: both models, every phase).
6. **Methodology:** pre-registration, frozen gates, the full gate history (including the A1 Δ5 confound as a worked example of a safety rule changing a verdict), and the measurement pitfalls (C8).

**What the paper must not say** (from the matrix):
- a proven or superior adaptive controller;
- that no adaptive controller could help;
- that KV never matters;
- generalisation beyond MLX 0.32.5, this Mac, and these two models.

## 3. Claim status for drafting

| Claim | Gemma | Qwen (coded / reading) | Use in paper |
|---|---|---|---|
| C1 allocator pool dominant risk | strong | reverses as coded / replicates (growth) | **Cross-model**, for growth and bound |
| C2 static limit, survival at no cost | strong | reverses as coded / not tested (Δ5) | **gemma-only**, with an explicit statement that Qwen survival was not tested |
| C3 adaptive tested ≯ static | strong (negative) | replicates (D2R NO-GO) | **Cross-model negative**, for the designs tested. Add that static was not sufficient on Qwen |
| C4 KV not material under the bound | moderate | **reverses** | **Model-dependent result.** Present both |
| C5 offload beats recompute | strong | partial (writes) | **Cross-model** on latency and safety. Report write cost scaling with KV |
| C6 verification necessary and sufficient | strong | **replicates** | **Cross-model**, the strongest claim |
| C7 prompt-cache capacity model; scheduling | strong; mixed | not tested | Setting and motivation; report the scheduling non-replication |
| C8 methodology | descriptive | first-run effect handled by Δ8 | Methodology section |
| New S3: capacity bound by footprint and reserve | — | descriptive | Discussion. Relative to the stated margin |

## 4. Remaining work before submission

| # | Item | Status | Blocking? |
|---|---|---|---|
| B1 | Second model | **Done** (P4-D6) | — |
| B2 | Systems related-work review and novelty statement | **Done** 2026-12-25 (`docs/PAPER_A_RELATED_WORK.md`, 56 references). Contributions restated in the draft. Open: full-text reading of mzCache, LLMS, KVSwap and SiliconBench; verify the MLX #3350 maintainer quote | No |
| B3 | Claims table regenerated from raw results by script; figures | **Done** (`experiments/paper_a/build_paper_a.py`, which writes `reports/paper_a/CLAIMS_TABLE.md` and 4 figures with CSVs; hashes verified; unit test) | No |
| B4 | Release artifact | **Done**: `LICENSE` (MIT, own code), `THIRD_PARTY_NOTICES.md`, `ENVIRONMENT.md`, `scripts/release/make_release.py` (history-free scrubbed snapshot, 0 leaks; frozen evidence unchanged in the repo). Open: confirm the copyright-holder line | No |
| V1 | A1 survival on Qwen under the P4-D4 guard criterion | **Optional**, not authorized. Needs a new pre-registration and a safety decision (`P4_RESEARCH_CLOSURE.md` §5) | No. Without it, C2's survival claim is stated as gemma-only |
| S1 | Second device (≤ 16 GB) | Deferred since P2-F | No (venue-dependent) |
| S2 | LM Studio server path under the cache limit | Not run | No |
| S4 | More seeds for latency claims | Not run | No |

## 5. Venue reasoning (for the project lead)
- **Full empirical-systems paper (workshop or main track).** This is plausible once B2–B4 are done. Its strengths:
  - two models with opposite KV regimes;
  - a pre-registered gate history;
  - a structural explanation of why the reactive controllers failed;
  - a cross-model verification result.
- **Weaknesses a reviewer will raise:**
  - one device;
  - three seeds per primary comparison;
  - an in-process harness rather than a server;
  - the Δ5 confound on A1;
  - synthetic content.

  All are disclosed in the gate history. None is hidden.

## 6. Paper B separation
Paper B (*Resource-Aware Recovery for On-Device LLM Agents*) is a separate, future paper. The proposal is in `docs/AGENT_RECOVERY_RESEARCH_PROPOSAL.md`. Paper A may cite the verified-restore result (K4) as its own finding. Paper B must re-establish anything it needs under its own pre-registered protocol and must not reuse Paper A's gates as its evidence.

The old P2–P3 "memory-layer" candidate, which the historical assessment also called "paper B", is a different thing. It remains NO-GO (D22) and is not the new Paper B.

## 7. Update 2026-12-25 (D25): drafting status and venues

**Readiness decision: READY TO DRAFT, and drafting has started** (`paper/paper_a_draft.md` v0.1). B2–B4 are closed. Before submission, three things remain:
1. Read the closest on-device papers (mzCache, LLMS, KVSwap) in full, and adjust contributions (iii) and (v) if they overlap.
2. Condense the related-work section into the manuscript, and get an internal review.
3. Decide the optional V1 (A1 survival on Qwen without the request projection). It needs a new pre-registration and a safety decision.

**Positioning:** an empirical, pre-registered measurement study with negative results. It is not a systems-mechanism paper, because the mechanisms (cache limit, offload, verification) are known.

**Venue recommendation** (not submitted; check each call for papers for current dates and scope):

| Tier | Venue type | Fit | Risk |
|---|---|---|---|
| **Recommended first** | ML-systems or mobile-systems **workshop** (for example EuroMLSys, HotMobile, a NeurIPS / MLSys systems-for-ML workshop) | Negative results and a measurement methodology are welcome; one device is acceptable | Lower visibility |
| Main track, measurement-friendly | **USENIX ATC** or **MobiSys / MobiCom** (on-device inference has active tracks; mzCache is MobiCom '26) | Strong if the related-work overlap is resolved and S1 (a second device) is added | One device and three seeds will draw criticism; closest prior art sits there |
| Main track, ML systems | **MLSys** | Audience for allocator / KV findings | Expects mechanisms or large-scale evaluation |
| Methodology angle | **ACM REP** (reproducibility) or an artifact track | The pre-registered gate history is the contribution | A narrower audience for the systems findings |

Recommended path: a workshop version now. Then, if S1 (a ≤ 16 GB device) and S2 (the server path) are approved and run, a main-track measurement paper at ATC or MobiSys.
