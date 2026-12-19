"""
server.py — S3: incident-investigation MCP server using the low-level mcp Python SDK.

Implements the same 4 investigation tools as [s3]-[mcp-server]-[fastmcp]-[ollama]/server.py
but using the mcp Python SDK directly instead of FastMCP. This shows what FastMCP
abstracts away: manual list_tools / call_tool handlers, explicit tool descriptors, and
the asyncio stdio_server() context manager.

Comparison with the FastMCP version:
  FastMCP              →   mcp Python SDK
  @mcp.tool()          →   @server.list_tools() + @server.call_tool()
  mcp.run("stdio")     →   async with stdio_server() as (r,w): await server.run(r,w,...)
  Auto descriptor      →   Manual types.Tool(name, description, inputSchema=...)

Pattern  : MCP Server (mcp Python SDK, stdio transport)
Step     : S3
Framework: mcp Python SDK (mcp.server.Server)
Backend  : Ollama (local) — not used by the server itself; listed for parity

Call flow:
    __main__
    └─ asyncio.run(main())
          └─ async with stdio_server() as (read, write):
                └─ server.run(read, write, InitializationOptions)
                      └─ list_tools()          → [Tool, Tool, Tool, Tool]
                      └─ call_tool(name, args) → [TextContent(json)]
                            └─ _classify_incident(alert)
                            └─ _gather_evidence(service, category)
                            └─ _lookup_runbook(category, service)
                            └─ _check_deploy_history(service)

Usage:
    python server.py              # stdio transport — connect from any MCP client
    python server.py --list-tools # print tool list without starting server
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path

# ── path setup ────────────────────────────────────────


# ── shared setup ──────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # repo root, so `_shared` resolves when launched over stdio
import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.fixtures.incident_store import DEPLOY_HISTORY, LOGS, METRICS, RUNBOOKS

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s3.mcp-python-server")

# ── mcp sdk imports ───────────────────────────────────
try:
    import mcp.types as types
    from mcp.server              import Server
    from mcp.server.stdio        import stdio_server
    from mcp.server.lowlevel     import NotificationOptions
    from mcp.server.models       import InitializationOptions
except ImportError as exc:
    raise ImportError("mcp>=1.0.0 required: pip install 'mcp[cli]'") from exc

server = Server("incident-investigator-sdk")

# ── tool schemas ──────────────────────────────────────
_TOOLS = [
    types.Tool(
        name="classify_incident",
        description=(
            "Classify an incident alert into category, severity, and affected service. "
            "Always call this first."
        ),
        inputSchema={
            "type": "object",
            "properties": {"alert": {"type": "string", "description": "Raw alert text"}},
            "required": ["alert"],
        },
    ),
    types.Tool(
        name="gather_evidence",
        description=(
            "Retrieve logs and metrics for the named service. "
            "Call after classify_incident."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "service":  {"type": "string", "description": "Service name"},
                "category": {"type": "string", "description": "Incident category"},
            },
            "required": ["service", "category"],
        },
    ),
    types.Tool(
        name="lookup_runbook",
        description=(
            "Return the runbook procedure for the incident category. "
            "Provides structured investigation steps and escalation path."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": ["network", "database", "deployment"]},
                "service":  {"type": "string"},
            },
            "required": ["category", "service"],
        },
    ),
    types.Tool(
        name="check_deploy_history",
        description=(
            "Return recent deployment records for a service. "
            "Call only when logs suggest a recent deploy caused the incident."
        ),
        inputSchema={
            "type": "object",
            "properties": {"service": {"type": "string"}},
            "required": ["service"],
        },
    ),
]


# ── tool implementations ──────────────────────────────

def _classify_incident(alert: str) -> dict:
    alert_lower = alert.lower()
    db_kw = ["replication", "postgres", "redis", "mongo", "vacuum",
              "disk", "wal", "eviction", "heap exhausted"]
    deploy_kw = ["deploy", "rollback", "canary", "helm", "configmap",
                  "readiness", "feature flag", "terraform"]
    if any(k in alert_lower for k in db_kw):
        category = "database"
    elif any(k in alert_lower for k in deploy_kw):
        category = "deployment"
    else:
        category = "network"
    severity = "P1" if "p1" in alert_lower or "severity: p1" in alert_lower else "P2"
    service  = "unknown"
    for svc in list(LOGS.keys()) + ["dns-resolver", "order-service", "kafka-consumer"]:
        if svc in alert_lower:
            service = svc
            break
    return {"category": category, "severity": severity,
            "affected_service": service, "confidence": 0.9 if service != "unknown" else 0.6}


def _gather_evidence(service: str, category: str) -> dict:
    logs    = LOGS.get(service,    [{"msg": f"No logs for '{service}'"}])
    metrics = METRICS.get(service, {"note": f"No metrics for '{service}'"})
    return {"service": service, "category": category, "logs": logs, "metrics": metrics}


def _lookup_runbook(category: str, service: str) -> dict:
    rb = RUNBOOKS.get(category, RUNBOOKS["network"])
    return {**rb, "service": service}


def _check_deploy_history(service: str) -> dict:
    return {"service": service, "recent_deploys": DEPLOY_HISTORY.get(service, [])}


_DISPATCH = {
    "classify_incident":    _classify_incident,
    "gather_evidence":      _gather_evidence,
    "lookup_runbook":       _lookup_runbook,
    "check_deploy_history": _check_deploy_history,
}


# ── mcp handlers ──────────────────────────────────────

@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return _TOOLS


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    log.debug("call_tool → %s  args=%s", name, arguments)
    fn = _DISPATCH.get(name)
    if fn is None:
        raise ValueError(f"Unknown tool: '{name}'")
    result = fn(**arguments)
    return [types.TextContent(type="text", text=json.dumps(result, indent=2))]


# ── entrypoint ────────────────────────────────────────

async def main() -> None:
    async with stdio_server() as (read_stream, write_stream):
        log.info("incident-investigator-sdk MCP server started (mcp Python SDK, stdio)")
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name="incident-investigator-sdk",
                server_version="1.0.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )



# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    if "--list-tools" in sys.argv:
        print("Tools (mcp Python SDK):")
        for t in _TOOLS:
            print(f"  {t.name}")
    else:
        asyncio.run(main())
