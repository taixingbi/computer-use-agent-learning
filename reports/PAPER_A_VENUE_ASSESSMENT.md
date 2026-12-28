# Paper A: venue assessment and submission readiness

**Date:** 2026-12-26.
**Manuscript:** `paper/paper_a_draft.md` v0.2. It is about 6,000 words with 4 figures and 2 tables, roughly 9–10 two-column pages.
**Nothing has been submitted.**

**How dates were checked** (web, 2026-12-26):
- **[V]:** read on the official venue page.
- **[V-snip]:** from the official site through a search snippet, because the page renders client-side.
- **Last year's:** a previous edition's figure, given only as a reference.

No deadline here is estimated. "Not found" means it could not be verified.

## 1. Venue comparison
| Venue | 2027 status and dates | Format | Fit | Verdict |
|---|---|---|---|---|
| **EuroMLSys 2027** (7th; at EuroSys '27, Rabat) | **Paper due Feb 10, 2027, 23:59 AoE** [V]; notification Mar 2 [V]; final paper Mar 20 [V]; workshop Apr 19, 2027 [V] | 2027 page limit, template and blinding **not stated** [V]. Last year's: 6 pages plus references and appendix, SIGPLAN, single-blind. ACM DL publication is optional (opt-out). AI-tool use must be disclosed [V] | **High.** The CFP lists "memory hierarchies, KV-cache management and state reuse or portability" and "benchmarking, workload characterisation, traces and reproducibility" [V]. It does not list on-device or edge work [V] | **Primary target** |
| **EMDL 2027** (MobiSys '27 workshop) | Not yet announced. MobiSys workshop proposals are due Jan 15, 2027; workshop-paper notification is Apr 13, 2027 [V]. Last year's EMDL deadline was Apr 18, 2026 (extended) | Not found | **Highest on topic.** EMDL 2026 listed KV-cache optimisation, memory management for autoregressive generation and mobile GenAI benchmarking [V] | **Backup.** Watch the MobiSys 2027 workshop list |
| HotMobile 2027 | Paper deadline **passed** (Oct 9, 2026) [V]. Posters and demos due **Jan 11, 2027 AoE** [V]; workshop Feb 24–25, Tucson [V] | Not found | Medium (mobile systems) | Optional poster only (not archival) |
| MLSys 2027 | **Passed** (Oct 30, 2026) [V-snip] | — | High | Not possible |
| MobiSys 2027 main track | **Passed** (Dec 4, 2026) [V] | 12 pages, acmart, single-blind [V] | Medium | Not possible |
| SenSys 2027 | Both rounds **passed** [V] | — | Low | Not possible |
| OSDI '27 | **Passed** (Dec 8, 2026) [V-snip] | — | The bar is too high for one device | Not suitable |
| ACM SIGOPS ATC 2027 | CFP not found. Last year's deadline was Jun 10, 2026 | — | Medium (operational-systems track) | Watch |
| SEC 2027 (Symposium on Edge Computing) | CFP not out. Event Dec 7–10, 2027 (tentative) [V-snip]. Last year's deadline was May 1, 2026 | Not found | Medium ("ML/AI at the edge") | Possible later full-paper venue |
| EdgeSys | No 2027 edition found. It moved to MobiSys in 2026 | — | Medium | Watch |
| ICLR 2027 workshops | Workshops Apr 29–30, 2027; suggested paper deadline about Feb 1 [V]. No efficient or on-device workshop identified | Varies | Unknown | Check the workshop list |
| arXiv (cs.DC, cross-list cs.LG/cs.PF) | Open all year | Any | — | A technical report at or after submission. First-time submitters need an endorsement. Check the venue's anonymity rules first |

**Source URLs:**
- https://euromlsys.eu/
- https://www.sigmobile.org/mobisys/2027/call_for_workshops/
- https://emdl-workshop.github.io/emdl26/cfp.html
- https://www.hotmobile.org/2027/
- https://mlsys.org/Conferences/2027
- https://www.sigmobile.org/mobisys/2027/call_for_papers/
- https://sensys.acm.org/2027/cfp.html
- https://www.usenix.org/conference/osdi27/call-for-papers
- https://atc.sigops.org/2026/cfp.html
- https://acm-ieee-sec.org/
- https://iclr.cc/Conferences/2027/CallForWorkshops
- https://info.arxiv.org/help/endorsement.html

## 2. Contribution-to-venue fit
| Contribution | EuroMLSys | EMDL |
|---|---|---|
| (i) Pre-registered decomposition, with negative results for adaptive control | Strong ("workload characterisation, reproducibility") | Strong |
| (ii) External detectors are blind to self-inflicted growth | Strong (memory hierarchies) | Strong |
| (iii) Restore vs recompute, including the safety half | Strong ("state reuse or portability") | Strong |
| (iv) The verdict reverses with attention architecture | Strong (KV-cache management) | Strong |
| (v) A verified-restore correctness requirement | Medium–strong | Strong |
| (vi) Gate history and artifact | Strong ("reproducibility") | Medium |
| On-device framing | Not a listed topic, so the framing must lead with KV and memory management | Core topic |

## 3. What is missing for submission
1. **Length.** About 6,000 words must become a likely 6 pages (about 4,000 words including figures). See §6, task 2.
2. **Format.** Conversion to the venue's LaTeX template (likely SIGPLAN or acmart), with the ACM CCS concepts and keywords.
3. **Authors.** Author list, affiliations and acknowledgements, none of which are in the draft. Anonymise if the venue turns out to be double-blind.
4. **Final related-work reading.** Read mzCache, LLMS and KVSwap in full, and run a final arXiv sweep.
5. **Figures.** Relabel Fig. 2 to MiB; optionally add a table of verification controls.
6. **AI-use disclosure.** EuroMLSys requires it [V]. The project lead must write and approve the statement.
7. **Licence.** Settle the copyright holder line in `LICENSE`.
8. **Artifact.** The release snapshot (`make_release.py --profile paper-a`) is ready; the dry run gave 0 leaks. Decide whether to link it before or after review.
9. **Venue confirmation.** Confirm the 2027 page limit and blinding with the EuroMLSys chairs or the submission site, which are not yet published.

## 4. Reviewer-risk analysis
| Risk | Likelihood | Mitigation in v0.2 | Residual |
|---|---|---|---|
| "One device, two models, one runtime version: no generality" | High | Scoped in the abstract, in "What we do not claim" and in the limitations. Framed as a methodology plus a decomposition | Accept. It is a workshop-level contribution |
| "The allocator pool and restore beating recompute are known" | High | Labelled replications, with [PyTorchMem, MLX3350, Gao24, Yu25] cited. The claim is the quantification, detectability and safety half | Medium |
| "Negative results: you failed to build a controller" | Medium | Reframed as locating the risk, with the structural reason (outside-in signals) | Low–medium |
| "The Δ5 confound weakens the Qwen transfer" | Medium | Its own §8, the post-hoc gemma check, and the bound-vs-survival distinction | Medium. The reader must accept "untested" |
| "Many gates, no multiplicity correction" | Medium | Stated; presented as a decision programme | Medium |
| "Wide CIs with 3 seeds; Qwen ratios not estimable" | Medium | CIs reported with n; not-estimable cases stated | Medium |
| "Synthetic workloads and co-tenants" | Medium | Stated; public Mooncake traces used where possible | Medium |
| "Overlap with mzCache and LLMS" | Medium | Cited as the closest work, with the difference stated | Medium until they are read in full |
| "Stops are your own guards, not OS failures" | Medium | Defined explicitly (§2); no OOM claim | Low |
| Units (MB vs MiB) | Low | A convention statement was added | Low |
| Too long for 6 pages | Certain | Cut plan in §6 | Work remains |

## 5. Reproducibility checklist
| Item | Status |
|---|---|
| Protocols with frozen gates, committed before data | Yes (`docs/P4D*_PROTOCOL.md`, with amendments) |
| Frozen analysis-code hashes | Yes for P4-D2 to P4-D6 (`results/p4d*/frozen.json`); re-verified 2026-12-26 (42/42 for P4-D4 to P4-D6) |
| A single command regenerates every table and figure | Yes. `build_paper_a.py` reproduced them byte-identically on 2026-12-26 |
| Raw data committed | Yes (`results/p4d0` to `p4d6`) |
| Environment documented | Yes (`ENVIRONMENT.md`, `requirements.lock`) |
| Seeds documented | Yes (protocols) |
| Tests | 533 pass |
| Scrubbed public snapshot | `scripts/release/make_release.py`. The full-profile dry run on 2026-12-26 gave 18,665 files, 12 rewritten, 0 leaks |
| Hardware-dependent re-runs | Documented as needing the device and guards; not part of the artifact check |
| Git history | **Never publish.** The local history contains personal paths in historical logs (they are scrubbed in the release) |

## 6. Prioritised final revision tasks
1. **Confirm the venue (needs the project lead).** EuroMLSys 2027 by Feb 10, 2027, with EMDL 2027 as the backup.
2. **Cut to about 4,000 words:**
   - abstract to about 180 words;
   - §4 to one paragraph per design;
   - Table 1 and §8 into an appendix;
   - §9 recommendations into a box;
   - related work to about 400 words.
3. **Read mzCache, LLMS and KVSwap in full,** and adjust contributions (iii) and (v) if they overlap.
4. **LaTeX conversion,** the bibliography (`paper/paper_a_refs.bib`), authors and CCS.
5. **Fig. 2 relabel;** optional verification-controls table.
6. **AI-use disclosure and the licence holder line** (project lead).
7. **Final consistency pass:** every number against `CLAIMS_TABLE.md`, after the cuts.
8. **arXiv technical report** (optional; project lead): the full-length version, posted at or after submission if the venue allows it.
