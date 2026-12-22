"""
tool_design.py — S3: demonstrates how tool description quality affects agent behaviour.

Runs the same incident alert through three tool description versions:

  v1 — Name only         e.g. "search_logs"
  v2 — What it does      e.g. "Search logs for a keyword"
  v3 — What + when + returns  (the full production-quality description)

For each version, the agent runs the same alert and the tool call accuracy is printed.
The lesson: the tool docstring is part of the prompt. Write it like instructions.

Pattern  : Tool Design Quality Comparison
Step     : S3
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ for version in [v1, v2, v3]:
          └─ run_version(alert, version)
                └─ _react_loop(alert, tools_for_version)
                └─ score_tools_called(tools_called, expected)   → accuracy
          └─ print comparison table

Usage:
    python tool_design.py
    python tool_design.py "ALERT: db-primary replication lag 45 minutes. Severity: P1."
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
sys.path.insert(0, str(Path(__file__).parent.parent))


# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.llm.ollama_client import DEFAULT_MODEL, get_llm
from _shared.llm.safe_tool_call import safe_tool_call

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s3.tool-design")

client = get_llm()

# ── tool descriptions — three quality levels ──────────

def _make_tools(version: str) -> list[dict]:
    """Return the same 2 tools with descriptions at the requested quality level."""

    if version == "v1":
        # Name only — no description, no schema guidance
        return [
            {"type": "function", "function": {
                "name": "search_logs",
                "description": "search_logs",
                "parameters": {"type": "object",
                               "properties": {"keyword": {"type": "string"},
                                              "limit":   {"type": "integer"}},
                               "required": ["keyword"]},
            }},
            {"type": "function", "function": {
                "name": "check_metrics",
                "description": "check_metrics",
                "parameters": {"type": "object",
                               "properties": {"service": {"type": "string"}},
                               "required": ["service"]},
            }},
        ]

    if version == "v2":
        # What it does — brief description, no when/returns
        return [
            {"type": "function", "function": {
                "name": "search_logs",
                "description": "Search the incident log store for log lines matching a keyword.",
                "parameters": {"type": "object",
                               "properties": {"keyword": {"type": "string",
                                              "description": "Keyword to search"},
                                              "limit": {"type": "integer"}},
                               "required": ["keyword"]},
            }},
            {"type": "function", "function": {
                "name": "check_metrics",
                "description": "Get recent metric values for a service.",
                "parameters": {"type": "object",
                               "properties": {"service": {"type": "string",
                                              "description": "Service name"}},
                               "required": ["service"]},
            }},
        ]

    # v3 — What + when + what it returns + guidance
    return [
        {"type": "function", "function": {
            "name": "search_logs",
            "description": (
                "Search the incident log store for log lines matching a keyword or error code. "
                "Use when the alert contains an exit code, error message, or exception name. "
                "Returns a list of log lines with timestamp, severity, and message. "
                "Example keywords: 'OOM', '137', 'timeout', 'connection refused'."
            ),
            "parameters": {"type": "object",
                           "properties": {
                               "keyword": {"type": "string",
                                           "description": "Keyword or error code from the alert (e.g. 'OOM', '137')"},
                               "limit":   {"type": "integer",
                                           "description": "Max log lines to return (default 10)"},
                           },
                           "required": ["keyword"]},
        }},
        {"type": "function", "function": {
            "name": "check_metrics",
            "description": (
                "Retrieve recent metric values (CPU %, memory %, error rate, latency, restarts) "
                "for a named service or component. "
                "Use after search_logs to confirm whether resource exhaustion or saturation caused the alert. "
                "Returns a dict of metric_name → value for the last 5 minutes."
            ),
            "parameters": {"type": "object",
                           "properties": {
                               "service": {"type": "string",
                                           "description": "Service name as it appears in the alert, e.g. 'payment-api'"},
                           },
                           "required": ["service"]},
        }},
    ]


SYSTEM = (
    "You are an incident investigator. Use tools to gather evidence, then write:\n"
    "FINAL_ANSWER: <root cause>\nEVIDENCE: <tools used>\nPROPOSED_FIX: <fix>\n"
    "Call at least one tool before writing FINAL_ANSWER."
)


# ── tool implementations ──────────────────────────────

def search_logs(keyword: str, limit: int = 10) -> list:
    store = {
        "OOM":  [{"ts": "10:01:22Z", "sev": "FATAL", "msg": "OOM Kill: payment-api score 892"},
                 {"ts": "10:01:18Z", "sev": "WARN",  "msg": "Heap usage 98% in payment-api"}],
        "137":  [{"ts": "10:01:22Z", "sev": "FATAL", "msg": "Exit code 137 — SIGKILL (OOM)"}],
        "replication": [{"ts": "10:01:10Z", "sev": "ERROR", "msg": "Replication lag 45 min on db-primary"}],
        "timeout":     [{"ts": "10:01:15Z", "sev": "WARN",  "msg": "DB query timeout after 30s"}],
    }
    for key, lines in store.items():
        if keyword.lower() in key.lower():
            return lines[:limit]
    return [{"msg": f"No logs for '{keyword}'"}]


def check_metrics(service: str) -> dict:
    store = {
        "payment-api": {"cpu_pct": 97.3, "mem_pct": 96.2, "error_rate_pct": 42.1,
                        "p99_latency_ms": 8820, "restarts_last_10m": 3},
        "db-primary":  {"cpu_pct": 34.1, "connections_active": 498, "connections_max": 500},
    }
    return store.get(service, {"error": f"No metrics for '{service}'"})


DISPATCH = {"search_logs": search_logs, "check_metrics": check_metrics}


# ── react loop ────────────────────────────────────────

def _react_loop(alert: str, tools: list[dict]) -> dict:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": f"Investigate: {alert}"},
    ]
    tools_called: list[str] = []
    for step in range(12):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages,
            tools=tools, tool_choice="auto",
        )
        msg = resp.choices[0].message
        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {"result": msg.content, "tools_called": tools_called, "steps": step + 1}
        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                fn   = tc.function.name
                args = json.loads(tc.function.arguments)
                tools_called.append(fn)
                result = safe_tool_call(fn, args, tools, lambda: DISPATCH[fn](**args))
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
        elif msg.content:
            messages.append({"role": "assistant", "content": msg.content})
    return {"result": "", "tools_called": tools_called, "steps": 12,
            "error": "max steps reached"}


# ── scoring ───────────────────────────────────────────

def _score(tools_called: list[str]) -> float:
    """Fraction of expected tools called (search_logs + check_metrics)."""
    expected = {"search_logs", "check_metrics"}
    called   = set(tools_called)
    return len(expected & called) / len(expected)


# ── entrypoint ────────────────────────────────────────


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    alert = (
        sys.argv[1] if len(sys.argv) > 1
        else "ALERT: payment-api pod restarted 3 times in 10 minutes. Last exit code 137. Severity: P1."
    )
    print(f"Alert: {alert}\n")
    print(f"{'─'*62}")
    print(f"  {'Version':<10}  {'Description quality':<30}  {'Tools hit':<8}  Steps")
    print(f"{'─'*62}")

    descriptions = {
        "v1": "Name only",
        "v2": "What it does",
        "v3": "What + when + returns",
    }

    for ver in ["v1", "v2", "v3"]:
        tools  = _make_tools(ver)
        output = _react_loop(alert, tools)
        score  = _score(output["tools_called"])
        icon   = "✓" if score >= 1.0 else ("~" if score > 0 else "✗")
        tc_str = ", ".join(output["tools_called"]) or "none"
        print(f"  {ver:<10}  {descriptions[ver]:<30}  {icon} {score:.0%}       {output['steps']}")
        log.info("%s  tools called: %s", ver, tc_str)

    print(f"{'─'*62}")
    print("\nLesson: v3 descriptions give the model enough context to call tools")
    print("in the right order and with correct arguments. The docstring IS the prompt.")
