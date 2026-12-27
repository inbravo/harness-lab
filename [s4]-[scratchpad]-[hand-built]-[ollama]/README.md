# S4 — Scratchpad Memory (hand-built, Ollama)

In-context scratchpad: the agent has two extra tools to write notes to itself and read them back
during one investigation.

Demonstrates working memory without any external store. The notes are kept in full: there is no
compaction step. For compaction, see `[s4]-[compaction]`.


## Step Diagram

```mermaid
flowchart TD
    A([P1 Alert]) --> B[ReAct Agent]
    B --> C{Next action}
    C -- write_scratchpad --> D[Notes held in a Python list]
    C -- read_scratchpad --> D
    C -- search_logs / check_metrics --> E[Evidence]
    D --> B
    E --> B
    C -- FINAL_ANSWER --> H([Report])

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#c48a1a,stroke:#fff,color:#fff
    style D fill:#7a5ba8,stroke:#fff,color:#fff
    style E fill:#2e8b6e,stroke:#fff,color:#fff
    style H fill:#666666,stroke:#fff,color:#fff
```

> Whether the agent writes notes at all is the model's choice. Nothing forces it.

## Files

| File | Purpose |
|---|---|
| `agent.py` | ReAct agent with `write_scratchpad` and `read_scratchpad` tools |

## Run

```bash
cd [s4]-[scratchpad]-[hand-built]-[ollama]
python agent.py
```

```bash
python agent.py "ALERT: db-primary replication lag 45 minutes. Severity: P1."
```

## What to expect

Default alert, one run each, 2026-12-27:

| Model | What happened |
|---|---|
| `llama3.1:8b` (default) | Wrote a note and answered without checking logs or metrics |
| `qwen2.5` | Checked logs and metrics and answered in 5 steps, without writing a note |
| `qwen2.5`, second run | Same checks, then no answer within 20 steps |

To use `qwen2.5`:

```bash
OLLAMA_MODEL=qwen2.5:latest python agent.py
```

This example has no stop rule yet. The one in `_shared/context/finish_rule.py` is used by the two memory examples.

## How the scratchpad works

Two extra tools are added to the standard evidence tools:

```python
write_scratchpad(text)  # append a note — returns {written: True, total_notes: N}
read_scratchpad()       # read all notes — returns {scratchpad: "1. ...\n2. ..."}
```

The scratchpad lives in a Python list inside `run()`. It is **not persisted** — it vanishes when the run ends. That is the key contrast with episodic memory (SQLite) and semantic memory (ChromaDB).

## Contrast with other S4 patterns

| Pattern | Persists? | Retrieval | Use when |
|---|---|---|---|
| Scratchpad | No (in-run only) | Read all | Tracking hypotheses within one run |
| Episodic (SQLite) | Yes | Keyword by service/category | "Have I seen this before?" |
| Semantic (ChromaDB) | Yes | Vector similarity | "Which runbook fits this alert?" |

## Status

`Ready` — `agent.py` implemented
