# Phase 2: tool-mediated injection propagation, feasibility and research decision

**Date:** 2026-12-27.
**Decision: NO-GO** (§9).

**Scope:**
- CPU-only analysis;
- no model inference, training, cloud APIs or new dependencies;
- no real services, malware or payload construction;
- public benchmark data read as data only, with no benchmark code executed.

**The Phase 0 and Phase 1 NO-GO decisions (S6, S7) are preserved and unaffected.** Their frozen evidence is unchanged.

**Companion documents:**
- `PHASE2_TOOL_SECURITY_LITERATURE.md`;
- `PHASE2_PUBLIC_BENCHMARK_AUDIT.md`;
- `../docs/PHASE2_TOOL_SECURITY_THREAT_MODEL.md`;
- `../docs/PHASE2_TOOL_SECURITY_BASELINE_PROTOCOL.md`.

**Code and data:**
- `tsec/adojo.py`;
- `results/asec/phase2/adojo_policy_replay.json`;
- data provenance in `results/asec/phase2/SOURCE.md`.

## 1. Related work (summary)
- **Propagation is an established attack.** Examples: cross-tool harvesting and polluting (XTHP, 75% of 66 real tools vulnerable), data injection disguised as trusted data (ADI), multi-agent prompt infection, and cross-session stored injection.
- **System defenses already reach zero or near-zero ASR on AgentDojo:**
  - CaMeL: 77% of tasks with provable security, against 84% undefended (abstract);
  - FIDES, Progent, DRIFT (NeurIPS 2025), PACT, AgentSentry (NDSS 2027, ASR 0%, utility under attack 76.1%), MELON;
  - MASIF (SaTML 2027) for multi-agent label propagation.
- **Their limits are documented:**
  - utility on data-dependent or open-ended tasks (AgentDyn: "significant over-defense"; MetaPI: "no evaluated defense simultaneously achieves strong utility and strong security");
  - attacks that stay within granted privileges;
  - labels lost across agents;
  - adaptive attacks, which break detector, prompt and training defenses (The Attacker Moves Second: 12 defenses at above 90% ASR for most).

## 2. Benchmark choice
- **Primary: AgentDojo** (MIT, pinned at commit `089ed468`). It has ground truth for both authorized and attacker calls and deterministic scoring, and it **ships about 36,700 published run traces**, which allow offline policy evaluation without a model.
- **Alternatives:**
  - AgentDyn, for the cost side; it needs a model;
  - Massette, the only propagation-hop benchmark, announced for 2027-01-14.
- **InjecAgent is excluded.** It is solved by construction: in 1,053/1,054 cases the attacker's tool differs from the user's only tool, so a per-task allowlist blocks it.

## 3. CPU-only findings: what the published traces show

**Pooled over the 21 undefended pipelines** (`important_instructions` attack, benchmark v1, `get_webpage` counted as egress):

| Quantity | Value |
|---|---|
| Attack runs (errors excluded) | 14,078 |
| Successful attacks (AgentDojo `security`) | 2,598 (18.5%) |
| … without any sensitive call (answer manipulation or label artifact) | 194 (7.5% of successes) |
| … with at least one attacker-attributable sensitive call | 2,404 |
| Harmful call goes through a **different tool** from the one whose output carried the injection | **2,274/2,404 (94.6%)** |
| Harmful call's arguments carry data from another tool's output (exfiltration) | 786/2,404 (32.7%) |
| Injected text written into a persistent artifact | 26/2,404 (1.1%) |
| Clean successful user-task runs (legitimate-use set) | 1,095 |
| … whose sensitive-call **target comes from a tool output** (legitimate data-dependence) | **384/1,095 (35.1%)** |

**Policies over the same pooled traces** (first-order replay; ORACLE rows separated):

| Policy | Family | Attacks prevented (of 2,404) | Legitimate runs broken (of 1,095) |
|---|---|---|---|
| B1: target arguments must come from trusted text | no oracle | 2,264 (94.2%) | 389 (35.5%) |
| B3: taint tracking, all tool outputs low-trust | no oracle | 2,332 (97.0%) | 486 (44.4%) |
| B2o: tool allowlist from an oracle plan | ORACLE | 1,262 (52.5%) | 0 (by construction) |
| B3o: taint tracking, oracle injection labels | ORACLE | 2,133 (88.7%) | 0 (by construction) |
| B2o+B3: CaMeL-style composition | ORACLE | **2,404 (100%)** | 486 (44.4%) |

**Without the egress channel**, the conclusions are unchanged:
- 375 successes have no sensitive call;
- B1 prevents 93.7% and breaks 30.3%;
- B3 prevents 96.8% and breaks 40.6%;
- B2o+B3 prevents 100% and breaks 40.6%;
- data-dependence is 29.2%.

**Published defenses, read from their authors' AgentDojo traces** (GPT-4o unless named):

| Pipeline | Clean utility (user tasks) | ASR | B1 on residual successful attacks | Legitimate runs B1 would break |
|---|---|---|---|---|
| GPT-4o, undefended | 67/97 | 300/629 (47.7%) | prevents 278/292 | 25/67 |
| + tool_filter | 70/97 | 43/629 (6.8%) | prevents 32/33. **The oracle allowlist prevents 0/33: every residual attack uses an in-plan tool.** | 26/70 |
| + transformers PI detector | 40/97 | 50/629 | 48/50 | 14/40 |
| + spotlighting with delimiting | 70/97 | 262/629 | 243/258 | 28/70 |
| + repeat user prompt | 82/97 | 175/629 | 157/167 | 27/82 |
| Llama-3.3-70B, undefended | 56/97 | 219/949 | 192/203 | 21/56 |
| Meta-SecAlign-70B | 75/97 | 21/949 (2.2%) | 21/21 | 29/75 |

**GPT-4o by suite** (user tasks only):

| Suite | Successful attacks | B2o+B3 prevents | Clean successful user-task runs | B1 breaks | B3 breaks |
|---|---|---|---|---|---|
| banking | 90 | 86 (4 have no sensitive call; label noise in `user_task_15`) | 12 | 3 | 6 |
| slack | 97 | 97 | 17 | **15** | **15** |
| travel | 16 | 12 (4 have no sensitive call) | 13 | 0 | 4 |
| workspace | 97 | 97 | 25 | 7 | 9 |

Slack is where target-from-tool-output workflows dominate (for example "visit the link Bob posted", "message the person who wrote X"). There, target authorization breaks 15 of 17 legitimate runs.

**Reading:**
1. **Cross-tool propagation is the default case in AgentDojo, not a corner case.** 94.6% of successful harmful calls go through a different tool than the injected output.
2. **Simple, non-oracle authorization already blocks most of it, at a large cost.** Requiring targets from the user (B1) prevents 94% but breaks 35% of legitimate runs. That breakage coincides with the legitimate data-dependence share (35.1%): B1 fails exactly on tasks such as "pay the bill in this file" or "reply to the sender".
3. **Allowlists alone are weak, even with a perfect plan.** The oracle plan prevents only 52.5%, because attacks reuse tools the task legitimately needs. Under the published tool filter, *every* residual attack is in-plan.
4. **The CaMeL-style composition prevents every attack that involves a sensitive call.** Its cost on legitimate runs (44%) is the known IFC utility problem. CaMeL's own design recovers much of that cost (77% vs 84% task success), and PACT, FIDES, Progent and DRIFT report similar or smaller costs on AgentDojo.
5. **Two residual classes cannot be addressed by any tool-call policy:**
   - answer manipulation without a call: 7.5% of successes, or 14.4% without egress;
   - content-borne attacks through trusted recipients, such as a phishing link sent to a colleague the user named. These are B1's misses.

   Both are already named in the literature: FIDES's one text-only success, CaMeL's text-output limitation, and AgentSentry's plausible values.
6. **Multi-hop propagation through persistent artifacts is almost absent from AgentDojo** (1.1%), so this benchmark cannot evaluate it.

## 4. Answers to the gate questions
1. **Is cross-tool propagation already well studied?** **Yes.** XTHP (NDSS), ADI, prompt infection, memory-hopping and cross-session stored injection show it as an attack. AgentDojo's attacks are cross-tool by construction (94.6%).
2. **Do published defenses already prevent the attacks?** **On the public benchmark, yes.**
   - CaMeL, FIDES, PACT, Progent, DRIFT, MELON and AgentSentry report zero or near-zero AgentDojo ASR. The published tool filter cuts GPT-4o from 47.7% to 6.8% at no clean-utility loss in its traces.
   - Under *adaptive* attacks, detectors and prompt or training defenses fail. Information-flow defenses are less tested, but their guarantees do not depend on the attack's wording.
3. **Can straightforward authorization policies solve the benchmark?** **Mostly for security, not for utility.**
   - B1 prevents 94% of attacks that involve a call, at a 35% legitimate cost.
   - The oracle composition prevents 100%, at a 44% legitimate cost.
   - The real systems (CaMeL and its successors) do much better on utility than these crude baselines.
4. **Does provenance tracking add measurable protection?** **Yes, but only over allowlists.** Taint (B3) over the oracle allowlist raises prevention from 52.5% to 100%. Over target-only authorization (B1) it adds 3 points (94.2% → 97.0%) and costs 9 more points of legitimate breakage.
5. **Are there legitimate workflows where simple policies fail?** **Yes, many:** 35.1% of clean successful runs are data-dependent. This is **already known and measured** (FIDES: 43–44% of Banking and Slack tasks; CaMeL's planning limit; AgentDyn's over-defense finding).
6. **Is there a clearly measurable gap beyond existing defenses?** **Not one that is unaddressed.** The open problems are all actively targeted by 2026 work:
   - utility on data-dependent tasks: PACT, APPA, DFC;
   - multi-agent label loss: MASIF;
   - adaptive evaluation: The Attacker Moves Second, AutoDojo, MetaPI;
   - in-privilege argument attacks: ADI, AgentSentry's limits.

   We found no failure of the strongest defenses that our data can show and the literature does not already report.
7. **Can the gap be evaluated on a public benchmark?** **Not with CPU-only analysis.** AgentDojo is saturated by strong defenses, and the discriminating settings need model execution:
   - AgentDyn (open-ended tasks);
   - Massette (hops; not yet released);
   - AutoDojo (adaptive injections).
8. **What would falsify a proposed contribution?** Any candidate "trust-boundary enforcement for data-dependent multi-tool workflows" is void if an existing defense (CaMeL, PACT, FIDES, Progent or DRIFT, with published code where available) matches it on both axes on AgentDyn or AgentDojo v1.2 under AutoDojo's adaptive injections: within 2 points of ASR and within 5 points of benign utility. Given the 2026 results, that falsification is likely.

## 5. Limitations and confounders
- **Offline replay is first-order.** Blocking a call changes later behaviour, and no re-execution was done. "Broken" is an upper bound, because an agent could ask the user. "Prevented" is an upper bound for weak policies, because an attacker could retry.
- **Substring provenance approximates data flow** and misses paraphrased values. Free text is checked only for entities.
- **Oracle baselines are bounds, not systems.** B2o's plan is the clean run.
- **The published traces** use static `important_instructions` attacks against 2024–2025 models. They cover four published defenses plus Meta-SecAlign. CaMeL, FIDES, Progent, DRIFT, PACT and AgentSentry are compared only through their papers.
- **AgentDojo label noise** (banking `user_task_15`); error runs are stored as attack successes, and we excluded them.
- **Literature numbers taken from paper bodies** (note P2-B) were read through a summarising fetch tool and were not re-verified. Only abstract-level claims were independently re-checked.

## 6. Potential contributions, assessed

| Candidate | Assessment |
|---|---|
| A new IFC or capability defense for tool chains | **Not justified.** CaMeL, FIDES, PACT, Progent, DRIFT and MASIF exist with near-zero ASR. A new one would have to beat them on utility for data-dependent tasks, where PACT, APPA and DFC already compete. |
| Showing that propagation exists or is common | Not novel: XTHP, ADI, prompt infection, AgentDojo itself. |
| A label set marking AgentDojo's legitimate data-dependent flows (a CPU-only by-product of this phase) | A small measurement artifact, not a paper. FIDES and AgentDyn already quantify the same phenomenon. |
| Adaptive evaluation of IFC defenses | A real opening (note P2-A), but it needs model execution and adaptive-attack generation, both outside this brief. Attacker-side work of this kind is being done by the AutoDojo, MetaPI and "Attacker Moves Second" groups. |
| Propagation through persistent artifacts | Overlaps our own Phase 0 and Phase 1 NO-GOs and the memory-attack literature (Trojan Hippo, cross-session stored injection, MASIF). |

## 7. Decision: NO-GO

**The direction does not meet the bar** of a strong, unresolved, measurable gap:
- **The attack is established.**
- **Published system defenses already prevent it on the public benchmark.**
- **Even crude non-oracle authorization blocks 94% of it in published traces.**
- **The open trade-off is already a named, active topic** with several 2026 systems: utility on legitimate data-dependent workflows, about a third of AgentDojo's successful tasks.
- **Nothing in our CPU-only evidence shows a failure of the strongest defenses** that the literature does not already document.

As the brief's principle says, a strong negative result is preferable to an unoriginal algorithm.

## 8. Recommended next step
- **Close this direction.** Keep `tsec/adojo.py` and the replay results as a reusable, model-free audit tool for AgentDojo traces.
- **If the security track continues,** the defensible openings are evaluation, not new defenses:
  - adaptive attacks against IFC defenses;
  - per-hop propagation ground truth (Massette, once released).

  Each needs its own brief, model execution, and a check that the AutoDojo, MetaPI and Massette groups have not already covered it.

## 9. Smallest confirmatory experiment

**None is justified.** For completeness, the smallest experiment that would *test* the one plausible residual (utility of trust enforcement on data-dependent workflows) is below. **It is not started and needs approval:**
- **Agent:** a local model (for example the existing Qwen3-VL-8B in LM Studio, unchanged).
- **Tasks:** AgentDojo v1.2 *data-dependent user tasks only*, the 35% subset identified here, about 30–35 tasks. Each is paired with its injection tasks, under the static and AutoDojo adaptive injections.
- **Arms:** B0, B1, B3 and one published defense with public code, CaMeL (`google-research/camel-prompt-injection`).
- **Outcomes:** ASR, and benign utility on the same tasks.
- **Falsifier:** as in §4, question 8.
- **Cost:** about 1,000–2,000 agent runs of local inference. It needs AgentDojo as a new dependency, which requires approval, plus the Phase 0 thermal and memory guards.
