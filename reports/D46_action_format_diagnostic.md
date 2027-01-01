# D46: why does the announced scroll not arrive? Action format diagnostic

2027-01-01. Engineering diagnostic without the virtual machine, not a benchmark result and not a research contribution. Protocol, fixed before any reply: `research/computer-use-agent-learning/docs/D46_PROTOCOL.md`. Data: `results/official/d46/`.

## 1. Result

**NO-GO.** Changing the format rule in the prompt does not make the model scroll.

| | A: official | B: two calls allowed | C: direct scroll |
|---|---|---|---|
| Replies | 10 | 10 | 10 |
| Scroll announced in the text | 9 | 8 | 8 |
| Scroll calls written, valid | 0 | 0 | 0 |
| **Scrolls accepted by the parser** | 0 | 0 | 0 |
| Only the mouse movement | 9 | 8 | 8 |
| Another action | 1 | 2 | 2 |
| Invalid or ambiguous | 0 | 0 | 0 |
| Cut off | 0 | 0 | 0 |

- **Not the parser.** In the recorded D45 runs all 5 scroll calls that the model wrote were carried out (348 replies). In this test the model wrote no scroll calls, so nothing could be dropped.
- **Not the one-action rule alone.** Version B allows movement and scroll in one reply, and the model still sent only the movement.
- **It is the model's output.** It announces the scroll, writes a movement, and in the next steps treats the scroll as done.

## 2. Test

Ten recorded states from D45 (without feedback line) in which Qwen 3.5 9B announced a scroll and sent only `mouse_move`. Each was asked again with three system prompts that differ in one or two lines:

| | Rule in the prompt |
|---|---|
| A | Official: a single tool call per reply |
| B | To scroll, two calls in one reply are allowed: first `mouse_move`, then `scroll` |
| C | To scroll, send `scroll` with `pixels` directly, without `mouse_move` before it |

Model, screenshots, history, decoding, official request builder and official parser are the same. **The replay is exact:** for version A the prompt has the recorded number of tokens in 10 of 10 states, and the reply is word for word the recorded one in 9 of 10. In the other state (`long_horizon-f006` step 15) the server answered differently although the temperature is 0, so replies are not fully repeatable.

Replies by state (m = only the mouse movement, S = scroll, o = another action):

| State | A | B | C |
|---|---|---|---|
| `aggregation-f004` step 17 | m | m | m |
| `aggregation-f004` step 21 | m | m | m |
| `hard_app-f007` step 15 | m | m | m |
| `hard_app-f007` step 24 | m | o | o |
| `long_horizon-f006` step 9 | m | m | m |
| `long_horizon-f006` step 15 | o | o | o |
| `long_horizon-f006` step 23 | m | m | m |
| `preference_inference-f023` step 9 | m | m | m |
| `preference_inference-f023` step 15 | m | m | m |
| `preference_inference-f023` step 22 | m | m | m |

"Other action" means that the model chose something else, for example a click on a filter. Those replies do not announce a scroll. No reply was invalid, ambiguous or cut off.

**Version C has a limit in the interface.** `scroll` acts where the pointer is, and the official parser ignores a `coordinate` given with it. A scroll without a movement can therefore hit the wrong area.

## 3. Root cause

| Candidate | Evidence | Assessment |
|---|---|---|
| Parser or runner drops the scroll | 5 of 5 written scrolls carried out; none written here | **Excluded** for this failure |
| One action per reply | Allowing two calls changes nothing (B) | **Not sufficient** as the cause |
| The model does not know that scrolling needs its own action | Saying so changes nothing (C; also 0 of 12 in D44 with a similar sentence) | **Not solved by telling it** |
| The model repeats its own earlier pattern | see below | **Best supported, not proven** |

**The first scroll of a run decides the rest.** Looked at after the protocol was fixed, so this is a lead and not a tested result:

| Runs with announced scrolls | First one | Later announced scrolls that were sent |
|---|---|---|
| D45, 3 runs | sent | 2 of 2 |
| D45, 7 runs | not sent | **0 of 51** |
| D44, 4 runs | not sent | **0 of 19** |

The history shows the model its own words "scroll down" next to a mouse movement. Its reasoning shows that it believes in the scroll: "the email list remains unchanged despite multiple scroll actions with increasing scroll amounts (10, 20, 30)". No scroll had been sent.

Two facts speak against this as the full explanation. At the first scroll of a run there was nothing to repeat, and the scroll was still missing in 7 of 10 runs of D45. And in the D45 runs with feedback, the history did say that the scroll was not carried out, and no scroll followed (0 of 25).

## 4. What this does not show

- **All ten states already hold earlier scrolls that were not sent** (1 to 9). Whether B or C would help at the first scroll of a run is open. Those states could not be rebuilt exactly, because the screen before step 1 was not saved.
- Ten states from four runs of one 4-bit model on one server are not ten independent cases.
- The VM was off. Nothing here says what a scroll would do in an application.
- B and C each are one wording.

## 5. Human annotation: ready

Checked in a separate Chrome profile with test clicks, which were deleted afterwards. **No human label exists, and none was made up.** Judge validation stays PENDING.

| Check | Result |
|---|---|
| Items reachable | 72 of 72, in 14 runs, each with all three choices |
| Steps and screenshots | 291 steps, 291 of 291 images load |
| Local judge hidden | none of 172 judge texts is in the page; nothing is preselected |
| Resume | 70 test labels still there after a reload and after a browser restart |
| Export | `labels.json` with 70 of 70 test labels |

Use the same browser until the end. The labels are stored there, and the page cannot load an exported file again. "Save labels" can be pressed at any time as a backup.

## 6. Deviations

- **One pass instead of two.** A pass took about 15 minutes, so the second did not fit. With one reply of A differing from the recording, a second pass could have changed single replies.
- The inference stop was moved from 07:45 to 07:48 to complete the first pass. This was decided after 23 of 30 replies, none of them with a scroll.
- The first start ended in an error of my own check before any reply; the check was moved, the prompts were not changed.
- The heat level reached 2; the stop is at 3.

## 7. Next step, not approved

One short replay without the VM could test the lead: same states, but with the history corrected, so that each earlier announced scroll is shown either with a scroll call or with its text removed. If the model then scrolls, the agent can be repaired by never letting such a reply into the history: refuse it and ask again. No training and no further benchmark runs follow from D46. D41 to D45 are unchanged.
