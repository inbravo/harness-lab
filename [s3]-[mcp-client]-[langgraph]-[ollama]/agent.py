"""
agent.py — S3: LangGraph MCP client connecting to the FastMCP incident-investigator server.

Wraps the MCP server's tools as LangChain tools via langchain-mcp-adapters, then runs
a LangGraph ReAct agent over them. This is the client counterpart to
[s3]-[mcp-server]-[fastmcp]-[ollama]/server.py.

What this demonstrates:
- stdio transport: the server is launched as a subprocess, communication is JSON-RPC
- MCP tool wrapping: langchain-mcp-adapters turns MCP tool descriptors into @tool functions
- Full separation: this file knows nothing about how the tools are implemented

Pattern  : MCP Client (LangGraph + langchain-mcp-adapters, stdio transport)
Step     : S3
Framework: LangGraph, langchain-mcp-adapters
Backend  : Ollama (local)

Call flow:
    __main__
    └─ asyncio.run(run(alert))
          └─ MultiServerMCPClient(SERVER_CONFIG)   [starts server.py as subprocess]
          └─ client.get_tools()                    → list of LangChain tools
          └─ create_react_agent(llm, tools)        → LangGraph graph
          └─ graph.ainvoke(HumanMessage)           [LangGraph ReAct loop over MCP tools]
          └─ return final answer

Usage:
    # server.py must be reachable — this agent launches it automatically via stdio
    python agent.py
    python agent.py "ALERT: auth-service returning 401 for all requests. Severity: P1."
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import asyncio
import logging
import sys
import time
from pathlib import Path

# ── path setup ────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))


# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.llm.ollama_client import get_chat_llm

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s3.mcp-client")

# ── server path ───────────────────────────────────────
_SERVER = str(
    Path(__file__).parent.parent
    / "[s3]-[mcp-server]-[fastmcp]-[ollama]"
    / "server.py"
)

SERVER_CONFIG = {
    "incident-investigator": {
        "command":   sys.executable,
        "args":      [_SERVER],
        "transport": "stdio",
    }
}

# ── system prompt ─────────────────────────────────────
_SYSTEM = (
    "You are an incident investigator. Use the available MCP tools to investigate the alert. "
    "Always call classify_incident first. "
    "End your response with:\n"
    "FINAL_ANSWER: <root cause>\nEVIDENCE: <tools used>\nPROPOSED_FIX: <fix>"
)


# ── public API ────────────────────────────────────────

async def run(alert: str) -> dict:
    """Connect to the MCP server and run a LangGraph ReAct agent over its tools."""
    try:
        from langchain_mcp_adapters.client import MultiServerMCPClient
    except ImportError as exc:
        raise ImportError(
            "langchain-mcp-adapters required: pip install langchain-mcp-adapters"
        ) from exc

    try:
        from langgraph.prebuilt    import create_react_agent
        from langchain_core.messages import HumanMessage
    except ImportError as exc:
        raise ImportError("langgraph>=0.2.0 required: pip install langgraph") from exc

    log.info("─── s3 / mcp-client starting ───")
    log.info("server: %s", _SERVER)
    log.info("alert:  %s", alert)

    t0 = time.monotonic()

    # langchain-mcp-adapters >= 0.1: the client is no longer a context manager.
    client = MultiServerMCPClient(SERVER_CONFIG)
    tools  = await client.get_tools()
    log.info("loaded %d MCP tools: %s", len(tools), [t.name for t in tools])

    llm   = get_chat_llm()
    graph = create_react_agent(llm, tools=tools, prompt=_SYSTEM)   # `prompt` replaced `state_modifier`

    response = await graph.ainvoke({
        "messages": [HumanMessage(content=f"Investigate this alert: {alert}")]
    })

    elapsed  = round(time.monotonic() - t0, 2)
    messages = response.get("messages", [])
    answer   = messages[-1].content if messages else ""

    tools_called = []
    for msg in messages:
        for tc in getattr(msg, "tool_calls", None) or []:
            tools_called.append(tc["name"] if isinstance(tc, dict) else tc.name)

    log.info("─── s3 / mcp-client done: %ss  tools=%s ───", elapsed, tools_called)
    return {
        "result":       answer,
        "tools_called": tools_called,
        "steps":        len(tools_called),
        "elapsed_s":    elapsed,
    }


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
    output = asyncio.run(run(alert))

    if "error" in output:
        print(f"\n✗ {output['error']}")
    else:
        print("\n── result ──────────────────────────────────────")
        print(output["result"])

    print(f"\nSteps: {output.get('steps')}  |  Tools: {output.get('tools_called', [])}")
    print(f"Elapsed: {output.get('elapsed_s')}s")
