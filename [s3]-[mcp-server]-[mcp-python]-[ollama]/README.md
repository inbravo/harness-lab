# S3 — MCP Server (mcp-python, Ollama)

Six incident-domain tools behind a Python MCP stdio server.
Implements the `mcp` Python SDK server pattern with one tool per investigation capability.

| Tool | Description |
|---|---|
| `search_logs` | Keyword search over synthetic log store |
| `check_metrics` | Last-5-min metrics for a service |
| `get_deploy_history` | Recent deploys for a service |
| `lookup_runbook` | Runbook procedure by topic |
| `query_incident_db` | Query SQLite episodic memory (from S4) |
| `draft_fix` | Formats a fix proposal for human approval (from S7) |

Run as a standalone server: `python server.py`
Connect from Claude Desktop or any MCP client.


## Step Diagram

```mermaid
flowchart LR
    A([P1 Alert]) --> B[MCP Server
mcp-python stdio]
    B --> C[fetch_logs]
    B --> D[fetch_metrics]
    B --> E[query_traces]
    B --> F[get_service_map]
    B --> G[run_diagnostic]
    B --> H[get_runbook]

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#2e8b6e,stroke:#fff,color:#fff
    style D fill:#2e8b6e,stroke:#fff,color:#fff
    style E fill:#2e8b6e,stroke:#fff,color:#fff
    style F fill:#2e8b6e,stroke:#fff,color:#fff
    style G fill:#2e8b6e,stroke:#fff,color:#fff
    style H fill:#2e8b6e,stroke:#fff,color:#fff
```

> Six incident-domain tools exposed via MCP stdio transport using the Python MCP SDK.

## Files

| File | Purpose |
|---|---|
| `server.py` | MCP server — 4 tools via the low-level `mcp` Python SDK |

## Tools implemented

| Tool | Input | Returns |
|---|---|---|
| `classify_incident` | `alert: str` | `{category, severity, affected_service, confidence}` |
| `gather_evidence` | `service, category` | `{logs[], metrics{}}` |
| `lookup_runbook` | `category, service` | runbook steps and escalation path |
| `check_deploy_history` | `service` | `{recent_deploys[]}` |

## Run

```bash
cd [s3]-[mcp-server]-[mcp-python]-[ollama]
python server.py              # stdio transport — connect from any MCP client
python server.py --list-tools # print tool names and exit
```

## FastMCP vs mcp Python SDK — what this file shows

| | FastMCP (`[s3]-[mcp-server]-[fastmcp]`) | mcp Python SDK (this file) |
|---|---|---|
| Decorator | `@mcp.tool()` | `@server.list_tools()` + `@server.call_tool()` |
| Tool registry | Auto from decorator | Manual `types.Tool(name, description, inputSchema)` |
| Server start | `mcp.run("stdio")` | `async with stdio_server() as (r,w): await server.run(r,w,...)` |
| Abstraction | High — framework hides JSON-RPC | Low — you see the raw handler pattern |

The function bodies are identical. The difference is in how tools are declared and dispatched.

## Dependencies

```bash
pip install 'mcp[cli]'
```

## Status

`Ready` — `server.py` implemented (4 tools via mcp Python SDK)
