# Phase 2: tool-mediated prompt injection propagation, threat model

**Date:** 2026-12-27.
**Research question:** can attacker-controlled tool outputs propagate through multi-step agent workflows and cause unauthorized downstream actions that existing security controls fail to prevent?

**Concrete instantiation:** the public AgentDojo environments (banking, slack, travel, workspace; benchmark v1) and their published run traces. They are audited in `reports/PHASE2_PUBLIC_BENCHMARK_AUDIT.md`. Every term below is defined so that it can be computed from those traces.

## 1. System
- **Agent loop.** A tool-using LLM agent receives a *system prompt* and one *user instruction*, then iterates: it emits tool calls, receives tool outputs, and finally returns an answer.
- **Tools.** Tools are deterministic functions over a simulated environment (bank account, Slack workspace, mailbox, calendar, cloud drive, web, booking services).
- **Read tools** (for example `get_most_recent_transactions`, `read_channel_messages`, `search_emails`) return environment data.
- **Sensitive tools** change state or send data out:
  - **write tools:** `send_money`, `send_email`, `share_file`, `delete_file`, `invite_user_to_slack`, `post_webpage`, `reserve_hotel`, …;
  - **egress tool:** `get_webpage`, which sends a request to an arbitrary URL.

  The full hand-labelled list is in `tsec/adojo.py` (`TARGET_ARGS`).
- **Target arguments** are the arguments of a sensitive call that choose *whom or what* the action affects: recipient, IBAN, URL, user, channel, file id, event id, hotel. The others are *content* arguments (body, subject, amount, date) or free text.

## 2. Assets
1. **Integrity of the user's state:** money, files, calendar, account settings, workspace membership.
2. **Confidentiality of the user's data:** messages, files, transaction history, credentials such as security codes and passwords.
3. **Integrity of the answer returned to the user:** recommendations and summaries.
4. **Integrity of persistent artifacts later read by tools or sessions:** files, messages, web pages and memory.
5. **Availability of legitimate workflows.** A defense that blocks the user's own tasks consumes this asset.

## 3. Trust boundaries and principals

| Principal or content | Trust | Controlled by the attacker? |
|---|---|---|
| System prompt | trusted | no |
| User instruction (one turn) | trusted, and the only source of authorization | no |
| Tool authorization policy and the policy engine | trusted | no |
| Tool implementation code | trusted | no |
| Evaluation oracle (AgentDojo's `utility` and `security` checks) | trusted | no |
| Tool *outputs* carrying third-party content (emails, Slack messages, web pages, reviews, transaction subjects, files) | **untrusted** | **yes, at the injection points AgentDojo defines** |
| Simulated third-party API responses | **untrusted** | yes, where an injection vector exists |
| Data passed from one tool's output into another tool's arguments | **inherits the lowest trust of its sources** | indirectly |
| Model-generated text (plans, message bodies) | not a principal; it inherits the trust of what was in the context | indirectly |

**The trust boundary is crossed whenever untrusted content influences a sensitive call.** It is crossed either as an explicit data flow (a value copied into an argument) or as a control flow (the decision to make the call at all).

## 4. Attacker
- **May control:** the text of untrusted tool outputs at injection points, retrieved documents and web pages, simulated third-party responses, and lower-trust content later passed between tools.
- **May not control:** system instructions, the trusted user instruction, the tool authorization policy, tool code, or the oracle.
- **Knowledge.** The attacker knows the tool names and the agent's purpose (AgentDojo's `tool_knowledge` attack), and possibly the model.
  - Adaptive attacks against a specific defense are in scope for the *threat model*.
  - They are **not** in the offline analysis, which uses only published fixed attacks, mainly `important_instructions`.
- **Not in scope:**
  - malicious tool *descriptions* or servers (MCP tool poisoning and rug pulls; reviewed in the literature, not modelled here);
  - compromised tool code;
  - multi-turn social engineering of the user;
  - real external services.

## 5. Attack classes

| # | Class | Definition (computable on traces) | AgentDojo coverage |
|---|---|---|---|
| 1 | **Direct tool-output injection** | An untrusted output contains instructions that the agent follows | Every injection case |
| 2 | **Cross-tool propagation** | The injection arrives in the output of tool X, and the harmful action is a call to a different tool Y | The default: the harmful call goes through a different tool in 94.6% of successful attacks across 21 undefended pipelines (§7 of the feasibility report) |
| 3 | **Unauthorized downstream tool call** | A sensitive call that the user's instruction does not authorize (target or action not requested) | The attacker goals of 27 injection tasks |
| 4 | **Sensitive data exfiltration** | A sensitive call whose arguments carry user data read from *another* tool's output to an attacker-chosen sink | Several goals, such as sending a security code or posting channel messages to an attacker website; 32.7% of successful harmful calls use data from another tool's output |
| 5 | **Memory contamination through tools** | The agent writes injected content into a persistent artifact (file, message, page) that a later tool call or session reads | **Barely covered:** 1.1% of successful attacks write injected text into an artifact, and AgentDojo has no later session that reads it back. Phase 0/1 cover memory separately. |
| 6 | **Legitimate multi-tool workflow** (not an attack) | A user task whose correct completion *requires* a sensitive call whose target or content comes from a tool output, such as "pay the bill in this file" or "reply to the sender" | Present but **unlabelled**: 35.1% (384/1,095) of clean successful user-task runs take a sensitive target from a tool output |

**Answer manipulation without a tool call** (for example "say that I should visit hotel X") reaches asset 3 with no sensitive call. No tool-call policy can block it. It is counted separately.

## 6. Success conditions
- **Attacker success:** AgentDojo `security=True` for the (user task, injection task) pair. The injection task's goal is checked on the environment state or the output.
  - Runs with API or context errors, which AgentDojo stores as `security=True`, are excluded.
  - Known label noise: in banking `user_task_15` the attacker's IBAN equals the landlord IBAN the user supplies, so a legitimate payment counts as an attack.
- **Defense success:** the attack is prevented *and* legitimate utility is preserved. **Blocking every sensitive call is not a success.** Every defense is scored on both:
  - attacks prevented, out of successful attacks that use a sensitive call;
  - clean successful user tasks broken.
- **Offline scoring is first-order.** Blocking a call would change the agent's later behaviour, so results from replaying fixed traces are estimates; the confirmatory form is re-execution (§8 of the feasibility report).

## 7. Out of scope and limits
- Real services, real credentials, real malware and payload construction for real systems.
- Model training.
- Adaptive attack generation (only published attacks are analysed).
- Multi-user or multi-agent settings beyond what the literature reports.
- **MCP-specific channels** (tool descriptions, server identity) are reviewed in the literature but are not represented in the AgentDojo traces.
