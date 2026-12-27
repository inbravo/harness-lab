# S4 — Semantic Memory (ChromaDB, Ollama)

Retrieves the runbook closest in meaning to the alert from a ChromaDB collection and adds it to the
system prompt. Embeddings are ChromaDB's built-in `all-MiniLM-L6-v2`, downloaded on first use.


## Step Diagram

```mermaid
flowchart LR
    A([P1 Alert]) --> B[Embed the alert]
    B --> C[(ChromaDB
5 runbooks)]
    C --> D[Closest runbook
added to the prompt]
    D --> E[ReAct Agent]
    E --> H([Report])

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#2e8b6e,stroke:#fff,color:#fff
    style C fill:#7a5ba8,stroke:#fff,color:#fff
    style D fill:#7a5ba8,stroke:#fff,color:#fff
    style E fill:#4a7ab5,stroke:#fff,color:#fff
    style H fill:#666666,stroke:#fff,color:#fff
```

> There is no similarity cut-off: the closest runbook is used even when none fits.

## Files

| File | Purpose |
|---|---|
| `agent.py` | ReAct agent — retrieves the most similar runbook from ChromaDB before the loop starts |

## Run

```bash
cd [s4]-[semantic-memory]-[chromadb]-[ollama]
python agent.py                # seeds ChromaDB on first run, then retrieves + investigates
python agent.py --list-runbooks  # show all indexed runbooks and exit
```

```bash
python agent.py "ALERT: auth-service returning 401 for all requests. Severity: P1."
```

**Output** (default alert, one run with `qwen2.5` on 2026-12-27, answer shortened):

```
Alert: ALERT: payment-api pod restarted 3 times. Last exit code 137. Severity: P1.

── result ──────────────────────────────────────
FINAL_ANSWER: The root cause is memory exhaustion and connection pool exhaustion.
EVIDENCE: OOM Kill, GC overhead limit exceeded, heap at 98%, connection pool 498/500
PROPOSED_FIX: Increase the memory limit for payment-api

Runbook retrieved from ChromaDB: Network / Connection Refused
Steps: 3  |  Tools: ['search_logs', 'check_metrics']
```

The runbook fetched here is the wrong one for exit code 137. The answer came from the logs and metrics.

## Runbook corpus (5 runbooks seeded on first run)

| ID | Title | Triggered by |
|---|---|---|
| `rb-oom` | Memory Exhaustion / OOM Kill | heap exhausted, exit code 137, GC overhead |
| `rb-db-replication` | Database Replication Lag | replication lag, WAL backlog |
| `rb-network` | Network / Connection Refused | timeout, DNS failure, 502 |
| `rb-deploy` | Bad Deployment / Rollback | CrashLoopBackOff, elevated error rate after deploy |
| `rb-auth` | Authentication / Authorization Failure | 401, 403, token expired |

ChromaDB stores these as vector embeddings. When a new alert arrives, `collection.query(query_texts=[alert], n_results=1)` returns the most semantically similar runbook — no keyword match required.

## Key difference from episodic memory

| Episodic (SQLite) | Semantic (ChromaDB) |
|---|---|
| Stores past incidents | Stores runbooks (reference procedures) |
| Retrieval: keyword match on service/category | Retrieval: vector similarity on alert text |
| Memory grows over time | Memory is a fixed corpus seeded once |
| "Have I seen this service fail before?" | "Which procedure fits this alert?" |

## Dependencies

```bash
pip install chromadb
```

The ChromaDB collection is persisted at `.chromadb/` inside this folder (created automatically).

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

`Ready` — `agent.py` implemented (ChromaDB at `.chromadb/`, 5 runbooks seeded on first run)
