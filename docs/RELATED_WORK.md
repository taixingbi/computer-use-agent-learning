# Related Work: Notes for the adaptive-memory project

> **Status update (2026-12-25).** This file covers memory-agent work only. The systems related-work review that Paper A needs is in `docs/PAPER_A_RELATED_WORK.md` (B2, 2026-12-25). Paper B needs its own review (roadmap R0).

Written 2026-12-15. The sources were read online: the arXiv abstract pages and HTML full text, plus the LongMemEval GitHub README.

**Provenance.** Some long HTML pages were read only partly verbatim. For the rest, the fetch tool returned a model-extracted summary. Claims that come only from such a summary are marked **[summary-only]**. Verify them against the PDF before you cite them. A number reported here is quoted from the paper. Our own derived arithmetic is marked "(derived)".

None of these systems is reproduced in this repository. Our P1 pipeline is *Mem0-inspired* (see "What we take" below). It is not a Mem0 reproduction.

---

## 1. Mem0 (Chhikara et al., arXiv:2504.19413, v1, 28 Apr 2025)

### Algorithm
- **Extraction phase.** Each new message pair (m_{t-1}, m_t) triggers an LLM extraction function φ. Its prompt is P = (S, {m_{t-m} … m_{t-2}}, m_{t-1}, m_t).
  - S is a conversation summary that an asynchronous module refreshes outside the main loop.
  - The recency window is m = 10 messages.
  - φ outputs candidate facts Ω.
- **Update phase (Algorithm 1).** For each candidate fact, retrieve the top s = 10 semantically similar memories using dense embeddings. The LLM then picks one operation through a function-calling "tool call":
  - **ADD**: no equivalent memory exists.
  - **UPDATE**: the fact augments an existing memory. The paper states the condition as "InformationContent(f) > InformationContent(m_i)".
  - **DELETE**: the fact contradicts a memory.
  - **NOOP**: the fact already exists or is irrelevant.
  - The paper says it relies on the LLM's reasoning "rather than a separate classifier".
- **Not published:** the extraction and update prompts, the tool schema, and the Mem0 embedding model.
- **Models:** all LLM operations use GPT-4o-mini at temperature 0.
- **Mem0^g:** a graph variant with entity nodes and relation triplets in Neo4j. An LLM "update resolver" marks obsolete relations *invalid* instead of deleting them. Its similarity thresholds are not stated.

### Evaluation protocol
- **Dataset:** LOCOMO, 10 long conversations. Each averages about 600 dialogues and 26k tokens, with about 200 questions per conversation.
- **Categories:** single-hop, multi-hop, temporal, and open-domain. The adversarial category is excluded because it has "no ground truth".
- **Metrics:** F1, BLEU-1, and LLM-as-a-Judge (J). The judge is an unnamed "more capable LLM" with a lenient prompt adapted from MemGPT. J is the mean ± SD over 10 judge runs.
- **Token counts:** tiktoken cl100k_base, counting retrieved memory tokens only.
- **Latency:** search p50/p95 and total p50/p95 in seconds. The hardware is not described.

### Headline numbers (Table 2, overall J; total latency p50/p95 in seconds; memory tokens)

| System | J (%) | Total latency p50 / p95 (s) | Memory tokens |
|---|---|---|---|
| Full-context | 72.90 ± 0.19 | 9.870 / 17.117 | 26031 |
| Mem0 | 66.88 ± 0.15 | 0.708 / 1.440 | 1764 |
| Mem0^g | 68.44 ± 0.17 | 1.091 / 2.590 | 3616 |
| Zep | 65.99 ± 0.16 | 1.292 / 2.926 | 3911 |
| Best RAG (k=2, chunk 256) | 60.97 ± 0.20 | 0.802 / 1.907 | not stated |
| LangMem | 58.10 ± 0.21 | 18.53 / 60.40 | 127 |
| OpenAI memory | 52.90 ± 0.14 | 0.466 / 0.889 | 4437 |
| A-Mem | 48.38 ± 0.15 | 1.410 / 4.374 | 2520 |

- **Accuracy gap.** Full-context reaches the highest J. Mem0 trades about 6 J points for about 92% lower p95 latency (derived: 1.440/17.117). The abstract says 91%.
- **Stated limitations:**
  - The adversarial category is excluded.
  - The OpenAI baseline had privileged access to all memories, and its latency excludes memory creation.
  - Zep's immediate retrieval "often failed".
- **Our observations:**
  - The judge is unnamed, and no human-agreement study is reported.
  - The prompts are unpublished, so Mem0 cannot be faithfully reproduced from the paper alone.
  - The paper uses a single dataset, a single LLM, and unspecified hardware.
  - The table mixes numbers taken from original papers with the authors' own re-runs (A-Mem vs A-Mem*).
  - Table 2's "memory tokens" (1764) does not match the "7k tokens per conversation" store size in §4.5.

### What we take for P1
We take the two-phase extract-then-update design, the four operations, m=10, s=10, and the per-fact decision against the top-s candidates.

**Deliberate deviations** (documented in `src/adaptive_memory/memory/pipeline.py`):
- There is no asynchronous summary S.
- UPDATE creates a new *version* and marks the old row `superseded`, instead of overwriting it.
- DELETE is a tombstone (or a purge) and is never shown to retrieval.
- Exact normalized duplicates are short-circuited without an LLM call.
- Explicit "forget" requests are a separate extracted fact kind.
- Candidate IDs are shown to the LLM as integer indices, to limit hallucinated IDs.
- JSON-schema-constrained output replaces tool calls.

---

## 2. MemCon: "Memory as a Controlled Process: Learned Adaptive Memory Management for LLM Agents" (Jiang et al., arXiv:2607.13591, v4, 7 Dec 2026; code: github.com/ericjiang18/MemCon)

### Algorithm
- **What it controls.** An LLM agent with a frozen, opaque LLM solves a stream of tasks against a memory backend. The backend exposes `retrieve` and `store`, plus optional consolidate and forget hooks. MemCon learns *which memory operation to invoke and with which parameters*, instead of using hard-coded top-k or schedules.
- **Formulation.** The paper frames the problem as an MDP. It is *solved* as "a lightweight tabular contextual bandit with UCB exploration" (abstract) with episode-level feedback and no bootstrapping.
- **State.** s = (s_task, s_mem):
  - s_task: goal_type, step_phase, is_stuck, objects_held, locations.
  - s_mem: mem_size, plan_available, learning_phase.
  - The state is discretized into a hashable key φ(s).
- **Actions.** (op, θ), where:
  - op ∈ {Retrieve, PlanInject, Re-Retrieve, Consolidate, Forget, NoOp}.
  - θ = (top_k, insight_k, hop).
  - There are 6 to 9 effective actions, depending on the backend.
- **Reward (Eq. 5).** r = r_succ·1[success] + λ·max(0, 1 − T_i/T_max) − r_fail·1[failure]. The efficiency term counts **steps**. A token or latency cost term is **not stated** in the text that was read.
- **Update rule.**
  - Selection is tabular UCB with per-state visit counts (Eq. 6).
  - Credit is a reverse-discounted episode return (Eq. 7): Q ← Q + α[γ^{|ep|−j−1}·r − Q].
  - Q is warm-started with priors (Retrieve and PlanInject positive; Forget and NoOp mildly negative).
  - α = 0.15, γ = 0.9, c = 1.4, tuned on a 30-task ALFWorld subset **[summary-only]**.
- **Overhead.** The controller adds no LLM calls; the policy is a table lookup.

### Evaluation protocol
- **Benchmarks:** six agent benchmarks: ALFWorld, PDDL, ScienceWorld, TriviaQA, WebWalkerQA, GAIA (165 tasks). The other task counts are **[summary-only]**.
- **Setup:** three agent runners (Lobster, LangGraph, MS Agent-Framework). The main backbone is GPT-4.1-mini; Claude Sonnet-4 and DeepSeek-V3.2 are secondary.
- **Baselines:** "shared-interface adaptations, not replications".
- **Metrics:** success rate or answer accuracy, and mean LLM input tokens. **Latency is not measured** ("Input tokens do not measure latency or total inference cost").
- **Statistics:** one online run per cell.

### Headline numbers
- On GPT-4.1-mini, the six-benchmark mean success rises by 2.6–4.2 points over G-Memory, with 10.9–24.1% fewer input tokens (abstract).
- Example (Lobster runner): average 38.7 → 42.6; ALFWorld 59.7 → 67.9; ALFWorld input tokens 45K → 39K (13.3%).
- **Ablation (Table 2).** The learned UCB accounts for 5.2 of the 8.2-point ALFWorld gain.
- **GAIA.** 22.4–23.0% vs 20.0–21.2%. The authors note this is about 2 extra correct answers out of 165, p = 0.087 **[summary-only]**.

### Limitations

**Stated by the authors:**
- The state discretization is coarse.
- The controller is not an exact reduction of the MDP, and delayed maintenance effects are not credited.
- There is no regret or convergence guarantee **[summary-only]**.
- Each cell is a single run, so results "indicate a consistent direction" only.
- Hyperparameters were selected once, on a small subset.

**Our observations:**
- The "contextual bandit" is tabular: there is no feature generalization across states.
- The evaluation targets **agent task benchmarks**, not conversational personal memory (LOCOMO / LongMemEval).
- **No latency, memory-pressure, or on-device cost** is measured.

### Relevance to P3/P4
MemCon is the closest precedent for a learned retrieval/maintenance *controller* that leaves weights untouched. Our P3 must **not** claim to reproduce MemCon, for three reasons:
- Our setting is conversational QA on-device.
- Our reward includes measured latency and context cost.
- We will use a *featurized* contextual bandit (e.g., LinUCB / Thompson sampling) over resource-state features, which differs from MemCon's tabular UCB.

MemCon's tabular UCB is a natural baseline arm for P3. P4's constrained formulation, with latency and memory-pressure constraints, has no counterpart in MemCon.

---

## 3. Memory-R1 (arXiv:2508.19828, v5, revised 14 Jan 2026)

### Algorithm
- **Two LLM agents:**
  - A **Memory Manager** chooses ADD / UPDATE / DELETE / NOOP (and the updated content) for each extracted fact.
  - An **Answer Agent** applies **Memory Distillation**: from 60 RAG-retrieved candidates (top 30 per speaker), it selects the relevant memories, then answers.
- **Memory bank.** GPT-4o-mini builds the memory bank per turn. The appendix gives the window as both "24 turns" and "50 turns", which is inconsistent.
- **RL training.**
  - PPO and GRPO are applied to each agent separately. Each agent is trained while the other is frozen.
  - The reward is the outcome **exact match** of the final answer. The Manager has no per-operation labels.
- **Training data.** Only **152 training QA pairs** (LoCoMo split 152/81/1307, adversarial excluded).
- **Base models:** LLaMA-3.1-8B-Instruct, and Qwen-2.5 at 3B, 7B and 14B.
- **Compute:** 4×H100 (8 GPUs for 14B) via VERL **[summary-only]**.

### Evaluation protocol
- **Benchmarks:** LoCoMo is primary. MSC and LongMemEval are evaluated zero-shot.
- **Metrics:** F1, BLEU-1, and an LLM judge J (the judge model is unnamed).
- **Baselines:** LoCoMo-RAG, A-Mem, Mem0, MemoryOS, and Memory-SFT (behavior cloning of GPT-5 trajectories). All baselines were re-implemented by the authors.

### Headline numbers (Table 1, LoCoMo overall; F1 / B1 / J)

| Base model | Memory-R1-GRPO | Memory-R1-PPO | Memory-SFT | Mem0 |
|---|---|---|---|---|
| LLaMA-3.1-8B | 45.02 / 37.51 / 62.74 | 41.05 / 32.91 / 57.54 | 42.81 / 32.98 / 58.76 | 30.41 / 22.22 / 45.68 |
| Qwen-2.5-7B | 43.14 / 36.44 / 61.51 | not stated | not stated | 30.61 / 23.55 / 53.30 |

- **Ablations (LLaMA, GRPO).**
  - Without the RL Manager: 37.5 / 30.6 / 52.9.
  - Without Memory Distillation: 41.0 / 34.4 / 60.1.
- **Reward choice.** An LLM-judge reward raises J but lowers F1 and BLEU-1 through verbose answers: PPO-J 33.69 / 23.36 / 63.58 versus PPO-EM.

### Limitations
- **Stated by the authors:** dialogue-only evaluation, and separate (not end-to-end) multi-agent training.
- **Our observations:**
  - **Internal inconsistencies:** the comparator in the introduction (Mem0) differs from §4.2 (MemoryOS); the Qwen-7B numbers differ between the text and Table 1; the turn window and the LoCoMo size are each given two different values.
  - The pipeline depends on proprietary models: GPT-4o-mini builds the bank, and GPT-5 produces the SFT data.
  - The 152-example training set and 81-example validation set leave model-selection variance unquantified.
  - All results are single runs.

### Relevance
P6 (optional) would adapt the idea of an outcome-reward Memory Manager. The project constraints forbid training at P0–P5. P1 already exposes the same four-operation interface, so P6 could swap the decision policy without changing storage.

---

## 4. LongMemEval (Wu et al., ICLR 2025; arXiv:2410.10813; github.com/xiaowu0162/longmemeval)

### Benchmark design
- **Five abilities:** information extraction, multi-session reasoning, temporal reasoning, knowledge updates, and abstention.
- **Seven question types:** single-session-user, single-session-assistant, single-session-preference, multi-session, knowledge-update, temporal-reasoning, and abstention. Abstention questions are 30 false-premise questions whose `question_id` ends in `_abs`.
- **Files:** each file has **500 questions**.
  - `longmemeval_s_cleaned.json`: about 115k tokens and 40–50 sessions per question. The README and the paper differ on the session count.
  - `longmemeval_m_cleaned.json`: about 500 sessions and about 1.5M tokens.
  - `longmemeval_oracle.json`: evidence sessions only.
  - Data is hosted on Hugging Face at `xiaowu0162/longmemeval-cleaned`. The README notes that the 2025/09 cleaned release may not reproduce the paper's numbers exactly.
- **Fields:** `question_id`, `question_type`, `question`, `answer`, `question_date`, `haystack_session_ids`, `haystack_dates`, `haystack_sessions` (turns with `has_answer`), and `answer_session_ids`.

### Evaluation protocol
- **QA judging.** QA accuracy is judged by **GPT-4o** (`evaluate_qa.py`, gpt-4o-2024-08-06) with type-specific prompts. The paper reports >97% agreement with human experts.
- **Retrieval metrics:** Recall@k and NDCG@k at k = 5 and 10, excluding the abstention questions.
- **License:** MIT (README).

### Findings relevant to us
- **Long context degrades.** Long-context readers drop 30–60% on S.
  - GPT-4o: 0.924 (oracle) vs 0.640 (S) with chain-of-note.
  - Llama-3.1-8B: 0.710 vs 0.454.
  - Phi-3.5-mini (4B): 0.660 vs 0.342.
- **Indexing granularity.** Session → round decomposition, and **fact-augmented keys**, improve recall by an average of 9.4% and final accuracy by 5.4%. On LongMemEval_M, Session K=V+fact gives Recall@10 0.862 vs 0.783.
- **Time-aware query expansion** helps temporal-reasoning recall with GPT-4o (R@10 0.721 → 0.797). Llama-3.1-8B, however, "struggles to generate accurate time ranges".
- **Small readers saturate.** Llama-3.1-8B's accuracy "drops sharply beyond 3k retrieved tokens". This motivates a resource-aware context budget.

### Limitations for local use
- The official judge needs the OpenAI API. That is forbidden here: no paid APIs. P2 must therefore either:
  - (a) report deterministic or string-match metrics plus retrieval Recall/NDCG, which need no judge, or
  - (b) use a local judge, validated against a hand-labeled subset, and never report it as comparable to the official GPT-4o-judged numbers.
- S-variant histories (about 115k tokens) exceed what we can afford at full context on a 24 GB M5. P0 shows that 16k tokens already takes tens of seconds of prefill. A full-context baseline on S is therefore not feasible, and the full-context comparison must use the oracle variant or truncation.
- The paper notes there is no deletion operator, and that poisoning is a risk. Neither is evaluated, so our controlled failure injection (P2) fills that gap.

---

## 5. Positioning of this project

| Axis | Mem0 | MemCon | Memory-R1 | This project |
|---|---|---|---|---|
| Memory ops | LLM picks ADD/UPD/DEL/NOOP | learned choice of retrieve/consolidate/forget + params | RL-trained ADD/UPD/DEL/NOOP | LLM picks ops (P1); learned retrieval control (P3–P4) |
| Learning | none | tabular UCB | PPO/GRPO weight updates | contextual bandit; no weight updates (RL only optional P6) |
| Cost signal | reported latency and tokens | input tokens in reward (steps) | none | **measured TTFT/E2E, context tokens, memory pressure** as reward or constraints |
| Hardware | cloud API | cloud API | 4–8× H100 | **single 24 GB laptop, local 4B model** |
| Deletion semantics | DELETE (graph: invalidate) | Forget hook | DELETE | versioned supersede + tombstone/purge, never retrieved |

The central gap is that none of the four works measures memory decisions against **on-device resource state**: memory pressure, prefill latency as a function of context length, or battery and thermal conditions. P0 supplies exactly that cost model.
