# P2: Memory deletion audit (LanceDB version history and retained evidence)

The audit uses synthetic data only, with no LLM server and no network.
- Reproduce with `python scripts/p2_deletion_audit.py`; raw output is in `results/p2_deletion/audit.json`.
- Unit tests: `tests/unit/test_p2.py::test_forget_cascade_removes_raw_evidence` and `::test_hard_purge_removes_bytes_from_sqlite_and_lance_history`.
- Versions: lancedb 0.42.1, SQLite as bundled with Python 3.12.16.

**Bottom line: we do not claim permanent deletion.** The default delete mode is a tombstone. It stops a deleted memory from being *retrieved*, but the content stays on disk in two places:
- the SQLite row, kept on purpose for audit;
- every older LanceDB table version, which can be checked out and holds the deleted memory's vector.

An explicit `hard_purge()` removes the content bytes and the vector bytes from every file we control. Pseudonymous IDs remain, as do copies outside our stores (see Residual risks).

## What was tested

The audit follows one synthetic memory, "User's home address is 12 Quillfeather Lane". It also adds a second, *unlinked* raw turn that mentions the same street. The user then sends "Please forget my home address."

The storage stack is the one M2/M3/M5 use:
- SQLite as the source of truth (memories, history, `raw_turns`, `memory_evidence`);
- a LanceDB index of active memories;
- a LanceDB index of raw turns.

Embeddings come from the deterministic `HashEmbedder`, so the exact float32 vector bytes of the memory can be searched for in every file.

At each stage the audit checks four things:
1. Can the memory be retrieved, either from the memory index or through the raw-evidence fallback?
2. Which LanceDB table versions still contain the row, found by `checkout(v)` on every version?
3. Which files contain the content bytes `Quillfeather`?
4. Which files contain the vector bytes, and which contain the memory UUID?

## Results

| Stage | Retrievable (memory index / raw fallback) | Lance versions holding the row (memories / raw) | Files with content bytes | Files with vector bytes | Files with memory UUID |
|---|---|---|---|---|---|
| S0 after ADD | yes / yes (2 turns) | v3 / v3–5 | `m.sqlite` | 1 Lance data file | sqlite, 1 manifest, 1 txn, 1 data file |
| S1 after DELETE (tombstone + evidence cascade) | **no / no** | **v3 / v3–8 (old versions still checkout-able)** | **`m.sqlite`** | **1 Lance data file** | sqlite, 2 manifests, 2 txns, 1 data file |
| S2 after `hard_purge()` | no / no | none / none | **none** | **none** | sqlite (tombstone key), 1 manifest, 1 txn (delete predicate) |

Lance versions dropped by `optimize(cleanup_older_than=0, delete_unverified=True)`: memories 4 → 1, raw 9 → 1.

### Findings

1. **LanceDB version-history gap (confirmed).**
   - `tbl.delete()` writes a new table version. The previous version, and the data file holding the deleted row's vector, stay on disk.
   - `tbl.checkout(old_version)` still returns that row.
   - A vector is derived personal data: embedding inversion can recover text from it. Delete-from-the-latest-version is therefore not deletion.
   - Fix: `deletion.lance_cleanup()` calls `optimize(cleanup_older_than=timedelta(0), delete_unverified=True)` and then reopens the table. **Caveat:** `delete_unverified=True` is only safe when no other writer is active. That holds for our single-process store; it would not hold for a shared LanceDB.
2. **SQLite keeps the content.**
   - The tombstone row keeps the text on purpose, for audit.
   - Old page images can also survive in free pages and the WAL.
   - Fix: `purge_deleted_rows()` overwrites every row in the deleted memory's lineage, plus its history, evidence quotes and deleted raw turns. Then `PRAGMA secure_delete=ON` and `VACUUM` rewrite the file.
3. **Retained raw evidence would re-expose deleted memories without the cascade.**
   - M2, M3 and M5 keep raw turns as evidence and as a fallback retrieval source.
   - On DELETE, `EvidenceLayer.on_delete` marks deleted, and removes from the raw index, two sets of turns:
     - every raw turn linked to any version of the memory's lineage;
     - every *unlinked* raw turn that contains the memory's value or a capitalised token from it.
   - In the audit the unlinked "mail carrier on Quillfeather Lane" turn was caught. On the P2-A dev split, M3 kept 0 of 3 raw turns that mention a forgotten value (`results/p2a/dev_dev1/raw_forgotten_retained_posthoc.json`).
   - **Limitation:** the cascade matches strings. A paraphrase that never repeats the value would survive. Examples: "my therapist" with no name, or a nickname.
4. **M4 (raw conversation retrieval) has no semantic deletion.**
   - A "please forget X" request is just another turn. The original turn stays retrievable: `m4_raw_only.raw_search_hits_with_secret_after_forget_request` is non-empty.
   - On the P2-A dev split, M4 kept 3 of 3 such turns.
   - M4 sometimes *answers* forget questions correctly only because the LLM obeys the forget request when it appears in the retrieved context. The data is still there.
5. **Residue after `hard_purge()` is pseudonymous IDs only.**
   - The random memory UUID survives as the SQLite tombstone key and inside one Lance manifest and one transaction file, as part of the delete predicate `id = '…'`.
   - It carries no content. It does reveal that *some* memory existed and was deleted.
   - Removing it would mean dropping tombstones and rewriting the table, i.e. `create_table(mode="overwrite")`. We did not do that, because tombstones are what make deletion auditable.

### Residual risks outside our stores (not handled, not measured)
- APFS local snapshots, Time Machine backups, swap/hibernation files, and SSD remapped blocks.
- LM Studio server logs and caches. The P2 runs sent deleted text to the local model *before* the forget request; whether LM Studio logs prompts was not audited.
- The MLX KV/prefix cache, which holds tokens of recent prompts in memory until evicted.
- Any copy already returned to the user or written into results JSONL. For example, `raw.jsonl` logs each turn's text by design. This is synthetic data only.

## Status
- Tombstone delete: not retrievable, **not deleted**.
- `hard_purge()`: content and vectors removed from SQLite and from all LanceDB versions, verified at the byte level. IDs remain.
- **Permanent deletion is not claimed.**
- `hard_purge()` is not called automatically. Doing so makes every delete O(table) and discards Lance time travel. Choosing a policy (immediate, batched, or on-demand) is deferred to P3.
