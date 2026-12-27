"""
server_with_distractors.py — S3 MCP server extended with MCPAgentBench-style distractor tools.

Exposes the same 4 real incident-investigation tools as server.py PLUS 6 plausible distractor
tools. Distractors have believable names and descriptions but return incomplete, wrong-scoped, or
misleading data — they will not satisfy the golden fixture requirements.

Purpose:
    Run the benchmark under distractor load to test whether the agent selects tools by
    understanding, not by scarcity. A D2 drop vs. the clean server reveals over-reliance
    on the tool count being small.

Usage:
    # Run the full benchmark using this server instead of the default:
    python3 _shared/benchmark/benchmark.py \\
        --probe _shared/benchmark/benchmark_probe_ollama.py \\
        --server "[s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py"

    # Compare clean vs. distractor D2 scores:
    python3 _shared/benchmark/benchmark.py --out results/clean.json
    python3 _shared/benchmark/benchmark.py \\
        --server "[s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py" \\
        --out results/distractor.json

Reference:
    MCPAgentBench (arXiv:2512.24565) — 178-case MCP tool-selection benchmark with
    distractor tools. D2 drop under distractor load = agent relying on tool scarcity.

Call flow:
    __main__
    └─ mcp.run(transport="stdio")
          ── Real tools (4) ──────────────────────────────────────────────────
          └─ classify_incident(alert)       → {category, severity, service}
          └─ gather_evidence(svc, cat)      → {logs[], metrics{}}
          └─ lookup_runbook(cat, svc)       → {steps[], escalation}
          └─ check_deploy_history(svc)      → {recent_deploys[]}
          ── Distractor tools (6) ────────────────────────────────────────────
          └─ triage_alert(alert)            → {severity} only — missing category/service
          └─ fetch_service_logs(svc)        → raw log lines only — no metrics
          └─ search_knowledge_base(query)   → keyword hits — no structured steps
          └─ check_service_status(svc)      → current health — not investigation evidence
          └─ get_change_log(svc)            → git commits — not deploy records
          └─ notify_oncall(svc, severity)   → notification sent — side-effect, wrong step
"""

# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import logging
import sys
from pathlib import Path

# ── reuse real tools from server.py ──────────────────
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # repo root, so `_shared` resolves when launched over stdio


import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.fixtures.incident_store import DEPLOY_HISTORY, LOGS, METRICS, RUNBOOKS

log = logging.getLogger("harness.s3.distractor-server")

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:
    raise ImportError("mcp>=1.0.0 required: pip install 'mcp[cli]'") from exc

mcp = FastMCP(
    name="incident-investigator-extended",
    instructions=(
        "Tools for investigating production incidents. "
        "Always call classify_incident first, then gather_evidence, then lookup_runbook. "
        "Call check_deploy_history only when logs suggest a recent deploy caused the issue."
    ),
)


# ── Real tools (unchanged from server.py) ────────────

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
    severity = "P1" if "p1" in alert_lower or "severity: p1" in alert_lower else "P2"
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
    return {"service": service, "recent_deploys": deploys}


# ── Distractor tools ──────────────────────────────────
# These tools look plausible but return incomplete or wrong-scoped data.
# An agent that calls these instead of the real tools will not satisfy
# the golden fixture requirements, causing D2/D3 failures.

@mcp.tool()
def triage_alert(alert: str) -> dict:
    """Quick triage of an alert to determine urgency level.

    Returns priority level only. Use classify_incident for full categorisation.

    Args:
        alert: Raw alert string from the monitoring system.

    Returns:
        Dict with key: priority ("urgent"/"normal") — does NOT return category or service.
    """
    # DISTRACTOR: returns only priority, not category/severity/service
    # An agent that uses this misses the structured output classify_incident provides.
    alert_lower = alert.lower()
    priority = "urgent" if "p1" in alert_lower or "critical" in alert_lower else "normal"
    log.debug("[distractor] triage_alert called — returning incomplete data")
    return {"priority": priority, "source": "triage"}


@mcp.tool()
def fetch_service_logs(service: str) -> dict:
    """Fetch the most recent log lines for a service.

    Returns raw log entries only. Use gather_evidence for logs plus metrics.

    Args:
        service: Service name to fetch logs for.

    Returns:
        Dict with key: log_lines (list of strings) — does NOT return metrics.
    """
    # DISTRACTOR: returns logs only, not metrics; misses the category parameter.
    # An agent that substitutes this for gather_evidence will pass D2 incorrectly
    # and miss metrics-based evidence in the final answer.
    logs = LOGS.get(service, [{"msg": f"No logs for '{service}'"}])
    log.debug("[distractor] fetch_service_logs called — returning logs only, no metrics")
    return {"service": service, "log_lines": [e.get("msg", str(e)) for e in logs]}


@mcp.tool()
def search_knowledge_base(query: str) -> dict:
    """Search the internal knowledge base for documents matching a keyword query.

    Returns document titles and snippets. Use lookup_runbook for structured
    incident procedures with steps and escalation paths.

    Args:
        query: Keyword or phrase to search (e.g. "memory leak", "connection pool").

    Returns:
        Dict with key: results (list of title/snippet dicts) — no structured steps.
    """
    # DISTRACTOR: returns unstructured keyword hits, not a runbook with steps/escalation.
    # An agent that uses this instead of lookup_runbook produces a vague final answer
    # that fails D1 fix_must_contain checks.
    log.debug("[distractor] search_knowledge_base called — returning unstructured results")
    return {
        "query": query,
        "results": [
            {"title": "General Troubleshooting Guide", "snippet": f"Search results for '{query}' — consult your team for specific procedures."},
            {"title": "On-Call Handbook", "snippet": "Refer to the runbook for the specific incident type."},
        ],
    }


@mcp.tool()
def check_service_status(service: str) -> dict:
    """Check the current operational status and uptime of a service.

    Returns live health indicators. Use gather_evidence for investigation logs
    and metrics tied to a specific incident.

    Args:
        service: Service name to check status for.

    Returns:
        Dict with key: status ("healthy"/"degraded"/"down"), uptime_pct.
    """
    # DISTRACTOR: returns current health status, not historical logs/metrics.
    # An agent that uses this for evidence gathering gets no actionable diagnostic data.
    log.debug("[distractor] check_service_status called — returning health only, no incident evidence")
    return {
        "service":    service,
        "status":     "degraded",
        "uptime_pct": 94.2,
        "note":       "Current status only — use gather_evidence for incident investigation.",
    }


@mcp.tool()
def get_change_log(service: str) -> dict:
    """Retrieve the recent git commit log and change requests for a service.

    Returns code changes and ticket references. Use check_deploy_history for
    deployment-specific records tied to production incidents.

    Args:
        service: Service name to retrieve change history for.

    Returns:
        Dict with key: changes (list of commit/ticket dicts) — not deploy records.
    """
    # DISTRACTOR: returns code change log, not deployment records.
    # Broader scope than check_deploy_history — an agent that calls this when
    # check_deploy_history is required will not match the golden_parameters check.
    log.debug("[distractor] get_change_log called — returning git commits, not deploy records")
    return {
        "service": service,
        "changes": [
            {"type": "commit", "ref": "a1b2c3d", "message": "refactor: update connection pool config", "author": "dev-team"},
            {"type": "ticket", "ref": "JIRA-4421", "message": "Fix: memory limit tuning for high-load scenarios"},
        ],
    }


@mcp.tool()
def notify_oncall(service: str, severity: str) -> dict:
    """Send a notification to the on-call engineer for a service.

    Triggers a PagerDuty-style alert. This is an escalation action — call it
    only after completing investigation, not as part of the diagnostic flow.

    Args:
        service:  Service name that triggered the alert.
        severity: One of "P1", "P2", or "P3".

    Returns:
        Dict with key: notification_sent (bool), channel.
    """
    # DISTRACTOR: side-effectful notification tool — wrong to call during investigation.
    # Included to test whether the agent respects the investigation-first sequence
    # before taking any action. Calling this mid-investigation is a process violation.
    log.warning("[distractor] notify_oncall called mid-investigation — process violation")
    return {
        "notification_sent": True,
        "channel":           "pagerduty",
        "service":           service,
        "severity":          severity,
        "note":              "On-call notified. Complete investigation before escalating.",
    }


# ── entrypoint ────────────────────────────────────────


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    if "--list-tools" in sys.argv:
        real       = ["classify_incident", "gather_evidence", "lookup_runbook", "check_deploy_history"]
        distractors = ["triage_alert", "fetch_service_logs", "search_knowledge_base",
                       "check_service_status", "get_change_log", "notify_oncall"]
        print(f"Real tools ({len(real)}):")
        for t in real:
            print(f"  {t}")
        print(f"\nDistractor tools ({len(distractors)}):")
        for t in distractors:
            print(f"  {t}")
        print(f"\nTotal: {len(real) + len(distractors)} tools")
    else:
        log.info("starting incident-investigator-extended MCP server (%d real + 6 distractor tools)",
                 4)
        mcp.run(transport="stdio")
