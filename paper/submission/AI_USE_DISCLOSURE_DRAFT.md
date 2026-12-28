# AI-use disclosure: DRAFT for the project lead

**Status:** draft. The project lead must check every statement against what actually happened, edit it, and approve it before submission. Nothing here has been submitted.

**Venue requirement (verified 2026-12-26).** The EuroMLSys 2027 page (https://euromlsys.eu/), under "Policy on the use of AI tools", says: "any use of AI tools (such as ChatGPT) in preparing a manuscript must be appropriately disclosed in the submission." It gives no required format or location.

**Status of the ACM policy.** The EuroSys 2027 CFP links ACM's authorship policy (https://www.acm.org/publications/policies/new-acm-policy-on-authorship). It was **not fetched**, and its exact wording is **UNVERIFIED**. Read it before finalising.

---

## Suggested text, for an acknowledgments or disclosure paragraph

> *Use of AI tools.* An AI assistant (Anthropic's Claude, used through Claude Code) was used extensively in this work. Under the authors' direction, it:
> - wrote and modified experiment, analysis and figure-generation code;
> - ran experiments within pre-registered protocols and safety limits that the authors approved;
> - drafted and revised protocols, reports and the text of this manuscript;
> - searched for and summarised related work.
>
> The authors set the research questions, approved every protocol and freeze before primary data, and approved each experimental phase. They are responsible for all content. Every number in the paper is regenerated from committed raw results by a script that verifies the hashes of the frozen analysis code. Citations were checked against the sources, and the closest prior work was read in full text. No AI tool is an author.

## Facts the project lead must confirm or correct

1. **Code:** the scope of AI involvement in experiment and analysis code. The repository history shows AI co-authorship trailers on commits.
2. **Running experiments:** whether "ran experiments" is accurate. Device runs were started by the assistant after the authors approved each phase.
3. **Writing:** whether the manuscript text is AI-drafted with human revision, or the reverse.
4. **Related work:** whether the summaries in the paper were verified by a human reader. The full-text reads of mzCache, LLMS, KVSwap and SiliconBench were done by AI agents (see `reports/PAPER_A_DEEP_PRIOR_ART_REVIEW.md`).
5. **Other tools:** whether any other AI tools were used, for example for figures, editing or translation.
6. **Placement:** whether ACM's policy requires the disclosure in a specific place, such as the acknowledgments section (UNVERIFIED).

## Do not

- Do not list an AI system as an author.
- Do not include personal identifiers in the anonymised submission version. Under double-blind review, which is UNVERIFIED for this workshop, the disclosure must not reveal the authors.
