# D47: with an example in its history, the model sends the scroll

2027-01-01. Engineering diagnostic without the virtual machine, not a benchmark result. Protocol, fixed before any reply: `research/computer-use-agent-learning/docs/D47_PROTOCOL.md`. Data: `results/official/d47/`. Follows `reports/D46_action_format_diagnostic.md`.

## 1. Result

**The history matters: SUPPORTED for version S, NOT SUPPORTED for version T.** Ten recorded D45 states, official prompt, one pass. Only the earlier replies that announced a scroll without sending it were changed:

| | R: as recorded | S: announced scroll call added | T: claim removed from the text |
|---|---|---|---|
| Replies | 10 | 10 | 10 |
| Scroll announced in the text | 9 | 9 | 7 |
| **Valid scrolls accepted by the parser** | **0** | **9** | **0** |
| Only the mouse movement | 9 | 0 | 8 |
| Another action | 1 | 1 | 2 |
| Invalid or cut off | 0 | 0 | 0 |

- **Every scroll announced in S was sent** (9 of 9), always as movement plus scroll in one reply. In the tenth state the model chose a click in all three versions.
- **One example was enough** in `aggregation-f004` step 17, the only state with a single corrected reply.
- **It is not only copying.** All nine go in the announced direction, and some amounts (10, 50) are not in the corrected history of that state.
- **Removing the false claim does not help.** In T the model announces scrolls again and sends the movement only.

## 2. What this means

- **The model can write the scroll call**, in the official format and with the official prompt. It is not a missing ability, and the one-action rule in the prompt does not stop it.
- **It needs an example, not a clean slate.** D46 suggested that the model repeats its own failed pattern. That is only half right: without the pattern (T) it still fails. What changes the behaviour is a correct example in the history. Instructions did not do it (D44, D46), and neither did a message after the failure (D45).
- This also fits the first scrolls of the recorded runs: when the first one was sent, the later ones were too.

**Correction to D46.** Its proposed repair, to refuse such a reply and ask again, is not supported: T resembles that case and gives 0 of 10.

## 3. Limits

- Ten states from four runs of one 4-bit model are not ten independent cases. One pass.
- **S shows imitation of a format, not understanding.** The added calls were never carried out, so the screenshots after them show no movement. A real run would look different.
- Nothing shows that the scrolls would have the right effect in an application, or that any task would be completed.
- The first scroll of a run, where no example exists yet, was not tested.
- Drags and triple-clicks, which the model also announces without sending, were not tested.

## 4. Run

- 30 of 30 replies, 09:47-10:01, highest heat level seen 2 (stop at 3). No deviation from the protocol.
- Version R repeats D46 version A in 10 of 10 states, word for word, with the recorded prompt length. That includes the one state that differs from the D45 recording.

## 5. Next step, not approved

Repair the agent: when a reply announces a scroll and sends only the movement, the agent adds the scroll itself and records the completed reply in the history. This also supplies the example that is missing at the first scroll. It changes the official agent, so results would be labelled as such. Whether it helps with tasks needs runs in the VM. A cheaper alternative is one worked example in the prompt, which can be tested without the VM.

No training follows. D41 to D46 keep their decisions.
