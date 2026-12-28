# Paper A v0.3: Reviewer Risk Assessment

**Date:** 2026-12-26. **Manuscript:** `paper/paper_a_v03.md`. **Target:** EuroMLSys 2027.

## How this assessment was made

1. **An independent adversarial review.** A separate reviewer agent, not anchored on this assessment, read the v0.3 manuscript and the four figures cold, and spot-checked 12 numbers against the claims table and claim matrix. It scored the manuscript **3/5 (borderline; weak reject as submitted, acceptable after wording fixes), confidence 4/5.**
2. **My own audit** against the deep prior-art review (`reports/PAPER_A_DEEP_PRIOR_ART_REVIEW.md`) and the source reports.
3. **Fact-checking the reviewer's claims against the sources before acting on them.** Two were wrong:
   - The thermal-drift attribution was correct as written: S4, Amendment 1.
   - A latency non-inferiority margin *was* pre-registered: ratio ≤ 1.10 and CI upper bound ≤ 1.20.

   One real discrepancy was found: Qwen's "36 MiB" is an allocation step, not logical KV.

**Fix status:**
- **Fixed:** applied to v0.3 (commit `b1f6628`).
- **Partly:** reduced by wording, but the weakness remains.
- **Open:** needs a decision or new evidence, which is not authorised.

---

## 1. Major weaknesses

| # | Weakness | Severity | Manuscript-only fix applied | Status | Residual risk |
|---|---|---|---|---|---|
| W1 | **The projection rule governs every Qwen verdict, not "one case".** Each S6 stop was a projected trip. Under gemma's 4 GiB guard, no Qwen run tripped (minimum 4,720 MiB). So the cross-model "KV reversal" compares a guard with a rule about 1.8 GiB stricter | Major, close to fatal for the Qwen half if hidden | Abstract: "every verdict on the full-attention model rests on a stricter projection rule". §4.1 states the unmatched footing and the 4,720 MiB guard-only minimum, and reframes the reversal as "KV *relative to a margin*". §4.5 is retitled "A projection rule governs every Qwen verdict". RQ3's answer says "*projected* margin" | Fixed in wording | **High.** A reviewer may conclude that the Qwen half shows only that our rule was conservative. The defence is the arithmetic: weights + KV + pool + a 1.5–2 GiB co-tenant leaves 30–600 MiB short of the margin even with zero KV growth. That is a capacity statement under a stated margin |
| W2 | **Two of the four adaptive designs never acted** (S3 clearing; S6 D2R). They are not evidence about adaptive control | Major | §4.3 splits the designs into "acted and lost" (prediction; S2 shedding) and "never triggered" (S3, D2R), and treats the latter as observability evidence. The abstract and contribution 1 say the same | Fixed | Medium. The empirical case against adaptivity rests on S0–S2 alone, and the S2 fixed arm had only 2 seeds |
| W3 | **Static versus adaptive is not tuning-matched.** The static limit was selected from 5 values on development seeds. The adaptive designs reused frozen detectors and were not retuned. An in-process-signal controller, the obvious alternative, was never built | Major | §4.3 states the mismatch and the missing controller. The abstract says "all driven by external pressure signals or weak predictors". "What we do not claim" and the limitations name the in-process controller | Partly | **High.** "You didn't build the obvious controller" is a fair and likely objection. Only new work removes it. Our answer: a static bound already removes the risk at no cost, so an in-process controller could at best match it |
| W4 | **The two models are confounded beyond attention:** size, mlx-lm vs mlx-vlm, seeds, run length, date, safety rule. Gemma's weights (6.5 GiB) exceed Qwen's (5.5 GiB) despite the nominal sizes | Major | §4.1 and the limitations list the unmatched factors. The conclusion says "differed sharply between our two models, consistent with their 9× KV-per-token difference". The weights inversion is stated and acknowledged as not decomposed | Fixed in wording | Medium. Only a matched model pair, which is new work, would isolate attention |
| W5 | **"Pre-registered" overclaims.** The protocols are internal commits, the programme was sequential with amendments, and the cache limit began as an exploratory arm | Major for the title | Title: "Pre-Registered" removed. The text says "an internal pre-registration, verifiable in the artifact, not a public registry". The limitations repeat it | Fixed | Low |
| W6 | **Thin statistics:** 3 seeds; a block bootstrap within runs misses between-run variance; 0/12 has a wide upper bound; "no measurable cost" was unqualified, and its workload unnamed | Major | Wilson upper bound (24%) reported. The workload is named as the lower-intensity rung the default survives, and the pre-registered non-inferiority criterion is stated. "No detectable cost" replaces "no measurable cost". §2 notes that the CIs treat seeds as fixed | Partly | Medium. More seeds would need new device runs, which are not authorised |
| W7 | **"Dominant risk" is conditional on the co-tenant cap.** Co-tenants were synthetic and at most 3 GiB, so external pressure could not dominate | Major | Abstract: "Under our synthetic co-tenants (≤3 GiB) …". The limitations contrast this with mzCache's real LMK kills on phones | Fixed | Medium. Reviewers from mobile systems will weigh this heavily |

## 2. The eight topics the brief asked about

| Topic | Assessment | How v0.3 handles it | Residual risk |
|---|---|---|---|
| **Single-device evaluation** | One 24 GB fanless M5. Results are capacity-relative | Limitations: "on 16 GB, Qwen plus a co-tenant would likely not fit at all; on 36 GB or more the projection rule might never bind". The title says "A Case Study on Apple Silicon" | **High.** This is the most common rejection reason for single-device work. Mitigation is framing (a case study) and the artifact |
| **Different model architectures** | Two models, unmatched (W4) | Reframed as a difference between two models, consistent with KV per token | Medium |
| **Projection-based safety rules** | Govern all of S6 (W1) | Defined in §2 alongside a three-threshold table. §4.5 makes it a methodological lesson | High (W1) |
| **No observed OS OOM** | Deliberate: guards prevented induced swap and termination | Abstract: "We measured risk to a safety margin, not failure". §2 lists the event types separately. The limitations contrast with mzCache | Medium. Some reviewers will see "risk to a margin" as weaker evidence than real kills |
| **Failed dynamic controllers** | Negative engineering, or a contribution? | Split into acted-and-lost and never-triggered (W2), with the tuning mismatch stated (W3) | High (W3) |
| **Co-tenant memory effects** | Synthetic 1–3 GiB processes on a fixed schedule | Stated in §2, the abstract and the limitations | Medium (W7) |
| **SSD write costs** | Application-level bytes. Amplification and wear unmeasured. The 3 GB criterion is pre-registered but not motivated | Extrapolation (more than 70 GiB per hour if sustained) stated as an extrapolation. Amplification and wear stated as unmeasured | Low–medium |
| **Limits of causal attribution** | Interventions: the cache limit and KV policies. Everything else is observational | A limitations bullet says so. §4.1's "minima coincided with … (observational)" | Low |

## 3. Novelty, significance and prior art

- **Novelty:** modest. Two of the original six contributions are replications, and v0.3 labels them as such. The non-overlapping contributions:
  - the static-versus-adaptive comparison;
  - the observability lesson;
  - the memory cost of recompute;
  - quantified offload writes;
  - "safety rules are part of the instrument".
- **Prior-art overlap** was checked against the full text of four papers (see the deep review). None makes our experimental claims. SiliconBench pre-empts the qualitative allocator message, and v0.3 cites it at that point.
- **Most likely rejection** (the reviewer's words, which I agree with): "after the confounds are removed, the solid result is 'set MLX's cache limit before load' on one device and one model".
- **Best defence:** a workshop that lists workload characterisation as a topic values careful negative results with a regenerable artifact. Lead with the static-versus-adaptive and observability findings, not with the knob.

## 4. Minor issues

**Fixed:**
- Cold-restore procedure stated: the file's pages are evicted and checked non-resident.
- The integrity finding now names the cause: the stored arrays carry no checksum.
- The verification-off control is named: a corrupted delta.
- The OFF512 26/26 result is attributed to a later phase.
- Gemma LRU512's completion is explained: it failed the fairness and wait criteria. A note is added to the Fig. 3 caption.
- Jargon replaced: "materiality bar" and "entry rule".
- The headroom definition is related to file-backed pages and distinguished from macOS's pressure level.
- Three-threshold table added.
- Figure labels de-jargoned in the images: study IDs instead of P4-D*, and no W1, C512, Δ5, B7 or "Phase C". The Fig. 2 Qwen bounded-run stop is annotated in the caption.
- Qwen KV per state separated into logical KV and the 36 MiB allocation step, as the reviewer found.

**Open, and needs layout:**
- Caption footnotes inside the PNGs will be small in a two-column layout. Move them into LaTeX captions when typesetting.
- Fig. 1 stops at 4K tokens while the text discusses 8K. The 8K figure is arithmetic, and that is stated.

**Open, by design:**
- Density of §4.3. It is shortened, but still dense for a 6-page paper if the limit turns out to be 6 pages (unverified).

## 5. Overall risk rating

| Dimension | Rating after v0.3 fixes |
|---|---|
| Novelty | Low–moderate |
| Significance | Moderate for practitioners on MLX/Apple Silicon; low beyond that |
| Methodological validity | Good within scope; W1 and W3 are the exposed flanks |
| Coverage (models and hardware) | Weak: one device, two unmatched models |
| Reproducibility | Strong for analysis (CPU-only regeneration, hash checks). Device runs need identical hardware |
| Statistical support | Weak–moderate |
| Fairness of comparisons | Moderate (W3) |
| Prior-art overlap | Low on claims, moderate on motivation |

**Expected outcome at EuroMLSys:** borderline. The outcome depends on how reviewers weigh careful negative results against single-device scope. I give no numeric odds. The score could not be improved further without new experiments, which this sprint did not authorise:
- an in-process-signal controller (W3);
- a matched model pair or a guard-matched Qwen rerun (W1, W4);
- more seeds (W6);
- a second device.
