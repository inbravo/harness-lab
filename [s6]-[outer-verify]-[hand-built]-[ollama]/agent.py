"""
agent.py — S6: Outer Verification Loop (hand-built, Ollama)

Production harnesses (5 of 11, Barbaste et al. 2026) wrap the agent's output in an
independent verification step outside the turn loop.  This is different from
Reflexion (the agent critiques itself) — the verifier is a separate LLM call with
a different system prompt, running at the harness level, invisible to the agent.

The harness runs the main agent, then passes the output + the original alert +
the tool call trace to a Verifier.  The Verifier evaluates:
  1. COMPLETENESS — did the answer address the alert?
  2. GROUNDEDNESS — is the answer supported by tool call results?
  3. FORMAT       — does the answer follow the required structure?

If verification fails, the harness retries the main agent (up to MAX_RETRIES),
injecting the verifier's critique as a hint.

Compare with _shared/grader.py which does post-hoc eval.  The outer-verify loop
uses the verifier as a gate BEFORE returning the answer — it changes the output.

Pattern  : Outer Verification Loop (Barbaste et al. 2026, arXiv 2609.00006, §6)
Step     : S6
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ run_with_verification(alert)
          └─ for attempt in range(MAX_RETRIES + 1):
                └─ inner_run(alert, hint)             → agent output + trace
                └─ verify(alert, output, trace)       → pass/fail + critique
                └─ if pass → return output
                └─ else → retry with critique as hint

Usage:
    python agent.py                     # single alert with verification
    python agent.py --no-verify         # run without outer loop (for comparison)
    python agent.py --show-verify       # print verifier output at each attempt
    TRACE=1 python agent.py --show-verify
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
log = logging.getLogger("harness.s6.outer_verify")

client  = get_llm()
MAX_RETRIES = 2

# ── tool schemas ──────────────────────────────────────
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "classify_incident",
            "description": "Classify an incident alert. Returns type (oom|db|network) and severity.",
            "parameters": {
                "type": "object",
                "properties": {"alert": {"type": "string"}},
                "required": ["alert"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gather_evidence",
            "description": "Collect logs and metrics for a classified incident. Use after classify_incident.",
            "parameters": {
                "type": "object",
                "properties": {
                    "incident_type": {"type": "string"},
                    "service":       {"type": "string"},
                },
                "required": ["incident_type", "service"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_runbook",
            "description": "Return the remediation runbook for an incident type. Use after gather_evidence.",
            "parameters": {
                "type": "object",
                "properties": {"incident_type": {"type": "string"}},
                "required": ["incident_type"],
            },
        },
    },
]

AGENT_SYSTEM = """\
You are an incident investigator. When given an alert, use the available tools to investigate.
Respond with exactly:

FINAL_ANSWER: <root cause in one sentence>
EVIDENCE: <comma-separated list of tool names used>
PROPOSED_FIX: <one-sentence remediation>

Rules:
- Do not guess before gathering evidence.
- Call classify_incident first.
- Use gather_evidence after classification.
- Use lookup_runbook to find the fix.
"""

VERIFIER_SYSTEM = """\
You are a verification agent. Your job is to evaluate whether an incident investigation answer
is complete and grounded in the tool call evidence.

Evaluate the answer against these criteria:
1. COMPLETENESS: Does the answer include FINAL_ANSWER, EVIDENCE, and PROPOSED_FIX?
2. GROUNDEDNESS: Is the answer consistent with the tool call results provided?
3. CORRECTNESS:  Does the fix make sense for the identified root cause?

Respond with exactly:
VERDICT: PASS or FAIL
ISSUES: <comma-separated list of issues, or "none">
CRITIQUE: <one sentence of feedback if FAIL, or "ok" if PASS>
"""


# ── tool implementations ──────────────────────────────

def classify_incident(alert: str) -> dict:
    alert_l = alert.lower()
    if "137" in alert or "oom" in alert_l or "memory" in alert_l:
        return {"classification": "oom", "severity": "P1", "service": "payment-api"}
    if "connection" in alert_l or "timeout" in alert_l or "db" in alert_l:
        return {"classification": "db", "severity": "P2", "service": "db-primary"}
    return {"classification": "unknown", "severity": "P3", "service": "unknown"}


def gather_evidence(incident_type: str, service: str) -> dict:
    data = {
        "oom": {"logs": [{"sev": "FATAL", "msg": "OOM Kill payment-api (137)"}], "metrics": {"mem_pct": 96, "restarts": 3}},
        "db":  {"logs": [{"sev": "WARN",  "msg": "Connection pool exhausted (498/500)"}], "metrics": {"conn": 498}},
    }
    return data.get(incident_type, {"logs": [], "metrics": {}})


def lookup_runbook(incident_type: str) -> dict:
    return {
        "oom": {"steps": ["Increase memory limit", "Add -Xmx JVM flags", "Check for memory leaks"]},
        "db":  {"steps": ["Increase pool limit", "Add connection idle eviction"]},
    }.get(incident_type, {"steps": ["Investigate manually"]})


TOOL_DISPATCH = {
    "classify_incident": lambda a: classify_incident(**a),
    "gather_evidence":   lambda a: gather_evidence(**a),
    "lookup_runbook":    lambda a: lookup_runbook(**a),
}


# ── inner agent ───────────────────────────────────────

def inner_run(alert: str, hint: str = "", max_steps: int = 15) -> dict:
    """Run the main investigation agent and collect its output + trace.

    Args:
        alert:     Raw alert string.
        hint:      Optional critique from a prior failed verification attempt.
        max_steps: Loop iteration limit.

    Returns:
        Dict with result (agent answer), tool_trace (list of {fn, args, result}).
    """
    system_content = AGENT_SYSTEM
    if hint:
        system_content += f"\n\n[RETRY HINT FROM VERIFIER]\n{hint}\n"

    messages: list[dict] = [
        {"role": "system", "content": system_content},
        {"role": "user",   "content": f"Investigate this alert: {alert}"},
    ]
    tool_trace: list[dict] = []

    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages, tools=TOOLS, tool_choice="auto",
        )
        msg = resp.choices[0].message

        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {"result": msg.content, "tool_trace": tool_trace}

        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                fn   = tc.function.name
                args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                log.info("  agent step %d — %s(%s)", step + 1, fn, json.dumps(args))
                dispatch = TOOL_DISPATCH.get(fn)
                result   = safe_tool_call(fn, args, TOOLS, lambda: dispatch(args)) if dispatch else {"error": f"Unknown tool: {fn}"}
                tool_trace.append({"fn": fn, "args": args, "result": result})
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})
        elif msg.content:
            messages.append({"role": "assistant", "content": msg.content})
        else:
            break

    return {"result": "FINAL_ANSWER: (no answer produced)", "tool_trace": tool_trace}


# ── outer verifier ────────────────────────────────────

def verify(alert: str, agent_answer: str, tool_trace: list[dict]) -> dict:
    """Run the outer verification step.

    Args:
        alert:        Original alert.
        agent_answer: The agent's final answer text.
        tool_trace:   List of tool calls + results from the agent run.

    Returns:
        Dict with verdict ("PASS"/"FAIL"), issues, critique.
    """
    trace_summary = json.dumps(tool_trace, indent=2)
    prompt = (
        f"Alert:\n{alert}\n\n"
        f"Tool calls and results:\n{trace_summary}\n\n"
        f"Agent answer:\n{agent_answer}\n\n"
        "Evaluate this answer."
    )

    resp = client.chat.completions.create(
        model=DEFAULT_MODEL,
        messages=[
            {"role": "system", "content": VERIFIER_SYSTEM},
            {"role": "user",   "content": prompt},
        ],
    )
    text = resp.choices[0].message.content or ""
    log.info("verifier: %s", text[:120])

    verdict   = "PASS" if "VERDICT: PASS" in text else "FAIL"
    issues    = ""
    critique  = ""
    for line in text.splitlines():
        if line.startswith("ISSUES:"):
            issues = line.replace("ISSUES:", "").strip()
        if line.startswith("CRITIQUE:"):
            critique = line.replace("CRITIQUE:", "").strip()

    return {"verdict": verdict, "issues": issues, "critique": critique, "raw": text}


# ── harness with outer loop ───────────────────────────

def run_with_verification(alert: str, show_verify: bool = False) -> dict:
    """Run the investigation agent with an outer verification loop.

    Args:
        alert:       Raw alert string.
        show_verify: Print verifier output at each attempt.

    Returns:
        Dict with final_result, attempts, verifications.
    """
    log.info("─── outer-verify starting ───")
    hint        = ""
    verifications: list[dict] = []

    for attempt in range(MAX_RETRIES + 1):
        log.info("attempt %d / %d", attempt + 1, MAX_RETRIES + 1)
        inner = inner_run(alert, hint=hint)
        v     = verify(alert, inner["result"], inner["tool_trace"])
        verifications.append({"attempt": attempt + 1, **v})

        if show_verify:
            print(f"\n  [verifier attempt {attempt+1}] {v['verdict']}  issues={v['issues']}")
            if v["critique"] and v["critique"] != "ok":
                print(f"  critique: {v['critique']}")

        if v["verdict"] == "PASS":
            return {
                "final_result":   inner["result"],
                "attempts":       attempt + 1,
                "verifications":  verifications,
                "passed":         True,
            }

        hint = v["critique"]

    # Exhausted retries — return last answer regardless
    return {
        "final_result":   inner["result"],
        "attempts":       MAX_RETRIES + 1,
        "verifications":  verifications,
        "passed":         False,
        "note":           "max retries reached; returning best available answer",
    }


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("alert", nargs="?",
                        default="ALERT: payment-api pod restarted 3 times. Last exit code 137. Severity: P1.")
    parser.add_argument("--no-verify",    action="store_true", help="Run without outer verification loop")
    parser.add_argument("--show-verify",  action="store_true", help="Print verifier output at each attempt")
    args = parser.parse_args()

    alert = args.alert
    print(f"Alert: {alert}\n")

    if args.no_verify:
        print("── running WITHOUT outer verification ──")
        out = inner_run(alert)
        print(out["result"])
        print(f"\nTool calls: {[t['fn'] for t in out['tool_trace']]}")
    else:
        print("── running WITH outer verification loop ──")
        out = run_with_verification(alert, show_verify=args.show_verify)
        print(out["final_result"])
        print(f"\nAttempts : {out['attempts']}")
        print(f"Passed   : {out['passed']}")
        verdicts = [v['verdict'] for v in out['verifications']]
        print(f"Verdicts : {verdicts}")
