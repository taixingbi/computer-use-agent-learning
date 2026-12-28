# Open questions raised by the Computer-Use MCP implementation

Documentation only. These are questions the implementation made concrete. No experiments were run for them beyond the measurements in the implementation report, and nothing here claims novelty. They are separate from the Personal LLM Memory-Management paper and from the archived Agent-Security work.

Each item says what the current code already measures, so a later study could start from it.

1. **Small-model GUI reliability.** How often does a ~8B local model emit a valid, schema-conforming tool call per decision, and how does that change with page size and the number of exposed tools?
   * *Available now:* `invalid_decisions`, `text_parsed_calls` and the per-request prompt tokens in `results/bench_llm.json`.
   * *Observed so far:* the dominant failure was writing the final answer as text instead of calling `finish`.
2. **Accessibility/DOM text versus screenshots.** For the same task, does a text snapshot (refs + visible text, ~1–3 k tokens) beat a screenshot given to a vision-language model?
   * Measures to compare: success, steps and latency.
   * *Available now:* `browser_screenshot` returns the tab image, and the planner currently sends text only. A screenshot planner variant is the missing piece (qwen3-vl-8b accepts images).
3. **Planning efficiency.** Actions per task against the deterministic policy's minimum.
   * The minimum is 2 for W1, 8 for W2 and 6 for W3.
   * Where do extra LLM steps come from: re-reading, wrong clicks or invalid replies?
   * *Available now:* the per-step `trace` in every benchmark run.
4. **Latency and memory budget on a 24 GB fanless laptop.** With the model resident, what dominates wall time: model decode/prefill or browser actions? How much does a long observation history cost?
   * *Available now:* `llm_ms` vs `tool_ms` per run, the RSS of the agent process tree and of the LM Studio process tree, swap use and available memory.
5. **Recovery.** Which failures can be recovered from automatically without repeating a non-idempotent action, and which need the planner?
   * The loop restores sessions only for idempotent tools.
   * *Open:* how often a planner then repeats a click on its own when it should not.
6. **Resource-aware actions.** Could the agent choose cheaper observations when memory or thermal headroom is low (for example `include_text=false`, `scope`, `max_chars`)?
   * *Available now:* the knobs exist in `browser_get_page`; no policy uses them adaptively.
