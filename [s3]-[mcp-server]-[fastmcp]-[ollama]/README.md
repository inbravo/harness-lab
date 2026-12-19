# S3 — MCP Server (FastMCP, Ollama)

The same 4 incident-investigation tools as `[s1]-[dynamic-agent]-[langgraph]-[ollama]`, now exposed over the **Model Context Protocol** using FastMCP. Any MCP client — Claude Desktop, LangChain MCP adapter, another agent — can call these tools without importing this file.

The LLM logic lives in the **client**, not here. This server is purely the tool and data layer.

## What changes vs S1 dynamic-agent

| Dimension | S1 Dynamic Agent | S3 MCP Server |
|---|---|---|
| Decorator | `@tool` (LangChain) | `@mcp.tool()` (FastMCP) |
| Invocation | In-process function call | JSON-RPC over stdio transport |
| Client coupling | LangGraph only | Any MCP-compatible client |
| Data exposed | Tools only | Tools + Resources |
| LLM routing | LangGraph `create_react_agent` | Client's choice |

The diff in tool code is literally just the import and decorator — the function bodies are identical.

## Architecture

```mermaid
flowchart LR
    subgraph CLIENT["MCP Client (Claude Desktop / LangGraph / any)"]
        LLM["LLM decides which tool to call"]
    end

    subgraph SERVER["server.py — MCP Server (stdio)"]
        T1["classify_incident"]
        T2["gather_evidence"]
        T3["lookup_runbook"]
        T4["check_deploy_history"]
        R1["Resource: incident://services"]
        R2["Resource: incident://runbooks/{category}"]
    end

    subgraph SHARED["_shared/fixtures/incident_store.py"]
        DS["LOGS · METRICS · RUNBOOKS · DEPLOY_HISTORY"]
    end

    LLM -- "JSON-RPC call" --> T1 & T2 & T3 & T4
    CLIENT -- "resource read" --> R1 & R2
    T1 & T2 & T3 & T4 --> DS
    R1 & R2 --> DS

    style CLIENT fill:#4a7ab5,stroke:#fff,color:#fff
    style SERVER fill:#2a6049,stroke:#fff,color:#fff
    style SHARED fill:#666666,stroke:#fff,color:#fff
```

## Tools

| Tool | Input | Returns |
|---|---|---|
| `classify_incident` | `alert: str` | `{category, severity, affected_service, confidence}` |
| `gather_evidence` | `service, category` | `{logs[], metrics{}}` |
| `lookup_runbook` | `category, service` | `{runbook_title, steps[], escalation}` |
| `check_deploy_history` | `service` | `{recent_deploys[]}` |

## Resources

| URI | Returns |
|---|---|
| `incident://services` | All 8 services with log/metric/deploy availability |
| `incident://runbooks/{category}` | Full runbook for `network`, `database`, or `deployment` |

Resources are **data Claude can browse** — read without a tool call. This is the key MCP concept that plain tool-calling doesn't have.

## Files

| File | Purpose |
|---|---|
| `server.py` | Standard server — 4 real tools + 2 resources |
| `server_with_distractors.py` | Benchmark variant — 4 real + 6 distractor tools (10 total) |

## Run

```bash
# list tools and resources (no client needed)
python server.py --list-tools
```

```bash
# run as stdio MCP server (wire to Claude Desktop or mcp CLI)
python server.py
```

```bash
# distractor benchmark: 6 plausible-but-wrong tools alongside the 4 real ones
python server_with_distractors.py
python server_with_distractors.py --list-tools   # see all 10 tools
```

## Test with mcp dev inspector

```bash
mcp dev server.py
```

### Step 1 — Server connects

On first launch the server shows as **Disconnected**. Toggle the switch to connect.

![MCP Inspector — server disconnected](img/mcp-inspector-disconnected.png)

### Step 2 — Tools registered and callable

Once connected, all 4 tools appear in the left panel. The centre panel shows the JSON result of the last tool call. The right **Protocol** tab shows every JSON-RPC message exchanged — this is the actual MCP wire protocol.

![MCP Inspector — connected, tools working](img/mcp-inspector-connected.png)

| Protocol label | Meaning |
|---|---|
| `CLIENT → SERVER` | Inspector sent a JSON-RPC request to your server |
| `TOOLS/CALL` | A tool invocation (what an LLM triggers) |
| `RESOURCES/READ` | A resource read — no tool call needed |
| `33ms OK` | Round-trip latency + success status |

## End-to-end flow (how MCP works in this example)

```
YOUR TERMINAL                      STDIN/STDOUT PIPE                  server.py PROCESS
─────────────────                  ─────────────────                  ──────────────────
$ mcp dev server.py
      │
      │  spawns two processes
      ├──────────────────────────────────────────────────────────────► FastMCP starts
      │                                                                 mcp.run(transport="stdio")
      │                                                                 registers 4 tools + 2 resources
      │                                                                 blocks, waiting for JSON-RPC
      │
      └──► Inspector UI starts
           http://127.0.0.1:6274
                │
                │  you click "Connect"
                │
                ▼
╔══════════════════════════════╗
║   MCP Inspector (browser)    ║
║                              ║
║  Tools (4)    │  Results     ║
║  ──────────   │  ─────────   ║
║  classify     │  { ... }     ║
║  gather       │              ║
║  lookup       │  Protocol    ║
║  check_deploy │  ─────────   ║
║               │  CLIENT→SRV  ║
╚══════════════════════════════╝
         │
         │  you fill in inputs and click Run Tool
         │  e.g. check_deploy_history
         │       { "service": "checkout-service" }
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                        JSON-RPC REQUEST (over stdin)                            │
│                                                                                 │
│  {                                                                              │
│    "jsonrpc": "2.0",                                                            │
│    "id": 3,                                                                     │
│    "method": "tools/call",                                                      │
│    "params": {                                                                  │
│      "name": "check_deploy_history",                                            │
│      "arguments": { "service": "checkout-service" }                             │
│    }                                                                            │
│  }                                                                              │
└──────────────────────────────────────┬──────────────────────────────────────────┘
                                       │  stdin →  server process
                                       ▼
                              ┌─────────────────┐
                              │  FastMCP router  │
                              │  in server.py    │
                              │                  │
                              │  "tools/call"    │
                              │  name matches    │
                              │  @mcp.tool()     │
                              └────────┬─────────┘
                                       │  calls Python function
                                       ▼
                     ┌────────────────────────────────────┐
                     │  def check_deploy_history(          │
                     │      service: str                   │
                     │  ) -> dict:                         │
                     │                                     │
                     │      deploys = DEPLOY_HISTORY       │
                     │               .get("checkout-      │
                     │                service", [])        │
                     │      return {                       │
                     │        "service": "checkout-svc",   │
                     │        "recent_deploys": [...]      │
                     │      }                              │
                     └───────────────┬────────────────────┘
                                     │  reads from
                                     ▼
                     ┌────────────────────────────────────┐
                     │  _shared/fixtures/incident_store.py          │
                     │                                     │
                     │  DEPLOY_HISTORY = {                 │
                     │    "checkout-service": [            │
                     │      { "version": "v2.4.1",         │
                     │        "change": "payment-sdk bump"}│
                     │      { "version": "v2.4.0", ... }   │
                     │    ], ...                           │
                     │  }                                  │
                     └───────────────┬────────────────────┘
                                     │  returns dict
                                     ▼
                              ┌─────────────────┐
                              │  FastMCP wraps   │
                              │  result in       │
                              │  JSON-RPC        │
                              │  response        │
                              └────────┬─────────┘
                                       │  stdout → inspector
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                        JSON-RPC RESPONSE (over stdout)                          │
│                                                                                 │
│  {                                                                              │
│    "jsonrpc": "2.0",                                                            │
│    "id": 3,                                                                     │
│    "result": {                                                                  │
│      "content": [{                                                              │
│        "type": "text",                                                          │
│        "text": "{\"service\": \"checkout-service\",                            │
│                  \"recent_deploys\": [{...}, {...}]}"                           │
│      }]                                                                         │
│    }                                                                            │
│  }                                                                              │
└──────────────────────────────────────┬──────────────────────────────────────────┘
                                       │
                                       ▼
╔══════════════════════════════╗
║   MCP Inspector (browser)    ║
║                              ║
║  Results                     ║
║  ──────────────────────────  ║
║  {                           ║
║    "service": "checkout-..   ║
║    "recent_deploys": [       ║
║      { "version": "v2.4.1"   ║
║        "change": "payment-   ║
║         sdk bump" }          ║
║      { "version": "v2.4.0" } ║
║    ]                         ║
║  }                           ║
║                              ║
║  Protocol tab: CLIENT→SERVER ║
║  TOOLS/CALL  33ms  OK  ✓     ║
╚══════════════════════════════╝
```

### Plain Python vs MCP — the key difference

```
Plain Python (S1 dynamic-agent):          MCP (S3 server):

agent.py imports the function             server.py runs as a SEPARATE PROCESS
calls it in-process                       client sends JSON-RPC over stdin/stdout
tight coupling — one language, one repo   any client, any language can connect
                                          Claude Desktop, inspector, curl — all work
```

### Resource call (no tool needed)

```
Inspector reads  incident://services
                       │
                       │  JSON-RPC: resources/read
                       ▼
              list_services() in server.py
                       │
                       ▼
              returns JSON of all 8 services
                       │
                       │  back over stdout
                       ▼
              Inspector shows it — no @mcp.tool() involved
```

> The `33ms OK` in the Protocol tab is the full round-trip time for one stdin → function → stdout cycle.

## Connect to Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "incident-investigator": {
      "command": "python",
      "args": ["/Users/inbravo/GitHub/harness-lab/[s3]-[mcp-server]-[fastmcp]-[ollama]/server.py"]
    }
  }
}
```

Restart Claude Desktop. The 4 tools appear in the tool picker automatically.

## Test with mcp CLI

```bash
pip install 'mcp[cli]'
mcp dev server.py
```

This opens an interactive inspector where you can call each tool and see the JSON-RPC request/response.

## Key observation

The server has **no LLM inside it**. The intelligence lives in the client. The server's job is:
1. Declare what tools exist (schema + docstring → exposed to the LLM as its tool description)
2. Execute them deterministically when called
3. Expose data resources the LLM can read without a tool call

This is the core MCP mental model: **server = capability provider, client = reasoning layer**.

## Next steps

- **S4** — `[s4]-[mcp-client]-[langchain]-[ollama]`: a LangChain agent that connects to this server over stdio and uses `langchain-mcp-adapters` to convert MCP tools into LangChain tools
- Compare: S1 dynamic-agent (tools in-process) vs S4 MCP client (tools over protocol)
