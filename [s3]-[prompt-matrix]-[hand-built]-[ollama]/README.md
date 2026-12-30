# S3 — Model-Family Prompt Matrix (hand-built, Ollama)

One prompt for every model is convenient. A matrix gives each model the prompt layout it does best with.
This one is chosen by test, not by guess.

## Step Diagram

```mermaid
flowchart TD
    A([Same sentences]) --> B[plain]
    A --> C[markdown]
    A --> D[xml]
    B --> E[Score each model on 8 learning alerts]
    C --> E
    D --> E
    E --> F[matrix.json: best layout per model]
    F --> G[Check on 8 other alerts against the plain prompt]

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#4a7ab5,stroke:#fff,color:#fff
    style D fill:#4a7ab5,stroke:#fff,color:#fff
    style E fill:#c48a1a,stroke:#fff,color:#fff
    style F fill:#2e8b6e,stroke:#fff,color:#fff
    style G fill:#b54a4a,stroke:#fff,color:#fff
```

> Choose the layout on one set of alerts, judge it on another.

The three layouts hold the same sentences (`_shared/context/prompt_layouts.py`), so a change in score comes from the format. A model keeps the plain layout unless another scores strictly higher.

## What the run showed

Layout chosen on the learning alerts (mean D1):

| Backend | plain | markdown | xml | Chosen |
|---|---|---|---|---|
| `qwen2.5` | 0.423 | 0.362 | **0.467** | xml |
| `llama3.1:8b` | **0.538** | 0.449 | 0.415 | plain |
| `gemma4:12b` | **0.873** | 0.796 | 0.867 | plain |

On the 8 test alerts only `qwen2.5` had a different prompt to compare:

| `qwen2.5` | D1 passed | Mean D1 | Tokens |
|---|---|---|---|
| plain | 2/8 | 0.565 | 1,843 |
| xml | 4/8 | 0.659 | 1,294 |

Read it with care: 4 alerts scored higher, 2 lower and 2 the same, on one run. It is a lead to follow, not a proven gain. Choosing the model mattered more than choosing the layout.

Full tables: [results/prompt_matrix.md](../results/prompt_matrix.md).

## Files

| File | Purpose |
|---|---|
| `agent.py` | Build the matrix, test it, or run one alert with it |
| `matrix.json` | The chosen layout per backend, with the scores behind it |

## Run

```bash
python3 agent.py --build                # 72 runs: every layout on every model
python3 agent.py --compare              # test the matrix on the other 8 alerts
python3 agent.py --backend qwen         # one alert with that model's layout
```

Run from this folder with the venv active. Rebuild the matrix when you change a model.

## Pattern

**Model-Family Prompt Matrix** — a prompt per model family. Source: Barbaste et al., "Harness Engineering", arXiv 2609.00006, 2026 (reported in 3 of 11 harnesses). The paper's matrices also vary tool formats; this example varies only the prompt layout.
