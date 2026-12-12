# S4 — Semantic Memory (ChromaDB, Ollama)

Same SQLite episodic memory as `[s4]-[episodic-memory]` but retrieval uses
ChromaDB + `nomic-embed-text` (Ollama) instead of keyword match.

Runs the same 30-incident replay and compares retrieval quality:
keyword recall vs. embedding recall vs. no memory baseline.


## Step Diagram

```mermaid
flowchart LR
    A([P1 Alert]) --> B[ReAct Agent]
    B --> C[nomic-embed-text
Ollama]
    C --> D[(ChromaDB
vector store)]
    D --> E{Similarity
threshold?}
    E -- hit --> F[Retrieve past fix
from SQLite]
    E -- miss --> G[Run investigation]
    F & G --> H([Report])

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#2e8b6e,stroke:#fff,color:#fff
    style D fill:#7a5ba8,stroke:#fff,color:#fff
    style E fill:#c48a1a,stroke:#fff,color:#fff
    style F fill:#7a5ba8,stroke:#fff,color:#fff
    style G fill:#4a7ab5,stroke:#fff,color:#fff
    style H fill:#666666,stroke:#fff,color:#fff
```

> ChromaDB + nomic-embed-text replaces keyword match — retrieval is now semantic similarity.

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

**Output:**

```
Alert: ALERT: payment-api pod restarted 3 times ...

── result ──────────────────────────────────────
FINAL_ANSWER: OOM kill caused by insufficient memory limit
EVIDENCE: search_logs (keyword=OOM), check_metrics
PROPOSED_FIX: Increase memory limit from 512Mi to 1Gi

Runbook retrieved from ChromaDB: Memory Exhaustion / OOM Kill
Steps: 3  |  Tools: ['search_logs', 'check_metrics']
```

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

## Status

`Ready` — `agent.py` implemented (ChromaDB at `.chromadb/`, 5 runbooks seeded on first run)
