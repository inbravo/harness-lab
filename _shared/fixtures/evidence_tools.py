"""
evidence_tools.py — log and metric tools over the shared synthetic incident store.

The golden fixtures cover eight services. Tools that read the shared store give
an agent real evidence for every one of them.

Usage:
    from _shared.fixtures.evidence_tools import DISPATCH, TOOLS

Call flow:
    (imported by an agent loop)
    ├─ search_logs(keyword, limit)   → matching log lines, each with its service
    └─ check_metrics(service)        → that service's metrics
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import logging

from _shared.fixtures.incident_store import LOGS, METRICS

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.fixtures.evidence-tools")


# ── tools ─────────────────────────────────────────────

def search_logs(keyword: str, limit: int = 10) -> list:
    """Log lines for a service name, or lines matching every word (else any word) of the keyword."""
    needle = keyword.lower().strip()
    lines = [{"service": service, **line} for service, rows in LOGS.items() for line in rows]
    by_service = [line for line in lines if needle == line["service"]]
    words = needle.split()
    text = [(line, f"{line['service']} {line['msg']}".lower()) for line in lines]
    every = [line for line, t in text if words and all(w in t for w in words)]
    some = [line for line, t in text if any(w in t for w in words if len(w) > 2)]
    found = by_service or every or some
    return found[: int(limit)] if found else [{"msg": f"No logs for '{keyword}'"}]


def check_metrics(service: str) -> dict:
    """Current metrics for one service."""
    return METRICS.get(service, {"error": f"No metrics for '{service}'", "known_services": sorted(METRICS)})


TOOLS = [
    {"type": "function", "function": {
        "name": "search_logs",
        "description": (
            "Search the incident log store. The keyword can be a service name, an error "
            "code or a phrase. Returns log lines with timestamps and severity."
        ),
        "parameters": {"type": "object",
                       "properties": {"keyword": {"type": "string"},
                                      "limit":   {"type": "integer", "default": 10}},
                       "required": ["keyword"]},
    }},
    {"type": "function", "function": {
        "name": "check_metrics",
        "description": "Retrieve recent metric values (CPU, memory, error rate) for a service.",
        "parameters": {"type": "object",
                       "properties": {"service": {"type": "string"}},
                       "required": ["service"]},
    }},
]

DISPATCH = {"search_logs": search_logs, "check_metrics": check_metrics}


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())
