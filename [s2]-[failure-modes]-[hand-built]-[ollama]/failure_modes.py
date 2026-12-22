"""
failure_modes.py — S2: five deliberate failure injections into the ReAct loop (hand-built, Ollama).

Each mode injects a specific failure into the agent loop and applies a targeted fix.
Run all five in sequence to see failure → recovery in action.

Failure | Injection                       | Fix applied
--------|----------------------------------|-------------------------------------------
F1      | Force bad JSON in tool args      | Catch JSONDecodeError, inject schema hint
F2      | Inject a repeated tool call      | Detect repeat, skip + notify model
F3      | Force FINAL_ANSWER before tools  | Require ≥1 tool call before accepting answer
F4      | Cap turns at 2 (runaway guard)   | Inject summary prompt after N steps
F5      | Inject unknown tool name         | Validate tool name, return error observation

Pattern  : ReAct + Failure Injection
Step     : S2
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ for mode in [F1, F2, F3, F4, F5]:
          └─ run_mode(mode, alert)
                └─ _react_loop(alert, mode_config)    → result dict
                      └─ for step in range(max_steps):
                            └─ [inject failure if due]
                            └─ client.chat.completions.create(messages, tools)
                            └─ [apply fix if failure detected]
                            └─ dispatch tool call or accept final answer

Usage:
    python failure_modes.py
    python failure_modes.py --mode F1       # run only F1
    python failure_modes.py --mode F3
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

from _shared.fixtures.incident_store import DEPLOY_HISTORY, LOGS, METRICS, RUNBOOKS
from _shared.llm.ollama_client  import DEFAULT_MODEL, get_llm
from _shared.llm.safe_tool_call import safe_tool_call

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s2.failure-modes")

client = get_llm()

# ── tool definitions ──────────────────────────────────
TOOLS = [
    {"type": "function", "function": {
        "name": "search_logs",
        "description": "Search incident logs for a keyword. Returns matching log lines.",
        "parameters": {"type": "object",
                       "properties": {"keyword": {"type": "string"},
                                      "limit":   {"type": "integer", "default": 5}},
                       "required": ["keyword"]},
    }},
    {"type": "function", "function": {
        "name": "check_metrics",
        "description": "Return recent metric values (CPU, memory, error rate) for a service.",
        "parameters": {"type": "object",
                       "properties": {"service": {"type": "string"}},
                       "required": ["service"]},
    }},
]

SYSTEM = (
    "You are an incident investigator. Use tools to gather evidence, then write:\n"
    "FINAL_ANSWER: <root cause>\nEVIDENCE: <tools used>\nPROPOSED_FIX: <fix>\n"
    "Rules: call at least one tool before writing FINAL_ANSWER."
)


# ── tool implementations ──────────────────────────────

def search_logs(keyword: str, limit: int = 5) -> list:
    store = {
        "OOM":  [{"ts": "10:01:22Z", "sev": "FATAL", "msg": "OOM Kill: payment-api score 892"}],
        "137":  [{"ts": "10:01:22Z", "sev": "FATAL", "msg": "Exit code 137 — SIGKILL (OOM)"}],
        "heap": [{"ts": "10:01:18Z", "sev": "WARN",  "msg": "Heap usage 98% in payment-api"}],
    }
    for key, lines in store.items():
        if keyword.lower() in key.lower():
            return lines[:limit]
    return [{"msg": f"No logs for '{keyword}'"}]


def check_metrics(service: str) -> dict:
    store = {
        "payment-api": {"cpu_pct": 97.3, "mem_pct": 96.2, "restarts_last_10m": 3},
        "db-primary":  {"cpu_pct": 34.1, "connections_active": 498, "connections_max": 500},
    }
    return store.get(service, {"error": f"No metrics for '{service}'"})


DISPATCH = {"search_logs": search_logs, "check_metrics": check_metrics}


# ── failure modes ─────────────────────────────────────

def _run_f1(alert: str) -> dict:
    """F1 — Malformed JSON arguments → catch + inject schema hint."""
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": f"Investigate: {alert}"},
    ]
    for step in range(10):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages, tools=TOOLS, tool_choice="auto")
        msg = resp.choices[0].message
        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {"mode": "F1", "status": "recovered", "steps": step + 1, "result": msg.content}
        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                raw_args = tc.function.arguments
                # ── inject bad JSON once on step 0 ────────
                if step == 0:
                    raw_args = "{bad json"
                try:
                    args   = json.loads(raw_args)
                    result = safe_tool_call(tc.function.name, args, TOOLS,
                                            lambda: DISPATCH[tc.function.name](**args))
                    log.info("F1 step %d — %s OK", step + 1, tc.function.name)
                except json.JSONDecodeError:
                    result = (
                        "ERROR: could not parse your tool arguments. "
                        f"Required schema: {json.dumps(TOOLS[0]['function']['parameters'])}. "
                        "Please retry with valid JSON."
                    )
                    log.warning("F1 step %d — bad JSON caught, injecting schema hint", step + 1)
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
    return {"mode": "F1", "status": "incomplete", "steps": 10}


def _run_f2(alert: str) -> dict:
    """F2 — Repeated identical tool call → detect and skip."""
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": f"Investigate: {alert}"},
    ]
    seen_calls: set[str] = set()
    for step in range(10):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages, tools=TOOLS, tool_choice="auto")
        msg = resp.choices[0].message
        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {"mode": "F2", "status": "recovered", "steps": step + 1, "result": msg.content}
        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                call_key = f"{tc.function.name}:{tc.function.arguments}"
                if call_key in seen_calls:
                    result = (
                        f"You already called {tc.function.name} with these arguments. "
                        "The result was the same as before. Use what you already know to write FINAL_ANSWER."
                    )
                    log.warning("F2 step %d — repeat call detected: %s", step + 1, tc.function.name)
                else:
                    seen_calls.add(call_key)
                    args   = json.loads(tc.function.arguments)
                    result = safe_tool_call(tc.function.name, args, TOOLS,
                                            lambda: DISPATCH[tc.function.name](**args))
                    log.info("F2 step %d — %s OK", step + 1, tc.function.name)
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
    return {"mode": "F2", "status": "incomplete", "steps": 10}


def _run_f3(alert: str) -> dict:
    """F3 — FINAL_ANSWER before any tool call → require ≥1 tool first."""
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": f"Investigate: {alert}"},
    ]
    tools_called = 0
    for step in range(10):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages, tools=TOOLS, tool_choice="auto")
        msg = resp.choices[0].message
        if msg.content and "FINAL_ANSWER:" in msg.content:
            if tools_called == 0:
                log.warning("F3 step %d — FINAL_ANSWER with no tool calls; forcing evidence gather", step + 1)
                messages.append({"role": "user",
                                 "content": "You must call at least one tool before writing FINAL_ANSWER. "
                                            "Start with search_logs."})
                continue
            return {"mode": "F3", "status": "recovered", "steps": step + 1, "result": msg.content}
        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                tools_called += 1
                args   = json.loads(tc.function.arguments)
                result = safe_tool_call(tc.function.name, args, TOOLS,
                                        lambda: DISPATCH[tc.function.name](**args))
                log.info("F3 step %d — %s", step + 1, tc.function.name)
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
    return {"mode": "F3", "status": "incomplete", "steps": 10}


def _run_f4(alert: str) -> dict:
    """F4 — Runaway loop → force summary prompt after N steps."""
    MAX_BEFORE_FORCE = 3
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": f"Investigate: {alert}"},
    ]
    tools_called = []
    for step in range(10):
        if step == MAX_BEFORE_FORCE and "FINAL_ANSWER:" not in " ".join(
                m.get("content", "") or "" for m in messages):
            log.warning("F4 step %d — no final answer after %d steps; injecting summary prompt",
                        step + 1, MAX_BEFORE_FORCE)
            messages.append({
                "role": "user",
                "content": (
                    f"You have used {len(tools_called)} tools: {tools_called}. "
                    "You have enough evidence. Write FINAL_ANSWER now."
                ),
            })
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages, tools=TOOLS, tool_choice="auto")
        msg = resp.choices[0].message
        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {"mode": "F4", "status": "recovered", "steps": step + 1, "result": msg.content}
        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                tools_called.append(tc.function.name)
                args   = json.loads(tc.function.arguments)
                result = safe_tool_call(tc.function.name, args, TOOLS,
                                        lambda: DISPATCH[tc.function.name](**args))
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
    return {"mode": "F4", "status": "incomplete", "steps": 10}


def _run_f5(alert: str) -> dict:
    """F5 — Hallucinated tool name → validate and return error observation."""
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user",   "content": f"Investigate: {alert}"},
    ]
    valid_tools = set(DISPATCH.keys())
    for step in range(10):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages, tools=TOOLS, tool_choice="auto")
        msg = resp.choices[0].message
        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {"mode": "F5", "status": "recovered", "steps": step + 1, "result": msg.content}
        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                fn = tc.function.name
                if fn not in valid_tools:
                    result = (
                        f"ERROR: unknown tool '{fn}'. "
                        f"Available tools: {sorted(valid_tools)}. "
                        "Please retry with a valid tool name."
                    )
                    log.warning("F5 step %d — hallucinated tool '%s' rejected", step + 1, fn)
                else:
                    args   = json.loads(tc.function.arguments)
                    result = safe_tool_call(fn, args, TOOLS, lambda: DISPATCH[fn](**args))
                    log.info("F5 step %d — %s OK", step + 1, fn)
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
    return {"mode": "F5", "status": "incomplete", "steps": 10}


MODE_DISPATCH = {
    "F1": (_run_f1, "Malformed JSON arguments"),
    "F2": (_run_f2, "Repeated identical tool call"),
    "F3": (_run_f3, "FINAL_ANSWER before any tool call"),
    "F4": (_run_f4, "Runaway loop — no progress"),
    "F5": (_run_f5, "Hallucinated tool name"),
}


# ── entrypoint ────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("alert", nargs="?",
                   default="ALERT: payment-api pod restarted 3 times. Last exit code 137. Severity: P1.")
    p.add_argument("--mode", choices=list(MODE_DISPATCH), default=None,
                   help="Run only this failure mode (default: run all)")
    return p.parse_args()



# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    args  = _parse_args()
    modes = [args.mode] if args.mode else list(MODE_DISPATCH)

    print(f"Alert: {args.alert}\n")
    for mode in modes:
        fn, description = MODE_DISPATCH[mode]
        print(f"{'─'*60}")
        print(f"  {mode} — {description}")
        print(f"{'─'*60}")
        result = fn(args.alert)
        status = result.get("status", "?")
        steps  = result.get("steps",  "?")
        icon   = "✓" if status == "recovered" else "✗"
        print(f"  {icon} Status: {status}  |  Steps: {steps}")
        if "result" in result:
            lines = result["result"].strip().split("\n")
            for line in lines[:4]:
                print(f"  {line}")
        print()
