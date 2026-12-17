"""
context_pruner.py — Prune oversized tool outputs from an OpenAI-style message list.

Prevents loop bloat when tool results grow large (long log dumps, full metric
histories) and would push the conversation toward the model's context limit.
Implements the Gemini 4 Hydrogen Rule 03 pattern for custom open-framework
loops: truncate stale large outputs so the agent retains useful signal without
inflating the prompt on every subsequent turn.

Call flow:
    caller
    └─ prune_tool_outputs(messages, max_chars)
          └─ iterates messages in-place
          └─ for each role=="tool" message: truncates content if len > max_chars
          └─ returns the pruned list (same list, mutated)

Usage:
    from _shared.context_pruner import prune_tool_outputs

    messages = prune_tool_outputs(messages, max_chars=4000)
    response = client.chat.completions.create(model=model, messages=messages)
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import logging

logger = logging.getLogger("harness.context_pruner")

# ── defaults ─────────────────────────────────────────
DEFAULT_MAX_CHARS = 4_000   # keep up to 4 k chars per tool output
_TRUNCATION_NOTICE = "\n… [truncated by context_pruner — tail shown above]"


# ── public API ────────────────────────────────────────

def prune_tool_outputs(
    messages: list[dict],
    max_chars: int = DEFAULT_MAX_CHARS,
) -> list[dict]:
    """Truncate tool-result content that exceeds max_chars.

    Keeps the most-recent characters of each tool output (the tail) so the
    agent retains the useful end of a log dump — stack traces, final metrics,
    last status lines — without inflating the context window on every step.

    Only messages with role "tool" are touched; all other roles pass through
    unchanged.  Mutation is in-place and the same list is returned.

    Args:
        messages:  OpenAI-style message list (list of dicts with "role" / "content").
        max_chars: Maximum characters to keep per tool-result message.
                   Content longer than this is truncated to its last max_chars
                   characters with a truncation notice appended.

    Returns:
        The same list, with oversized tool outputs truncated.
    """
    pruned = 0
    for msg in messages:
        if msg.get("role") != "tool":
            continue
        content = msg.get("content") or ""
        if len(content) > max_chars:
            tail = content[-max_chars:]
            msg["content"] = tail + _TRUNCATION_NOTICE
            pruned += 1

    if pruned:
        logger.debug("pruned %d tool output(s) to %d chars each", pruned, max_chars)

    return messages


def estimate_message_chars(messages: list[dict]) -> int:
    """Return the total character count across all message content fields.

    Useful as a lightweight proxy for token count before deciding whether
    to prune.  Multiply by ~0.25 for a rough token estimate.

    Args:
        messages: OpenAI-style message list.

    Returns:
        Total characters across all content fields.
    """
    return sum(len(msg.get("content") or "") for msg in messages)


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())
