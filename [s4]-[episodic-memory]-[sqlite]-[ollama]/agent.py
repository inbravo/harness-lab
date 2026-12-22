"""
agent.py — S4: ReAct agent with SQLite episodic memory (hand-built, Ollama).

Stores every resolved incident in a local SQLite database. Before starting a new
investigation, the agent retrieves the most recent similar incidents and uses them
as context — "I've seen this service fail before."

Run twice with the same alert. On the second run, the agent finds the first run
in memory and may reach the answer faster or with higher confidence.

Memory DB: logs/episodes.db (created automatically)

Contrast:
  S4 scratchpad    — in-run only: vanishes when the run ends
  S4 episodic      — SQLite: persists across runs, queryable by service/category
  S4 semantic      — ChromaDB: vector search by similarity (see [s4]-[semantic-memory])

Pattern  : ReAct + Episodic Memory (SQLite)
Step     : S4
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ run(alert)
          └─ _recall_similar(service, category)     → past incidents (from SQLite)
          └─ [inject past incidents into system prompt]
          └─ for step in range(max_steps):           [ReAct loop]
                └─ client.chat.completions.create(messages, tools)
                └─ dispatch tool call
                └─ if FINAL_ANSWER → _store_episode(...)  → SQLite
          └─ return result

Usage:
    python agent.py
    python agent.py "ALERT: payment-api pod restarted again. Severity: P1."
    python agent.py --show-memory     # list stored episodes without investigating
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
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

# ── path setup ────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))


# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.llm.ollama_client import DEFAULT_MODEL, get_llm
from _shared.llm.safe_tool_call import safe_tool_call

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s4.episodic-memory")

client  = get_llm()
DB_PATH = Path(__file__).parent.parent / "logs" / "episodes.db"
DB_PATH.parent.mkdir(exist_ok=True)


# ── sqlite memory ─────────────────────────────────────

def _init_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS episodes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            ts          TEXT NOT NULL,
            service     TEXT,
            category    TEXT,
            alert       TEXT,
            root_cause  TEXT,
            proposed_fix TEXT,
            tools_called TEXT
        )
    """)
    conn.commit()
    return conn


def _store_episode(service: str, category: str, alert: str,
                   root_cause: str, proposed_fix: str, tools_called: list[str]) -> None:
    with _init_db() as conn:
        conn.execute(
            "INSERT INTO episodes (ts, service, category, alert, root_cause, proposed_fix, tools_called) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (datetime.utcnow().isoformat(), service, category,
             alert, root_cause, proposed_fix, json.dumps(tools_called)),
        )
        conn.commit()
    log.info("stored episode: service=%s category=%s", service, category)


def _recall_similar(service: str, category: str, limit: int = 3) -> list[dict]:
    try:
        with _init_db() as conn:
            rows = conn.execute(
                "SELECT ts, service, category, root_cause, proposed_fix "
                "FROM episodes WHERE service=? OR category=? ORDER BY ts DESC LIMIT ?",
                (service, category, limit),
            ).fetchall()
        return [{"ts": r[0], "service": r[1], "category": r[2],
                 "root_cause": r[3], "proposed_fix": r[4]} for r in rows]
    except Exception:
        return []


def _show_all_episodes() -> None:
    with _init_db() as conn:
        rows = conn.execute(
            "SELECT ts, service, category, root_cause FROM episodes ORDER BY ts DESC"
        ).fetchall()
    if not rows:
        print("No episodes stored yet. Run agent.py first.")
        return
    print(f"\n{'─'*72}")
    print(f"  {'Timestamp':<24}  {'Service':<18}  {'Category':<12}  Root cause")
    print(f"{'─'*72}")
    for r in rows:
        print(f"  {r[0][:19]:<24}  {r[1]:<18}  {r[2]:<12}  {(r[3] or '')[:40]}")
    print(f"{'─'*72}\n")


# ── tools ─────────────────────────────────────────────
TOOLS = [
    {"type": "function", "function": {
        "name": "search_logs",
        "description": (
            "Search the incident log store for lines matching a keyword or error code. "
            "Returns log lines with timestamps and severity."
        ),
        "parameters": {"type": "object",
                       "properties": {"keyword": {"type": "string"},
                                      "limit":   {"type": "integer", "default": 10}},
                       "required": ["keyword"]},
    }},
    {"type": "function", "function": {
        "name": "check_metrics",
        "description": "Retrieve recent metric values (CPU, memory, error rate) for a service.",
        "parameters": {"type": "object",
                       "properties": {"service": {"type": "string"}},
                       "required": ["service"]},
    }},
]


def search_logs(keyword: str, limit: int = 10) -> list:
    store = {
        "OOM":  [{"ts": "10:01:22Z", "sev": "FATAL", "msg": "OOM Kill: payment-api score 892"},
                 {"ts": "10:01:18Z", "sev": "WARN",  "msg": "Heap usage 98% in payment-api"}],
        "137":  [{"ts": "10:01:22Z", "sev": "FATAL", "msg": "Exit code 137 — SIGKILL (OOM)"}],
        "replication": [{"ts": "10:01:10Z", "sev": "ERROR",
                         "msg": "Replication lag 45 min on db-primary"}],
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


DISPATCH = {"search_logs": search_logs, "check_metrics": check_metrics}


# ── classify helper (keyword-based, no LLM) ───────────

def _quick_classify(alert: str) -> tuple[str, str]:
    a = alert.lower()
    category = "database" if any(k in a for k in ["replication", "postgres", "redis", "heap"]) \
               else "deployment" if any(k in a for k in ["deploy", "rollback", "canary"]) \
               else "network"
    service  = next((s for s in ["payment-api", "db-primary", "auth-service",
                                 "checkout-service"] if s in a), "unknown")
    return service, category


# ── public API ────────────────────────────────────────

def run(alert: str, max_steps: int = 20) -> dict:
    """Run the ReAct + episodic memory loop for a single alert."""
    log.info("─── s4 / episodic-memory starting ───")
    service, category = _quick_classify(alert)

    past = _recall_similar(service, category)
    memory_context = ""
    if past:
        lines = [f"- [{p['ts'][:10]}] {p['service']} / {p['category']}: "
                 f"{p['root_cause']} → fix: {p['proposed_fix']}" for p in past]
        memory_context = (
            "\n\nPast incidents from memory (most recent first):\n" + "\n".join(lines) +
            "\nUse these as context — if the pattern matches, you may need fewer tool calls."
        )
        log.info("recalled %d past episodes for service=%s category=%s",
                 len(past), service, category)
    else:
        log.info("no past episodes found for service=%s category=%s", service, category)

    system = (
        "You are an incident investigator with access to past incident memory. "
        "Use tools to gather evidence, then write:\n"
        "FINAL_ANSWER: <root cause>\nEVIDENCE: <tools used>\nPROPOSED_FIX: <fix>"
        + memory_context
    )

    messages = [
        {"role": "system", "content": system},
        {"role": "user",   "content": f"Investigate this alert: {alert}"},
    ]
    tools_called: list[str] = []
    root_cause = proposed_fix = ""

    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages,
            tools=TOOLS, tool_choice="auto",
        )
        msg = resp.choices[0].message
        if msg.content and "FINAL_ANSWER:" in msg.content:
            for line in msg.content.split("\n"):
                if line.startswith("FINAL_ANSWER:"):
                    root_cause = line.replace("FINAL_ANSWER:", "").strip()
                if line.startswith("PROPOSED_FIX:"):
                    proposed_fix = line.replace("PROPOSED_FIX:", "").strip()
            _store_episode(service, category, alert, root_cause, proposed_fix, tools_called)
            return {"result": msg.content, "tools_called": tools_called,
                    "past_episodes_used": len(past), "steps": step + 1}
        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                fn   = tc.function.name
                args = json.loads(tc.function.arguments)
                tools_called.append(fn)
                result = safe_tool_call(fn, args, TOOLS, lambda: DISPATCH[fn](**args))
                log.info("step %02d  %s", step + 1, fn)
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
        elif msg.content:
            messages.append({"role": "assistant", "content": msg.content})

    return {"error": "max steps reached", "steps": max_steps,
            "tools_called": tools_called, "past_episodes_used": len(past)}


# ── entrypoint ────────────────────────────────────────


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("alert", nargs="?",
                   default="ALERT: payment-api pod restarted 3 times. Last exit code 137. Severity: P1.")
    p.add_argument("--show-memory", action="store_true",
                   help="Print all stored episodes and exit")
    args = p.parse_args()

    if args.show_memory:
        _show_all_episodes()
        sys.exit(0)

    print(f"Alert: {args.alert}\n")
    output = run(args.alert)

    if "error" in output:
        print(f"\n✗ {output['error']}")
    else:
        print("\n── result ──────────────────────────────────────")
        print(output["result"])

    print(f"\nSteps: {output.get('steps')}  |  "
          f"Past episodes used: {output.get('past_episodes_used', 0)}  |  "
          f"Tools: {output.get('tools_called', [])}")
    print(f"\nTip: run again to see memory in action → python agent.py")
