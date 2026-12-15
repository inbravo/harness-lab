# S3 — Deferred Tool Loading (hand-built, Ollama)

Production harnesses (8 of 9 skills adopters) hide most tool schemas behind a discovery step. This example shows why and how.

| Mode | Initial prompt | Schema chars | Model behaviour |
|---|---|---|---|
| eager | All 4 tool schemas | ~2,800 chars | Model sees everything immediately |
| deferred | Only `list_tools` meta-tool | ~400 chars | Model discovers categories, harness injects schemas on demand |

The harness intercepts `list_tools(category="…")` calls and injects the full schemas for the requested category into the active tool list — the model never sees the full tool registry upfront.

## Why it matters

- **Token budget**: Injecting 40 tool schemas upfront consumes 2,000–8,000 prompt tokens before the conversation starts.
- **Model focus**: A smaller, targeted tool set improves selection accuracy. The model is less likely to call the wrong tool when it only sees 2–4 relevant schemas.
- **Dynamic capability**: New tools can be loaded mid-session based on what the agent discovers it needs.

## Step Diagram

```mermaid
flowchart TD
    A([Alert]) --> B[Initial prompt:\nlist_tools only]
    B --> C[Agent: list_tools category=triage]
    C --> D[Harness: inject triage schemas]
    D --> E[Agent: classify_incident]
    E --> F[Agent: list_tools category=evidence]
    F --> G[Harness: inject evidence schemas]
    G --> H[Agent: gather_evidence]
    H --> I[Agent: list_tools category=remediation]
    I --> J[Harness: inject remediation schemas]
    J --> K[Agent: lookup_runbook]
    K --> L([FINAL_ANSWER])

    style A fill:#666666,stroke:#fff,color:#fff
    style L fill:#2d6a4f,stroke:#fff,color:#fff
    style D fill:#4a7ab5,stroke:#fff,color:#fff
    style G fill:#4a7ab5,stroke:#fff,color:#fff
    style J fill:#4a7ab5,stroke:#fff,color:#fff
```

## Files

| File | Purpose |
|---|---|
| `agent.py` | Eager vs. deferred tool loading; `list_tools` meta-tool harness intercept |

## Run

```bash
cd "[s3]-[deferred-tools]-[hand-built]-[ollama]"
python agent.py --mode deferred    # deferred loading (default)
```

```bash
python agent.py --mode eager       # all schemas upfront
python agent.py --mode both        # compare initial schema size
```

**Output (both mode):**
```
── Mode: EAGER ──
Initial schema size: 2847 chars
FINAL_ANSWER: OOM kill caused by ...

── Mode: DEFERRED ──
Initial schema size: 412 chars
Categories deferred-loaded: ['triage', 'evidence', 'remediation']
FINAL_ANSWER: OOM kill caused by ...
```

## What to look for

- Compare `initial_schema_chars` between modes. What is the reduction?
- In deferred mode: how many `list_tools` calls does the agent make? Is that expected?
- Try adding a 5th tool category and see if the agent discovers it.

## Pattern

**Deferred Loading** — Near-universal in production harnesses. Source: Barbaste et al., "Harness Engineering", arXiv 2609.00006, 2026.

## Status

`Ready` — `agent.py` implemented
