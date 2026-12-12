# S4 — Episodic Memory (SQLite, Ollama)

SQLite table of solved incidents. After each run the agent writes:
`(alert_hash, root_cause, fix, tools_used, quality_score, ts)`

On a new alert, retrieves the top-3 most similar past incidents by keyword match
and injects them into the system prompt as "similar past incidents".

Compares pass rate with and without memory on the 30-incident replay set.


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

> SQLite stores alert_hash, root_cause, fix, tools_used, quality_score — keyword match for retrieval.

## Files

| File | Purpose |
|---|---|
| `agent.py` | ReAct agent — recalls past incidents from SQLite before the loop starts, stores result after |

## Run

```bash
cd [s4]-[episodic-memory]-[sqlite]-[ollama]
python agent.py               # first run — no memory yet, stores result
python agent.py               # second run — recalls first run, faster answer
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

Retrieval: `WHERE service=? OR category=? ORDER BY ts DESC LIMIT 3` — most recent matching episodes are injected as context into the system prompt before the ReAct loop starts.

## Status

`Ready` — `agent.py` implemented (SQLite at `logs/episodes.db`)
