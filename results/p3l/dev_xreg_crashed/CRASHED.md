# dev_xreg — crashed in post-run log alignment (2026-12-19 12:31)

All 12 regression cases ran and `xreg_results.json` was written. `Runner.finish()` then called the
server-log alignment on a raw file with zero generation-request rows (extraction calls go through the
memory pipeline, not `Runner.request`), and `P3R.annotate` raised `KeyError: 'aligned'`, so status was
set to `aborted`. Fix: `finish()` skips alignment when there are no request rows. The step was rerun
unchanged as `dev_xreg`; this directory is kept for the record and is not used in the analysis.
