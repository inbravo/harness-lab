# S1 — Task Decomposition (hand-built, Ollama)

Given an alert, asks the LLM to decompose the investigation into subtasks and label each one
`fixed` (deterministic lookup) or `open-ended` (requires reasoning). Outputs a JSON task graph.


## Step Diagram

```mermaid
flowchart LR
    A([P1 Alert]) --> B[LLM: Decompose]
    B --> C{Task type}
    C -- fixed --> D[Deterministic lookup]
    C -- open-ended --> E[LLM reasoning]
    D & E --> F([Task graph JSON])

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#c48a1a,stroke:#fff,color:#fff
    style D fill:#2e8b6e,stroke:#fff,color:#fff
    style E fill:#4a7ab5,stroke:#fff,color:#fff
    style F fill:#666666,stroke:#fff,color:#fff
```

> LLM labels each subtask as fixed or open-ended and builds a JSON task graph before execution.

## Files

| File | Purpose |
|---|---|
| `decompose.py` | Main agent — decomposes alert into task graph, executes each task |

## Run

```bash
cd [s1]-[decomposition]-[hand-built]-[ollama]
python decompose.py
```

```bash
# Custom alert
python decompose.py "ALERT: db-primary replication lag 45 minutes. Severity: P1."
```

**Output:**

```
── task graph ──────────────────────────────────
  ■ [t1] classify_incident  — Determine category and service
  ■ [t2] gather_evidence    — Pull logs and metrics
  ○ [t3] lookup_runbook     — Get investigation procedure
  ○ [t4] synthesise         — Write final answer

── final answer ────────────────────────────────
FINAL_ANSWER: ...
```

`■` = fixed (deterministic lookup, no LLM)  `○` = open-ended (LLM reasoning)

## Key idea

The decomposition step runs before any tool call. The LLM labels each subtask as `fixed` (deterministic — route to a function) or `open-ended` (needs reasoning — call the LLM). This separates planning from execution and avoids burning LLM tokens on work that doesn't need it.

## Status

`Ready` — `decompose.py` implemented
