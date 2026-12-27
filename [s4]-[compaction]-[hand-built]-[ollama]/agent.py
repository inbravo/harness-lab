"""
agent.py — S4: Context Compaction with LLM Summarisation (hand-built, Ollama)

Production harnesses (7 of 11, Barbaste et al. 2026) use threshold-triggered LLM
summarisation to manage long conversations — not truncation, not vector retrieval.

When the history passes the threshold (70% of MAX_TOKENS, checked at the start of
each turn), the harness does one of two things:
  summarise : production pattern. The LLM summarises the older messages; the
              summary and the last KEEP_RECENT messages replace the history.
  truncate  : naive. The oldest messages are dropped until under the threshold,
              so information is lost silently.

--mode takes summarise, truncate or both. run_session() also accepts "none",
which never compacts.

At the default MAX_TOKENS = 4096 (threshold 2,867) the 8-turn session ends near
1,550 estimated tokens, so nothing compacts. Set MAX_TOKENS = 1500 to see it.

Pattern  : LLM Summarisation / Lineage Compaction (Barbaste et al. 2026, arXiv 2609.00006, §4)
Step     : S4
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ run_session(mode)
          └─ for each user turn:
                └─ if tokens > threshold → _compact_summarise() or _compact_truncate()
                └─ ReAct loop: LLM call → tool calls → append results
          (returns turn, compaction, message and token counts)

Usage:
    python agent.py                       # summarise mode (default)
    python agent.py --mode truncate       # naive truncation
    python agent.py --mode both           # compare strategies
    python agent.py --show-compaction     # print each compaction event
    TRACE=1 python agent.py --mode both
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
log = logging.getLogger("harness.s4.compaction")

client = get_llm()

# ── context budget ────────────────────────────────────
MAX_TOKENS    = 4096   # simulated context limit (small to trigger compaction)
COMPACT_AT    = 0.70   # compact when history fills this fraction of MAX_TOKENS
COMPACT_THRESHOLD = int(MAX_TOKENS * COMPACT_AT)
# After compaction, keep last N recent messages as "working context"
KEEP_RECENT   = 2


def _estimate_tokens(messages: list[dict]) -> int:
    """Rough token estimate: 1 token ≈ 4 chars."""
    return sum(len(json.dumps(m)) // 4 for m in messages)


# ── tool schemas ──────────────────────────────────────
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_incident_status",
            "description": (
                "Return the current status of an incident by ID. "
                "Returns: status, assigned_team, last_updated, open_actions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "incident_id": {"type": "string", "description": "Incident ID, e.g. INC-1234"},
                },
                "required": ["incident_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_service_health",
            "description": "Return the current health metrics for a service.",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                },
                "required": ["service"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "post_incident_update",
            "description": "Post a status update to an incident. Returns: update_id, timestamp.",
            "parameters": {
                "type": "object",
                "properties": {
                    "incident_id": {"type": "string"},
                    "message":     {"type": "string", "description": "Update message"},
                    "status":      {"type": "string", "enum": ["investigating", "mitigated", "resolved"]},
                },
                "required": ["incident_id", "message", "status"],
            },
        },
    },
]

SYSTEM = """\
You are a senior incident commander running a multi-turn incident response.
Answer each user question using the available tools.
When you have resolved the user's question, give a concise answer.
"""

# ── tool implementations ──────────────────────────────

_incident_state = {
    "INC-1234": {
        "status": "investigating",
        "assigned_team": "platform",
        "last_updated": "2026-11-17T10:05:00Z",
        "open_actions": ["root-cause analysis in progress", "memory limit PR open"],
    },
    "INC-1235": {
        "status": "mitigated",
        "assigned_team": "db-team",
        "last_updated": "2026-11-17T09:30:00Z",
        "open_actions": ["connection pool limit increased", "monitoring alert added"],
    },
}


def get_incident_status(incident_id: str) -> dict:
    return _incident_state.get(incident_id, {"error": f"Incident '{incident_id}' not found"})


def get_service_health(service: str) -> dict:
    health = {
        "payment-api": {"status": "degraded",   "mem_pct": 92, "error_rate": 0.08, "latency_p99_ms": 450},
        "db-primary":  {"status": "recovering", "connections": 420, "connections_max": 500},
        "api-gateway": {"status": "healthy",    "latency_p99_ms": 85, "error_rate": 0.001},
    }
    return health.get(service, {"error": f"No health data for '{service}'"})


def post_incident_update(incident_id: str, message: str, status: str) -> dict:
    if incident_id in _incident_state:
        _incident_state[incident_id]["status"] = status
    return {"update_id": "UPD-9981", "incident_id": incident_id, "status": status, "posted": True}


TOOL_DISPATCH = {
    "get_incident_status":  lambda a: get_incident_status(**a),
    "get_service_health":   lambda a: get_service_health(**a),
    "post_incident_update": lambda a: post_incident_update(**a),
}


# ── compaction strategies ─────────────────────────────

def _compact_truncate(messages: list[dict], system: dict) -> list[dict]:
    """Naive: drop oldest non-system messages until under threshold."""
    non_system = [m for m in messages if m.get("role") != "system"]
    while _estimate_tokens([system] + non_system) > COMPACT_THRESHOLD and len(non_system) > KEEP_RECENT:
        non_system.pop(0)
    log.info("  truncate: kept %d messages", len(non_system))
    return [system] + non_system


def _compact_summarise(messages: list[dict], system: dict, show: bool = False) -> list[dict]:
    """Production: call LLM to summarise history, then compact."""
    non_system = [m for m in messages if m.get("role") != "system"]
    if not non_system:
        return messages

    # Keep the most recent turns as working context, summarise the rest
    to_summarise = non_system[:-KEEP_RECENT] if len(non_system) > KEEP_RECENT else non_system
    recent       = non_system[-KEEP_RECENT:] if len(non_system) > KEEP_RECENT else []

    summarise_prompt = (
        "Summarise the following incident response conversation compactly. "
        "Preserve: incident IDs mentioned, root causes found, actions taken, current status. "
        "Be concise — 3–5 bullet points maximum.\n\n"
        + "\n".join(
            f"{m['role'].upper()}: {m.get('content', '') or json.dumps(m)}"
            for m in to_summarise
        )
    )

    try:
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL,
            messages=[{"role": "user", "content": summarise_prompt}],
        )
        summary_text = resp.choices[0].message.content
    except Exception as exc:
        log.warning("compaction LLM call failed: %s — falling back to truncate", exc)
        return _compact_truncate(messages, system)

    summary_message = {
        "role":    "system",
        "content": f"[COMPACTED HISTORY — previous context summarised]\n{summary_text}",
    }

    if show:
        print(f"\n── compaction event ──────────────────────────────")
        print(f"Summarised {len(to_summarise)} messages → compact summary")
        print(f"Summary:\n{summary_text}")
        print(f"─────────────────────────────────────────────────\n")

    log.info("  summarise: compacted %d messages → 1 summary + %d recent", len(to_summarise), len(recent))
    return [system, summary_message] + recent


# ── multi-turn session ────────────────────────────────

# Synthetic multi-turn session that will grow the context over multiple exchanges
SESSION_TURNS = [
    "What is the current status of incident INC-1234?",
    "How is the payment-api service doing right now?",
    "What about db-primary — is it healthy?",
    "Post an update to INC-1234: memory limit has been increased, monitoring for improvement. Status: mitigated.",
    "Check the status of INC-1235 as well.",
    "What is the api-gateway latency?",
    "Post a summary update to INC-1234: both memory and connection pool issues addressed, services recovering.",
    "Give me a brief incident summary for the post-mortem.",
]


def run_session(mode: str = "summarise", show_compaction: bool = False, max_steps_per_turn: int = 8) -> dict:
    """Run a multi-turn incident command session with the given compaction strategy.

    Args:
        mode:              "summarise", "truncate", or "none".
        show_compaction:   Print a summary of each compaction event.
        max_steps_per_turn: Max ReAct steps per user turn.

    Returns:
        Dict with mode, turns_completed, compaction_count, final_message_count,
        final_token_estimate.
    """
    system_msg   = {"role": "system", "content": SYSTEM}
    messages     = [system_msg]
    compactions  = 0
    turns_done   = 0

    log.info("─── compaction / %s mode ───", mode)

    for turn_idx, user_input in enumerate(SESSION_TURNS):
        messages.append({"role": "user", "content": user_input})
        log.info("turn %d — user: %s", turn_idx + 1, user_input[:60])

        # Check if compaction is needed before this turn's LLM call
        token_est = _estimate_tokens(messages)
        if mode != "none" and token_est > COMPACT_THRESHOLD:
            log.info("  token estimate %d > threshold %d — compacting (%s)", token_est, COMPACT_THRESHOLD, mode)
            if mode == "summarise":
                messages = _compact_summarise(messages, system_msg, show=show_compaction)
            else:
                messages = _compact_truncate(messages, system_msg)
            compactions += 1

        # ReAct loop for this turn
        for step in range(max_steps_per_turn):
            try:
                resp = client.chat.completions.create(
                    model=DEFAULT_MODEL,
                    messages=messages,
                    tools=TOOLS,
                    tool_choice="auto",
                )
            except Exception as exc:
                log.error("LLM error turn %d step %d: %s", turn_idx + 1, step, exc)
                break

            msg = resp.choices[0].message

            if msg.content and not msg.tool_calls:
                messages.append({"role": "assistant", "content": msg.content})
                log.info("  turn %d answer: %s", turn_idx + 1, (msg.content or "")[:80])
                break

            if msg.tool_calls:
                messages.append(msg.model_dump(exclude_none=True))
                for tc in msg.tool_calls:
                    fn   = tc.function.name
                    args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                    log.info("  step %d — %s(%s)", step + 1, fn, json.dumps(args))
                    dispatch = TOOL_DISPATCH.get(fn)
                    result   = safe_tool_call(fn, args, TOOLS, lambda: dispatch(args)) if dispatch else {"error": f"Unknown tool: {fn}"}
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})
            else:
                break

        turns_done += 1

    return {
        "mode":                mode,
        "turns_completed":     turns_done,
        "compaction_count":    compactions,
        "final_message_count": len(messages),
        "final_token_estimate": _estimate_tokens(messages),
    }


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode", choices=["summarise", "truncate", "both"], default="summarise",
        help="Compaction strategy (default: summarise)",
    )
    parser.add_argument("--show-compaction", action="store_true",
                        help="Print compaction summaries as they happen")
    args = parser.parse_args()

    modes = ["summarise", "truncate"] if args.mode == "both" else [args.mode]

    for mode in modes:
        print(f"\n{'─'*60}")
        print(f"  Compaction mode: {mode.upper()}")
        print(f"  Max tokens: {MAX_TOKENS}  |  Compact at: {int(COMPACT_AT*100)}%  ({COMPACT_THRESHOLD} tok)")
        print(f"{'─'*60}")
        out = run_session(mode=mode, show_compaction=args.show_compaction)
        print(f"Turns completed   : {out['turns_completed']}")
        print(f"Compaction events : {out['compaction_count']}")
        print(f"Final messages    : {out['final_message_count']}")
        print(f"Final token est.  : {out['final_token_estimate']}")
