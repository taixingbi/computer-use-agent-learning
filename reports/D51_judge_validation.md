# D51: is the local judge validated against people?

January 1, 2027.

## 1. Result

**Human validation: PENDING.** No human labels exist, so no accuracy, precision, recall or agreement with people can be given. The comparison of D44 (the local judge wrongly passed 6 of the 7 items it passed) is against Claude's verdicts. **That is no substitute for independent people**, and the judge stays unusable for scores.

## 2. The existing package

`~/.cache/mypcbench-d44/annotation/index.html` on the project computer; not in this repository, because it holds benchmark screenshots.

| Check | Result |
|---|---|
| Rubric items | 72 of 72, no duplicate |
| Runs and steps | 14 runs, 291 steps |
| Screenshots | 291 of 291 present |
| Judge verdicts in the page | none |
| Progress is saved and survives closing | yes, in the browser (tested in D46) |
| Export | yes, "Save labels" |
| Human labels so far | none found: no exported file. Labels kept only in a person's browser cannot be seen from outside |

The page was **not changed** today, so labels already given in a browser remain.

## 3. New cases from D50

`~/.cache/mypcbench-d50/annotation/index.html`, also local only: **42 items** from the 8 runs of D50, 191 screenshots, none missing.

The new page can also **load** a saved file and continue from it, which the first page cannot. Tested in a browser with a throwaway copy: labels survive a reload, a label already given wins over the loaded one, entries of other pages are ignored, and both pages keep their labels apart. Like the first page it shows request, steps, screenshots and data changes, and neither the judge's verdicts nor which version of the agent was running. One hint remains: a reader who knows the experiment could guess the version from how scrolls are sent.

## 4. What the cases cover

Wanted were false success, partial success, wrong changes and unclear evidence.

- **False success:** the project board run of the original agent. It reported success although the message it had typed was never sent and the board was unchanged.
- **Partial success:** the tax return run that opened the right return and went no further.
- **Unclear evidence:** two items where the verdict here is marked as debatable.
- **Wrong changes:** none occurred in D50; the first page has one (`cua_only-f011`, D45).

## 5. The local judge on the D50 runs

Qwen3-VL-8B with the official judge code, one pass, 16 minutes, after the verdicts here had been committed (`28c955bb`). Data: `results/official/d50/local_judge.json`. **Agreement with Claude's verdicts is no validation.**

| | Items | Passed by the judge | of these, not met by Claude's verdict | Missed |
|---|---|---|---|---|
| D50, original agent | 21 | 4 | 3 | 0 |
| D50, with the example | 21 | 3 | 3 | 0 |
| **D50, all** | **42** | **7** | **6** | **0** |
| D44, for comparison (pass 1) | 43 | 7 | 6 | 0 |

One of the six is debatable. The pattern of D44 repeats: generous, never too strict.

**The silent failure deceives the judge too.** In the false success above it writes that the agent "scrolled to view tasks"; that scroll was announced and never sent. And it accepts the message as posted because it is "visible in the input field, ready to be sent". A judge that reads what an agent *says* inherits the agent's error. Two cases, no measurement, but a reason to check sent actions and databases, not texts.

## 6. How to finish this

1. Open a page, enter initials, label, press "Save labels". For a first useful figure, one person and the 72 items are enough; for agreement between people, two are needed.
2. `python3 annotate.py --agree LABELS.json KEY=JUDGE_DIR...` compares them with the judge: accuracy, false passes, false fails and kappa.
3. The judge has graded the D44 and D50 runs. For the D45 items it would still have to.

Until then every verdict in D44, D45 and D50 is Claude's, from databases, files and recorded steps.
