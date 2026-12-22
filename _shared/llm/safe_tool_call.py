"""
safe_tool_call.py — Run a model's tool call without letting a wrong one crash the agent.

Description:
    The model writes the tool name and arguments as text, so either can be wrong.
    This checks the call against the tool schemas first. A wrong call is returned
    to the model as an error result, so it can correct itself on the next step.

Usage:
    from _shared.llm.safe_tool_call import safe_tool_call

    result = safe_tool_call(fn, args, TOOLS, lambda: TOOL_DISPATCH[fn](args))

Call flow:
    safe_tool_call(name, args, schemas, call)
    └─ name not in schemas            → error result (lists the valid tools)
    └─ wrong or missing argument      → error result (lists the expected arguments)
    └─ call()                         → the tool's own result
          └─ TypeError / ValueError   → error result (bad argument value)
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.tool_call")


# ── internals ─────────────────────────────────────────
def _error(name: str, reason: str, **hints: Any) -> dict:
    """Log a bad tool call and build the result sent back to the model."""
    log.warning("bad tool call %s: %s", name, reason)
    return {"error": f"Bad tool call: {reason}", **hints}


# ── public API ────────────────────────────────────────
def is_bad_call(result: Any) -> bool:
    """Return True if result is the error safe_tool_call() builds for a wrong call."""
    return isinstance(result, dict) and str(result.get("error", "")).startswith("Bad tool call")


def safe_tool_call(name: str, args: dict, schemas: list[dict], call: Callable[[], Any]) -> Any:
    """Check a tool call against its schema, then run it.

    Args:
        name:    Tool name the model asked for.
        args:    Arguments the model wrote.
        schemas: Tool schemas in OpenAI function-calling format.
        call:    Runs the tool. Only invoked if the call passes the check.

    Returns:
        The tool's result, or a dict with an "error" key if the call is wrong.
    """
    specs = {s["function"]["name"]: s["function"].get("parameters", {}) for s in schemas}
    if name not in specs:
        return _error(name, f"unknown tool '{name}'", valid_tools=sorted(specs))

    expected = list(specs[name].get("properties", {}))
    if not isinstance(args, dict):
        return _error(name, "arguments must be a JSON object", expected_arguments=expected)

    wrong   = sorted(set(args) - set(expected))
    missing = sorted(set(specs[name].get("required", [])) - set(args))
    if wrong or missing:
        return _error(name, f"wrong arguments {wrong}, missing arguments {missing}",
                      expected_arguments=expected)

    try:
        return call()
    except (TypeError, ValueError) as e:
        return _error(name, str(e), expected_arguments=expected)


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())
