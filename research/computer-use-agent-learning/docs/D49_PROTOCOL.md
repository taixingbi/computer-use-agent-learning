# D49 protocol: does a faulty action history cause more than missing scrolls?

Fixed on January 1, 2027, before any D49 reply. Recorded states, no VM, no statement about completed tasks. D41 to D48 stay as decided.

**Basis.** The user's plan for D49 reached this project cut off ("... for controlled comparison with"). Question, failure categories, conditions, correction types, unused states and the second model come from it. The thresholds and the details below are set here, because the plan's own are missing.

## Failures, from the audit (`official/audit.py`)

| Failure | Model | Recorded | Used here |
|---|---|---|---|
| Scroll announced, movement sent | Qwen 3.5 9B | 81 steps, 4 tasks | yes |
| Drag or triple-click announced, something else sent | Qwen 3.5 9B | 18 steps, 1 task | 3 states, description only |
| Typing without text, key press without key | Qwen3-VL-8B | 20 steps, 2 runs | yes |
| Unknown action names | Qwen3-VL-8B | 29 steps, 1 run | no, repaired by the adapter since D43 |
| Same call again | both | frequent | no, a consequence of several causes |
| False claim of success | Qwen 3.5 9B | 1 confirmed | no, too few |

## Conditions

| | Request | Kind |
|---|---|---|
| O | as recorded | |
| X | worked example in the prompt. For scrolls and drags: example E of D48 (click, then Ctrl+A). For missing arguments: one typing and one key example | deployable |
| S | earlier failed calls completed as announced | **oracle, diagnosis only: these calls never ran that way** |
| F | each earlier failed step is followed by a line that says what was not carried out | deployable |
| P | earlier failed steps left out, with their screens | deployable |
| PX | P and X | deployable |
| L | control for PX: as many other earlier steps left out, the failed ones kept, and X | control |

F, P and PX find failed steps in the reply itself (announced but not sent, or argument missing), so they need no knowledge of the right answer. No deployable condition shows an action as done that was not. What is known for scrolls is not repeated: X gave 0 of 17 and S 16 of 17 after earlier failures (D47, D48).

## States

- **Scroll, Qwen 3.5 9B, 10:** not used in D46 to D48 and not in the prompt test of D44, all after at least two unsent scrolls. O, F, P, PX, L.
- **Check, Qwen 3.5 9B, 13:** the check states of D48 with X; compared with their version A from D48. Three of them announce a scroll up.
- **Drag, Qwen 3.5 9B, 3:** one run. O, S, PX. In S the end point of the drag is set by hand.
- **Arguments, Qwen3-VL-8B, 13:** two runs of D43; 2 states at the first failure (O, X), 11 after it (all). Many are almost the same situation (the same word typed again), so this is closer to three or four cases than to eleven.
- **Scrolls in the other model, Qwen3-VL-8B, 6:** three first scrolls (O) and three later ones (O, S) from runs of Qwen 3.5. Does this model take over the failure from a history that is not its own? Description only.

A state counts only if O shows the failure again. For steps before step 9, and for conditions that leave steps out, the first screen is a picture of the D45 snapshot. For the D43 and D44 runs it is only similar. Qwen3-VL-8B runs with the D43 adapter for action names.

## Counting and decision

Good: the announced action is sent completely (scroll not against the announced direction; typing with a text; key press with a key). Fail: the same failure again. Other: another valid action. All shares are of all valid states, "other" included.

- **The history effect goes beyond scrolls:** SUPPORTED if S gives at least 70% good in the argument states, NOT SUPPORTED below 30%, else INCONCLUSIVE.
- **F, P, PX, per model:** FIX CANDIDATE with at least 70% good and at least 50 points more than L; NO-GO below 30%; else INCONCLUSIVE. Fewer than 8 valid states: INCONCLUSIVE.
- X harms if more than 2 of the 13 check states get worse than version A.

## Limits

90 minutes in all. Qwen 3.5 first, then Qwen3-VL. Temperature 0, one pass, context 16,384, one request at a time. Stop at heat level 3 or critical memory pressure, 15 s pause before each call at level 2. No VM, no training, no paid service.
