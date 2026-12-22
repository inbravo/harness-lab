"""
decompose.py — S1: task decomposition agent for incident investigation (hand-built, Ollama).

Before calling any tool, the agent asks the LLM to decompose the alert into a task
graph. Each subtask is labelled either 'fixed' (deterministic lookup — no LLM needed)
or 'open-ended' (requires reasoning). Fixed tasks use the shared tool implementations
directly; open-ended tasks make an LLM call with the evidence gathered so far.

Contrast with the fixed pipeline (always runs all 5 steps) and the dynamic agent
(decides turn-by-turn). Decomposition decides the whole plan upfront, then executes it.

Pattern  : Task Decomposition
Step     : S1
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ run(alert)
          └─ decompose(alert)             → task_graph (list of task dicts)
          └─ for task in task_graph:
                └─ if task["type"] == "fixed":
                      └─ FIXED_DISPATCH[task["action"]](task["args"])  → result
                └─ if task["type"] == "open-ended":
                      └─ _llm_reason(task, evidence_so_far)            → str
          └─ synthesise(alert, evidence)  → FINAL_ANSWER string

Usage:
    python decompose.py
    python decompose.py "ALERT: db-primary replication lag 45 minutes. Severity: P1."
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

from _shared.fixtures.incident_store import DEPLOY_HISTORY, LOGS, METRICS, RUNBOOKS
from _shared.llm.ollama_client  import DEFAULT_MODEL, get_llm

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s1.decomposition")

client = get_llm()

# ── decomposition prompt ──────────────────────────────
_DECOMPOSE_SYSTEM = """\
You are an incident planning agent. Given an alert, output a JSON task graph — an ordered
list of investigation subtasks. Each task must have:
  "id":     unique short label
  "action": one of classify_incident | gather_evidence | lookup_runbook | check_deploy_history | synthesise
  "type":   "fixed" (deterministic lookup, no LLM) or "open-ended" (requires LLM reasoning)
  "args":   dict of arguments known at planning time (can be empty if unknown until runtime)
  "reason": one sentence explaining why this task is needed

Return only valid JSON — a list of task objects, nothing else.
"""

_DECOMPOSE_USER = """\
Alert: {alert}

Decompose this into an ordered investigation task graph.
Typical sequence: classify → gather_evidence → lookup_runbook → (optional) check_deploy_history → synthesise
Label classify_incident and gather_evidence as "fixed".
Label lookup_runbook, check_deploy_history, and synthesise as "open-ended".

Args guidance (use exactly these key names):
  classify_incident:    {{"args": {{}}}}          — alert is injected at runtime, leave args empty
  gather_evidence:      {{"args": {{}}}}          — service/category filled from classify result at runtime
  lookup_runbook:       {{"args": {{}}}}          — filled from classify result at runtime
  check_deploy_history: {{"args": {{}}}}          — filled from classify result at runtime
  synthesise:           {{"args": {{}}}}          — open-ended, no pre-planned args needed
"""


# ── fixed tool implementations ────────────────────────

def _classify_incident(alert: str) -> dict:
    alert_lower = alert.lower()
    db_kw     = ["replication", "postgres", "redis", "mongo", "vacuum",
                 "disk", "wal", "eviction", "heap exhausted"]
    deploy_kw = ["deploy", "rollback", "canary", "helm", "configmap",
                 "readiness", "feature flag", "terraform"]
    if any(k in alert_lower for k in db_kw):
        category = "database"
    elif any(k in alert_lower for k in deploy_kw):
        category = "deployment"
    else:
        category = "network"
    severity = "P1" if "p1" in alert_lower or "severity: p1" in alert_lower else "P2"
    service  = "unknown"
    for svc in list(LOGS.keys()) + ["dns-resolver", "order-service", "kafka-consumer"]:
        if svc in alert_lower:
            service = svc
            break
    return {"category": category, "severity": severity,
            "affected_service": service, "confidence": 0.9 if service != "unknown" else 0.6}


def _gather_evidence(service: str, category: str = "network") -> dict:
    logs    = LOGS.get(service,    [{"msg": f"No logs for '{service}'"}])
    metrics = METRICS.get(service, {"note": f"No metrics for '{service}'"})
    return {"service": service, "category": category, "logs": logs, "metrics": metrics}


def _lookup_runbook(category: str, service: str = "unknown") -> dict:
    rb = RUNBOOKS.get(category, RUNBOOKS["network"])
    return {**rb, "service": service}


def _check_deploy_history(service: str) -> dict:
    return {"service": service, "recent_deploys": DEPLOY_HISTORY.get(service, [])}


FIXED_DISPATCH = {
    "classify_incident":    lambda a: _classify_incident(**a),
    "gather_evidence":      lambda a: _gather_evidence(**a),
    "lookup_runbook":       lambda a: _lookup_runbook(**a),
    "check_deploy_history": lambda a: _check_deploy_history(**a),
}


# ── helpers ───────────────────────────────────────────

def _parse_json(text: str) -> list | dict:
    text  = text.strip()
    start = text.find("[") if "[" in text else text.find("{")
    end   = text.rfind("]") + 1 if "[" in text else text.rfind("}") + 1
    if start == -1:
        return []
    try:
        return json.loads(text[start:end])
    except json.JSONDecodeError:
        return []


def _llm_reason(task: dict, evidence: dict) -> str:
    """Run one LLM reasoning step for an open-ended task."""
    prompt = (
        f"Task: {task.get('action')} — {task.get('reason', '')}\n\n"
        f"Evidence gathered so far:\n{json.dumps(evidence, indent=2)}\n\n"
        "Provide a concise, evidence-grounded answer for this task."
    )
    response = client.chat.completions.create(
        model=DEFAULT_MODEL,
        messages=[
            {"role": "system", "content": "You are an incident analyst. Be concise and cite evidence."},
            {"role": "user",   "content": prompt},
        ],
    )
    return response.choices[0].message.content or ""


# ── decompose ─────────────────────────────────────────

def decompose(alert: str) -> list[dict]:
    """Ask the LLM to plan a task graph for this alert."""
    response = client.chat.completions.create(
        model=DEFAULT_MODEL,
        messages=[
            {"role": "system", "content": _DECOMPOSE_SYSTEM},
            {"role": "user",   "content": _DECOMPOSE_USER.format(alert=alert)},
        ],
    )
    raw   = response.choices[0].message.content or "[]"
    tasks = _parse_json(raw)
    log.info("LLM decomposition output: %s", raw)
    if not isinstance(tasks, list) or not tasks:
        log.warning("decomposition produced no tasks — using default sequence")

        ## Default task graph if LLM fails to produce valid JSON
        tasks = [
            {"id": "t1", "action": "classify_incident",    "type": "fixed",
             "args": {"alert": alert}, "reason": "Determine category and service"},
            {"id": "t2", "action": "gather_evidence",      "type": "fixed",
             "args": {}, "reason": "Pull logs and metrics"},
            {"id": "t3", "action": "lookup_runbook",       "type": "open-ended",
             "args": {}, "reason": "Get investigation procedure"},
            {"id": "t4", "action": "synthesise",           "type": "open-ended",
             "args": {}, "reason": "Write final answer"},
        ]
    log.info("decomposed into %d tasks", len(tasks))
    for t in tasks:
        log.info("  [%s] %s (%s)", t.get("id", "?"), t.get("action"), t.get("type"))
    return tasks


# ── execute ───────────────────────────────────────────

def run(alert: str) -> dict:
    """Decompose the alert into a task graph and execute each task."""
    log.info("─── s1 / decomposition starting ───")
    log.info("alert: %s", alert)

    task_graph = decompose(alert)
    evidence: dict = {"alert": alert}
    results:  list = []
    final_answer = ""

    for task in task_graph:
        action = task.get("action", "")
        t_type = task.get("type",   "fixed")
        args   = task.get("args") or {}

        # ── fill runtime args from accumulated evidence ────
        if action == "classify_incident":
            args = {"alert": alert}  # always use original alert; ignore LLM-planned args

        if action == "gather_evidence" and "service" not in args:
            clf = evidence.get("classify_incident", {})
            args["service"]  = clf.get("affected_service", "unknown")
            args["category"] = clf.get("category", "network")

        if action in ("lookup_runbook", "check_deploy_history") and not args:
            clf = evidence.get("classify_incident", {})
            args["category"] = clf.get("category", "network")
            args["service"]  = clf.get("affected_service", "unknown")

        if t_type == "fixed" and action in FIXED_DISPATCH:
            # the model planned these arguments, so they can be wrong
            try:
                result = FIXED_DISPATCH[action](args)
            except TypeError as e:
                log.warning("bad arguments for %s: %s", action, e)
                result = {"error": f"Bad tool call: {e}"}
            log.info("fixed task %s → %s", action, str(result)[:60])
        elif action == "synthesise":
            result = _llm_reason(task, evidence)
            final_answer = result
            log.info("synthesise → %s…", str(result)[:80])
        else:
            result = _llm_reason(task, evidence)
            log.info("open-ended task %s → %s…", action, str(result)[:60])

        evidence[action] = result
        results.append({"task": action, "type": t_type, "result": result})

    if not final_answer:
        final_answer = _llm_reason(
            {"action": "synthesise", "reason": "Write a final answer from all evidence"},
            evidence,
        )

    log.info("─── s1 / decomposition done ───")
    return {
        "task_graph":    task_graph,
        "results":       results,
        "final_answer":  final_answer,
        "tasks_run":     len(results),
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
    output = run(alert)

    print("\n── task graph ──────────────────────────────────")
    for t in output["task_graph"]:
        marker = "■" if t.get("type") == "fixed" else "○"
        print(f"  {marker} [{t.get('id','?')}] {t.get('action')}  — {t.get('reason','')}")

    print("\n── final answer ────────────────────────────────")
    print(output["final_answer"])
    print(f"\nTasks run: {output['tasks_run']}")
