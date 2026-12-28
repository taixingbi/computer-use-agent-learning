# dev_l3 (first attempt) — INVALID, kept as a record

- Started 2026-12-18 07:24:08 on AC power. 1,804 of about 3,600 requests were written before I stopped it at 12:2x.
- At 07:32:37 the lid was closed. macOS entered clamshell sleep, and `caffeinate -i -s` cannot prevent that.
- The power source changed to battery. The system then slept, with brief maintenance DarkWakes, until the lid was reopened at 12:12:35.
- 919 rows (38 sessions) were issued inside that window: 916 on battery, many during DarkWake. In many of those rows the request's wall time exceeds its `perf_counter` time by about 1,000 s, because the monotonic clock stops during sleep.
- A further 165 rows after the lid was reopened were also on battery.
- Latency and cache measurements from this run are not usable. It is excluded from all analysis and rerun in full as `dev_l3`, with new guards: a stop when sleep is detected, and a stop when the power source changes.
- Rows before 07:32:37 (885 rows, AC) were clean, but they are also replaced by the full rerun, for consistency.
