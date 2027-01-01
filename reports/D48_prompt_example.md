# D48: an example in the prompt helps at the first scroll, not after failed ones

2027-01-01. Engineering diagnostic without the virtual machine, no statement about completed tasks. Protocol, fixed before any reply: `research/computer-use-agent-learning/docs/D48_PROTOCOL.md`. Data: `results/official/d48/`. Follows D46 and D47.

## 1. Result

**INCONCLUSIVE by the rule fixed in advance.** The example gives a good scroll in 5 of 13 new states (38%; 70% were needed), and 3 of 13 check states got worse (2 were allowed). Behind the average are two very different groups:

| Good scrolls | First scroll of a run | Later, after scrolls that were not sent | Development states (D46/D47) |
|---|---|---|---|
| A: official prompt | 0 of 6 | 0 of 7 | 0 of 10 (D46) |
| **B: one worked scroll example** | **5 of 6** | **0 of 7** | **0 of 10** |
| C: the same rule in words | 1 of 6 | 0 of 7 | 0 of 10 |
| E: worked example without a scroll | **5 of 6** | 0 of 7 | 0 of 10 |
| D: corrected history | does not exist | **7 of 7** | 9 of 10 (D47) |

A is 0 in the new states by construction: a state counts only if A announces the scroll and sends the movement alone.

- **The history outweighs the prompt.** Once the request holds the model's own unsent scrolls, the example changes nothing (0 of 17 with the development states). Correcting the history works in 7 of 7 new states, which confirms D47 on states not used before.
- **At the first scroll the example works.** The one exception is a state in which B, C and E all chose a click instead.
- **The example does not have to be about scrolling.** E shows a click followed by Ctrl+A and does as well as B. What helps seems to be the sight of two calls in one reply. Saying so in words helped once.

## 2. Side effect: the wrong direction

The example scrolls down. In all three states in which the model announced a scroll **up** under version B, it sent a negative amount, which is **down**. Under the official prompt one of the same three was wrong.

| Announced "up" | A | B | D and version S of D47 | E |
|---|---|---|---|---|
| Right direction | 2 of 3 | **0 of 3** | 5 of 5 | 1 of 1 |

Small numbers, but the loss of two working scrolls is real. Amounts were not copied: the example's -4 never appears, the sign may have been. Version B should not be used as it is. An example in both directions, or E, would have to be tested.

## 3. Check states

- Ten steps with a click, typing, key, wait or end: nine keep the same kind of action. In one (`cua_only-f011` step 23) the model no longer ends the task but clicks on. The recorded end was the false claim of success from D45, so this change is not clearly harm. It counts as such by the rule.
- No reply was invalid or cut off, and the parser lost no scroll.

## 4. Rebuilding the states

- The prompt length matches the recording in 27 of 27 requests of version A. 21 of 27 replies are word for word the recorded ones. The six others are all before step 9, where the unsaved first screen is replaced by a picture of the same snapshot without the mouse pointer.
- One of 14 states was dropped: asked again, A sent the scroll (`preference_inference-f023` step 6).

## 5. Deviations and limits

- **The variability test did not fit:** 3 of 18 replies, no conclusion. The 60 minutes of model time were used up.
- The protocol names one D44 state with a stand-in first screen. There are two: `b aggr 3` and `b aggr 8`.
- New states, but the same four tasks and applications as before, and one 4-bit model. First scrolls: six states from three tasks with a good answer in B.
- Only the next reply was examined, not what follows from it.
- Nothing here shows more completed tasks.

## 6. What follows

If the example makes the first scroll succeed, the history may never fill with unsent scrolls, and then the later states would not arise. That is a hypothesis about whole runs. It needs the VM. The direction error must be solved first.

Not approved. No training follows. D41 to D47 keep their decisions.

## 7. Found on the way: why the bank data changes

Open since D44. At each reset the official runner calls every application once (`_prewarm_lazy_dbs` in `env.py`); its comment says this starts a first-run migration and backfill. The bank then receives two bookings of the travel application, and the balance goes from $58,892.25 to $55,677.25. This happens before the agent's first step, was identical in all 14 D45 runs and did not appear in the service check without the runner. So it is most likely part of the official start and no disturbance. Derived from code and recorded data; not yet confirmed by a single call in the VM.
