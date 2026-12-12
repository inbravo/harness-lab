# S4 — Scratchpad Memory (hand-built, Ollama)

In-context scratchpad: the agent appends observations to a running JSON block in the system prompt.
When the scratchpad exceeds 1000 tokens, a compaction step drops resolved observations and
keeps only open questions and confirmed facts.

Demonstrates working memory management without any external store.


## Step Diagram

```mermaid
flowchart TD
    A([P1 Alert]) --> B[ReAct Agent]
    B --> C[Scratchpad
in system prompt]
    C --> D{> 1000 tokens?}
    D -- No --> E[Append observation]
    D -- Yes --> F[Compact: drop resolved
keep open + confirmed]
    E & F --> G{Done?}
    G -- No --> B
    G -- Yes --> H([Report])

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#7a5ba8,stroke:#fff,color:#fff
    style D fill:#c48a1a,stroke:#fff,color:#fff
    style E fill:#7a5ba8,stroke:#fff,color:#fff
    style F fill:#7a5ba8,stroke:#fff,color:#fff
    style G fill:#c48a1a,stroke:#fff,color:#fff
    style H fill:#666666,stroke:#fff,color:#fff
```

> In-context scratchpad compacted when it exceeds 1 000 tokens — keeps only open questions and confirmed facts.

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

**Output:**

```
── result ──────────────────────────────────────
FINAL_ANSWER: Replication lag caused by high write throughput on db-primary ...
EVIDENCE: search_logs, check_metrics, write_scratchpad (×2)
PROPOSED_FIX: Throttle writes or add replica capacity

── scratchpad (what the agent wrote to itself) ─
  1. Hypothesis: replication lag due to write volume — check metrics
  2. Confirmed: connections_active 498/500 — write saturation confirmed
```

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
