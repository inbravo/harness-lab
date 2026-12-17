"""
client_claude.py — Drive the FastMCP incident-investigator server with Claude.

Connects to server.py over stdio, pulls the tool list via MCP, converts them
to Anthropic tool format, then runs a standard agentic loop:
  Claude → tool_use → MCP server → tool_result → Claude → … → text reply.

Usage:
    python client_claude.py
    python client_claude.py "payment-api redis replication lag p1"

Requires ANTHROPIC_API_KEY in the environment.

Call flow:
    __main__
    └─ asyncio.run(main())
          └─ connect to server.py via stdio (mcp.client.stdio)
                └─ list_tools() → build Anthropic tools[]
                └─ investigate(alert)
                      └─ Claude (claude-sonnet-4-5) with tools
                            └─ tool_use block → call_mcp_tool()
                            └─ tool_result → next Claude turn
                            └─ stop_reason == "end_turn" → print reply
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import json
import logging
import sys
from pathlib import Path

import anthropic
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

# ── logging ───────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(name)s — %(message)s",
    stream=sys.stderr,
)
log = logging.getLogger("harness.s3.client-claude")

# ── constants ─────────────────────────────────────────
MODEL        = "claude-sonnet-4-5"
SERVER_SCRIPT = Path(__file__).parent / "server.py"
PYTHON        = sys.executable            # same venv as this script

DEFAULT_ALERT = (
    "ALERT severity: P1 — payment-api redis replication lag 45 s, "
    "connection pool exhausted, 503 errors spiking"
)

SYSTEM = (
    "You are an on-call SRE assistant. "
    "Investigate the incident alert step by step using the available tools. "
    "Always start with classify_incident, then gather_evidence and lookup_runbook. "
    "Call check_deploy_history only when evidence suggests a recent deploy caused the issue. "
    "Finish with a concise incident summary and recommended next action."
)


# ── helpers ───────────────────────────────────────────

def _mcp_tool_to_anthropic(tool) -> dict:
    """Convert an MCP ToolInfo object to Anthropic tool format."""
    schema = tool.inputSchema or {"type": "object", "properties": {}}
    return {
        "name":        tool.name,
        "description": tool.description or "",
        "input_schema": schema,
    }


# ── core logic ────────────────────────────────────────

async def investigate(session: ClientSession, alert: str, tools: list[dict]) -> None:
    """Run the agentic loop: Claude drives tool calls against the MCP server."""
    client = anthropic.Anthropic()

    messages: list[dict] = [{"role": "user", "content": alert}]
    log.info("starting investigation | model=%s | alert=%r", MODEL, alert[:80])

    turn = 0
    while True:
        turn += 1
        log.info("→ Claude turn %d", turn)

        response = client.messages.create(
            model=MODEL,
            max_tokens=4096,
            system=SYSTEM,
            tools=tools,
            messages=messages,
        )

        log.info("← stop_reason=%s  content_blocks=%d", response.stop_reason, len(response.content))

        # ── collect tool calls ────────────────────────
        tool_uses   = [b for b in response.content if b.type == "tool_use"]
        text_blocks = [b for b in response.content if b.type == "text"]

        # print any text streamed before tool calls
        for b in text_blocks:
            if b.text.strip():
                print(f"\n[Claude]\n{b.text}\n")

        # ── done? ─────────────────────────────────────
        if response.stop_reason == "end_turn":
            break

        if not tool_uses:
            log.warning("stop_reason=%s but no tool_use blocks — stopping", response.stop_reason)
            break

        # ── execute tool calls via MCP server ─────────
        tool_results: list[dict] = []
        for block in tool_uses:
            log.info("  tool_use: %s(%s)", block.name, json.dumps(block.input)[:120])
            result = await session.call_tool(block.name, block.input)

            # MCP result.content is a list of content objects; flatten to str
            if result.content:
                raw = result.content[0]
                content_str = raw.text if hasattr(raw, "text") else str(raw)
            else:
                content_str = "{}"

            log.info("  tool_result: %s…", content_str[:160])
            tool_results.append({
                "type":        "tool_result",
                "tool_use_id": block.id,
                "content":     content_str,
            })

        # ── append assistant turn + tool results ──────
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user",      "content": tool_results})

    log.info("investigation complete after %d Claude turn(s)", turn)


async def main() -> None:
    alert = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else DEFAULT_ALERT
    print(f"\n{'─'*60}")
    print(f"Alert: {alert}")
    print(f"{'─'*60}\n")

    server_params = StdioServerParameters(
        command=PYTHON,
        args=[str(SERVER_SCRIPT)],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # pull tools from MCP server
            tools_response = await session.list_tools()
            tools = [_mcp_tool_to_anthropic(t) for t in tools_response.tools]
            log.info("loaded %d tools from MCP server: %s",
                     len(tools), [t["name"] for t in tools])

            await investigate(session, alert, tools)



# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    asyncio.run(main())
