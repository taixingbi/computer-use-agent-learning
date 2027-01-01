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

NEWCASES

The new page can also **load** a saved file and continue from it, which the first page cannot. Tested in a browser with a throwaway copy: labels survive a reload, a label already given wins over the loaded one, entries of other pages are ignored, and both pages keep their labels apart. Like the first page it shows request, steps, screenshots and data changes, and neither the judge's verdicts nor which version of the agent was running. One hint remains: a reader who knows the experiment could guess the version from how scrolls are sent.

## 4. What the cases cover

Wanted were false success, partial success, wrong changes and unclear evidence.
COVERAGE

## 5. How to finish this

1. Open a page, enter initials, label, press "Save labels". For a first useful figure, one person and the 72 items are enough; for agreement between people, two are needed.
2. `python3 annotate.py --agree LABELS.json KEY=JUDGE_DIR...` compares them with the judge: accuracy, false passes, false fails and kappa.
3. The judge has graded only the seven D44 runs. Before a comparison on D45 and D50 runs it would have to grade these as well.

Until then every verdict in D44, D45 and D50 is Claude's, from databases, files and recorded steps.
