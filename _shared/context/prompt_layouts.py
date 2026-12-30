"""
prompt_layouts.py — one investigator prompt, written in three layouts.

The sentences are identical in every layout. Only the formatting differs, so a
difference in score between layouts comes from the format and nothing else.

    plain     paragraphs
    markdown  headings and bullets
    xml       tagged sections

Usage:
    from _shared.context.prompt_layouts import LAYOUTS, render
    system = render("markdown")

Call flow:
    render(layout)   → the system prompt string
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import logging

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.context.prompt-layouts")

LAYOUTS = ("plain", "markdown", "xml")

ROLE = "You are an incident investigator."
STEPS = (
    "Search the logs for the affected service.",
    "Check the metrics of the affected service.",
    "Answer only from what the tools returned.",
)
REPLY = (
    "FINAL_ANSWER: <root cause>",
    "EVIDENCE: <the log lines and metrics that show it>",
    "PROPOSED_FIX: <fix>",
)
REPLY_LEAD = "When you have enough evidence, reply in exactly this form:"


# ── layouts ───────────────────────────────────────────

def render(layout: str = "plain") -> str:
    """Return the system prompt in the given layout."""
    reply = "\n".join(REPLY)
    if layout == "plain":
        return f"{ROLE} {' '.join(STEPS)}\n\n{REPLY_LEAD}\n{reply}"
    if layout == "markdown":
        steps = "\n".join(f"- {s}" for s in STEPS)
        return f"# Role\n{ROLE}\n\n# Steps\n{steps}\n\n# Reply format\n{REPLY_LEAD}\n{reply}"
    if layout == "xml":
        steps = "\n".join(STEPS)
        return f"<role>\n{ROLE}\n</role>\n<steps>\n{steps}\n</steps>\n<reply_format>\n{REPLY_LEAD}\n{reply}\n</reply_format>"
    raise ValueError(f"unknown layout '{layout}'")


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module  # noqa: E402
trace_module(globals())
