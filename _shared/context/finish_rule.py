"""
finish_rule.py — when a ReAct loop must stop investigating and answer.

Without a rule like this a local model can keep calling the same tools until the
step limit, or reply with nothing after a tool result and be asked the same
thing again and again.

Usage:
    from _shared.context.finish_rule import FINISH_PROMPT, MAX_TOOL_CALLS, parse_field

    finishing = len(tools_called) >= MAX_TOOL_CALLS or only_repeated_calls
    # when finishing: append FINISH_PROMPT and call the model without tools

Call flow:
    (imported by an agent loop)
    └─ parse_field(text, name)   → the value after "FINAL_ANSWER:" or "PROPOSED_FIX:"
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import logging
import re

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.context.finish-rule")

# ── limits ────────────────────────────────────────────
MAX_TOOL_CALLS = 6

FINISH_PROMPT = (
    "Stop investigating. Using only the evidence you already have, reply now with:\n"
    "FINAL_ANSWER: <root cause>\nEVIDENCE: <the log lines and metrics that show it>\n"
    "PROPOSED_FIX: <fix>"
)


# ── parsing ───────────────────────────────────────────

def parse_field(text: str, name: str) -> str:
    """
    Read one field of the answer, allowing Markdown bold and a value on the next line.

    Args:
        text: the model's final reply
        name: field label, e.g. "FINAL_ANSWER"
    Returns:
        str: the first line of the value, or "" if the label is missing
    """
    match = re.search(rf"{name}\**\s*:\**\s*([^\n]+)", text)
    return match.group(1).strip() if match else ""


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())
