# Paper A — On-Device Memory Management: research summary (archive)

**Status (2026-12-25):** The research is **frozen** (P4-D0 → P4-D6). The paper is **ready to draft**; draft v0.1 is at `paper/paper_a_draft.md`. It has **not been submitted.**

**Working titles:**
- *Where On-Device LLM Memory Risk Comes From: A Pre-Registered Study of Static Bounds and Adaptive Control on Apple Silicon* (draft title);
- earlier: *Cache- and Resource-Aware Memory Management for On-Device Personal LLMs*.

This file is an index and summary. The authoritative records are the documents it links to; none is changed here.

## 1. Executive summary
- **What was studied.** Where memory risk comes from in multi-session LLM serving on a 24 GB fanless Apple-silicon laptop, and whether adaptive control helps. Two models were used, with opposite KV regimes: gemma-4-E4B (G) and Qwen3-VL-8B (Q). Every phase had a pre-registered gate.
- **Main findings:**
  1. **The dominant self-inflicted risk is MLX's buffer pool.** The default allocator keeps freed buffers that the OS does not reclaim, about 650 MB per new-size prefill (A1).
  2. **A static `set_cache_limit` (≤ 1 GiB) bounds that pool.** On G it survives real co-tenants of ≤ 2 GiB at no measurable cost (A2, A3; the survival result is gemma-only).
  3. **Four kinds of reactive, pressure-driven control did not beat a fixed budget** (R1, R2, D3). External-pressure detection is structurally blind to self-inflicted growth.
  4. **Whether KV is a material memory risk depends on attention architecture.** It is not material on G and is material on Q (R3, R4 reverse).
  5. **Hash-verified SSD restore with a recompute fallback recovered every injected fault on both models.** Unverified restore served wrong state (K4). This is the strongest cross-model claim.

## 2. Claim-to-evidence
Authoritative: `reports/P4_CLAIM_EVIDENCE_MATRIX.md`, which has per-claim evidence, the cross-model column and the allowed wording. The table regenerated from raw results by script is `reports/paper_a/CLAIMS_TABLE.md` (built by `experiments/paper_a/build_paper_a.py`, with hashes verified).

| Claim (P4 matrix id) | Short form | Evidence | Status for the paper |
|---|---|---|---|
| A1 | The allocator pool is the dominant self-inflicted risk | P4-D3 A/B, P4-D4, P4-D6 | Cross-model (growth) |
| A2, A3 | A static cache limit bounds it and survives co-tenants ≤ 2 GiB at no cost | P4-D4 0/12 trips vs 4/4; P95 1.014 | Bound: cross-model. Survival: **gemma-only** (Δ5 confound on Q) |
| R1, R2, D3 | Reactive / pressure-driven control did not beat static; recompute eviction is worse than offload | P4-D2, P4-D3, P4-D5, P4-D6 D | Cross-model negative, for the designs tested |
| R3, R4 | KV is not material under the bound; static budget sufficient | G yes; **Q reverses** | Model-dependent; present both |
| K1, K3 | Verified restore is 21–230× faster than recompute; writes scale with per-token KV | P4-D0, P4-D5, P4-D6 | Cross-model; report the write cost |
| K4 | Verification is necessary and sufficient | Unverified controls wrong in every phase | **Cross-model, strongest** |
| S1–S3 | The cache limit does not bound active memory; minima are set by co-tenants plus prefill transients (G); capacity is limited by footprint plus reserve (Q) | P4-D4, P4-D5, P4-D6 C | Descriptive / discussion |
| C7a, C7b | Prompt-cache residency model exact; scheduling gain did not replicate (0.925×, NO-GO) | P4-B-V, P4-C1-V | Setting; report the non-replication |
| C8 | Measurement pitfalls on a fanless laptop | P3-R, P4-A–D5 | Methodology |

## 3. Defensible contributions
These are as stated in `paper/paper_a_draft.md` §1; the allowed wording is in the P4 matrix.
1. A pre-registered causal decomposition of memory risk on a consumer unified-memory device, with negative results for four kinds of adaptive control.
2. Evidence that external-pressure detection cannot see self-inflicted growth, for both allocator and KV growth.
3. On this platform, recompute is both slower and less safe than verified restore. This contrasts with a datacenter engine's recompute default.
4. The verdict on a KV policy reverses with attention architecture on the same device.
5. A verified-restore correctness requirement, with a positive control in every phase.
6. A complete, hash-verified gate history and artifact. This includes a safety rule that changed a verdict (Δ5) and the measurement pitfalls.

**Not claimed:**
- a proven or superior adaptive controller;
- that no controller could help;
- that KV never matters;
- generality beyond MLX 0.32.5, this Mac, and these two models.

The mechanisms themselves (cache limit, offload, verification) are known. The paper is a measurement study, not a mechanism paper.

## 4. Related-work gaps
Source: `docs/PAPER_A_RELATED_WORK.md` (56 references).
- **Open, and blocking submission:** read mzCache, LLMS and KVSwap in full (and SiliconBench). They may overlap contributions (iii) and (v). Verify the maintainer status of MLX issue #3350.
- **Gaps this work fills,** as far as the review found: there is no pre-registered on-device study that separates allocator from KV risk; there is no cross-architecture reversal result on one device; and there is no on-device safety comparison of verified restore against recompute.

## 5. Submission readiness and blockers
Source: `reports/P4_PAPER_READINESS.md` §4, §7.

| Item | Status |
|---|---|
| Second model (B1), related-work review (B2), scripted claim table and figures (B3), release artifact (B4) | Done |
| Full-text reading of the closest on-device papers, condensing related work, internal review | **Open, blocking** |
| Confirm the copyright-holder line in `LICENSE` | Open (project lead) |
| V1: A1 survival on Qwen | Optional; not authorized; needs a new pre-registration |
| S1 second device (≤ 16 GB), S2 server path, S4 more seeds | Not run; venue-dependent |
| R2 audit caveat (restore-position audit, `docs/PAPER_A_RESTORE_POSITION_AUDIT.md`) | Added as one limitations line in the draft (`aceb26c`) |

**Venue recommendation (not submitted):** an ML-systems or mobile-systems workshop first. A main-track measurement paper (ATC, MobiSys) only if S1 and S2 are approved and run. Weaknesses a reviewer will raise:
- one device;
- three seeds;
- an in-process harness;
- the Δ5 confound;
- synthetic content.

## 6. Reproducibility
- **Environment:** `ENVIRONMENT.md` covers the hardware, the engine Python (MLX 0.32.5 / mlx-vlm 0.8.3), the models and the safety wrappers.
- **Analysis only (no device):**
  ```
  .venv/bin/python -m pytest -q
  .venv/bin/python experiments/paper_a/build_paper_a.py
  ```
  The second command verifies 42 frozen hashes and regenerates the claim table and figures.
- **Device runs:** the per-phase commands are in `README.md` ("Reproduce"). The `run_p4d*.sh` wrappers need AC power and stop on the 4 GiB headroom guard. P4-D6 wrote 52 GB to the SSD.
- **Public release:**
  ```
  .venv/bin/python scripts/release/make_release.py --out <empty dir> --profile paper-a
  ```
  This makes a history-free, scrubbed snapshot. A dry run on 2026-12-25 gave 1,962 files, 187 MB, 0 leaks. **Never publish the git history.** Licence: `LICENSE` (MIT, own code) and `THIRD_PARTY_NOTICES.md`.
