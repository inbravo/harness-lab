# S3 — MCP Client (LangGraph, Ollama)

LangGraph agent that connects to the MCP server from `[s3]-[mcp-server]` via
`langchain-mcp-adapters` (stdio transport). Wraps all six MCP tools as LangChain tools.

Shows the full end-to-end: Ollama model → LangGraph loop → MCP stdio → synthetic tool execution.


## Step Diagram

```mermaid
flowchart LR
    A([P1 Alert]) --> B[LangGraph Agent]
    B --> C[langchain-mcp-adapters]
    C --> D[MCP stdio transport]
    D --> E[MCP Server
s3-mcp-server]
    E --> F[6 tools]
    F --> G([Root-cause report])

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#2e8b6e,stroke:#fff,color:#fff
    style D fill:#2e8b6e,stroke:#fff,color:#fff
    style E fill:#4a7ab5,stroke:#fff,color:#fff
    style F fill:#2e8b6e,stroke:#fff,color:#fff
    style G fill:#666666,stroke:#fff,color:#fff
```

> LangGraph agent wraps the MCP server tools via langchain-mcp-adapters over stdio transport.

## Files

| File | Purpose |
|---|---|
| `agent.py` | LangGraph ReAct agent — connects to FastMCP server via stdio, runs investigation |

## Run

```bash
cd [s3]-[mcp-client]-[langgraph]-[ollama]
python agent.py
```

```bash
python agent.py "ALERT: auth-service returning 401 for all requests. Severity: P1."
```

The agent automatically launches `[s3]-[mcp-server]-[fastmcp]-[ollama]/server.py` as a subprocess via stdio. No separate server startup needed.

**Output:**

```
Alert: ALERT: payment-api pod restarted 3 times ...

── result ──────────────────────────────────────
FINAL_ANSWER: OOM kill — heap exceeded memory limit
EVIDENCE: classify_incident, gather_evidence, lookup_runbook
PROPOSED_FIX: Increase memory limit from 512Mi to 1Gi

Steps: 3  |  Tools: ['classify_incident', 'gather_evidence', 'lookup_runbook']
Elapsed: 6.2s
```

## Key differences vs S1 dynamic-agent

| | S1 dynamic-agent | S3 MCP client |
|---|---|---|
| Tool source | `@tool` functions imported in-process | MCP server launched as subprocess |
| Transport | Direct Python call | JSON-RPC over stdin/stdout |
| Coupling | LangGraph + tools in same file | Client file knows nothing about tool internals |
| Swap server | Requires code change | Change `SERVER_CONFIG` path |

## Dependencies

```bash
pip install langgraph langchain-mcp-adapters
```

## Status

`Ready` — `agent.py` implemented (requires FastMCP server at `[s3]-[mcp-server]-[fastmcp]-[ollama]/server.py`)
