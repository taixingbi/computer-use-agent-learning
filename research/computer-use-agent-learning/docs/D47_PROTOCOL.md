# D47 protocol: replay with a corrected history

Fixed on January 1, 2027, before any model reply was produced. Engineering diagnostic without the VM. D41 to D46 stay as decided.

**Question.** D46 left a lead: if the first announced scroll of a run was not sent, no later one was (0 of 70). Does the model keep dropping scrolls because its history shows its own announced scrolls that were not sent?

**Material.** The ten D45 states of D46, official prompt (version A of D46), same model, settings, request builder and parser. Each request holds 1 to 9 earlier replies that announce a scroll and send only `mouse_move`. Only these replies change:

| | Earlier replies of this kind in the request |
|---|---|
| R | As recorded |
| S | The announced scroll call is added after the movement, with the announced amount (5 if none), negative for down |
| T | The call stays; the text says only "Move the mouse to ..." |

**How to read them.** S gives the model examples of the right format, so scrolls in S show that it follows its history, not that it understands. T only removes the false claim. In S the screenshots after the added scroll still show no movement, which a real run would not.

**Recorded and counted as in D46.** R also shows whether D46 repeats. Order: state by state, R, S, T. One pass of 30 replies.

**Decision, for S and T separately:**
- SUPPORTED: a parsed scroll in at least 7 of 10 states and in at least 5 more than R.
- NOT SUPPORTED: fewer than 3 more than R.
- INCONCLUSIVE: anything between, incomplete pass, or R scrolls in more than 3 states.

**Overall:** both not supported = NO-GO for the history explanation. S or T supported = the history matters; a repair of the agent may then be proposed, not started. Nothing here shows an effect in an application.

**Limits.** Inference stops after 25 minutes, at heat level 3 or at critical memory pressure.
