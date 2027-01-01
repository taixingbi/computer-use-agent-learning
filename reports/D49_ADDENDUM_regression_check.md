# D49 addendum: does the combined intervention hold up in new states?

January 1, 2027. Rule fixed before any reply: `research/computer-use-agent-learning/docs/D50_PROTOCOL.md`, part 1. Data: `results/official/d50/regress.jsonl`. The D49 report and its thresholds stay as they are.

## 1. Result

**Not released for the VM.** The wrong-direction problem is largely solved, but the intervention sends the scroll in only **9 of 17** new states; the rule asked for 12.

| Rule | Needed | Found | |
|---|---|---|---|
| (a) new states with a scroll that is not in the wrong direction | 12 of 17 | **9 of 17** | missed |
| (b) scrolls in the wrong direction, all replies | at most 1 | 1 of 10 | met |
| (c) ordinary steps harmed | at most 1 of 8 | 0 of 8 | met |

D49 had found 7 of 10 with the same idea, exactly at its threshold. **On new states that figure is not confirmed.** What is confirmed: the old failure (announce a scroll, send only the movement) came back in **0 of 17**.

## 2. Why scrolls went the wrong way

The official tool description for the amount reads, in full, "Scroll amount.". **Nothing tells the model that positive means up.** The unchanged agent therefore already gets it wrong: in `retrieval-f032` (D45) it announced "scroll up" twice and sent -5 and -10. An example with a negative number (D48) then tips the guess, 3 of 3 upward scrolls went down.

The repair is one sentence that names both directions, and an example without any scroll in it, so there is nothing to copy. On the seven new states that had announced a scroll up:

| | proper scroll | wrong direction | another action |
|---|---|---|---|
| D49 version | 2 | 1 | 4 |
| with the sentence | 3 | 0 | 4 |

One wrong direction remains: `retrieval-f032`, step 6, where the unchanged agent also sends -5. Three upward scrolls more or less are too few to measure the sentence; it removes a real gap in the description.

## 3. What the other 8 replies do

They are valid actions, no failures of the old kind. Checked against the screenshots:
- 6 hit what they name: the next week (2), the Writer icon, the Files tab, "Show details" in the mail, a channel in the list;
- 1 clicks on plain text, which does nothing;
- 1 names `#dundie-awards-planning`, which is not on the screen, and clicks `#random`.

With the failed steps gone, the model is back at an earlier point and may well decide differently. Whether that is better cannot be seen from one reply. By the rule these do not count as good.

## 4. What is left out, and what is not

- The rule is narrower than in D49: a step is left out only if nothing but a pointer movement was sent. In the recorded runs, three "triple-clicks" ran as double-clicks; D49 would have hidden these executed actions, now they stay.
- Apart from replies cut off at the length limit, the text of every failed step is a single line with the announcement. No figures or notes are lost.
- The task text and the newest screen are always in the request. Only the screen *before* a failed step goes.
- The complete record stays in the runner's log and in a request log for every step (`official/clean_history.py`). Nothing is ever added to the history.

## 5. Limits

17 states come from 9 runs (the protocol says 8, a counting mistake); six of them are almost the same calendar screen. In feedback runs of D45 the notes of that time were not shown. One pass, temperature 0, one model. Only the next reply was tested.

The 11 text and key states of D49 are two underlying runs, as noted there. They were not tested again.
