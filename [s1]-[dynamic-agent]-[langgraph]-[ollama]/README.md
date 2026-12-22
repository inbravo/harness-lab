# S1 — Dynamic Agent (LangGraph, Ollama)

The same five investigation concerns as `[s1]-[fixed-pipeline]` — classify, gather evidence, consult runbook, analyse, propose fix — expressed as four deterministic tools that a LangGraph ReAct agent calls in whatever order it decides. The LLM routes, the tools don't call LLMs.

```
alert → LangGraph ReAct loop → (classify → gather → runbook → deploy?) → FINAL_ANSWER
```

| Tool | Does | Returns |
|---|---|---|
| `classify_incident` | Keyword classifier — always first | `{category, severity, affected_service, confidence}` |
| `gather_evidence` | Log + metric lookup from 8-service store | `{logs[], metrics{}}` |
| `lookup_runbook` | Structured checklist per category | `{steps[], escalation}` |
| `check_deploy_history` | Recent deploys for a service | `{recent_deploys[]}` |


## Step Diagram

```mermaid
flowchart LR
    A([P1 Alert]) --> B[LangGraph Agent]
    B --> C{Next tool?}
    C -- always first --> D[classify_incident]
    C -- after classify --> E[gather_evidence]
    C -- after gather --> F[lookup_runbook]
    C -- if deploy suspected --> G[check_deploy_history]
    C -- done --> H([FINAL_ANSWER])
    D & E & F & G --> C

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#c48a1a,stroke:#fff,color:#fff
    style D fill:#4a7ab5,stroke:#fff,color:#fff
    style E fill:#4a7ab5,stroke:#fff,color:#fff
    style F fill:#4a7ab5,stroke:#fff,color:#fff
    style G fill:#4a7ab5,stroke:#fff,color:#fff
    style H fill:#666666,stroke:#fff,color:#fff
```

> The LLM decides the tool sequence. It may skip `check_deploy_history` for non-deployment incidents, or call tools in a different order if the alert warrants it. No hardcoded step order.


## Key contrast with fixed-pipeline

| Dimension | S1 Fixed Pipeline | S1 Dynamic Agent |
|---|---|---|
| Routing | Hard-coded 5 steps, always | LLM decides which tools, in what order |
| Evidence | None — reasons from alert text only | Real logs + metrics from data store |
| LLM calls | 5 (one per step) | 1 reasoning LLM + N tool dispatches |
| Predictability | Fully deterministic | LLM-guided (may vary per model) |
| Framework | Raw OpenAI client | LangChain `create_agent` (runs on LangGraph) |

## Data store

8 services, independent from the S2 store:

| Service | Category | Synthetic incident |
|---|---|---|
| `payment-api` | network | OOM kill — heap at 96% of 4096 MB |
| `gateway` | network | db-primary connection pool exhausted (500/500) |
| `auth-service` | deployment | JWT key rotation broke all 401s |
| `search-api` | network | Elasticsearch split-brain — cluster RED |
| `db-primary` | database | Replication lag 45 min — long-running query |
| `redis` | database | Eviction rate 10 k/s — maxmemory not updated after resize |
| `checkout-service` | deployment | payment-sdk 3.1.2→3.2.0 broke checkout (22% errors) |
| `feature-flag-service` | deployment | REDIS_URL stale — pod not restarted after migration |

## Run

```bash
# default alert (payment-api OOM)
python agent.py
```

```bash
# custom alert
python agent.py "ALERT: auth-service returning 401 for all requests. Severity: P1."
```

```bash
# enable structured trace output
TRACE=1 python agent.py
```

```bash
# hello world: see which tools the model picks on each run
python check_tool_call_order_variation.py
```

## Expected output

```
Alert: ALERT: payment-api pod restarted 3 times in 10 minutes. Last exit code 137. Severity: P1.

── result ──────────────────────────────────────
FINAL_ANSWER: payment-api was OOM-killed (exit code 137) due to heap exhaustion at 96% of its 4096 MB limit
EVIDENCE: classify_incident, gather_evidence, lookup_runbook
PROPOSED_FIX: Increase payment-api memory limit to 6144 MB and investigate heap leak in connection pool

Steps  : 3  |  Tools: ['classify_incident', 'gather_evidence', 'lookup_runbook']
Elapsed: 4.1s
```

## Files

```mermaid
flowchart TD
    subgraph DA["agent.py — LangGraph dynamic agent"]
        RUN["run(alert)"]
        BUILD["build_graph() — create_agent(llm, tools)"]
        T1["classify_incident @tool"]
        T2["gather_evidence @tool"]
        T3["lookup_runbook @tool"]
        T4["check_deploy_history @tool"]
        RUN --> BUILD
        BUILD --> T1 & T2 & T3 & T4
    end

    subgraph SH["_shared"]
        SH1["get_chat_llm() — ChatOllama"]
        SH2["BudgetEnforcer"]
        SH3["Tracer"]
    end

    RUN --> SH1 & SH2 & SH3
```

## Next steps

- Compare dynamic-agent vs fixed-pipeline in `compare.py` (S1 fixed-pipeline README)
- **S2 ReAct loop** — `[s2]-[react-loop]-[hand-built]-[ollama]`: hand-built ReAct loop without LangGraph
