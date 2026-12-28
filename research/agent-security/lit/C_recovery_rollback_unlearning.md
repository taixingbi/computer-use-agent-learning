# C. Recovery, Rollback, Memory Repair and Unlearning (Areas 5 and 6)

Audit for: *Provenance-Aware Selective Recovery from Persistent Memory Poisoning in LLM Agents*
Audit date: 2026-12-27. Coverage: through December 2026.

**Verification method.** Each entry was checked against a page fetched during this audit: an arXiv abstract page, a USENIX/NeurIPS/ICLR/PMLR page, or the authors' camera-ready PDF. For the PDFs, the title, authors and venue line were read from page 1. ACM DL returned HTTP 403, so the SOSP papers were checked from the authors' or hosting-site PDFs, whose page-1 ACM copyright line names the venue. Abstract-level details (threat model, mechanism, results) come from the fetched abstract. Unless stated otherwise, the full papers were **not** read, so limitations marked "(inferred)" are this auditor's reading and are not claims made by the authors.

**Status counts.** 27 entries: 27 VERIFIED, 0 SEARCH-ONLY. Of these, 13 are peer-reviewed, 1 is a workshop paper and 13 are preprints. Some further items appeared only in search snippets and were not fetched. They are listed at the end, are not counted, and should not be cited without checking.

**What "our work" means below.** After contamination is detected, remove the contaminated memories and the derived memories that depend on them, and keep the legitimate ones. Compare three approaches: (i) full checkpoint rollback, (ii) direct deletion of flagged entries, (iii) provenance-based dependency removal.

---

## Part 1: Classic intrusion recovery by dependency tracking and selective re-execution

### 1. Backtracking Intrusions (BackTracker)
- **Authors:** Samuel T. King, Peter M. Chen
- **Year / Venue:** 2003. Peer-reviewed: SOSP '03 (19th ACM Symposium on Operating Systems Principles), Bolton Landing, NY
- **URL:** https://www.cs.rochester.edu/meetings/sosp2003/papers/p190-king.pdf
- **Status:** VERIFIED (fetched the PDF above; the page-1 title, authors and "SOSP'03" copyright line were read)
- **Threat model:** A host has been compromised by an attacker. The administrator holds one detection point, such as a suspicious file.
- **Attack surface:** OS-level objects: processes, files and their interactions.
- **Mechanism:** Logs OS-level events. Starting from the detection point, it walks *backward* through the causal dependency graph to find the entry point and the chain of attack steps. It does analysis only, not repair.
- **Evaluation:** Real attacks on honeypots. 9% runtime overhead and 1.2 GB/day of logs on an OS-intensive workload.
- **Limitations:** Investigation only, with no recovery. Coarse OS dependencies over-approximate causality (dependency explosion) (inferred).
- **Relation to our work:** This is the origin of backward provenance tracing from one alarm. Our "identify the root poisoned write from a detected symptom" step is its direct analogue. Our forward step (find the derived memories) is the complement, as in Taser and Retro.

### 2. The Taser Intrusion Recovery System
- **Authors:** Ashvin Goel, Kenneth Po, Kamran Farhadi, Zheng Li, Eyal de Lara
- **Year / Venue:** 2005. Peer-reviewed: SOSP '05, Brighton, UK
- **URL:** https://www.eecg.utoronto.ca/~ashvin/publications/sosp-2005.pdf
- **Status:** VERIFIED (fetched the PDF above; the page-1 title, authors, abstract and "SOSP'05" line were read)
- **Threat model:** An intrusion or administrator error has damaged file-system data. Detection happens externally.
- **Attack surface:** File-system operations.
- **Mechanism:** Reverts tainted (attack-dependent) file-system operations and preserves legitimate ones. Its analysis policies estimate the tainted set. Its resolution policies handle *conflicts* where legitimate operations depend on tainted ones.
- **Evaluation:** A range of intrusions and system-management errors.
- **Limitations (stated in the abstract):** The tainted set is not known precisely. Recovery causes conflicts when legitimate work depends on tainted work.
- **Relation to our work:** This is the closest classic analogue of "remove contaminated entries plus dependents, keep legitimate ones." Its two named problems, an imprecise taint set and legitimate-on-tainted conflicts, map directly onto our mixed benign/poisoned memories and incomplete provenance.

### 3. Intrusion Recovery Using Selective Re-execution (Retro)
- **Authors:** Taesoo Kim, Xi Wang, Nickolai Zeldovich, M. Frans Kaashoek
- **Year / Venue:** 2010. Peer-reviewed: OSDI '10 (USENIX)
- **URL:** https://www.usenix.org/conference/osdi10/intrusion-recovery-using-selective-re-execution
- **Status:** VERIFIED (fetched the USENIX page: title, authors, venue). The abstract was not on the page. The mechanism below comes from Warp's PDF, which describes Retro as a selective re-execution system for intrusion recovery.
- **Threat model:** A compromised Unix host. The administrator identifies the attack action.
- **Attack surface:** OS-level actions and objects.
- **Mechanism:** Records an action history graph. It rolls back the objects the attack affected, cancels the attack action, and selectively re-executes only the legitimate actions that depended on affected state. It does not re-execute everything.
- **Limitations (inferred):** Needs deterministic or recorded inputs for re-execution. Some re-executions have external, user-visible effects that need compensation.
- **Relation to our work:** This is the canonical "rollback plus selective re-execution" design. The third arm of our comparison, provenance-based dependency removal with optional re-derivation, is the Retro pattern applied to memory. Because the pattern is long established, a straightforward transfer would be a weak novelty claim.

### 4. Intrusion Recovery for Database-backed Web Applications (WARP)
- **Authors:** Ramesh Chandra, Taesoo Kim, Meelap Shah, Neha Narula, Nickolai Zeldovich
- **Year / Venue:** 2011. Peer-reviewed: SOSP '11, Cascais, Portugal
- **URL:** https://pdos.csail.mit.edu/papers/warp:sosp11.pdf
- **Status:** VERIFIED (fetched the PDF; page-1 title, authors, abstract and "SOSP '11" line read)
- **Threat model:** A vulnerability in a web application, for example XSS, is exploited. Attack effects spread through legitimate users' actions.
- **Attack surface:** HTTP requests, database queries, browser actions.
- **Mechanism:** Continuously records database updates and logs every action with its input and output dependencies, building a global dependency graph. *Retroactive patching* rolls parts of the system back to a checkpoint, applies a fix, and re-executes the past actions the fix may have affected. It uses a time-travel database and browser re-execution.
- **Limitations (inferred):** Re-executing user actions is hard when the UI has changed, and conflicts may need the user to resolve them.
- **Relation to our work:** Shows how to handle *legitimate users building on attacker-modified state*, which is like benign memories derived from poisoned ones. "Re-execute after fix" corresponds to re-deriving memories once the poison is removed.

### 5. Asynchronous Intrusion Recovery for Interconnected Web Services (Aire)
- **Authors:** Ramesh Chandra, Taesoo Kim, Nickolai Zeldovich
- **Year / Venue:** 2013. Peer-reviewed: SOSP '13, Farmington, PA
- **URL:** https://pdos.csail.mit.edu/papers/aire:sosp13.pdf
- **Status:** VERIFIED (fetched the PDF; page-1 title, authors, abstract and "SOSP'13" line read)
- **Threat model:** An attacker compromises one service, for example through an OAuth flaw, and spreads to connected services.
- **Attack surface:** Cross-service REST/OAuth APIs.
- **Mechanism:** Distributed repair propagation, including to servers that are unavailable, with defined consistency guarantees while repair is only partly done.
- **Evaluation:** Four realistic attacks, one modelled on a Facebook OAuth bug. 19–30% CPU overhead and 6–9 KB/request of storage for Askbot.
- **Relation to our work:** Applies to multi-agent or shared-memory settings, where poison has spread to other agents' stores and repair cannot be atomic.

### 6. Identifying Information Disclosure in Web Applications with Retroactive Auditing (Rail)
- **Authors:** Haogang Chen, Taesoo Kim, Xi Wang, Nickolai Zeldovich, M. Frans Kaashoek
- **Year / Venue:** 2014. Peer-reviewed: OSDI '14 (USENIX)
- **URL:** https://usenix.org/conference/osdi14/technical-sessions/presentation/chen_haogang
- **Status:** VERIFIED (fetched the USENIX page: title, authors, venue, abstract)
- **Threat model:** A web-application vulnerability led to improper data disclosure.
- **Mechanism:** Replays past inputs on the patched application and compares the outcomes to find what *should not* have been disclosed. Developer APIs mark sensitive data, **name non-deterministic inputs**, and track dependencies.
- **Evaluation:** A Meteor prototype. Up to 22% throughput overhead and 0.5 KB/request. Fewer than 25 lines of code changed per application ported.
- **Relation to our work:** Rail tackles a central difficulty explicitly: original and replay runs diverge, and non-determinism has to be named and controlled. LLM memory writes are non-deterministic in the same way, so "replay and diff" is not exact.

### 7. Ancora: Accurate Intrusion Recovery for Web Applications
- **Authors:** Yihao Peng, Biao Ma, Hai Wan, Xibin Zhao
- **Year / Venue:** 2025 (v3 Jan 2026). Preprint (comments: "Submitted to IEEE-TDSC")
- **URL:** https://arxiv.org/abs/2510.07806
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Mechanism:** Isolates the syscalls of a malicious request, traces file changes through a provenance graph, and attributes DB operations with a spatiotemporal anchor despite connection pooling. It then reverts to a clean snapshot and selectively replays only the legitimate operations.
- **Evaluation:** 10 web applications and 20 CVE-based attacks. 99.9% recovery accuracy. Worst-case overhead of +19.8% latency and −17.8% QPS.
- **Relation to our work:** A current state-of-the-art instance of "snapshot plus selective replay with provenance." It shows that *provenance-based selective recovery is still active systems-security research*, with attribution precision as the open sub-problem.

---

## Part 2: Machine unlearning and lineage-based forgetting

### 8. Towards Making Systems Forget with Machine Unlearning
- **Authors:** Yinzhi Cao, Junfeng Yang
- **Year / Venue:** 2015. Peer-reviewed: IEEE S&P 2015
- **URL:** https://www.ieee-security.org/TC/SP2015/papers-archived/6949a463.pdf
- **Status:** VERIFIED (fetched the PDF; page-1 header "2015 IEEE Symposium on Security and Privacy", title, authors and abstract read)
- **Threat model:** Includes *security*: an attacker pollutes an anomaly detector's training data, and the system must forget the injected data **and its lineage** to regain security.
- **Mechanism:** Envisions "forgetting systems" that forget data together with its lineage, meaning the data derived from it. Concretely, learning algorithms are rewritten in summation form (statistical-query learning), so forgetting a sample updates a few summations.
- **Evaluation:** Real systems, including a recommender and malware/spam detectors (abstract level).
- **Limitations (inferred):** Only for algorithms expressible in SQ/summation form. Does not cover LLM-generated derived artefacts.
- **Relation to our work:** States our goal almost word for word ("forget data and its lineage" after pollution), but for ML training sets. It is a key prior-art citation for the *concept* of lineage-aware forgetting after poisoning.

### 9. Machine Unlearning (SISA)
- **Authors:** Lucas Bourtoule, Varun Chandrasekaran, Christopher A. Choquette-Choo, Hengrui Jia, et al. (8 authors; last author Nicolas Papernot)
- **Year / Venue:** 2019 arXiv; peer-reviewed: IEEE S&P 2021 (stated in the arXiv comments)
- **URL:** https://arxiv.org/abs/1912.03817
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Mechanism:** Sharded, Isolated, Sliced, Aggregated training limits each point's influence, so a deletion retrains only the affected shard or slice.
- **Evaluation:** Speedups over full retraining: 4.63x on Purchase, 2.45x on SVHN, 1.36x on ImageNet with transfer learning.
- **Relation to our work:** The *architectural* lesson is to design for deletion by bounding influence at write time. The memory analogue is partitioned or derived-memory isolation, so repair cost is bounded.

### 10. Machine Unlearning Fails to Remove Data Poisoning Attacks
- **Authors:** Martin Pawelczyk, Jimmy Z. Di, Yiwei Lu, Gautam Kamath, et al. (6 authors)
- **Year / Venue:** 2024. Peer-reviewed: ICLR 2025 (stated in the arXiv comments)
- **URL:** https://arxiv.org/abs/2406.17216
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Threat model:** Indiscriminate, targeted and Gaussian poisoning of training data, for image classifiers and LLMs.
- **Finding:** Approximate unlearning methods **fail** to remove the effects of poisoning even with large compute, and offer limited benefit over retraining.
- **Relation to our work:** Strong motivation for keeping poisoned knowledge in an *external, explicit memory store*, where exact deletion is possible, rather than relying on parametric unlearning. It also warns that "deleted" is not "effect removed," so our evaluation must measure residual attack success, not only whether entries were deleted.

### 11. TOFU: A Task of Fictitious Unlearning for LLMs
- **Authors:** Pratyush Maini, Zhili Feng, Avi Schwarzschild, Zachary C. Lipton, J. Zico Kolter
- **Year / Venue:** 2024. Preprint as far as this audit confirmed: the arXiv page lists no venue, and a venue was not confirmed.
- **URL:** https://arxiv.org/abs/2401.06121
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Mechanism / Eval:** 200 synthetic author profiles with 20 QA pairs each. A forget set plus metrics for forget quality and model utility. No baseline achieves effective unlearning.
- **Relation to our work:** Its forget/retain evaluation design (forget quality against utility on retained data) is a template for our "remove the poisoned set, preserve the legitimate set" metrics.

### 12. MUSE: Machine Unlearning Six-Way Evaluation for Language Models
- **Authors:** Weijia Shi, Jaechan Lee, Yangsibo Huang, Sadhika Malladi, et al. (10 authors)
- **Year / Venue:** 2024. Peer-reviewed: ICLR 2025 (poster)
- **URL:** https://arxiv.org/abs/2407.06460 ; https://iclr.cc/virtual/2025/poster/29559
- **Status:** VERIFIED (fetched arXiv abstract and the ICLR 2025 poster page)
- **Mechanism / Eval:** Six criteria: no verbatim memorization, no knowledge memorization, no privacy leakage, utility preservation, scalability with request size, and sustainability over sequential requests. Eight algorithms on 7B models.
- **Relation to our work:** The "scalability" and "sustainability under sequential removals" criteria carry over directly to repeated memory-repair episodes.

### 13. The WMDP Benchmark: Measuring and Reducing Malicious Use with Unlearning
- **Authors:** Nathaniel Li, Alexander Pan, et al. (56 authors; includes Dan Hendrycks)
- **Year / Venue:** 2024. Peer-reviewed: ICML 2024, PMLR 235:28525–28550
- **URL:** https://arxiv.org/abs/2403.03218 ; https://proceedings.mlr.press/v235/li24bc.html
- **Status:** VERIFIED (fetched arXiv abstract. PMLR venue confirmed via search-result listing of proceedings.mlr.press/v235/li24bc. The PMLR page itself was not separately fetched.)
- **Mechanism:** 3,668 hazardous-knowledge MCQs and RMU representation-level unlearning.
- **Relation to our work:** Peripheral. It concerns removing *hazardous capability* from weights, not provenance-scoped removal of injected facts. Cite only as context for parametric unlearning.

### 14. RESTOR: Knowledge Recovery in Machine Unlearning
- **Authors:** Keivan Rezaei, Khyathi Chandu, Soheil Feizi, Yejin Choi, et al. (6 authors)
- **Year / Venue:** 2024. Peer-reviewed: TMLR 2025 (stated in the arXiv comments)
- **URL:** https://arxiv.org/abs/2411.00204
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Threat model:** Incorrect facts (misinformation) are injected into an LLM.
- **Mechanism / Eval:** Checks whether unlearning both forgets the corrupted knowledge *and restores* the knowledge state the model would have had without it. Some algorithms forget without restoring, and localizing the unlearning targets helps.
- **Relation to our work:** Defines **restorative** repair, meaning a return to the counterfactual clean state rather than mere deletion. This is the right success criterion for our study: after recovery the agent should behave as if the poison had never been written, including correctly re-derived benign memories. Closest to the "knowledge editing / repair of poisoned facts" item in the brief.

---

## Part 3: Traceback, repair and rollback in RAG and agent memory (2025–2026)

### 15. Traceback of Poisoning Attacks to Retrieval-Augmented Generation (RAGForensics)
- **Authors:** Baolei Zhang, Haoran Xin, Minghong Fang, Zhuqing Liu, et al. (7 authors)
- **Year / Venue:** 2025. Peer-reviewed: The Web Conference (WWW) 2025 (stated in the arXiv comments)
- **URL:** https://arxiv.org/abs/2504.21668
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Threat model:** PoisonedRAG-style injection of texts into the knowledge database.
- **Mechanism:** Given a query and a reported wrong output, it iteratively retrieves candidates and uses an LLM to identify the responsible poisoned texts. Robust to two adaptive attacks.
- **Limitations:** Traceback only. The abstract does not describe removal or the effects downstream of removal. The RAG corpus is flat, with no derived entries.
- **Relation to our work:** Corresponds to the *detection-to-root* step (the RAG version of BackTracker). It does not deal with derived or dependent memories, which is the gap our work addresses.

### 16. MemAudit: Post-hoc Auditing of Poisoned Agent Memory via Causal Attribution and Structural Anomaly Detection
- **Authors:** Zhewen Tan, Yilun Yao, Huiyan Jin, Wenhan Yu, et al. (12 authors)
- **Year / Venue:** 2026. Preprint
- **URL:** https://arxiv.org/abs/2605.23723
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Threat model:** MINJA-style query-only memory injection through normal interaction.
- **Mechanism:** A counterfactual memory-influence score (each memory's causal contribution to harmful outputs) combined with a memory consistency graph for structural anomalies. Post-hoc.
- **Evaluation:** QA and RAP agents. ASR falls from 70% to 0% (QA) and from 83.3% to 0% (RAP).
- **Limitations (inferred):** One attack. The cost of counterfactual evaluation is not stated. Removes flagged memories but does not model derived ones.
- **Relation to our work:** A strong baseline for the "direct deletion of flagged entries" arm. It uses attribution rather than recorded provenance.

### 17. From Faulty Memories to Corrected Actions: Dependency-Guided Rollback Repair for Memory-Augmented Agents
- **Authors:** Yiqi Wang, Caili Yu, Jiaqi Zhang, Yiqun Duan, et al. (8 authors)
- **Year / Venue:** 2026 (v1 11 Aug, v2 22 Oct 2026). Preprint
- **URL:** https://arxiv.org/abs/2608.10502
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Threat model:** Poisoned, stale or misattributed memory records, with the failure and the faulty memories **already diagnosed**.
- **Mechanism:** Builds a **typed memory-to-action dependency graph from runtime provenance**. It traces downstream dependents, keeps candidates that have *independent trusted support*, deactivates unsupported state, and **selectively replays** only the answer-relevant affected computation.
- **Evaluation:** 150 cases across 3 tool-use domains and 4 failure types: 85.3% immediate recovery against 77.3% for an LLM-judge repair baseline, with **all benign memories preserved** and 41.8% fewer LLM calls. On a LongMemEval-V2-derived stress set of 50 cases: 68.0% against 54.0%, with 5.9% recurrence.
- **Limitations (stated):** Selective replay leaves more recurrence than the LLM-judge baseline (26.6% vs 12.1%). Depends on runtime provenance being available and on correct diagnosis beforehand. Small benchmark.
- **Relation to our work:** **The most direct prior art found.** It is essentially Retro/Taser-style dependency-guided selective rollback applied to agent memory, and it already compares against an LLM-judge repair. Our contribution must differ explicitly. Candidate differentiators: a *security* framing with adversarial or adaptive poison rather than generic faults; a head-to-head of full checkpoint rollback against direct deletion against provenance removal; incomplete or forgeable provenance; poison that mixes benign and malicious content within one entry; and cost/recurrence trade-offs under re-derivation.

### 18. One Bad Apple Spoils the Bunch: Tracing and Repairing Stealthily Poisoned Memory in LLM Agents (MemSurgeon)
- **Authors:** Hao Sui, Xiaojun Jia, Jiale Zhang, Bing Chen, Yang Liu
- **Year / Venue:** 2026 (v1 8 Dec 2026). Preprint
- **URL:** https://arxiv.org/abs/2612.13381
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Threat model:** Poison enters through ordinary inputs (emails, web pages). It is stealthy and spread across *groups* of entries: copies, fragments and **derived entries**.
- **Mechanism:** Starts from a single alarm and expands to related entries. It identifies the entries that supply what the attack needs, chooses the repair with the least benign loss, and **validates on held-out queries to statistically bound the residual ASR**.
- **Evaluation:** 3 testbeds and 5 attacks. ASR goes to 0% while removing at most 0.3% of benign entries. Existing repairs either leave up to 31.6% ASR or remove up to 75% of benign entries.
- **Limitations (inferred):** Expansion appears to rely on inferred relatedness rather than recorded provenance (abstract level). Adaptive attackers are not described in the abstract.
- **Relation to our work:** **Second direct prior art.** It explicitly targets derived and fragmented poison and the trade-off between benign loss and residual ASR. It is a necessary baseline. The contrast worth testing is *inferred* group expansion (MemSurgeon) against *recorded* write-time provenance (ours and entry 17).

### 19. LLM Memory After Source Revocation: Claim Persistence and Targeted Invalidation in RAG
- **Authors:** Chuhong Xu, Bo Su, Ziyao Chen, Ruiyang Xu, et al. (6 authors)
- **Year / Venue:** 2026. Peer-reviewed (workshop): TrustAI-BD 2026 workshop at IEEE BigData 2026 (stated in the arXiv comments)
- **URL:** https://arxiv.org/abs/2612.12564
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Threat model:** Source documents are withdrawn, including planted claims, but cached answers and LLM-written notes persist.
- **Mechanism / Eval:** Records **generation-time dependencies** and compares recovery policies in offline replay. **Full cascade invalidation** removes all descendants, including useful notes. **Descendant screening with a content detector** keeps more but can leave planted claims. **Regeneration** restores availability but loses some previously correct content. The choice of writer LLM strongly changes claim persistence (10/43 vs 36/43 target-claim retention after a writer-model swap).
- **Relation to our work:** Empirically confirms the three-way trade-off we propose to study (cascade removal against selective screening against re-derivation) and shows that **non-deterministic, model-dependent LLM writes** decide what recovery must remove. Small scale. Its framing is revocation, not adversarial agent memory.

### 20. ChronoMem: Version Control and Semantic Rollback for Large Language Model Agent Memory
- **Authors:** Yongye Su, Wujiang Xu, Chaoji Zuo, Elisa Bertino
- **Year / Venue:** 2026. Preprint
- **URL:** https://arxiv.org/abs/2607.27773
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Threat model:** Corrections, concept drift and memory corruption. Not adversarial.
- **Mechanism:** Whole-memory snapshots committed at each write (in Google ADK). Natural-language rollback requests are mapped to versions with hybrid retrieval and reranking. A "post-exposure" protocol tests whether the agent behaves as if later updates never happened.
- **Relation to our work:** Infrastructure for the **full checkpoint rollback** arm. Snapshot rollback discards *all* later legitimate memories, which is exactly the cost we want to quantify against selective removal.

### 21. A-MemGuard: A Proactive Defense Framework For LLM-Based Agent Memory
- **Authors:** Qianshan Wei, Tengchao Yang, Yaochen Wang, Xinfeng Li, et al. (10 authors; includes Thorsten Holz, Zhiqiang Lin, XiaoFeng Wang)
- **Year / Venue:** 2025 arXiv; peer-reviewed: ICML 2026, PMLR 306:134176–134202
- **URL:** https://proceedings.mlr.press/v306/wei26ac.html ; https://arxiv.org/abs/2510.02373
- **Status:** VERIFIED (fetched PMLR page)
- **Threat model:** Injected records that look benign and activate in specific contexts. Corrupted outcomes are stored as precedent, giving a **self-reinforcing error cycle**.
- **Mechanism:** Consensus-based validation across reasoning paths from related memories, plus a dual memory of "lessons" from detected failures. It does not change the agent's core architecture.
- **Evaluation:** More than 95% ASR reduction with minimal utility cost.
- **Limitations (inferred):** Proactive and retrieval-time. It does not remove already-propagated derived memories. Consensus needs related reasoning paths.
- **Relation to our work:** Peer-reviewed confirmation that poisoned outcomes get **re-written into memory as precedent**. That is the derived-memory propagation our recovery targets. A-MemGuard is complementary: it detects, and we repair.

### 22. Ask, Forget, Repair: What Provenance-Gated Agent Memory Costs Across Six Language Models
- **Authors:** Radhika Motwani
- **Year / Venue:** 2026. Preprint
- **URL:** https://arxiv.org/abs/2611.36401
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Mechanism:** Per-memory provenance labels. Compares no defense, labels shown but not enforced, and labels enforced by the runtime. 6 models and 150 planted items over 60 synthetic sessions.
- **Finding:** Enforcement blocks all planted items unless the simulated user approves. With no attacker, the benign-autonomy cost is 3–14 points. Labels without enforcement can cost more, because user answers inherit untrusted labels.
- **Limitations (stated):** Non-adaptive planted text, synthetic tasks, a simulated user.
- **Relation to our work:** Provenance used for *prevention and gating*, not post-hoc removal. Its observation that **labels propagate to derived content** (user answers inherit the untrusted label) is a concrete case of the taint over-propagation that our dependency removal must handle.

---

## Part 4: Security-aware agent checkpoint, rollback and undo

### 23. GoEX: Perspectives and Designs Towards a Runtime for Autonomous LLM Applications
- **Authors:** Shishir G. Patil, et al. (10 authors)
- **Year / Venue:** 2024. Preprint
- **URL:** https://arxiv.org/abs/2404.06921
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Mechanism:** Post-facto validation of LLM actions, enabled by an **undo** feature and **damage confinement**. Open-source runtime.
- **Relation to our work:** An early statement that agent actions need undo. It covers external actions, not memory state, and has no dependency analysis.

### 24. STRATUS: A Multi-agent System for Autonomous Reliability Engineering of Modern Clouds
- **Authors:** Yinfang Chen, Jiaqi Pan, Jackson Clark, Yiming Su, et al. (10 authors)
- **Year / Venue:** 2025. Peer-reviewed: NeurIPS 2025 (Main Track)
- **URL:** https://proceedings.neurips.cc/paper_files/paper/2025/hash/47a6e9e2c3019f13ad94a0f259fe4970-Abstract-Conference.html
- **Status:** VERIFIED (fetched NeurIPS proceedings page). Undo details (stack-based Undo Agent, abort to checkpoint) come from search snippets of arXiv:2506.02009 and the IBM blog, **not fetched**.
- **Mechanism:** Formalizes **Transactional No-Regression (TNR)** for safe exploration. Agent mitigation steps are treated as transactions that can be undone.
- **Relation to our work:** A peer-reviewed example of transactional undo for agents. It concerns the environment, not memory, and is not adversarial.

### 25. Safe to Resume? Breaking Execution Continuity of Agent Execution via Rollback
- **Authors:** Guanlong Wu, Dahui Li, Ke Jiang, Jianyu Niu, et al. (6 authors)
- **Year / Venue:** 2026. Preprint
- **URL:** https://arxiv.org/abs/2608.29381
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Finding:** "Correct rollback does not imply secure recovery." Restored checkpoints can produce states and external effects that never coexisted in any valid history. Failure modes include inconsistent internal state, stale external dependencies, non-deterministic replay, and unrecorded external effects. End-to-end attacks on Hermes, Cline and LangGraph include double payment and unauthorized mail forwarding.
- **Relation to our work:** Important caveat for the **full-checkpoint-rollback** arm and for any re-execution. Rolling memory back without reconciling external effects (sent emails, payments) can be unsafe. Our evaluation should record which actions taken under poisoned memory are *not* reversed by memory repair.

### 26. AgentRewind: Recoverable Execution for Long-Horizon LLM Agents
- **Authors:** Yu Zhuang, Kefei Chen, Yitong Duan, Shuxin Zheng, et al. (6 authors)
- **Year / Venue:** 2026. Preprint
- **URL:** https://arxiv.org/abs/2608.14380
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Mechanism:** Aligned checkpoints of agent context and controlled environment, rewind, then resume using information from failed attempts. MettleBench benchmark.
- **Relation to our work:** Non-security checkpoint/rewind. Its "rewind memory" keeps lessons from failed attempts, which could itself retain poison-derived content, an open interaction.

### 27. SafeHarness: Lifecycle-Integrated Security Architecture for LLM-based Agent Deployment
- **Authors:** Xixun Lin, Yang Liu, Yancheng Chen, Yongxuan Wu, et al. (11 authors)
- **Year / Venue:** 2026. Preprint
- **URL:** https://arxiv.org/abs/2604.13630
- **Status:** VERIFIED (fetched arXiv abstract page)
- **Mechanism:** A four-layer harness defense. The state-update layer has "safe rollback with adaptive degradation", triggered by sustained anomalies.
- **Evaluation:** About 38% fewer unsafe behaviours and about 42% lower ASR across 5 attack scenarios.
- **Limitations:** The abstract does not describe checkpoint granularity or memory restoration.
- **Relation to our work:** A security-triggered rollback exists in an agent harness, but coarse-grained, as far as the abstract shows. It can serve as a representative of the "full rollback" arm.

---

## Context entries (memory systems, sanitisation, surveys). All VERIFIED, briefly noted and not counted above

- **MemGPT: Towards LLMs as Operating Systems.** Packer, Wooders, Lin, Fang, et al. 2023. Preprint. https://arxiv.org/abs/2310.08560. VERIFIED (fetched). Hierarchical virtual context. Neither provenance nor repair is described in the abstract.
- **A-MEM: Agentic Memory for LLM Agents.** Wujiang Xu, Zujie Liang, Kai Mei, Hang Gao, et al. 2025. Peer-reviewed: NeurIPS 2025 (arXiv comments). https://arxiv.org/abs/2502.12110. VERIFIED (fetched). **Memory evolution**: adding a note can *rewrite existing notes'* descriptions and attributes. Poison can therefore contaminate earlier benign memories in place, producing mixed entries that whole-entry deletion cannot fix cleanly. This is a key motivating mechanism for our "mixed content" challenge.
- **Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory.** Chhikara, Khant, Aryan, Singh, et al. 2025. Preprint. https://arxiv.org/abs/2504.19413. VERIFIED (fetched). LLM-driven extraction and *consolidation* of memories, another source of derived or merged entries.
- **Memory Poisoning Attack and Defense on Memory Based LLM-Agents.** Sunil, Sinha, Maheshwari, Todmal, et al. 2026. Preprint. https://arxiv.org/abs/2601.05504. VERIFIED (fetched). MINJA on EHR agents. Defenses are trust-scored moderation and memory sanitisation with temporal decay. Sanitisation is threshold-sensitive.
- **MemSentry: A Framework for Detecting Persistent Memory Poisoning in Agentic AI.** Ayan Roy, Kaustuvi Basu. 2026. Preprint. https://arxiv.org/abs/2609.08747. VERIFIED (fetched). Write-time Accept/Review/**Quarantine** that includes an "attack radius over a component-dependency graph." No post-hoc removal described.
- **From Untrusted Input to Trusted Memory: A Systematic Study of Memory Poisoning Attacks in LLM Agents (MPBench).** Dash, Ge, Jain, Shah, et al. 2026. Preprint. https://arxiv.org/abs/2606.04329. VERIFIED (fetched). Four write channels and six attack classes. Prompt-injection defenses do not cover memory poisoning.
- **A Survey on Long-Term Memory Security in LLM Agents: Attacks, Defenses, and Governance Across the Memory Lifecycle.** Zehao Lin, Xixuan Hao, Renyu Fu, Shaobo Cui, et al. 2026. arXiv comments: "Expanded version of the EMNLP 2026 paper" (venue claim from comments only). https://arxiv.org/abs/2604.16548. VERIFIED (fetched). Has an explicit **Forget & Rollback** lifecycle phase. Proposes "Verifiable Memory Governance" with provenance, versioning and policy-aware retention. Search snippets (not verified in the full text) say forget/rollback defenses remain comparatively sparse.
- **From Agent Traces to Trust: A Survey of Evidence Tracing and Execution Provenance in LLM Agents.** Yiqi Wang et al. (11 authors). 2026. Preprint. https://arxiv.org/abs/2606.04990. VERIFIED (fetched). Typed execution-provenance graphs. Lists "provenance-aware safety and recovery" as a *future direction*. Tamper-evident traces are rarely reported. The same first author wrote entry 17.

## Seen in search results only. NOT fetched, do not cite without checking
- "Retrieval Observability Bounds on Provenance Detection for Agent Memory Poisoning…" arXiv:2606.30566. SEARCH-ONLY.
- "Replicating Belief, Not Bits: Epistemic State Replication for Agentic Systems" (ESR, semantic rollback of poisoned premises), arXiv:2607.09748. SEARCH-ONLY.
- "MemPoison: Uncovering Persistent Memory Threats…" arXiv:2607.14651. SEARCH-ONLY.
- "MemForm: Benchmarking Memory Formation Poisoning in LLM Agents" arXiv:2610.14431. SEARCH-ONLY.
- ACRFence (semantic rollback attacks on agent checkpoint restore), blog only. SagaLLM (compensating transactions). DART (admissibility-checked rollback). SEARCH-ONLY.
- A laundering-of-lineage-defenses review ("TMA-NM"), cited inside arXiv:2607.21962. SEARCH-ONLY, and it could not be identified.
- Letta, MemoryOS: no security-recovery papers were found or fetched in this pass.

---

## What is solved / what is open

**(a) Is provenance/dependency-based selective undo already well established in systems security?**
Yes, firmly. Backward dependency tracing from a detection point (BackTracker, #1), selective revert of tainted operations that preserves legitimate ones and resolves conflicts (Taser, #2), rollback plus selective re-execution (Retro, #3), retroactive patching with re-execution of legitimate dependent user actions (WARP, #4), distributed and asynchronous repair (Aire, #5), replay with explicitly named non-determinism (Rail, #6), and current provenance-graph snapshot-and-replay (Ancora, #7) together form a 20-year line of work. Lineage-aware forgetting after poisoning was stated as a goal by Cao & Yang (#8), and deletion-friendly design by SISA (#9). **Applying dependency-guided selective removal to agent memory is therefore a transfer of a known technique and cannot be the novelty claim on its own.** Reviewers in systems security will expect these citations.

**(b) What is specifically hard for LLM agent memory that classic selective re-execution does not handle?**
1. **Non-deterministic, model-dependent derivation.** Re-deriving a memory after removing the poison does not reproduce the "clean counterfactual." The writer LLM's choices decide what persists (#19: changing the writer model moved target-claim retention from 10/43 to 36/43). Rail (#6) controls non-determinism through named inputs. An LLM writer cannot be pinned that way, and "correct rollback does not imply secure recovery" (#25).
2. **Mixed and merged entries.** Consolidation and memory evolution (A-MEM, Mem0) rewrite existing entries in place, so one entry can contain both benign and poisoned content. Classic systems track whole objects such as files, rows and requests. Sub-entry (claim-level) provenance is largely unaddressed. #19's comparison of cascade against screening shows the precision/recall tension, and #22 shows label over-propagation.
3. **Incomplete or soft provenance.** Influence goes through retrieval into the context window and then into a write. Which retrieved memories actually *caused* a derived write is not recorded by syscall-style logging. Approaches split between recorded provenance (#17, #19) and inferred or attributional relatedness (#16, #18). How the two compare when provenance is partial, and the cost of over- or under-approximation, is open.
4. **Poisoning that targets the repair mechanism.** Laundering through summaries or tool echoes defeats lineage defenses (search-only lead). Self-reinforcing precedent (#21). Rewind memories that keep content from failed runs (#26). Classic systems assume an append-only, trustworthy audit log. Tamper-evident agent traces are rarely reported (context entry: "From Agent Traces to Trust" survey).
5. **Re-derivation cost and residual effect.** Re-running LLM writes costs money and time. #17 shows selective replay gives *more* recurrence than broad LLM-judge repair (26.6% vs 12.1%), a precision/completeness trade-off. #10 shows that "deleting the data" is not the same as "removing its effect." #14 (RESTOR) defines the restorative criterion that should be measured.
6. **External side effects.** Actions taken under poisoned memory (emails, payments) are not undone by memory repair, and checkpoint resume can be unsafe (#25). Classic systems compensate. Agent-memory repair work mostly ignores this.

**(c) Has anyone already applied selective rollback or dependency removal to LLM agent memory?**
**Yes, as of late 2026.** Three preprints and one workshop paper do substantially this:
- **#17 Dependency-Guided Rollback Repair** (Aug/Oct 2026): a typed memory-to-action provenance graph, downstream tracing, keeping entries with independent trusted support, and selective replay. It reports full preservation of benign memories.
- **#18 MemSurgeon** (Dec 2026): alarm-seeded expansion over copies, fragments and derived entries, minimum-benign-loss repair, and statistical residual-ASR validation.
- **#19 Source revocation in RAG memory** (Dec 2026, IEEE BigData workshop): generation-time dependencies, comparing full cascade invalidation, detector-screened descendants and regeneration. This is close to our proposed three-way comparison.
- **#20 ChronoMem** provides snapshot or version rollback (the full-rollback arm), and **#16 MemAudit** provides the attribution-based direct-deletion arm.

**Residual open space (candidate novelty, to be checked against the full texts of #17–#19):**
- A **controlled head-to-head** of full checkpoint rollback against direct deletion against provenance-based dependency removal (against inferred-relatedness expansion such as #18) under **adversarial and adaptive** poisoning. #17 is fault-oriented and assumes correct diagnosis. #19 is revocation-oriented and small-scale.
- Robustness to **incomplete, noisy or adversarially forged provenance**, and to laundering through summarisation.
- **Sub-entry or claim-level** repair of memories that mix benign and poisoned content (A-MEM-style evolution), rather than whole-entry deactivation.
- Measuring the **restorative** criterion (#14) for agent memory: does the repaired store match a never-poisoned counterfactual run, given that re-derivation is non-deterministic?
- Cost accounting (LLM calls, re-derivation) against residual ASR and recurrence, and treatment of **irreversible external actions** taken while poisoned (#25).

**Bottom line:** The basic idea of provenance-aware selective recovery has classic precedent (#1–#8) and close 2026 agent-memory instances (#17, #18, #19). A defensible contribution now has to come from the comparative and adversarial evaluation, robustness under imperfect provenance, handling of mixed entries, and non-determinism and cost. It should not claim novelty for the mechanism itself.
