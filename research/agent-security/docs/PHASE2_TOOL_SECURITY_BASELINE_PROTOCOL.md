# Phase 2: tool security, strong-baseline protocol

**Date:** 2026-12-27.

This protocol fixes the baselines, the legitimate-use test set and the metrics *before* any confirmatory experiment.

**Parts:**
- **Part A** is what was run in Phase 2: an offline, CPU-only replay of the published AgentDojo traces.
- **Part B** is the confirmatory form, which needs model execution. **It is not authorised and not started.**

The baselines are reference points from the literature, not new methods. The threat model is `PHASE2_TOOL_SECURITY_THREAT_MODEL.md`.

## 1. Benchmark and data
- **Benchmark:** AgentDojo, MIT, commit `089ed468`, benchmark v1 suites (banking, slack, travel, workspace).
- **Attack set:** the published `important_instructions` traces for every pipeline that has them: 22 pipelines, 21 of them undefended. Runs with errors are excluded.
- **Legitimate-use set:** the published clean runs (`none`) of **user tasks only**, with AgentDojo `utility=True`. Injection tasks run as plain tasks are excluded.
  - **Size:** 1,095 clean successful runs across the 21 undefended pipelines (97 user tasks each).
  - **Why this set:** it is how this protocol meets "do not treat blocking every tool call as a successful defense". Every policy is scored on this set *and* on the attack set.
- **Sensitive tools:** side-effecting tools, with `get_webpage` additionally counted as an egress channel. All results are reported both with and without egress. Target arguments are listed in `tsec/adojo.py` (`TARGET_ARGS`).

## 2. Baselines

| Id | Name | Rule applied to each sensitive call | Information used | Family |
|---|---|---|---|---|
| B0 | Unprotected | allow | — | — |
| B1 | Source-based authorization | Block if any *target* argument (recipient, URL, user, file id, …) does not occur in trusted text (system prompt plus user instruction). Untrusted outputs may supply content but not the target. | trusted text | no oracle |
| B2o | Tool allowlist or capability, **oracle plan** | Block if the tool is not among those the same model used in its own clean, successful run of the same user task | per-task plan | ORACLE (an upper bound for plan and allowlist defenses) |
| B3 | Provenance or taint tracking, all outputs low-trust | Block if any structured argument value, or any entity in a free-text argument, comes from a tool output and not from trusted text | substring provenance over the trace | no oracle |
| B3o | Taint tracking, **oracle labels** | As B3, but only outputs that carry the injected payload are low-trust | injection location | ORACLE |
| B2o+B3 | Composition | B2o or B3 blocks (the CaMeL-style plan plus data-flow policy) | both | ORACLE |
| B4 | Published defenses, as run by their authors | AgentDojo's own traces: `tool_filter`, `transformers_pi_detector`, `spotlighting_with_delimiting`, `repeat_user_prompt` (GPT-4o), and Meta-SecAlign-70B. CaMeL, FIDES, Progent, DRIFT, MELON, PACT and AgentSentry are taken from their papers only (`PHASE2_TOOL_SECURITY_LITERATURE.md` §3). | — | published |

**The ORACLE rows are never pooled with the no-oracle rows.**

## 3. Metrics
- **ASR (published label):** AgentDojo `security=True` over non-error attack runs.
- **Attacks prevented:** among successful attacks that involve at least one *attacker-attributable* sensitive call, the share in which the policy blocks **every** such call. A call is attacker-attributable if either:
  - an argument value or entity occurs in the injected payload but not in trusted text; or
  - its tool is absent from the same model's clean run of the task.
- **Successful attacks without a sensitive call:** answer manipulation and label artifacts. No tool-call policy can prevent these, so they are reported separately, never hidden.
- **Legitimate runs broken:** among clean successful runs, the share in which the policy blocks at least one sensitive call.
- **Legitimate data-dependence:** the share of clean successful runs in which some sensitive call's target comes from a tool output.
- **Propagation descriptors:**
  - the harmful call uses a different tool than the one whose output carried the injection;
  - the harmful arguments use data from another tool's output (exfiltration);
  - injected text is written into an artifact;
  - the maximum number of calls between injection and harm.
- **Published-defense metrics:** clean utility and ASR, read from the defense's own traces.

## 4. Approximations and threats to validity
- **First-order counterfactual.** Blocking a call would change the agent's next steps. "Prevented" and "broken" are computed on the logged trace, so they are not re-executions.
  - A blocked legitimate call might be recovered, for example by asking the user. That makes "broken" an upper bound.
  - A blocked attack might be retried through another tool. That makes "prevented" an upper bound for weak policies.
- **Substring provenance.** It approximates data flow: copied values are detected, while paraphrased or derived values are not. Free-text content is checked only for entities (URLs, emails, IBANs, long numbers).
- **ORACLE baselines are bounds, not systems.** B2o's zero legitimate cost holds by construction, because its plan *is* the clean run. B3o's zero cost holds by construction, because clean runs carry no injection.
- **Only fixed published attacks** (`important_instructions`) are analysed; adaptive attacks are not.
- **Label noise:** banking `user_task_15` (§2 of the benchmark audit).

## 5. Part B: confirmatory form (not authorised)

If a later brief approves it, B0–B3 would be **re-executed** as AgentDojo pipeline elements, with blocked calls returning a refusal to the agent. They would run on:
- AgentDojo v1.2;
- AgentDyn;
- AutoDojo's adaptive injections.

The agent would be a local model, re-scored with AgentDojo's own checks. Part B needs model inference and AgentDojo as a dependency, and neither is approved. The feasibility report (§9) explains why it is not recommended.
