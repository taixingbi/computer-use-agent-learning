"""LFR: CPU-only infrastructure for the 'Stateful LLM Agent Recovery Under Model and Service Failures' track.

Separate from Paper A / Paper B. Reuses the frozen Paper B R1 tool server and ledger oracle by import only
(lfr.r1bridge verifies their pinned hashes first). No model, no GPU, loopback only.
"""
