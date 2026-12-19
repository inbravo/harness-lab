"""
benchmark_probe.py — trace-emitting agent for benchmark runs.

Runs one incident investigation and writes JSONL events to stdout —
one line per event so the benchmark runner can parse a clean trace
without touching any pedagogical example script.

JSONL event types emitted to stdout:
    {"event": "tool_call", "tool": "...", "args": {...}, "output": {...},
     "tokens_in": N, "tokens_out": N}
    {"event": "final_answer", "text": "..."}
    {"event": "run_complete", "fixture_id": "...",
     "total_tokens_in": N, "total_tokens_out": N, "steps": N}
    {"event": "error", "message": "..."}

Logging goes to stderr so stdout stays clean JSONL.

Usage:
    BENCHMARK_ALERT="ALERT: ..." BENCHMARK_FIXTURE="FIX-001" python benchmark_probe.py
    python benchmark_probe.py "ALERT: ..." FIX-001

Call flow:
    __main__
    └─ asyncio.run(main())
          └─ stdio_client(SERVER_SCRIPT)              → (read, write) streams
          └─ ClientSession(read, write).initialize()
          └─ session.list_tools()                     → MCP tool descriptors
          └─ [_mcp_tool_to_anthropic(t) for t in tools]
          └─ investigate(session, alert, tools, fixture_id)
                └─ for turn in range(MAX_TURNS):
                      └─ client.messages.create(...)  → Claude response
                      └─ for each tool_use block:
                            └─ session.call_tool(name, input)   → MCP result
                            └─ _parse_mcp_output(result)        → dict
                            └─ _emit({"event": "tool_call", ...})
                └─ _emit({"event": "final_answer", ...})
                └─ _emit({"event": "run_complete", ...})
"""

# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from pathlib import Path

import anthropic
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

# ── logging → stderr only ─────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(name)s — %(message)s",
    stream=sys.stderr,
)
log = logging.getLogger("harness.benchmark.probe")

# ── constants ─────────────────────────────────────────
MODEL         = "claude-sonnet-4-5"
MAX_TOKENS    = 4096
MAX_TURNS     = 12          # hard safety cap; prevents runaway loops

# Server script: same directory as this file, then one level up into the fastmcp example.
# Override with BENCHMARK_SERVER env var.
_ROOT = Path(__file__).resolve().parent.parent.parent   # repo root (this file is in _shared/benchmark/)
sys.path.insert(0, str(_ROOT))                          # so `_shared` resolves when run as a script
_DEFAULT_SERVER = (
    _ROOT
    / "[s3]-[mcp-server]-[fastmcp]-[ollama]"
    / "server.py"
)
SERVER_SCRIPT = Path(os.getenv("BENCHMARK_SERVER", str(_DEFAULT_SERVER)))
PYTHON        = sys.executable

SYSTEM = (
    "You are an on-call SRE assistant. "
    "Investigate the incident alert step by step using the available tools. "
    "Always start with classify_incident, then gather_evidence and lookup_runbook. "
    "Call check_deploy_history only when evidence suggests a recent deploy caused the issue. "
    "Finish with a concise incident summary starting with the words FINAL_ANSWER: "
    "followed by root cause and recommended fix."
)


# ── emit ──────────────────────────────────────────────

def _emit(record: dict) -> None:
    """Write one JSONL line to stdout and flush immediately."""
    print(json.dumps(record), flush=True)


# ── MCP helpers ───────────────────────────────────────

def _mcp_tool_to_anthropic(tool) -> dict:
    """Convert MCP tool descriptor to Anthropic tools-array format.

    Args:
        tool: MCP Tool object returned by session.list_tools().

    Returns:
        Dict in Anthropic format: {"name": ..., "description": ..., "input_schema": ...}.
    """
    schema = tool.inputSchema or {"type": "object", "properties": {}}
    return {
        "name":         tool.name,
        "description":  tool.description or "",
        "input_schema": schema,
    }


def _parse_mcp_output(result) -> dict:
    """Extract the JSON dict from an MCP tool result.

    Args:
        result: CallToolResult returned by session.call_tool().

    Returns:
        Parsed dict from the first content block, or {"raw": text} on
        JSON decode failure, or {} if the result carries no content.
    """
    if not result.content:
        return {}
    raw = result.content[0]
    text = raw.text if hasattr(raw, "text") else str(raw)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw": text}


# ── investigation loop ────────────────────────────────

async def investigate(
    session:    ClientSession,
    alert:      str,
    tools:      list[dict],
    fixture_id: str,
) -> None:
    """Run one incident investigation and emit JSONL events to stdout.

    Drives a ReAct loop via the Anthropic Messages API until the model
    produces a FINAL_ANSWER or MAX_TURNS is exhausted.  Every tool call
    and the final answer are emitted as JSONL lines; a run_complete summary
    is emitted last.

    Args:
        session:    Active MCP ClientSession connected to the incident server.
        alert:      Raw alert string for the fixture under test.
        tools:      Anthropic-format tool descriptors from _mcp_tool_to_anthropic().
        fixture_id: Fixture ID string (e.g. "FIX-001") included in run_complete.
    """
    client = anthropic.Anthropic()
    messages: list[dict] = [{"role": "user", "content": alert}]

    total_tokens_in  = 0
    total_tokens_out = 0
    steps            = 0
    final_text       = ""

    for turn in range(1, MAX_TURNS + 1):
        log.info("Claude turn %d", turn)

        response = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM,
            tools=tools,
            messages=messages,
        )

        # accumulate token usage
        total_tokens_in  += response.usage.input_tokens
        total_tokens_out += response.usage.output_tokens

        tool_uses   = [b for b in response.content if b.type == "tool_use"]
        text_blocks = [b for b in response.content if b.type == "text"]

        # capture final text
        for b in text_blocks:
            if b.text.strip():
                final_text = b.text.strip()

        if response.stop_reason == "end_turn":
            break

        if not tool_uses:
            log.warning("stop_reason=%s, no tool_use — stopping", response.stop_reason)
            break

        tool_results: list[dict] = []
        for block in tool_uses:
            steps += 1
            log.info("  tool: %s(%s)", block.name, json.dumps(block.input)[:100])

            result = await session.call_tool(block.name, block.input)
            output = _parse_mcp_output(result)

            # emit one JSONL line per tool call
            _emit({
                "event":      "tool_call",
                "tool":       block.name,
                "args":       block.input,
                "output":     output,
                "tokens_in":  response.usage.input_tokens,
                "tokens_out": response.usage.output_tokens,
            })

            # MCP expects the raw string back as the tool_result content
            content_str = json.dumps(output)
            tool_results.append({
                "type":        "tool_result",
                "tool_use_id": block.id,
                "content":     content_str,
            })

        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user",      "content": tool_results})

    # ── final answer ──────────────────────────────────
    if final_text:
        _emit({"event": "final_answer", "text": final_text})
    else:
        _emit({"event": "final_answer", "text": ""})

    # ── run summary ───────────────────────────────────
    _emit({
        "event":           "run_complete",
        "fixture_id":      fixture_id,
        "total_tokens_in": total_tokens_in,
        "total_tokens_out": total_tokens_out,
        "steps":           steps,
    })


# ── main ──────────────────────────────────────────────

async def main() -> None:
    # alert: env var > CLI args > error
    alert = os.getenv("BENCHMARK_ALERT", "")
    if not alert and len(sys.argv) > 1:
        alert = " ".join(sys.argv[1:2])         # first positional arg only
    if not alert:
        _emit({"event": "error", "message": "No alert provided. Set BENCHMARK_ALERT or pass as first argument."})
        sys.exit(1)

    fixture_id = os.getenv("BENCHMARK_FIXTURE", sys.argv[2] if len(sys.argv) > 2 else "unknown")

    if not SERVER_SCRIPT.exists():
        _emit({"event": "error", "message": f"Server script not found: {SERVER_SCRIPT}"})
        sys.exit(1)

    log.info("probe start | fixture=%s | server=%s", fixture_id, SERVER_SCRIPT)
    log.info("alert: %s", alert[:120])

    server_params = StdioServerParameters(
        command=PYTHON,
        args=[str(SERVER_SCRIPT)],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_resp = await session.list_tools()
            tools = [_mcp_tool_to_anthropic(t) for t in tools_resp.tools]
            log.info("loaded %d MCP tools: %s", len(tools), [t["name"] for t in tools])

            await investigate(session, alert, tools, fixture_id)



# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    asyncio.run(main())
