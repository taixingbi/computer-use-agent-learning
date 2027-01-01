# D46 protocol: action format diagnostic

Fixed on January 1, 2027, before any model reply was produced. Engineering diagnostic, not a benchmark and not a research contribution. D41 to D45 stay as decided.

**Question.** In D45 the model often announced a scroll and sent only a mouse movement. Is that caused by the rule of one action per reply, by the model itself, or by the action parser?

**Material.** Ten recorded states from the D45 runs without the feedback line. In each the model announced a scroll and sent only `mouse_move`:
long_horizon-f006 steps 9, 15, 23; preference_inference-f023 steps 9, 15, 22; aggregation-f004 steps 17, 21; hard_app-f007 steps 15, 24.
Only steps from 9 on are used: the screen before step 1 was not saved, and from step 9 on it is folded out of the request, so the request can be rebuilt exactly. 20 of 29 such states qualify; ten were spread over the four tasks.

**Versions.** Only these lines of the system prompt differ (`EDITS` in `official/format_replay.py`):

| | Prompt |
|---|---|
| A | Official, unchanged: "A single tool_call block" per reply |
| B | One block; to scroll, two blocks are allowed in one reply, first `mouse_move`, then `scroll` |
| C | One block; to scroll, send `scroll` with `pixels` directly, no `mouse_move` before it |

C is possible in the official interface, with a limit: `scroll` acts where the pointer already is, and the parser ignores a `coordinate` given with it.

**Same in all versions.** Qwen 3.5 9B 4-bit, LM Studio, context 16,384, one request at a time, screenshots, history, official request builder and parser, temperature 0, at most 2,048 tokens, 8 screenshots, folding by 4, thinking on, date pinned to 2026-12-31. Order: state by state, A, B, C. Then, if time permits, everything a second time. With temperature 0 the second pass checks repeatability; it is not new evidence.

**Recorded per reply.** Scroll announced; scroll calls written; valid ones (amount other than 0); scrolls in the parser's action list; movement only; other action; invalid; cut off at the token limit; direction against the announced direction; reasoning text. The VM is off, so nothing is said about effects in an application.

**Checks of the replay.** The prompt token count of A must equal the recorded one. Recorded D45 replies are also checked: does each scroll call written appear in the runner's log?

**Decision, per complete pass of 30 replies:**
- PARSER ISSUE: at least 3 valid scroll calls missing from the parser's list.
- FIX CANDIDATE: B or C gives a parsed scroll in at least 7 of 10 states and in at least 5 more than A, in every complete pass.
- NO-GO: neither gives 3 more than A.
- INCONCLUSIVE: anything between, no complete pass, or A scrolls in more than 3 states (the replay would not reproduce the problem).

**Limits.** Start of work 07:23, stop at 07:53. Inference stops at 07:45, at heat level 3 or at critical memory pressure. No run in the VM follows automatically.
