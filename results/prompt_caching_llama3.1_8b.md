# S4 prompt caching

Model `llama3.1:8b` (Ollama, temperature 0, seed 7) · 2026-12-30 · 5 calls per layout, median of calls 2 to 5

| Layout | Prompt tokens | Prompt reading (s) | Whole call (s) |
|---|---|---|---|
| stable | 2,274 | 0.19 | 2.3 |
| stamp_first | 2,284 | 11.82 | 14.03 |
| stamp_last | 2,284 | 0.34 | 2.47 |

The reply is capped at 40 tokens, so the whole call is mostly the time to start and write a short answer.
