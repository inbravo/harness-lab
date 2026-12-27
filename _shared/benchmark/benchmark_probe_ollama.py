"""
benchmark_probe_ollama.py — Ollama-backed trace-emitting agent for benchmark runs.

Same JSONL output format as benchmark_probe.py — the benchmark runner (benchmark.py)
calls this via --probe and parses the same events. Only the LLM client changes:
Anthropic API → Ollama OpenAI-compatible endpoint.

JSONL event types emitted to stdout:
    {"event": "tool_call", "tool": "...", "args": {...}, "output": {...},
     "tokens_in": N, "tokens_out": N}
    {"event": "final_answer", "text": "..."}
    {"event": "run_complete", "fixture_id": "...",
     "total_tokens_in": N, "total_tokens_out": N, "steps": N}
    {"event": "error", "message": "..."}

Logging goes to stderr so stdout stays clean JSONL.

Usage:
    BENCHMARK_ALERT="ALERT: ..." BENCHMARK_FIXTURE="FIX-001" python benchmark_probe_ollama.py
    OLLAMA_MODEL=qwen2.5:latest python benchmark_probe_ollama.py "ALERT: ..." FIX-001

Run via benchmark.py:
    python3 _shared/benchmark/benchmark.py --probe _shared/benchmark/benchmark_probe_ollama.py
    python3 _shared/benchmark/benchmark.py --probe _shared/benchmark/benchmark_probe_ollama.py --layer canonical

Call flow:
    __main__
    └─ asyncio.run(main())
          └─ stdio_client(SERVER_SCRIPT)                      → (read, write) streams
          └─ ClientSession(read, write).initialize()
          └─ session.list_tools()                             → MCP tool descriptors
          └─ [_mcp_tool_to_openai(t) for t in tools]
          └─ investigate(session, alert, tools, fixture_id)
                └─ OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")
                └─ for turn in range(MAX_TURNS):
                      └─ client.chat.completions.create(...)  → Ollama response
                      └─ for each tool_call in msg.tool_calls:
                            └─ session.call_tool(name, args)  → MCP result
                            └─ _parse_mcp_output(result)      → dict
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

from openai import OpenAI
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

# ── logging → stderr only ─────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(name)s — %(message)s",
    stream=sys.stderr,
)
log = logging.getLogger("harness.benchmark.probe.ollama")

# ── constants ─────────────────────────────────────────
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
MODEL           = os.getenv("OLLAMA_MODEL", "qwen2.5:latest")
MAX_TOKENS      = 4096
MAX_TURNS       = 12          # hard safety cap; prevents runaway loops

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

def _mcp_tool_to_openai(tool) -> dict:
    """Convert MCP tool descriptor to OpenAI function-call format.

    Args:
        tool: MCP Tool object returned by session.list_tools().

    Returns:
        Dict in OpenAI tools-array format: {"type": "function", "function": {...}}.
    """
    schema = tool.inputSchema or {"type": "object", "properties": {}}
    return {
        "type": "function",
        "function": {
            "name":        tool.name,
            "description": tool.description or "",
            "parameters":  schema,
        },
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
    raw  = result.content[0]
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

    Drives a ReAct loop via the Ollama OpenAI-compatible endpoint until the
    model produces a FINAL_ANSWER or MAX_TURNS is exhausted.  Every tool call
    and the final answer are emitted as JSONL lines; a run_complete summary is
    emitted last.

    Args:
        session:    Active MCP ClientSession connected to the incident server.
        alert:      Raw alert string for the fixture under test.
        tools:      OpenAI-format tool descriptors from _mcp_tool_to_openai().
        fixture_id: Fixture ID string (e.g. "FIX-001") included in run_complete.
    """
    client = OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")

    # OpenAI format: system prompt inside messages, not a separate parameter
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": alert},
    ]

    total_tokens_in  = 0
    total_tokens_out = 0
    steps            = 0
    final_text       = ""

    for turn in range(1, MAX_TURNS + 1):
        log.info("Ollama turn %d", turn)

        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )

        msg           = response.choices[0].message
        finish_reason = response.choices[0].finish_reason

        # Ollama may return None usage; guard before accumulating
        if response.usage:
            total_tokens_in  += response.usage.prompt_tokens     or 0
            total_tokens_out += response.usage.completion_tokens or 0

        tokens_in_this_turn  = (response.usage.prompt_tokens     or 0) if response.usage else 0
        tokens_out_this_turn = (response.usage.completion_tokens or 0) if response.usage else 0

        # capture any text content the model produced this turn
        if msg.content and msg.content.strip():
            final_text = msg.content.strip()

        # done: model wrote FINAL_ANSWER with no pending tool calls
        if msg.content and "FINAL_ANSWER:" in msg.content and not msg.tool_calls:
            break

        if finish_reason == "stop" and not msg.tool_calls:
            break

        if not msg.tool_calls:
            log.warning("finish_reason=%s, no tool_calls — stopping", finish_reason)
            break

        # append assistant turn including tool_calls for proper history
        messages.append({
            "role":       "assistant",
            "content":    msg.content or "",
            "tool_calls": [
                {
                    "id":   tc.id,
                    "type": "function",
                    "function": {
                        "name":      tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in msg.tool_calls
            ],
        })

        for tc in msg.tool_calls:
            steps += 1
            try:
                args = json.loads(tc.function.arguments)
            except json.JSONDecodeError:
                args = {}
                log.warning("  could not parse arguments for %s: %s", tc.function.name, tc.function.arguments)

            log.info("  tool: %s(%s)", tc.function.name, json.dumps(args)[:100])

            result = await session.call_tool(tc.function.name, args)
            output = _parse_mcp_output(result)

            _emit({
                "event":      "tool_call",
                "tool":       tc.function.name,
                "args":       args,
                "output":     output,
                "tokens_in":  tokens_in_this_turn,
                "tokens_out": tokens_out_this_turn,
            })

            # OpenAI tool result format: role=tool, keyed by tool_call_id
            messages.append({
                "role":         "tool",
                "tool_call_id": tc.id,
                "content":      json.dumps(output),
            })

    # ── final answer ──────────────────────────────────
    _emit({"event": "final_answer", "text": final_text})

    # ── run summary ───────────────────────────────────
    _emit({
        "event":             "run_complete",
        "fixture_id":        fixture_id,
        "total_tokens_in":   total_tokens_in,
        "total_tokens_out":  total_tokens_out,
        "steps":             steps,
    })


# ── main ──────────────────────────────────────────────

async def main() -> None:
    alert = os.getenv("BENCHMARK_ALERT", "")
    if not alert and len(sys.argv) > 1:
        alert = " ".join(sys.argv[1:2])
    if not alert:
        _emit({"event": "error", "message": "No alert provided. Set BENCHMARK_ALERT or pass as first argument."})
        sys.exit(1)

    fixture_id = os.getenv("BENCHMARK_FIXTURE", sys.argv[2] if len(sys.argv) > 2 else "unknown")

    if not SERVER_SCRIPT.exists():
        _emit({"event": "error", "message": f"Server script not found: {SERVER_SCRIPT}"})
        sys.exit(1)

    log.info("probe start | fixture=%s | model=%s | server=%s", fixture_id, MODEL, SERVER_SCRIPT)
    log.info("alert: %s", alert[:120])

    server_params = StdioServerParameters(
        command=PYTHON,
        args=[str(SERVER_SCRIPT)],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_resp = await session.list_tools()
            tools      = [_mcp_tool_to_openai(t) for t in tools_resp.tools]
            log.info(
                "loaded %d MCP tools: %s",
                len(tools),
                [t["function"]["name"] for t in tools],
            )

            await investigate(session, alert, tools, fixture_id)



# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    asyncio.run(main())
