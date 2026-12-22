"""
agent.py — S1: LangGraph dynamic agent for incident investigation (LangGraph + Ollama).

The same five investigation concerns as [s1]-[fixed-pipeline] — classify, gather
evidence, consult runbook, analyse, propose fix — expressed as four tools that a
LangGraph ReAct agent can call in any order it chooses. The key contrast with the
fixed pipeline: the LLM decides the routing, can skip steps it deems unnecessary,
and writes the FINAL_ANSWER synthesis itself rather than receiving it from a
hard-coded fifth LLM call.

Pattern  : Dynamic Agent (LangGraph ReAct)
Step     : S1
Framework: LangChain create_agent (runs on LangGraph)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ run(alert, max_steps=15)
          └─ build_graph()
                └─ get_chat_llm()                       → ChatOllama instance
                └─ create_agent(llm, TOOLS, _SYSTEM) → compiled LangGraph graph
          └─ with BudgetEnforcer(max_steps)
          └─ with tracer.span("s1-dynamic-agent-run")
          └─ graph.invoke(HumanMessage)                 [LangGraph ReAct loop]
                └─ classify_incident(alert)             → {category, severity, service}
                └─ gather_evidence(service, category)   → {logs[], metrics{}}
                └─ lookup_runbook(category, service)    → {steps[], escalation}
                └─ check_deploy_history(service)        → {recent_deploys[]}  [conditional]
          └─ budget.tick() per tool call
          └─ returns {result, tools_called, steps, elapsed_s, budget}

Usage:
    python agent.py
    python agent.py "ALERT: auth-service returning 401 for all requests. Severity: P1."
    TRACE=1 python agent.py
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
import time
from pathlib import Path

# ── path setup ────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))


# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.context.budget         import BudgetEnforcer
from _shared.fixtures.incident_store import DEPLOY_HISTORY, LOGS, METRICS, RUNBOOKS
from _shared.llm.ollama_client  import DEFAULT_MODEL, get_chat_llm
from _shared.observability.tracer         import Tracer

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s1.dynamic-agent")

# ── langgraph imports ─────────────────────────────────
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools    import tool

try:
    from langchain.agents import create_agent
except ImportError as exc:
    raise ImportError(
        "langgraph>=0.2.0 required: pip install langgraph"
    ) from exc

# ── module-level singletons ───────────────────────────
tracer = Tracer("s1-dynamic-agent")

# ── tools ─────────────────────────────────────────────

@tool
def classify_incident(alert: str) -> dict:
    """Classify an incident alert into category, severity, and affected service.

    Uses keyword matching to determine the incident type without an LLM call.
    Call this first for any new alert.

    Args:
        alert: Raw alert string from the monitoring system.

    Returns:
        Dict with keys: category (network/database/deployment), severity (P1/P2),
        affected_service (extracted service name), confidence (0.0–1.0).
    """
    alert_lower = alert.lower()

    # ── category ──────────────────────────────────────
    db_keywords    = ["replication", "postgres", "redis", "mongo", "mysql",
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


@tool
def gather_evidence(service: str, category: str) -> dict:
    """Retrieve logs and metrics for the named service from the evidence store.

    Use after classify_incident to get concrete data before drawing conclusions.
    Returns both log entries and metrics in one call.

    Args:
        service:  Service name from classify_incident (e.g. "payment-api").
        category: Incident category from classify_incident (e.g. "network").

    Returns:
        Dict with keys: logs (list of timestamped entries), metrics (key/value dict),
        service (echoed), category (echoed). Falls back to empty logs/metrics if
        the service is not in the store.
    """
    logs    = LOGS.get(service, [{"msg": f"No logs on record for '{service}'"}])
    metrics = METRICS.get(service, {"note": f"No metrics on record for '{service}'"})
    log.debug("gather_evidence → service=%s logs=%d metrics=%d", service, len(logs), len(metrics))
    return {"service": service, "category": category, "logs": logs, "metrics": metrics}


@tool
def lookup_runbook(category: str, service: str) -> dict:
    """Return the runbook procedure for the incident category.

    Call this once you know the category to get structured investigation steps
    and the right escalation path.

    Args:
        category: One of "network", "database", or "deployment".
        service:  Affected service name (used for context in the response).

    Returns:
        Dict with keys: runbook_title, steps (list), escalation, service (echoed).
    """
    rb = RUNBOOKS.get(category, RUNBOOKS["network"])
    log.debug("lookup_runbook → category=%s title=%s", category, rb["runbook_title"])
    return {**rb, "service": service}


@tool
def check_deploy_history(service: str) -> dict:
    """Return recent deployment records for a service.

    Most useful for deployment-category incidents, or when logs mention a recent
    version bump or config change. Call if you suspect a deploy caused the incident.

    Args:
        service: Service name (e.g. "checkout-service", "auth-service").

    Returns:
        Dict with keys: service, recent_deploys (list of version/ts/change dicts).
        Returns empty list if no deploy history is on record for the service.
    """
    deploys = DEPLOY_HISTORY.get(service, [])
    log.debug("check_deploy_history → service=%s deploys=%d", service, len(deploys))
    return {"service": service, "recent_deploys": deploys}


# The order of this list does NOT control the order of tool calls. It only tells
# the model which tools exist; the model picks the next one at each step.
# The usual sequence comes mostly from the "Rules" in _SYSTEM below. Those are
# instructions, not guarantees: the model can skip, repeat or reorder tools, or
# ask for several at once, especially with a different model or alert.
# If the order must always be the same, call the tools from code or wire them as
# fixed steps in a graph (compare the s1 fixed-pipeline example).
TOOLS = [classify_incident, gather_evidence, check_deploy_history, lookup_runbook]

# ── system prompt ─────────────────────────────────────
_SYSTEM = (
    "You are an incident investigator. When given an alert, use your tools to gather "
    "evidence and then write a concise report. You MUST end your response with exactly "
    "this format:\n\n"
    "FINAL_ANSWER: <root cause in one sentence>\n"
    "EVIDENCE: <comma-separated list of tool names you used>\n"
    "PROPOSED_FIX: <one-sentence remediation>\n\n"
    "Rules:\n"
    "- Always call classify_incident first.\n"
    "- Call gather_evidence after classifying — do not guess before seeing the data.\n"
    "- Call lookup_runbook for the investigation checklist.\n"
    "- Call check_deploy_history only if logs or metrics suggest a recent deploy caused the issue.\n"
    "- Write FINAL_ANSWER only after you have seen tool results."
)


# ── graph ─────────────────────────────────────────────

def build_graph():
    """Build and return a compiled LangGraph ReAct agent.

    Returns:
        Compiled LangGraph agent ready for invoke().
    """
    llm = get_chat_llm()
    return create_agent(llm, tools=TOOLS, system_prompt=_SYSTEM)


# ── public API ────────────────────────────────────────

def run(alert: str, max_steps: int = 15) -> dict:
    """Run the dynamic LangGraph agent for a single incident alert.

    Args:
        alert:     Raw alert string.
        max_steps: Soft upper bound passed to BudgetEnforcer.

    Returns:
        Dict with keys: result, tools_called, steps, elapsed_s, budget (or error).
    """
    log.info("─── s1 / dynamic-agent starting ───")
    log.info("alert: %s", alert)

    graph = build_graph()
    tools_called: list[str] = []

    with BudgetEnforcer(max_steps=max_steps) as budget:

        # Get current system time
        t0 = time.monotonic()
        with tracer.span("s1-dynamic-agent-run") as span:
            try:
                # Invoke the LangGraph agent with the alert as a HumanMessage
                response = graph.invoke({
                    "messages": [HumanMessage(content=f"Investigate this alert: {alert}")]
                })
            except Exception as exc:
                log.error("LangGraph invoke failed: %s", exc)
                return {"error": str(exc), "steps": 0, "budget": budget.summary}

        # Get current system time - t0 to calculate elapsed time
        elapsed = round(time.monotonic() - t0, 2)

        # Extract messages called from the response
        messages = response.get("messages", [])

        # Tool results arrive as separate ToolMessages, matched to the request by call id
        results = {m.tool_call_id: m.content for m in messages if isinstance(m, ToolMessage)}

        # Extract tools called from the messages
        for msg in messages:

            # Extract tool calls from the message if present
            for tc in getattr(msg, "tool_calls", None) or []:
                tools_called.append(tc["name"] if isinstance(tc, dict) else tc.name)

                # Tick the budget for each tool call
                budget.tick()

                # Log each tool call and its response
                log.info("tool call: %s → %s", tools_called[-1], results.get(tc["id"], "<no result>"))

        answer = messages[-1].content if messages else ""
        span.set("tools_called", tools_called)
        span.set("elapsed_s", elapsed)

    log.info("─── s1 / dynamic-agent done: %ss  tools=%s ───", elapsed, tools_called)
    return {
        "result":       answer,
        "tools_called": tools_called,
        "steps":        len(tools_called),
        "elapsed_s":    elapsed,
        "budget":       budget.summary,
    }


# ── entrypoint ────────────────────────────────────────


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    alert = (
        sys.argv[1]
        if len(sys.argv) > 1
        else (
            "ALERT: payment-api pod restarted 3 times in 10 minutes. "
            "Last exit code 137. Severity: P1."
        )
    )
    print(f"Alert: {alert}\n")
    output = run(alert)

    if "error" in output:
        print(f"\n✗ {output['error']}")
    else:
        print(f"\n── result ──────────────────────────────────────")
        print(output["result"])

    print(f"\nSteps  : {output.get('steps')}  |  Tools: {output.get('tools_called', [])}")
    if "budget" in output:
        b = output["budget"]
        print(f"Elapsed: {b['elapsed_s']}s")
