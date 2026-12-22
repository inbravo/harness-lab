"""
agent.py — S3: Deferred Tool Loading (hand-built, Ollama)

Production harnesses (Claude Code, Gemini CLI, Hermes) hide most of their tools
behind a discovery step.  Instead of sending 40+ tool schemas upfront, only a
lightweight list_tools meta-tool is sent initially.  The agent calls list_tools
to discover categories, then the harness injects the full schemas only for the
tools the agent requests.  This reduces prompt bloat by 60-80% and focuses
model attention on the right tool subset.

Two modes:
  eager    : ALL tool schemas sent in the initial system prompt (traditional)
  deferred : only list_tools sent initially; schemas injected on-demand

Pattern  : Deferred Loading (Barbaste et al. 2026, arXiv 2609.00006, §3)
           Near-universal: 8 of 9 skills-adopting harnesses
Step     : S3
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ main(mode)
          ├─ run(alert, mode="eager")     → all schemas upfront
          └─ run(alert, mode="deferred")  → schemas on-demand via list_tools
                └─ _handle_list_tools(category) → inject schemas into next turn

Usage:
    python agent.py                      # eager mode (traditional)
    python agent.py --mode deferred      # deferred loading
    python agent.py --mode both          # compare token counts
    TRACE=1 python agent.py --mode deferred
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import argparse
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
log = logging.getLogger("harness.s3.deferred_tools")

client = get_llm()

# ══════════════════════════════════════════════════════
# Tool registry — full schemas organised by category
# In deferred mode, the harness owns this; the model never sees it upfront.
# ══════════════════════════════════════════════════════

_TOOL_REGISTRY: dict[str, list[dict]] = {
    "triage": [
        {
            "type": "function",
            "function": {
                "name": "classify_incident",
                "description": (
                    "Classify an incident alert to determine its type and severity. "
                    "Call this FIRST on any new alert. "
                    "Returns: classification (oom|network|db|unknown), severity (P1–P4)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "alert": {"type": "string", "description": "Raw alert text"},
                    },
                    "required": ["alert"],
                },
            },
        },
    ],
    "evidence": [
        {
            "type": "function",
            "function": {
                "name": "gather_evidence",
                "description": (
                    "Collect logs and metrics for a classified incident. "
                    "Use after classify_incident. "
                    "Returns: logs (list), metrics (dict)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "incident_type": {"type": "string", "description": "From classify_incident"},
                        "service":       {"type": "string", "description": "Affected service name"},
                    },
                    "required": ["incident_type", "service"],
                },
            },
        },
    ],
    "remediation": [
        {
            "type": "function",
            "function": {
                "name": "lookup_runbook",
                "description": (
                    "Return the remediation runbook for an incident type. "
                    "Use after gather_evidence to find the fix. "
                    "Returns: steps (list), escalation contact."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "incident_type": {"type": "string", "description": "From classify_incident"},
                    },
                    "required": ["incident_type"],
                },
            },
        },
    ],
    "deployment": [
        {
            "type": "function",
            "function": {
                "name": "check_deploy_history",
                "description": (
                    "List recent deployments for a service. "
                    "Use when logs suggest a deploy may have caused the incident. "
                    "Returns: list of deploy records with timestamp, version, author."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "service": {"type": "string", "description": "Service name"},
                        "hours":   {"type": "integer", "description": "Look-back window in hours", "default": 24},
                    },
                    "required": ["service"],
                },
            },
        },
    ],
}

# ── meta-tool: list_tools ─────────────────────────────
# This is the ONLY tool sent in deferred mode initially.

_LIST_TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "list_tools",
            "description": (
                "List available tool categories and their tools. "
                "Call this to discover what tools are available before choosing one. "
                "Pass a category name to get the full tool schemas for that category."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": (
                            "Category to load. Available: triage, evidence, remediation, deployment. "
                            "Leave empty to list all categories."
                        ),
                    },
                },
                "required": [],
            },
        },
    }
]


# ── tool implementations ──────────────────────────────

def classify_incident(alert: str) -> dict:
    alert_l = alert.lower()
    if "137" in alert or "oom" in alert_l or "memory" in alert_l:
        return {"classification": "oom", "severity": "P1", "service": "payment-api"}
    if "timeout" in alert_l or "connection" in alert_l:
        return {"classification": "db", "severity": "P2", "service": "db-primary"}
    if "network" in alert_l or "latency" in alert_l:
        return {"classification": "network", "severity": "P2", "service": "api-gateway"}
    return {"classification": "unknown", "severity": "P3", "service": "unknown"}


def gather_evidence(incident_type: str, service: str) -> dict:
    data = {
        "oom": {
            "logs": [
                {"ts": "2026-11-17T10:01:22Z", "sev": "FATAL", "msg": "OOM Kill: payment-api (4821) score 892"},
                {"ts": "2026-11-17T10:01:18Z", "sev": "WARN",  "msg": "Heap usage 98%"},
            ],
            "metrics": {"mem_pct": 96.2, "restarts": 3, "exit_code": 137},
        },
        "db": {
            "logs": [
                {"ts": "2026-11-17T10:01:10Z", "sev": "WARN", "msg": "Connection pool exhausted (498/500)"},
            ],
            "metrics": {"connections_active": 498, "connections_max": 500},
        },
    }
    return data.get(incident_type, {"logs": [], "metrics": {}, "note": f"No evidence for type '{incident_type}'"})


def lookup_runbook(incident_type: str) -> dict:
    runbooks = {
        "oom": {
            "steps": ["1. Increase memory limit", "2. Add -Xmx flags", "3. Check for memory leaks"],
            "escalate_to": "platform-team",
        },
        "db": {
            "steps": ["1. Check active connections", "2. Increase pool limit or add replicas"],
            "escalate_to": "db-team",
        },
    }
    return runbooks.get(incident_type, {"steps": ["Investigate manually"], "escalate_to": "oncall"})


def check_deploy_history(service: str, hours: int = 24) -> list[dict]:
    return [
        {"ts": "2026-11-17T09:50:00Z", "version": "v2.14.1", "author": "ci-bot",    "status": "success"},
        {"ts": "2026-11-17T09:30:00Z", "version": "v2.14.0", "author": "alice@co",  "status": "success"},
    ]


TOOL_DISPATCH = {
    "classify_incident":  lambda a: classify_incident(**a),
    "gather_evidence":    lambda a: gather_evidence(**a),
    "lookup_runbook":     lambda a: lookup_runbook(**a),
    "check_deploy_history": lambda a: check_deploy_history(**a),
}


# ── deferred harness logic ────────────────────────────

def _handle_list_tools(category: str | None) -> tuple[str, list[dict]]:
    """Handle list_tools meta-call.

    Returns:
        (result_json, schemas_to_inject) — harness injects the schemas into
        the next tool array alongside list_tools, so the model can use them.
    """
    if not category:
        summary = {cat: [t["function"]["name"] for t in tools]
                   for cat, tools in _TOOL_REGISTRY.items()}
        return json.dumps({"categories": summary}), []

    schemas = _TOOL_REGISTRY.get(category, [])
    if not schemas:
        return json.dumps({"error": f"Unknown category: '{category}'"}), []

    names = [s["function"]["name"] for s in schemas]
    return json.dumps({"loaded": category, "tools": names}), schemas


# ── agent loop ────────────────────────────────────────

SYSTEM = """\
You are an incident investigator. Investigate the given alert and produce a root-cause analysis.

When you have enough evidence, respond with exactly:

FINAL_ANSWER: <root cause in one sentence>
PROPOSED_FIX: <one-sentence remediation>

Rules:
- Call classify_incident first on any alert.
- Use gather_evidence after classification.
- Use lookup_runbook to find the fix.
- Do not guess before gathering evidence.
"""


def run(alert: str, mode: str = "deferred", max_steps: int = 20) -> dict:
    """Run the incident investigation loop in eager or deferred tool mode.

    Args:
        alert:     Raw alert string.
        mode:      "eager" (all schemas upfront) or "deferred" (discover on-demand).
        max_steps: Loop iteration limit.

    Returns:
        Dict with mode, steps, tools_called, result, initial_schema_tokens (approx).
    """
    # In eager mode, all schemas go into the initial tool list.
    # In deferred mode, only list_tools is exposed initially.
    all_schemas = [s for schemas in _TOOL_REGISTRY.values() for s in schemas]
    initial_tools = all_schemas if mode == "eager" else _LIST_TOOLS_SCHEMA

    # Rough token proxy: character count of the serialized schemas
    initial_schema_chars = len(json.dumps(initial_tools))

    messages: list[dict] = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": f"Investigate this alert: {alert}"},
    ]
    tools_called:    list[str]  = []
    active_tools:    list[dict] = list(initial_tools)
    deferred_loaded: list[str]  = []

    log.info("─── deferred-tools / %s mode ───", mode)
    log.info("initial tool schemas: %d  (~%d chars)", len(initial_tools), initial_schema_chars)

    for step in range(max_steps):
        try:
            resp = client.chat.completions.create(
                model=DEFAULT_MODEL,
                messages=messages,
                tools=active_tools,
                tool_choice="auto",
            )
        except Exception as exc:
            log.error("LLM error at step %d: %s", step, exc)
            return {"mode": mode, "error": str(exc), "steps": step}

        msg = resp.choices[0].message

        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {
                "mode":                  mode,
                "steps":                 step + 1,
                "tools_called":          tools_called,
                "deferred_loaded":       deferred_loaded,
                "result":                msg.content,
                "initial_schema_chars":  initial_schema_chars,
            }

        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                fn   = tc.function.name
                args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                tools_called.append(fn)
                log.info("step %d — %s(%s)", step + 1, fn, json.dumps(args))

                if fn == "list_tools" and mode == "deferred":
                    # Deferred harness intercepts list_tools and injects schemas
                    result_str, new_schemas = _handle_list_tools(args.get("category"))
                    if new_schemas:
                        cat = args.get("category", "")
                        deferred_loaded.append(cat)
                        # Inject the new schemas into active tool list (not duplicates)
                        existing = {t["function"]["name"] for t in active_tools}
                        for s in new_schemas:
                            if s["function"]["name"] not in existing:
                                active_tools.append(s)
                        log.info("  → deferred: injected %d schemas for category '%s'", len(new_schemas), cat)
                else:
                    dispatch = TOOL_DISPATCH.get(fn)
                    result_str = json.dumps(safe_tool_call(fn, args, all_schemas, lambda: dispatch(args))) if dispatch else json.dumps({"error": f"Unknown tool: {fn}"})

                messages.append({
                    "role":         "tool",
                    "tool_call_id": tc.id,
                    "content":      result_str,
                })
        elif msg.content:
            messages.append({"role": "assistant", "content": msg.content})
        else:
            break

    return {"mode": mode, "error": "max steps reached", "steps": max_steps, "tools_called": tools_called}


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode", choices=["eager", "deferred", "both"], default="deferred",
        help="Tool loading mode (default: deferred)",
    )
    args = parser.parse_args()

    alert = (
        "ALERT: payment-api pod restarted 3 times in 10 minutes. "
        "Last exit code 137. Severity: P1."
    )
    print(f"Alert: {alert}\n")

    modes = ["eager", "deferred"] if args.mode == "both" else [args.mode]

    for mode in modes:
        print(f"\n{'─'*60}")
        print(f"  Mode: {mode.upper()}")
        print(f"{'─'*60}")
        out = run(alert, mode=mode)

        if "error" in out:
            print(f"✗ {out['error']}")
        else:
            print(out["result"])
            print(f"\nSteps: {out['steps']}")
            print(f"Initial schema size: {out['initial_schema_chars']} chars")
            if out.get("deferred_loaded"):
                print(f"Categories deferred-loaded: {out['deferred_loaded']}")
