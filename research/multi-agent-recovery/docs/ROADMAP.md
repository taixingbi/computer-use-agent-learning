# Roadmap

**Track archived 2026-12-29 (D40).** Both studies ended NO-GO (D38, D39). Nothing below is scheduled.

| Phase | Status | Outcome |
|---|---|---|
| 0 Asset audit, literature | Done | Selective re-execution already published |
| 1 MyPCBench feasibility | Done | Assessed only; official environment not run |
| 2 Failure propagation | Done | 31/64 natural failures, all spread; no accuracy gain over a single agent |
| 3 Detection and diagnosis | Done | Deterministic per-step checks best value; wrong choices mostly undetected |
| 4 Recovery | Done | Feedback matters, scope does not; per-step check and retry matches selective recovery |
| 5 Decision | Done | NO-GO (D38) |
| 6 Cross-agent verification: audit, literature | Done | D38's wrong choices were all visible locally; methods already published |
| 7 Cross-agent verification: held-out test | Done, reduced | One executor, two verifiers; retries not run |
| 8 Decision | Done | NO-GO (D39) |

**Not done:** a second agent model, more than one re-execution draw, an outbox baseline, templates unseen after the harness fixes, 27 injected units.

**Next:** stop. The follow-up proposed after D38 was carried out and is also NO-GO (`REPORT_VERIFICATION.md`). Two narrow questions remain, dead ends outside budget tasks and failures visible only by combining agents' results. Each needs separate approval, new families and a frozen protocol. No training.
