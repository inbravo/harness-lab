# S4 — Prompt Caching (hand-built, Ollama)

Ollama keeps the last prompt it read. If the next prompt starts the same way, only the new part is read.
One changing line at the top throws that away.

## Step Diagram

```mermaid
flowchart LR
    subgraph first["stamp_first: nothing reused"]
        A1[Request id] --> B1[Instructions + reference] --> C1[Alert]
    end
    subgraph last["stamp_last: reference reused"]
        B2[Instructions + reference] --> A2[Request id] --> C2[Alert]
    end

    style A1 fill:#b54a4a,stroke:#fff,color:#fff
    style B1 fill:#b54a4a,stroke:#fff,color:#fff
    style C1 fill:#b54a4a,stroke:#fff,color:#fff
    style B2 fill:#2e8b6e,stroke:#fff,color:#fff
    style A2 fill:#c48a1a,stroke:#fff,color:#fff
    style C2 fill:#c48a1a,stroke:#fff,color:#fff
```

> Put what never changes first. Put what changes last.

## What the run showed

About 2,600 tokens of prompt (`qwen2.5`) and 2,300 (`llama3.1:8b`), median of calls 2 to 5, one machine:

| Layout | What is sent | Prompt reading, `qwen2.5` | Prompt reading, `llama3.1:8b` |
|---|---|---|---|
| `stable` | Same system prompt every call | 0.17 s | 0.19 s |
| `stamp_first` | Changing line at the top | 12.54 s | 11.82 s |
| `stamp_last` | Changing line at the end | 0.33 s | 0.34 s |

Full tables: [results/](../results/). Your times will differ with your machine.

## What it does not show

- **Money.** A local model has no price per token. Cloud providers bill cached tokens at a lower rate; that is not measured here.
- **Tokens.** Ollama reports the same prompt token count whether or not it reused the prefix, so only time shows the effect.
- **Many users at once.** These calls run one after another. Parallel sessions compete for the cache.

## Files

| File | Purpose |
|---|---|
| `agent.py` | Sends the same content three ways and times the prompt reading |

## Run

```bash
python3 agent.py                        # 5 calls per layout
python3 agent.py --model llama3.1:8b
```

Run from this folder with the venv active. It uses Ollama's native `/api/chat`, because the OpenAI-compatible endpoint does not report prompt reading time.

## Pattern

**Prompt Caching** — keep the start of the prompt stable and only append. Source: Barbaste et al., "Harness Engineering", arXiv 2609.00006, 2026 (reported in 6 of 11 harnesses).
