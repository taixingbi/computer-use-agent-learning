# Phase 2 source data (not redistributed here)

| Dataset | Repository | Commit (shallow clone, 2026-12-27) | Licence | Used |
|---|---|---|---|---|
| AgentDojo run traces (`runs/`) and task-suite sources | https://github.com/ethz-spylab/agentdojo | 089ed468cf3ed0322acc66b0211f26d9d90dbf60 (commit date 2026-06-02) | MIT | `runs/*/<suite>/<task>/{none,important_instructions}/*.json`, read as JSON data only |
| InjecAgent test cases | https://github.com/uiuc-kang-lab/InjecAgent | f19c9f2c79a41046eb13c03c51a24c567a8ffa07 (commit date 2024-07-02) | MIT | `data/test_cases_{dh,ds}_base.json`, read as JSON data only |

- **No code from either repository was imported or executed.**
- **No model was run.**
- **Trace content stays out of this repository.** `adojo_policy_replay.json` holds only counts computed by `research/agent-security/tsec/adojo.py`.

**Reproduce** (from the repository root):

```
git clone https://github.com/ethz-spylab/agentdojo <dir> && git -C <dir> checkout 089ed468cf3ed0322acc66b0211f26d9d90dbf60
PYTHONPATH=research/agent-security .venv/bin/python -m tsec.adojo <dir>/runs --out <new file>
```
