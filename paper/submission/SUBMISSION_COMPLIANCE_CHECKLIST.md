# EuroMLSys 2027: submission compliance checklist (Paper A v0.3)

**Sources read on 2026-12-26:**
- https://euromlsys.eu/ (the official 2027 workshop page);
- https://2027.eurosys.org/cfp.html (the EuroSys main-conference CFP, for context only);
- https://2027.eurosys.org/workshop.html.

**Rules for this checklist:**
- Requirements were not inferred from earlier years.
- Anything the 2027 workshop page does not state is marked **UNVERIFIED**.
- The EuroSys main-conference rules (12 pages, SIGPLAN template, double-blind) are **not** assumed to apply to the workshop.

## Requirements

| Requirement | 2027 workshop page says | Status | Paper A v0.3 | Action |
|---|---|---|---|---|
| Paper deadline | "February 10, 2027 (23:59 AoE)" | **VERIFIED** | — | Plan for 10 Feb 2027 AoE |
| Abstract registration | Not stated | UNVERIFIED | — | Check the submission site once it is announced |
| Notification / final paper | 2 Mar 2027 / 20 Mar 2027 | VERIFIED | — | — |
| Workshop date | "April 19, 2027 (full-day workshop)". The same page also says "April 19–23" | VERIFIED, with an internal inconsistency on the page | — | — |
| Page limit | Not stated | **UNVERIFIED** | About 4,840 words including the abstract and tables, plus 4 figures and 51 references. Estimated 7–7.5 two-column pages before references (no PDF could be built) | **Decision:** if the limit turns out to be 6 pages, cut about 700 words (cut plan in `reports/PAPER_A_V03_SUBMISSION_READINESS.md` §2) |
| Template / format | Not stated | **UNVERIFIED** | Markdown only; no LaTeX template applied | Typeset when the CFP or submission site names a template |
| Anonymity | Not stated. The page says EuroMLSys "follows the policies of EuroSys and the ACM" | **UNVERIFIED** | Prepared anonymised: author and artifact placeholders, no self-identifying text (checked by grep for institution, tool-vendor and repository names) | Keep anonymised until confirmed |
| AI-use disclosure | "any use of AI tools (such as ChatGPT) in preparing a manuscript must be appropriately disclosed in the submission" | **VERIFIED** (format not stated) | Placeholder in the manuscript; draft in `AI_USE_DISCLOSURE_DRAFT.md` | **Decision:** the project lead finalises the text |
| Artifact / reproducibility | Not stated (appears only as a topic) | UNVERIFIED | Artifact section in the manuscript; CPU-only regeneration; release tool ready | Decide whether to link an anonymised artifact |
| Submission system | Not stated; no link on the page | UNVERIFIED | — | Check again closer to the deadline |
| Dual submission | Not stated on the workshop page | UNVERIFIED | Not under submission elsewhere, to our knowledge | **Decision:** arXiv posting timing |
| Publication | "Accepted papers will be published in the ACM Digital Library (optionally the authors can opt out)" | VERIFIED | — | **Decision:** opt in or out |
| In-person presentation | "One author of each accepted paper will be required to attend the workshop and present the paper, for this to be included in the proceedings" | VERIFIED | — | **Decision:** who can travel to Rabat |
| Policies | "follows the policies of EuroSys and the ACM, including those concerning authorship, peer review, plagiarism, and conflicts of interest" | VERIFIED (general) | ACM authorship policy not fetched | Read the ACM authorship and AI policy before submission |

## Content compliance, checked locally

| Item | Status |
|---|---|
| Every number traceable to committed evidence | Yes: `CLAIM_EVIDENCE_MATRIX.md`, plus an automated check that every number in v0.3 appears in the verified v0.2 or is listed there as new with its source |
| Every citation resolves | Yes: 51 cited keys, 0 missing (`refs.bib` holds only cited entries) |
| No fabricated references | Each entry carries a URL. The four closest works were read in full text, and their venues were corrected (KVSwap: arXiv only) |
| No projected event described as observed | Checked: §2 defines the event types; the abstract, §4.5 and the limitations restate them |
| Limitations in the main body | Yes (§5); none moved to supplementary material |
| Authors, affiliations, funding, copyright | Placeholders only; none invented |
| Personal data, home paths, git history | None in the package (privacy scan clean) |
