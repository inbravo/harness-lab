# S3 — Backend Swap (hand-built, Ollama)

The agent code never names a model. A config file does. Change one entry and the same agent runs on another model.

## Step Diagram

```mermaid
flowchart LR
    A([agent.py]) --> B[backends.json]
    B -- qwen --> C[qwen2.5]
    B -- llama --> D[llama3.1:8b]
    B -- gemma --> E[gemma4:12b]
    C --> F([Same loop, prompt and tools])
    D --> F
    E --> F
    F --> G([Score and cost per model])

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#2e8b6e,stroke:#fff,color:#fff
    style D fill:#2e8b6e,stroke:#fff,color:#fff
    style E fill:#2e8b6e,stroke:#fff,color:#fff
    style F fill:#666666,stroke:#fff,color:#fff
    style G fill:#c48a1a,stroke:#fff,color:#fff
```

> Swapping the model takes one line of config. It does not give you the same answers.

## The config

`_shared/llm/backends.json` holds one entry per backend:

| Field | Meaning |
|---|---|
| `model` | Model name the endpoint knows |
| `params` | Request fields this model needs (the two thinking models set `reasoning_effort: none`) |
| `base_url` | Another OpenAI-compatible endpoint. Default: the local Ollama |
| `api_key_env` | Name of the environment variable holding the key. Never put a key in the file |

Only local models have been run. The last two fields are there for another provider, which has **not been tested**.

## What the run showed

8 test alerts, one run each, temperature 0:

| Backend | Model | D1 passed | Mean D1 | Tokens | Seconds |
|---|---|---|---|---|---|
| qwen | `qwen2.5:latest` | 2/8 | 0.565 | 1,843 | 16.6 |
| llama | `llama3.1:8b` | 1/8 | 0.461 | 1,214 | 11.7 |
| gemma | `gemma4:12b` | 4/8 | 0.743 | 1,871 | 18.2 |

`llama3.1:8b` was cheapest, and answered after a single tool call on every alert although the prompt asks for logs and metrics.

D1 counts expected keywords in the answer, and 8 alerts is a small set. Full table: [results/backend_swap.md](../results/backend_swap.md).

## Files

| File | Purpose |
|---|---|
| `agent.py` | Run one alert on a chosen backend, or compare all of them |
| `../_shared/llm/backends.json` | The backends |
| `../_shared/llm/backends.py` | Builds the client from an entry |
| `../_shared/context/investigate_loop.py` | The ReAct loop, shared with the prompt matrix |

## Run

```bash
python3 agent.py --backend llama
python3 agent.py --compare              # about 7 minutes on the test machine
```

Run from this folder with the venv active.

## Pattern

**Backend Swap** — change the model or provider by config, not code. Listed in [agent-bench](https://github.com/inbravo/agent-bench) under deployment and backend portability.
