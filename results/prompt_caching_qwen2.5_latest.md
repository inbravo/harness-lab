# S4 prompt caching

Model `qwen2.5:latest` (Ollama, temperature 0, seed 7) · 2026-12-30 · 5 calls per layout, median of calls 2 to 5

| Layout | Prompt tokens | Prompt reading (s) | Whole call (s) |
|---|---|---|---|
| stable | 2,604 | 0.17 | 2.02 |
| stamp_first | 2,626 | 12.54 | 14.31 |
| stamp_last | 2,625 | 0.33 | 2.05 |

The reply is capped at 40 tokens, so the whole call is mostly the time to start and write a short answer.
