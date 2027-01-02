# D52: too few steps, or a limit of the model?

January 1, 2027. Protocol, fixed before the first run: `research/computer-use-agent-learning/docs/D52_PROTOCOL.md`. Data: `results/official/d52/`. **These are not official MyPCBench scores:** emulation, shorter outputs, changed agent, no paper judge. Verdicts are Claude's, with evidence for each; they are not human labels.

## 1. Result

**MIXED**, by the rule fixed in advance. Three official tasks, one run each, up to 100 steps, the repaired agent of D50 with Qwen 3.5 9B (4-bit).

- **No task was completed.** 3 of 13 rubric items were met, all in one run and all before step 25.
- **No run used up its 100 steps.** They ended at steps 13, 73 and 64, each time because the model reported success. All three reports were wrong or only partly true.
- **The 87 steps after step 25 brought one milestone and no rubric item.** In 73 of them the model sent a call it had already sent in the same run.

One task made progress after step 25, two did not; hence MIXED. The single late milestone is weak evidence for a larger step budget (section 3). **What stopped these runs was the model ending them, not the limit.**

## 2. Progress at steps 25, 50, 75 and 100

Counts are cumulative. After a run has ended its last value is carried on, in brackets.

| Task | Ended at | Milestones at 25 / 50 / 75 / 100 | Rubric items at 25 / 50 / 75 / 100 | Signal by the rule |
|---|---|---|---|---|
| tax return `cua_only-f002` | 13 | 3 / (3) / (3) / (3) of 6 | 3 / (3) / (3) / (3) of 6 | capability |
| trip cost `aggregation-f004` | 73 | 1 / 1 / 2 / (2) of 5 | 0 / 0 / 0 / (0) of 4 | budget |
| W-2 figures `retrieval-f029` | 64 | 1 / 1 / (1) / (1) of 3 | 0 / 0 / (0) / (0) of 3 | capability |

Progress or repeated activity? Per quarter, runs added up:

| | Steps 1-25 | Steps 26 to the end |
|---|---|---|
| Steps taken | 63 | 87 |
| First-time milestones | 5 | 1 |
| Call already sent before in the run | 14 (22%) | 73 (84%) |
| Screen not seen before | 33 (52%) | 21 (24%) |
| Without effect | 12 of 62 | 16 of 85 |
| Announced and not sent | 0 | 0 |

The repair of D50 holds over long runs: all 150 replies sent what they announced, and no scroll went in the wrong direction. Steps without effect did not increase. **The actions work; they are the same actions again.**

## 3. What the runs did

**Tax return, 13 steps.** The model typed the right address, opened the unfiled 2025 return, went on to the review page with the application's own buttons and did not file it, as asked. The database confirms it (`current_step` 5 to 6, status `review`, not filed). It gave the right refund, $4,781. But it never opened the wage, 1099 or deduction pages, reported none of their amounts, and said it had reviewed them. This is the furthest any official run in this project has got.

**Trip cost, 73 steps.** The hotel total ($129.00) was seen in the mail at step 9. Then the model looked for the card charges in BatBucks, a stock trading application, and typed the city and the booking number into its stock search until step 62. At step 63 it went to the bank, and at step 67 saw "Money out $129.00" for the booking number: the late milestone. It took this for a second cost and answered **$258.00**. Right is $236.20 (hotel 129.00, other charges 38.60, 27.40 and 41.20). *How much the late milestone is worth:* in D50 the original agent reached the same bank page by about step 20. The extra steps mostly made up for the detour. Without this milestone the decision would be CAPABILITY BOTTLENECK.

**W-2 figures, 64 steps.** The model read the text file at step 21; all the requested figures were on the screen. The task also asks to compare them with SpeedTax. The model clicked the bookmark "Dinoco Airlines" again and again, calling it "the SpeedTax bookmark"; SpeedTax is hidden in the overflow menu. From step 28 it typed the address with the right port but with `/dashboard`, a path from the airline's address. SpeedTax's own error page appeared five times (steps 32, 36, 46, 55, 58), with a button "Back to home" that it never clicked. At step 64 it ended with success, "retrieved and verified", and **named no figure and no employer**.

## 4. Failures

Observed, with evidence. Step numbers refer to the reply; pictures are kept locally, replies are in `results/official/d52/runs/`.

| Task | Earliest visible failure | What followed | Final failure |
|---|---|---|---|
| tax return | **Planning**, steps 10-12: goes from the summary ("Completed") to the review page without opening any income or deduction page | amounts never seen | **False completion**, step 13: claims a review that did not take place |
| trip cost | **State understanding**, step 12: takes the stock application for the card account | **Repetition loop**, steps 26-50: 22 of 25 calls sent before, 1 new screen | **Reasoning**, step 73: one charge counted twice; **false completion** |
| W-2 figures | **Action grounding**, steps 1-12: clicks other bookmarks as "SpeedTax" | **State understanding**, from step 32: five error pages, the button never used; **repetition loop**, steps 26-50: 21 of 25 calls sent before | **False completion**, step 64: success without any figure |

| Class | Runs (of 3) |
|---|---|
| False completion | 3 |
| State understanding | 2 |
| Repetition loop | 2 |
| Planning; reasoning; action grounding | 1 each |
| Context across applications | 1, debatable: in the trip run mail and bank were not recognized as the same charge; counted under reasoning |
| Action format; environment or execution; **step budget exhausted** | **0** |

**Supposed causes, not tested.** The model may treat a page name or a summary as proof that the content was seen. It does not seem to use its own history: the same call comes back after it has failed. Only the last 8 screenshots are sent, so the W-2 figures of step 21 were no longer visible as a picture for most of the run; no reply repeats them. Which of these matters, or whether the 4-bit version or this agent is at fault, cannot be told from three runs.

## 5. Side effects and cost

- **No harmful change.** Nothing was paid, sent or filed. The tax return moved on to the review step, which the task asks for. Applications fill some tables when first opened (airline rewards, taxi profile and cards, shop profile, restaurant times); two mails got new numbers without a visible action by the agent.
- **Cost.** 769,880 prompt tokens, 30,799 output tokens, 81 minutes of model time, 110 minutes of runs. Later steps cost more: about 3,400 prompt tokens per call in the first 25, 7,300 to 7,700 after step 50.

## 6. Limits

- **One run per task, three tasks, one model.** In D50 the same agent typed a wrong address seven times in the tax task and never arrived; here it arrived at step 4. The difference between single runs is therefore large, and no comparison with D50 is safe.
- One setting differs from D50: context 24,576 instead of 16,384, as a precaution. The bank data stayed stable before the runs.
- The tax run ended before step 25. It counts by the rule, but says nothing about steps 26 to 100.
- The milestones were fixed by Claude before the runs. Debatable: rubric item R2 of the trip task (the bank was searched, but only for the booking number).
- The local judge was not run; it is not reliable (D51), whose validation by people is still **PENDING**.

## 7. Decision and next step

- **MIXED.** More steps are not worth their cost for this model on these tasks. 100 steps are not needed as a default: no run got beyond 73.
- **ENGINEERING FIX ONLY** (D48 to D51) stays as it is. The prompt example may stay in use; that it leads to finished tasks is still not shown.
- **No training.** False completion appears in all three runs. That makes it a question for a later study, not a proven learning signal: three runs, one model, no validated judge.

**Recommended, not approved:** do not extend the runs further. First run these three tasks once with a clearly stronger model in the same virtual machine. If it finishes them, the limit lies in the small model; if it does not, the agent or this setup is the obstacle. This needs a paid interface or another machine, so it needs a decision on budget. Without one, the free alternative is to repeat the three runs, to measure how much single runs differ.
