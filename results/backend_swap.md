# S3 backend swap

Same agent, prompt and tools; only the config entry changes · Ollama, temperature 0, seed 7 · 2026-12-30 · 8 test alerts · D1 passes at 0.70

| Backend | Model | Answered | D1 passed | Mean D1 | Tool calls | Tokens | Seconds |
|---|---|---|---|---|---|---|---|
| qwen | qwen2.5:latest | 8/8 | 2/8 | 0.565 | 2.2 | 1,843 | 16.6 |
| llama | llama3.1:8b | 8/8 | 1/8 | 0.461 | 1.0 | 1,214 | 11.7 |
| gemma | gemma4:12b | 8/8 | 4/8 | 0.743 | 2.4 | 1,871 | 18.2 |
