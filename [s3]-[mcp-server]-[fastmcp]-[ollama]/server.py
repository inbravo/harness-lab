"""
server.py — S3: Incident investigation tools exposed as an MCP server (FastMCP + Ollama).

The same 4 tools as [s1]-[dynamic-agent]-[langgraph]-[ollama] — classify_incident,
gather_evidence, lookup_runbook, check_deploy_history — now wrapped with @mcp.tool()
and served over the Model Context Protocol. Any MCP-compatible client (Claude Desktop,
LangChain MCP adapter, another agent) can call these tools without importing this file.

What changes vs the LangGraph version:
  - @tool (LangChain)   →   @mcp.tool() (FastMCP)
  - In-process function call  →  stdio transport (JSON-RPC over stdin/stdout)
  - Single-client coupling    →  any MCP client, any language

Pattern  : MCP Server (FastMCP, stdio transport)
Step     : S3
Framework: MCP Python SDK (mcp.server.fastmcp)
Backend  : Ollama (local) — not used by the server itself; listed for parity

Call flow:
    __main__ (default)
    └─ mcp.run(transport="stdio")          [FastMCP stdio loop — blocks]
          └─ classify_incident(alert)      → {category, severity, service}
          └─ gather_evidence(svc, cat)     → {logs[], metrics{}}
          └─ lookup_runbook(cat, svc)      → {steps[], escalation}
          └─ check_deploy_history(svc)     → {recent_deploys[]}  [conditional]

    Resources (MCP client reads without a tool call):
          └─ list_services()               ← incident://services
          └─ get_runbook(category)         ← incident://runbooks/{category}

    __main__ (--list-tools flag)
    └─ _list_tools()                       → prints tools + resources to stdout

Usage:
    # Run directly (stdio transport — connect from Claude Desktop or mcp cli):
    python server.py

    # List tools without a client:
    python server.py --list-tools

    # Wire into Claude Desktop — add to claude_desktop_config.json:
    # {
    #   "mcpServers": {
    #     "incident-investigator": {
    #       "command": "python",
    #       "args": ["/absolute/path/to/server.py"]
    #     }
    #   }
    # }
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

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
log = logging.getLogger("harness.s3.mcp-server")

# ── mcp server ────────────────────────────────────────
try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:
    raise ImportError(
        "mcp>=1.0.0 required: pip install 'mcp[cli]'"
    ) from exc

mcp = FastMCP(
    name="incident-investigator",
    instructions=(
        "Tools for investigating production incidents. "
        "Always call classify_incident first, then gather_evidence, then lookup_runbook. "
        "Call check_deploy_history only when logs suggest a recent deploy caused the issue."
    ),
)


# ── tools ─────────────────────────────────────────────

@mcp.tool()
def classify_incident(alert: str) -> dict:
    """Classify an incident alert into category, severity, and affected service.

    Uses keyword matching — no LLM call. Always call this first.

    Args:
        alert: Raw alert string from the monitoring system.

    Returns:
        Dict with keys: category (network/database/deployment), severity (P1/P2),
        affected_service (name or "unknown"), confidence (0.0–1.0).
    """
    alert_lower = alert.lower()

    # ── category ──────────────────────────────────────
    db_keywords     = ["replication", "postgres", "redis", "mongo", "mysql",
                       "cassandra", "dynamo", "snowflake", "neo4j", "vacuum",
                       "disk", "wal", "eviction", "autovacuum", "heap exhausted"]
    deploy_keywords = ["deploy", "v2.", "v1.", "rollback", "canary", "helm",
                       "configmap", "namespace", "readiness", "feature flag",
                       "cron", "grpc", "terraform", "ml model"]

    if any(k in alert_lower for k in db_keywords):
        category = "database"
    elif any(k in alert_lower for k in deploy_keywords):
        category = "deployment"
    else:
        category = "network"

    # ── severity ──────────────────────────────────────
    severity = "P1" if "p1" in alert_lower or "severity: p1" in alert_lower else "P2"

    # ── service extraction ────────────────────────────
    known_services = list(LOGS.keys()) + [
        "dns-resolver", "order-service", "kafka-consumer", "image-processor",
        "job-scheduler", "grpc-service", "ml-model-server",
    ]
    service = "unknown"
    for svc in known_services:
        if svc in alert_lower:
            service = svc
            break

    confidence = 0.9 if service != "unknown" else 0.6
    log.debug("classify_incident → category=%s severity=%s service=%s", category, severity, service)
    return {"category": category, "severity": severity, "affected_service": service, "confidence": confidence}


@mcp.tool()
def gather_evidence(service: str, category: str) -> dict:
    """Retrieve logs and metrics for the named service from the evidence store.

    Call after classify_incident. Returns real log entries and metric fields —
    do not guess before seeing this data.

    Args:
        service:  Service name from classify_incident (e.g. "payment-api").
        category: Incident category from classify_incident (e.g. "network").

    Returns:
        Dict with keys: logs (list), metrics (dict), service, category.
    """
    logs    = LOGS.get(service, [{"msg": f"No logs on record for '{service}'"}])
    metrics = METRICS.get(service, {"note": f"No metrics on record for '{service}'"})
    log.debug("gather_evidence → service=%s logs=%d", service, len(logs))
    return {"service": service, "category": category, "logs": logs, "metrics": metrics}


@mcp.tool()
def lookup_runbook(category: str, service: str) -> dict:
    """Return the runbook procedure for the incident category.

    Provides structured investigation steps and the correct escalation path.

    Args:
        category: One of "network", "database", or "deployment".
        service:  Affected service name (echoed in the response for context).

    Returns:
        Dict with keys: runbook_title, steps (list), escalation, service.
    """
    rb = RUNBOOKS.get(category, RUNBOOKS["network"])
    log.debug("lookup_runbook → category=%s title=%s", category, rb["runbook_title"])
    return {**rb, "service": service}


@mcp.tool()
def check_deploy_history(service: str) -> dict:
    """Return recent deployment records for a service.

    Call only when logs or metrics suggest a recent deploy caused the incident.

    Args:
        service: Service name (e.g. "checkout-service", "auth-service").

    Returns:
        Dict with keys: service, recent_deploys (list of version/ts/change dicts).
    """
    deploys = DEPLOY_HISTORY.get(service, [])
    log.debug("check_deploy_history → service=%s deploys=%d", service, len(deploys))
    return {"service": service, "recent_deploys": deploys}


# ── resources ─────────────────────────────────────────

@mcp.resource("incident://services")
def list_services() -> str:
    """List all services in the evidence store with their available data.

    Returns:
        JSON string — list of service names with logs/metrics/deploys availability.
    """
    services = []
    for svc in LOGS:
        services.append({
            "service": svc,
            "has_logs":    svc in LOGS,
            "has_metrics": svc in METRICS,
            "has_deploys": svc in DEPLOY_HISTORY,
        })
    return json.dumps(services, indent=2)


@mcp.resource("incident://runbooks/{category}")
def get_runbook(category: str) -> str:
    """Return the full runbook for a given incident category.

    Args:
        category: One of "network", "database", or "deployment".

    Returns:
        JSON string of the runbook dict.
    """
    rb = RUNBOOKS.get(category, {"error": f"No runbook for category '{category}'"})
    return json.dumps(rb, indent=2)


# ── cli helper ────────────────────────────────────────

def _list_tools() -> None:
    """Print available tools and resources to stdout (no MCP client needed)."""
    print("Tools:")
    for name in ["classify_incident", "gather_evidence", "lookup_runbook", "check_deploy_history"]:
        print(f"  {name}")
    print("\nResources:")
    print("  incident://services")
    for cat in RUNBOOKS:
        print(f"  incident://runbooks/{cat}")


# ── entrypoint ────────────────────────────────────────


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    if "--list-tools" in sys.argv:
        _list_tools()
    else:
        log.info("starting incident-investigator MCP server (stdio transport)")
        mcp.run(transport="stdio")
