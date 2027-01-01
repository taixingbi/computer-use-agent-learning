# D50: does a prompt example help on whole tasks?

January 1, 2027. Protocol: `research/computer-use-agent-learning/docs/D50_PROTOCOL.md`; each part was fixed before its first reply. Data: `results/official/d50/`. **These are not official MyPCBench scores:** 25 steps, emulation, shorter outputs, changed agent, no paper judge.

## 1. Result

**ENGINEERING FIX ONLY**, for condition C (static prompt example). **Condition B (failed steps removed plus example) was not run:** it missed its entry test.

- **The failure disappears.** In four pairs of runs, the original agent announced 25 scrolls and sent none. With the example it announced 5 and sent all 5. Announced and not sent: **25 → 0**.
- **Fewer steps do nothing.** 36 of 81 checked steps without effect in the original, 8 of 96 with the example.
- **No task gets done.** 0 of 4 in both versions. Rubric items met: 1 of 21 in the original, 0 of 21 with the example.

So the repair removes a real obstacle, and behind it stand others. That better actions lead to finished tasks is **not shown**.

## 2. Why C and not B

B had to send a proper scroll in at least 12 of 17 new recorded states. It did in 9; in the other 8 the model chose another valid action (`reports/D49_ADDENDUM_regression_check.md`). The limit was not changed afterwards. The plan for that case asks for diagnosis. C tests the mechanism found in D46 to D49 directly: **if the first scroll is right, does a faulty history never arise?** Nothing is removed from the history in C, so **this result says nothing about B**.

The text in C: one example that selects a text field and presses Ctrl+A (two calls in one reply), and the sentence "For the scroll action, positive pixels scroll up and negative pixels scroll down." Pre-check on 7 first scrolls of D48: 6 proper, none in the wrong direction.

## 3. The four pairs

Qwen 3.5 9B (4-bit), greedy, same snapshot, one run per task and version, order alternating. A: original, C: with the example.

| | trip cost `aggregation-f004` | pay $500 `situated_action-f011` | tax return `cua_only-f002` | project board `long_horizon-f006` | Total |
|---|---|---|---|---|---|
| | A / C | A / C | A / C | A / C | A / C |
| Seen before in D44, D45 | yes | no | no | yes | |
| Steps | 25 / 25 | 25 / 25 | 25 / 25 | **10** / 25 | 85 / 100 |
| Actions sent as announced | 14 / 25 | 18 / 25 | 19 / 25 | 9 / 25 | 60 of 85 / 100 of 100 |
| Announced, not sent | 11 / 0 | 7 / 0 | 6 / 0 | 1 / 0 | **25 / 0** |
| Without effect (of 24) | 11 / 0 | 9 / 4 | 15 / 3 | 1 of 9 / 1 | **36 / 8** |
| Scrolls sent | 0 / 2 | 0 / 3 | 0 / 0 | 0 / 0 | 0 / 5 |
| Scrolls in the wrong direction | 0 / 0 | 0 / 1 | 0 / 0 | 0 / 0 | 0 / 1 |
| Rubric items met | 0 / 0 of 4 | 0 / 0 of 4 | **1** / 0 of 6 | 0 / 0 of 7 | 1 / 0 of 21 |
| False claim of success | no / no | no / no | no / no | **yes** / no | 1 / 0 |
| Task completed | no / no | no / no | no / no | no / no | 0 / 0 |

**Uncertainty.** The unit is the task, not the step. "Announced, not sent" is lower in all four pairs; the exact paired test gives p = 0.125, the smallest value four pairs can give (two-sided). Steps without effect: p = 0.25, lower in three pairs, equal in one. The size of the difference is convincing, the number of tasks is not. Together with D48, where the same example worked on 5 of 6 first scrolls, the effect on sending scrolls is well supported for this model.

## 4. What the runs did

- **Trip cost.** With the example the model scrolls the hotel receipt to the end and sees "Total charged: $129.00"; the original sent none of its eleven scrolls today and never gets there. **But then it does not go to the bank or the travel application.** It searches the mail for "card charge" until the steps run out. The original goes to the bank and searches for the hotel there. Neither answers.
- **Pay $500.** Both look for the credit card among the payees of the bill page and do not find the transfer. Nothing was paid; the bank tables are unchanged.
- **Tax return.** The original finds the right address with the second one it tries, opens the unfiled 2025 return (the one item met) and gets stuck on its first page with six unsent scrolls. The run with the example types the wrong address, `localhost:3013` (the project board), seven times and never arrives. No scroll was needed there, so this is probably chance, not an effect of the example. One run each cannot tell.
- **Project board.** The original typed an invented message ("3 tasks moved from Backlog to Todo, and 2 tasks completed!") into a group chat, **did not send it**, and reported success after 10 steps. The board was unchanged and the text was still in the input field. With the example the model looked for the project notes in the terminal, found two, and did not manage to read them.

**What holds the runs back once actions arrive:** repeating the same plan (in C, 50 of 100 calls had been sent before in the same run, 39 of 85 in A), not knowing where in an application something is, and not writing down what was found. Repetition is thus **not** solved by the example.

## 5. Side effects and cost

- **Wrong direction:** 1 of 5 scrolls (+5 for "scroll down"), corrected by the model in the next step. The sentence on the sign reduces this error and does not remove it.
- **Unintended changes:** none by either version. Dinoco's reward list (both tax runs) is filled when that application is first opened. In one run TableFind's free tables were renewed; the agent never opened it. The cause was not examined.
- **Cost per step:** about the same. Prompt tokens per call 3,166 and 3,422, output tokens 248 and 222, model time 24 and 23 s.

| | A | C |
|---|---|---|
| Prompt tokens | 269,096 | 342,192 |
| Output tokens | 21,087 | 22,198 |
| Model time | 34 min | 39 min |

C has more in total because one run of A ended early. All eight runs took 1 h 51 min. Highest heat level 2, memory pressure at most "warning", no safety stop, no repeated run.

## 6. The bank data, solved

Open since D44: in every run the checking balance fell by $3,175 and two bookings appeared. **Cause, confirmed in the VM:** the first call to the bank application creates two bookings from the travel application (-$2,257 and -$918). The official runner makes this call at every reset, before the agent's first step. A second call changes nothing (`results/official/d50/bank_cause.txt`). `official/prewarm.py` now makes the calls once before the snapshot. In all eight runs the bank stayed the same.

## 7. Limits

- Four tasks, one run each, one 4-bit model on one server. The fifth pair was not started: the limit was 18:15, the fourth pair ended at 18:16.
- 25 steps instead of 100. Some tasks might be finished with more steps, in either version.
- Verdicts on rubric items are Claude's, from databases, files and steps, and not blind. Two are debatable and marked in `verdicts.json`; counting them as met gives 2 and 1 of 21.
- The example and the sentence were tested together, not separately.

## 8. Reproduce

Setup as in D45. After `settle.sh` and before `boot.sh save`: `prewarm.py`, then `actions.py OUT` after the snapshot. In `research/computer-use-agent-learning/official`:

```bash
export TOOLFMT=official SLEEP=8 STEPS=25 LIMIT=1800 COOL=60 RUNNER=$PWD/alias_run.py TERMFIX=1 FEEDBACK=0 PIN_DATE=YYYY-MM-DD
CONTEXT=original ./batch.sh qwen/qwen3.5-9b out/original tasks/aggregation-f004.json
CONTEXT=example  ./batch.sh qwen/qwen3.5-9b out/example  tasks/aggregation-f004.json     # CONTEXT=clean is condition B
python3 paired.py out results/official/d50/verdicts.json --b example
```
