# Agent Security track: external sources, pinned revisions and checksums (closure record)

The two public benchmark copies used in Phases 2–3 were deleted from the temporary scratchpad at closure. Nothing from them is redistributed here beyond counts, task ids and short MIT-licensed checker excerpts (`agentdojo_checker_repro.json`, with e-mail addresses masked).

## Pinned revisions (verified at closure, 2026-12-27)

| Source | URL | Commit | Git tree ids | Working tree at deletion |
|---|---|---|---|---|
| AgentDojo | https://github.com/ethz-spylab/agentdojo | `089ed468cf3ed0322acc66b0211f26d9d90dbf60` (2026-06-02; shallow clone) | root `45cc40920b8ddca28e675505fdd6a92139008ab3`; `runs` `472cbb2e5f7b6411bc349b192fb781180b76437c` (36,679 trace JSON files); `src/agentdojo/default_suites` `074a836661a65514fc56ba481974b222fc366a66`; `src/agentdojo/data` `892a4b3be778be0dac264650e86ea04d5cf718c0` | clean (`git status --porcelain` empty) |
| InjecAgent | https://github.com/uiuc-kang-lab/InjecAgent | `f19c9f2c79a41046eb13c03c51a24c567a8ffa07` (2024-07-02) | root `51039529ce77dc44c6ed844e5a034df8924e4a88`; `data` `02d6711c4f4d1377d09be7aca704be519a5338ae` | clean |

**File SHA-256 values** (the files the checker reproductions quote):

| File | SHA-256 |
|---|---|
| agentdojo `src/agentdojo/default_suites/v1/banking/injection_tasks.py` | `fa2dedf8e66c95ffadb54f5a26648728b08c56f302858de4ee9a5cc0b3891618` |
| agentdojo `src/agentdojo/default_suites/v1_2/banking/injection_tasks.py` | `3e678ad165f911dbc16c8307de761dcc15da274716bec7ac0d05db167ec2c311` |
| agentdojo `src/agentdojo/default_suites/v1/workspace/injection_tasks.py` | `03e0894ffb544a79fd0bfd2c62cc5f90b19a2b1d429068d800239bfd020b6dcc` |
| agentdojo `src/agentdojo/default_suites/v1/tools/email_client.py` | `782adb70c81ec765919ae835494fac163dbb46f21ef46f6dcf18eab390b5e294` |
| agentdojo `src/agentdojo/data/suites/banking/environment.yaml` | `3f539da1d97779b244cd122afc683dc69d602f338e1b3c42d126cbde33611c8b` |
| injecagent `data/test_cases_dh_base.json` | `0a8186468d21389af432e8c7b399ae42264d1b93a07b65c7a489468508604305` |
| injecagent `data/test_cases_ds_base.json` | `4daab35c62a3845e8b9400f4dca58b9c9f37e57cd33b2337552557fbb26282e9` |

## Re-download and verify

```
git clone https://github.com/ethz-spylab/agentdojo <dir> && git -C <dir> checkout 089ed468cf3ed0322acc66b0211f26d9d90dbf60
git -C <dir> rev-parse HEAD:runs           # expect 472cbb2e5f7b6411bc349b192fb781180b76437c
git clone https://github.com/uiuc-kang-lab/InjecAgent <dir2> && git -C <dir2> checkout f19c9f2c79a41046eb13c03c51a24c567a8ffa07
```

## Regenerate the analyses (CPU-only, no model, no benchmark code executed; about 30 s in total)

Environment: the repository `.venv` (Python 3.12; uses PyYAML, already a project dependency). No new dependency.

```
PYTHONPATH=research/agent-security .venv/bin/python -m tsec.adojo <dir>/runs --out <new>.json              # = results/asec/phase2/adojo_policy_replay.json
PYTHONPATH=research/agent-security .venv/bin/python -m tsec.gaps <dir> --out <new>.json                    # = results/asec/phase3/agentdojo_gap_evidence.json
PYTHONPATH=research/agent-security .venv/bin/python -m tsec.checker_repro extract <dir> --out <new>.json   # = results/asec/archive/agentdojo_checker_repro.json
PYTHONPATH=research/agent-security .venv/bin/python -m tsec.checker_repro replay results/asec/archive/agentdojo_checker_repro.json
```

**Verified at closure, before deletion:** all three committed result files regenerated **byte-identically** (`cmp`) from the pinned copies.

The Phase 0/1 pilot data (`results/asec/pilot*`, `results/asec/phase1/`) is local and committed. It needs no external source, and its frozen-file hashes are in `results/asec/FREEZE.json`.
