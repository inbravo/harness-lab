# S4 — Episodic Memory (SQLite, Ollama)

SQLite table of solved incidents. After each run the agent writes:
`(ts, service, category, alert, root_cause, proposed_fix, tools_called)`

On a new alert, retrieves up to three past incidents for the same service or
category, same service first, and adds them to the system prompt.

To compare quality and cost with memory off and on, see the benchmark below.


## Step Diagram

```mermaid
flowchart LR
    A([P1 Alert]) --> B[ReAct Agent]
    B --> C{Similar incident
in memory?}
    C -- Yes --> D[(SQLite
episodic store)]
    C -- No --> E[Run investigation]
    D --> F[Retrieve past fix]
    E --> G[Write to SQLite]
    F & G --> H([Report])

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#c48a1a,stroke:#fff,color:#fff
    style D fill:#7a5ba8,stroke:#fff,color:#fff
    style E fill:#4a7ab5,stroke:#fff,color:#fff
    style F fill:#7a5ba8,stroke:#fff,color:#fff
    style G fill:#7a5ba8,stroke:#fff,color:#fff
    style H fill:#666666,stroke:#fff,color:#fff
```

> SQLite stores each answered alert; retrieval matches on service or category.

## Files

| File | Purpose |
|---|---|
| `agent.py` | ReAct agent — recalls past incidents from SQLite before the loop starts, stores result after |

## Run

```bash
cd [s4]-[episodic-memory]-[sqlite]-[ollama]
python agent.py               # first run — no memory yet, stores result
python agent.py               # second run — recalls the first run
```

```bash
python agent.py "ALERT: payment-api pod restarted again. Severity: P1."
python agent.py --show-memory  # list all stored episodes and exit
```

**Output (second run):**

```
Alert: ALERT: payment-api pod restarted 3 times ...

── result ──────────────────────────────────────
FINAL_ANSWER: OOM kill — same pattern as 2026-12-12 incident ...
EVIDENCE: search_logs (confirmed by memory), check_metrics
PROPOSED_FIX: Increase memory limit to 1Gi

Steps: 2  |  Past episodes used: 1  |  Tools: ['search_logs', 'check_metrics']
```

## Memory schema (SQLite — `logs/episodes.db`)

```sql
CREATE TABLE episodes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT,       -- ISO-8601 timestamp
    service      TEXT,       -- e.g. payment-api
    category     TEXT,       -- network | database | deployment
    alert        TEXT,       -- raw alert text
    root_cause   TEXT,       -- extracted from FINAL_ANSWER
    proposed_fix TEXT,       -- extracted from PROPOSED_FIX
    tools_called TEXT        -- JSON array of tool names used
)
```

Retrieval: `WHERE service=? OR category=? ORDER BY service=? DESC, ts DESC LIMIT 3` — matching episodes, same service first, are injected as context into the system prompt before the ReAct loop starts.

## When the loop stops

The agent must answer after six tool calls, after a call it has already made, or after an empty reply.
It is then called once more without tools. The rule is in `_shared/context/finish_rule.py`.
Evidence comes from the shared store through `_shared/fixtures/evidence_tools.py`, and the model is the
lab's reasoning model (`OLLAMA_REASON_MODEL`, default `qwen2.5:latest`).

## Benchmark: memory off and on

From the repo root:

```bash
python _shared/benchmark/check_memory_payoff.py
```

Results are written to `results/memory_payoff.md`.

## Status

`Ready` — `agent.py` implemented (SQLite at `logs/episodes.db`)
