"""P3-K local knowledge store (documents, chunks, embeddings, metadata).

Separate from long-term personal memory (`adaptive_memory.memory`), which is unchanged: document content is never
written into personal memory, and the two keep separate provenance. See docs/P3K_ARCHITECTURE.md.
"""
