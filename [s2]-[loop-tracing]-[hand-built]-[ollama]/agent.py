"""
agent.py — S2: ReAct loop with TRACE forced on (hand-built, Ollama).

Identical investigation logic to [s2]-[react-loop] but TRACE is always enabled.
Every thought, tool call, and observation is written to a JSONL file so viewer.py
can render the full call tree after the run.

Run agent.py first, then viewer.py to see the annotated call tree.

Pattern  : ReAct + JSONL Tracing
Step     : S2
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ run(alert)
          └─ open trace file  → logs/trace_<run_id>.jsonl
          └─ for step in range(max_steps):   [ReAct loop]
                └─ client.chat.completions.create(messages, tools)   → Ollama
                └─ _emit(event)                 → append JSONL line
                └─ if "FINAL_ANSWER:" in content → return
                └─ if tool_calls:
                      └─ DISPATCH[fn](**args)   → observation
                      └─ _emit(tool_result event)

Usage:
    python agent.py
    python agent.py "ALERT: db-primary replication lag 45 minutes. Severity: P1."
    python viewer.py                           # render the latest trace
    python viewer.py logs/trace_<id>.jsonl     # render a specific trace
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
import time
import uuid
from pathlib import Path

# ── path setup ────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))


# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.llm.ollama_client import DEFAULT_MODEL, get_llm
from _shared.llm.safe_tool_call import safe_tool_call

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s2.loop-tracing")

client  = get_llm()
LOG_DIR = Path(__file__).parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

# ── tools ─────────────────────────────────────────────
TOOLS = [
    {"type": "function", "function": {
        "name": "search_logs",
        "description": (
            "Search the incident log store for log lines matching a keyword. "
            "Returns a list of matching log lines with timestamps and severity."
        ),
        "parameters": {"type": "object",
                       "properties": {"keyword": {"type": "string"},
                                      "limit":   {"type": "integer", "default": 10}},
                       "required": ["keyword"]},
    }},
    {"type": "function", "function": {
        "name": "check_metrics",
        "description": (
            "Retrieve recent metric values for a named service. "
            "Returns CPU, memory, error rate, and latency for the last 5 minutes."
        ),
        "parameters": {"type": "object",
                       "properties": {"service": {"type": "string"}},
                       "required": ["service"]},
    }},
]

SYSTEM = (
    "You are an incident investigator. When given an alert, use tools to gather "
    "evidence, then write:\nFINAL_ANSWER: <root cause>\nEVIDENCE: <tools used>\n"
    "PROPOSED_FIX: <fix>\nCall at least one tool before writing FINAL_ANSWER."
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
    return [{"msg": f"No logs for keyword '{keyword}'"}]


def check_metrics(service: str) -> dict:
    store = {
        "payment-api": {"cpu_pct": 97.3, "mem_pct": 96.2, "error_rate_pct": 42.1,
                        "p99_latency_ms": 8820, "restarts_last_10m": 3},
        "db-primary":  {"cpu_pct": 34.1, "connections_active": 498, "connections_max": 500,
                        "replication_lag_ms": 2700000},
    }
    return store.get(service, {"error": f"No metrics for '{service}'"})


DISPATCH = {"search_logs": search_logs, "check_metrics": check_metrics}


# ── tracer ────────────────────────────────────────────

class _Tracer:
    def __init__(self, run_id: str):
        self.path  = LOG_DIR / f"trace_{run_id}.jsonl"
        self._file = self.path.open("w", encoding="utf-8")

    def emit(self, event: str, **kwargs):
        record = {"ts": time.time(), "event": event, **kwargs}
        self._file.write(json.dumps(record) + "\n")
        self._file.flush()

    def close(self):
        self._file.close()


# ── public API ────────────────────────────────────────

def run(alert: str, max_steps: int = 20) -> dict:
    """Run the ReAct loop with full JSONL tracing."""
    run_id = uuid.uuid4().hex[:8]
    tracer = _Tracer(run_id)
    log.info("─── s2 / loop-tracing starting  run_id=%s ───", run_id)
    log.info("trace → %s", tracer.path)

    tracer.emit("run_start", alert=alert, run_id=run_id)

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": f"Investigate this alert: {alert}"},
    ]
    tools_called: list[str] = []
    t0 = time.monotonic()

    for step in range(max_steps):
        t_step = time.monotonic()
        resp   = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages,
            tools=TOOLS, tool_choice="auto",
        )
        step_ms = int((time.monotonic() - t_step) * 1000)
        msg     = resp.choices[0].message
        usage   = resp.usage

        tracer.emit("llm_response", step=step,
                    content=msg.content or "",
                    tool_calls=[tc.function.name for tc in (msg.tool_calls or [])],
                    prompt_tokens=usage.prompt_tokens     if usage else 0,
                    completion_tokens=usage.completion_tokens if usage else 0,
                    elapsed_ms=step_ms)

        if msg.content and "FINAL_ANSWER:" in msg.content:
            elapsed = round(time.monotonic() - t0, 2)
            tracer.emit("final_answer", step=step, content=msg.content, elapsed_s=elapsed)
            tracer.close()
            log.info("─── s2 / loop-tracing done: %ss  tools=%s ───", elapsed, tools_called)
            return {"run_id": run_id, "trace": str(tracer.path),
                    "steps": step + 1, "result": msg.content,
                    "tools_called": tools_called, "elapsed_s": elapsed}

        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                fn   = tc.function.name
                args = json.loads(tc.function.arguments)
                tools_called.append(fn)
                t_tool = time.monotonic()
                result = safe_tool_call(fn, args, TOOLS, lambda: DISPATCH[fn](**args))
                tool_ms = int((time.monotonic() - t_tool) * 1000)
                tracer.emit("tool_call", step=step, tool=fn, args=args,
                            result=result, elapsed_ms=tool_ms)
                log.info("step %02d  %-20s  %d ms", step + 1, fn, tool_ms)
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
        elif msg.content:
            tracer.emit("reasoning", step=step, content=msg.content)
            messages.append({"role": "assistant", "content": msg.content})

    tracer.emit("max_steps_reached", steps=max_steps)
    tracer.close()
    return {"run_id": run_id, "trace": str(tracer.path),
            "error": "max steps reached", "steps": max_steps,
            "tools_called": tools_called}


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
        print(f"\n── result ──────────────────────────────────────")
        print(output["result"])

    print(f"\nTrace: {output.get('trace')}")
    print(f"Steps: {output.get('steps')}  |  Tools: {output.get('tools_called', [])}")
    print(f"\nRun:  python viewer.py {output.get('trace', '')}")
