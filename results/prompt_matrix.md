# S3 model-family prompt matrix

Ollama, temperature 0, seed 7 · 2026-12-30 · 8 test alerts, none used to choose the layouts · D1 passes at 0.70

## Layout chosen on the 8 learning alerts (mean D1)

| Backend | Model | plain | markdown | xml | Chosen |
|---|---|---|---|---|---|
| qwen | qwen2.5:latest | 0.423 | 0.362 | 0.467 | xml |
| llama | llama3.1:8b | 0.538 | 0.449 | 0.415 | plain |
| gemma | gemma4:12b | 0.873 | 0.796 | 0.867 | plain |

## On the test alerts

| Backend | Prompt | Answered | D1 passed | Mean D1 | Tool calls | Tokens | Seconds |
|---|---|---|---|---|---|---|---|
| qwen | shared (plain) | 8/8 | 2/8 | 0.565 | 2.2 | 1,843 | 15.3 |
| qwen | own (xml) | 8/8 | 4/8 | 0.659 | 2.0 | 1,294 | 14.1 |
| llama | shared (plain) | 8/8 | 1/8 | 0.461 | 1.0 | 1,214 | 11.6 |
| llama | same as shared | 8/8 | 1/8 | 0.461 | 1.0 | 1,214 | 11.6 |
| gemma | shared (plain) | 8/8 | 4/8 | 0.743 | 2.4 | 1,871 | 18.6 |
| gemma | same as shared | 8/8 | 4/8 | 0.743 | 2.4 | 1,871 | 18.6 |
