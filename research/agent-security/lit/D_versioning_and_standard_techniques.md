# D. Versioning, history, and standard restore techniques (desk research, 2026-12-27)

Question: after attacker content OVERWROTE a legitimate memory entry in place (UPDATE in an extract-then-update memory layer), do existing agent-memory systems or standard data-management techniques keep enough history to restore the legitimate value?

All claims below come from pages fetched on 2026-12-27. "Not confirmed" means the fetched page did not establish the point.

## Agent memory systems

- **Mem0 (mem0ai)**
  - *History kept:* Yes. Open-source Mem0 writes a SQLite `history` table (default `~/.mem0/history.db`). Its columns are `id, memory_id, old_memory, new_memory, event, created_at, updated_at, is_deleted, actor_id, role`. `get_history(memory_id)` returns the rows in time order. The platform API has `GET /v1/memories/{memory_id}/history/`, which returns `old_memory` ("the previous state of the memory"), `new_memory`, `event` (ADD/UPDATE/DELETE), and `input` ("the conversation input that led to this memory change").
  - *Prior value recoverable:* Yes as data. The pre-UPDATE text sits in `old_memory`, and the input that triggered the write is also recorded on the platform API, which gives a provenance hook.
  - *Restore:* No restore or revert function exists in `storage.py`. The history is only written and read; `reset()` drops it. Restoring means reading `old_memory` and calling `update()` yourself. That works per entry, but by hand.
  - *Paper (2504.19413):* UPDATE replaces the existing memory, and DELETE removes it. The graph variant Mem0g marks contradicted relationships "as invalid rather than physically removing them to enable temporal reasoning". The paper does not mention the history log.
  - URLs: https://docs.mem0.ai/open-source/python-quickstart ; https://docs.mem0.ai/api-reference/memory/history-memory ; https://raw.githubusercontent.com/mem0ai/mem0/main/mem0/memory/storage.py ; https://arxiv.org/html/2504.19413 ; https://docs.mem0.ai/core-concepts/memory-operations/update (this page does not mention history).

- **Zep / Graphiti**
  - *History kept:* A bi-temporal model. Valid time (`t_valid`/`t_invalid`) records when a fact held true. Transaction time (`t'_created`/`t'_expired`) records when the system created or invalidated it. When a new edge contradicts an old one, the old edge is invalidated by setting its invalid time, not deleted. The graph keeps "historical records of relationship evolution".
  - *Prior value recoverable:* Yes. Graphiti says "old facts are invalidated — not deleted", and you can "query what's true now, or what was true at any point in time".
  - *Selectivity:* Per fact (edge). An undo or "re-validate" operation is **not confirmed**. Invalidation "consistently prioritizes new information", so an attacker's newer fact wins by default.
  - The fetched pages did not show the exact field names `valid_at`/`invalid_at`: **not confirmed**.
  - URLs: https://arxiv.org/abs/2501.13956 ; https://arxiv.org/html/2501.13956 ; https://github.com/getzep/graphiti

- **Letta (MemGPT)**
  - *Classic memory blocks:* Destructive. "Setting `value` completely replaces the entire block content", and under concurrent writes "last write wins". The docs page mentions no version history or undo.
  - *Archival memory:* Agents can only insert and search. Developers can delete passages through the SDK. No versioning or undo is documented.
  - *Newer MemFS / Context Repositories:* "Every memory edit is committed to the MemFS git repository. This provides version history...". Prior block content can therefore be recovered from git, per file or commit.
  - A documented Letta revert or restore command is **not confirmed**; you would use plain git. Whether every change gets its own commit is also **not confirmed**. The Letta blog post returned 403.
  - URLs: https://docs.letta.com/guides/agents/memory-blocks ; https://docs.letta.com/guides/agents/archival-memory ; https://docs.letta.com/letta-code/memfs

- **ChronoMem (arXiv 2607.27773; Su, Xu, Zuo, Bertino)**
  - *History kept:* It "commits whole-memory snapshots at each memory write" and is integrated into Google ADK. A natural-language undo request is mapped to a historical version by hybrid retrieval and reranking.
  - *Granularity:* **Global only.** "Rollback restores the _entire_ long-term memory state to a prior snapshot". The paper contrasts this with per-entry rollback and "truncates versions after a rollback (Git 'reset'-style)", so legitimate writes made after the restore point are lost.
  - *What it does not cover:* Poisoning is cited as motivation, but there is no method for identifying tainted versions; the user's request chooses the version. Derived or downstream memories are not addressed, apart from a best-effort index sync. History is linear only, and branching or merging is not implemented.
  - URLs: https://arxiv.org/abs/2607.27773 ; https://arxiv.org/html/2607.27773

- **A-MEM (arXiv 2502.12110)**
  - *History kept:* None reported. During memory evolution, new notes update the "contextual representations and attributes of existing historical memories", and "the evolved memory m_j* then replaces the original memory m_j in the memory set". The section mentions no archiving or versioning.
  - *Prior value recoverable:* No, within A-MEM's design. The paper says the old version is overwritten in place. Only about the first 100k characters of the HTML were read.
  - URLs: https://arxiv.org/abs/2502.12110 ; https://arxiv.org/html/2502.12110

## Classic techniques

- **Write-ahead logging / ARIES (Mohan, Haderle, Lindsay, Pirahesh, Schwarz, ACM TODS 17(1):94-162, 1992)**
  - Every change is logged before it is applied. Log records carry redo and undo information, and recovery "repeats history" and then undoes uncommitted transactions. Partial rollbacks to savepoints are supported (it is in the paper title).
  - *For our case:* The before-image of an overwritten value is in the log, and undo works per transaction. However, ARIES undoes only *uncommitted* work. Undoing an attacker's write that has already committed needs compensation outside ARIES.
  - The ACM DL page returned 403, so this summary relies on Wikipedia, which cites the paper.
  - URL: https://en.wikipedia.org/wiki/Algorithms_for_Recovery_and_Isolation_Exploiting_Semantics

- **Event sourcing (Fowler)**
  - All changes are stored as events. The pattern supports Complete Rebuild (replay events from empty) and Temporal Query (state at any past time). Event Replay handles a wrong past event: reverse it and the events after it, then replay the corrected sequence to "compute the consequences". Fowler also mentions Retroactive Events.
  - *For our case:* This is selective. You can drop one tainted event and recompute downstream state, but only if derived state comes from a deterministic replay. Choosing which events are wrong is left to the user.
  - URL: https://martinfowler.com/eaaDev/EventSourcing.html

- **Temporal / bitemporal databases, SQL:2011**
  - System-versioned (transaction-time) tables use `PERIOD FOR SYSTEM_TIME ... WITH SYSTEM VERSIONING`, and the system maintains the periods automatically. Application-time (valid-time) tables are also defined, and combining the two gives bitemporal tables. Queries can use `AS OF SYSTEM TIME` and `VERSIONS BETWEEN SYSTEM TIME`.
  - *For our case:* A prior value can be read per row and per time. That history rows are explicitly kept on update is not stated on the fetched page, though it is implied by "system versioning". Restoration is a manual per-row re-write.
  - URL: https://en.wikipedia.org/wiki/SQL:2011

- **Retro, selective re-execution (Kim, Wang, Zeldovich, Kaashoek, OSDI 2010)**
  - Retro records an action history graph of actions, causes, and effects. The administrator identifies the offending actions, and Retro "selectively undo[es] the offending actions—that is, constructing a new system state, as if the offending actions never took place, but all legitimate actions remained". It re-executes the downstream legitimate actions that depended on them.
  - The paper contrasts this with checkpoint rollback, which forces users to re-apply legitimate changes by hand.
  - *For our case:* This is the closest prior art for selective, taint-propagating repair. Its inputs are the identified attack actions and a system that can be re-executed deterministically.
  - URLs: https://www.usenix.org/conference/osdi10/intrusion-recovery-using-selective-re-execution ; http://www.usenix.org/events/osdi10/tech/full_papers/Kim.pdf

## Conclusion

1. Restoring the pre-attack version of an overwritten entry is standard. Databases do it with WAL undo, system-versioned tables, and event sourcing. Mem0's `history` table (old/new values plus the triggering input), Zep/Graphiti's invalidate-not-delete facts, and Letta's git-backed MemFS all keep the prior value.
2. Product support is uneven. Mem0 records old values but has no restore call. A-MEM and classic Letta blocks overwrite in place. ChronoMem rolls back only globally and truncates later history, which discards legitimate writes made after the restore point.
3. Selective undo with downstream repair is also prior art: Retro (OSDI 2010) and event-sourcing replay. Both assume the attack actions have already been identified and that derived state can be replayed deterministically.
4. Not covered: automatically deciding WHICH versions or writes are tainted, especially when the attacker's UPDATE is the "newest wins" write. Also not covered: separating consolidated or evolved notes (Mem0 UPDATE merges, A-MEM evolution) that blend tainted and clean content in one record.
5. Also not covered: re-deriving LLM-generated summaries and notes downstream, since non-deterministic re-extraction breaks Retro and event-sourcing replay. A GO needs a gap in those areas; "B0–B3 lack version restoration" is not a gap.
