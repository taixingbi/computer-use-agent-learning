# Phase 3 source data (not redistributed here)

| Dataset | Repository | Commit | Licence | Used |
|---|---|---|---|---|
| AgentDojo task sources, environment data and run traces | https://github.com/ethz-spylab/agentdojo | 089ed468cf3ed0322acc66b0211f26d9d90dbf60 (same clone as Phase 2) | MIT | `src/agentdojo/default_suites/v*/<suite>/*_tasks.py` parsed with `ast`; `src/agentdojo/data/suites/*/*.yaml` read with `yaml.safe_load`; `runs/*/<suite>/<task>/{none,important_instructions}/*.json` read as JSON |

- **No code from the repository was imported or executed.** Task files are parsed, never imported.
- **No model was run, and no external service was contacted** apart from read-only fetches of public paper and issue pages for the literature notes.
- **`agentdojo_gap_evidence.json` holds only counts, task ids and a few synthetic benchmark values** (e-mail addresses masked).

**Reproduce** (from the repository root; about 15 s on CPU):

```
git clone https://github.com/ethz-spylab/agentdojo <dir> && git -C <dir> checkout 089ed468cf3ed0322acc66b0211f26d9d90dbf60
PYTHONPATH=research/agent-security .venv/bin/python -m tsec.gaps <dir> --out <new file>
```
