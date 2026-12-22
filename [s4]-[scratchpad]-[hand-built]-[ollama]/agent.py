"""
agent.py — S4: ReAct agent with an in-loop scratchpad (hand-built, Ollama).

Adds two extra tools to the standard ReAct loop:
  write_scratchpad(text)  — append a note to the agent's working memory
  read_scratchpad()       — read back everything written so far

The agent can use the scratchpad to track hypotheses, record partial conclusions,
and avoid re-deriving the same facts on later turns. Run twice with the same alert:
the scratchpad does NOT persist between runs — that is episodic memory (S4-sqlite).

Contrast:
  S2 react-loop    — stateless: messages is the only context
  S4 scratchpad    — adds an in-loop write/read surface (vanishes after run)
  S4 episodic      — SQLite: survives across runs (see [s4]-[episodic-memory]-[sqlite])

Pattern  : ReAct + Scratchpad Memory
Step     : S4
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ run(alert)
          └─ for step in range(max_steps):
                └─ client.chat.completions.create(messages, tools=TOOLS_WITH_SCRATCH)
                └─ if write_scratchpad → _scratchpad.append(text)
                └─ if read_scratchpad  → return "\n".join(_scratchpad)
                └─ if search_logs / check_metrics → standard evidence
                └─ if FINAL_ANSWER → return

Usage:
    python agent.py
    python agent.py "ALERT: db-primary replication lag 45 minutes. Severity: P1."
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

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
log = logging.getLogger("harness.s4.scratchpad")

client = get_llm()

# ── tools (evidence + scratchpad) ─────────────────────
TOOLS = [
    {"type": "function", "function": {
        "name": "search_logs",
        "description": (
            "Search the incident log store for log lines matching a keyword or error code. "
            "Returns matching log lines with timestamps and severity."
        ),
        "parameters": {"type": "object",
                       "properties": {"keyword": {"type": "string"},
                                      "limit":   {"type": "integer", "default": 10}},
                       "required": ["keyword"]},
    }},
    {"type": "function", "function": {
        "name": "check_metrics",
        "description": (
            "Retrieve recent metric values (CPU, memory, error rate) for a named service. "
            "Use to confirm whether resource exhaustion caused the alert."
        ),
        "parameters": {"type": "object",
                       "properties": {"service": {"type": "string"}},
                       "required": ["service"]},
    }},
    {"type": "function", "function": {
        "name": "write_scratchpad",
        "description": (
            "Append a note to your working scratchpad. "
            "Use to record a hypothesis, a partial conclusion, or a fact you want to refer back to. "
            "The scratchpad is private to this run — it does not affect the tool call history."
        ),
        "parameters": {"type": "object",
                       "properties": {"text": {"type": "string",
                                               "description": "Note to record on the scratchpad"}},
                       "required": ["text"]},
    }},
    {"type": "function", "function": {
        "name": "read_scratchpad",
        "description": (
            "Read everything you have written to your scratchpad so far. "
            "Use when you want to recall a hypothesis or avoid repeating work."
        ),
        "parameters": {"type": "object", "properties": {}, "required": []},
    }},
]

SYSTEM = (
    "You are an incident investigator with a scratchpad. "
    "Use write_scratchpad to record hypotheses and partial conclusions as you work. "
    "Use read_scratchpad to recall what you have written. "
    "When you have enough evidence, write:\n"
    "FINAL_ANSWER: <root cause>\nEVIDENCE: <tools used>\nPROPOSED_FIX: <fix>"
)


# ── tool implementations ──────────────────────────────

def search_logs(keyword: str, limit: int = 10) -> list:
    store = {
        "OOM":  [{"ts": "10:01:22Z", "sev": "FATAL", "msg": "OOM Kill: payment-api score 892"},
                 {"ts": "10:01:18Z", "sev": "WARN",  "msg": "Heap usage 98% in payment-api"}],
        "137":  [{"ts": "10:01:22Z", "sev": "FATAL", "msg": "Exit code 137 — SIGKILL (OOM)"}],
        "replication": [{"ts": "10:01:10Z", "sev": "ERROR", "msg": "Replication lag 45 min on db-primary"}],
        "timeout":     [{"ts": "10:01:15Z", "sev": "WARN",  "msg": "DB query timeout after 30s"}],
    }
    for key, lines in store.items():
        if keyword.lower() in key.lower():
            return lines[:limit]
    return [{"msg": f"No logs for '{keyword}'"}]


def check_metrics(service: str) -> dict:
    store = {
        "payment-api": {"cpu_pct": 97.3, "mem_pct": 96.2, "error_rate_pct": 42.1,
                        "restarts_last_10m": 3},
        "db-primary":  {"cpu_pct": 34.1, "connections_active": 498, "connections_max": 500},
    }
    return store.get(service, {"error": f"No metrics for '{service}'"})


# ── public API ────────────────────────────────────────

def run(alert: str, max_steps: int = 20) -> dict:
    """Run the ReAct + scratchpad loop for a single alert."""
    log.info("─── s4 / scratchpad starting ───")
    _scratchpad: list[str] = []

    def write_scratchpad(text: str) -> dict:
        _scratchpad.append(text)
        log.info("scratchpad ← %s", text[:60])
        return {"written": True, "total_notes": len(_scratchpad)}

    def read_scratchpad() -> dict:
        content = "\n".join(f"{i+1}. {note}" for i, note in enumerate(_scratchpad))
        log.info("scratchpad → %d notes", len(_scratchpad))
        return {"scratchpad": content or "(empty)", "notes": len(_scratchpad)}

    dispatch = {
        "search_logs":    lambda a: search_logs(**a),
        "check_metrics":  lambda a: check_metrics(**a),
        "write_scratchpad": lambda a: write_scratchpad(**a),
        "read_scratchpad":  lambda _: read_scratchpad(),
    }

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": f"Investigate this alert: {alert}"},
    ]
    tools_called: list[str] = []

    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages,
            tools=TOOLS, tool_choice="auto",
        )
        msg = resp.choices[0].message
        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {"result": msg.content, "tools_called": tools_called,
                    "scratchpad": _scratchpad, "steps": step + 1}
        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                fn   = tc.function.name
                args = json.loads(tc.function.arguments)
                tools_called.append(fn)
                # read_scratchpad takes no arguments, so ignore any the model adds
                result = safe_tool_call(fn, {} if fn == "read_scratchpad" else args, TOOLS,
                                        lambda: dispatch[fn](args))
                log.info("step %02d  %s", step + 1, fn)
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
        elif msg.content:
            messages.append({"role": "assistant", "content": msg.content})

    return {"error": "max steps reached", "steps": max_steps,
            "tools_called": tools_called, "scratchpad": _scratchpad}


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
    output = run(alert)

    if "error" in output:
        print(f"\n✗ {output['error']}")
    else:
        print("\n── result ──────────────────────────────────────")
        print(output["result"])

    if output.get("scratchpad"):
        print("\n── scratchpad (what the agent wrote to itself) ─")
        for i, note in enumerate(output["scratchpad"], 1):
            print(f"  {i}. {note}")

    print(f"\nSteps: {output.get('steps')}  |  Tools: {output.get('tools_called', [])}")
