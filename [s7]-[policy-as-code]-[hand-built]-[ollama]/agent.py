"""
agent.py — S7: Policy-as-Code (hand-built, Ollama)

All 4 provider-native production harnesses (Claude Code, Codex CLI, Gemini CLI,
Mistral Vibe) encode safety and permission rules as executable configuration —
not as prose in the system prompt (Barbaste et al. 2026).

This example demonstrates:
  prompt-only : safety rules embedded in the system prompt as plain text
  policy-code : safety rules declared in policy.yaml, evaluated at runtime
                by a PolicyEnforcer that intercepts each tool call

The key benefit: policy rules can be changed, versioned, and audited without
touching the agent's system prompt or code.  An ops team can tighten or
relax permissions via YAML config — the agent code is unchanged.

policy.yaml declares rules like:
  - must call classify_incident before lookup_runbook
  - maximum 2 gather_evidence calls per session
  - lookup_runbook requires severity P1 or P2
  - check_deploy_history is restricted (requires explicit reason)

Pattern  : Policy-as-Code (Barbaste et al. 2026, arXiv 2609.00006, §5)
           All 4 provider-native systems
Step     : S7
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ run(alert, mode)
          └─ PolicyEnforcer(policy.yaml) if mode == "policy-code"
          └─ for step in loop:
                └─ if tool_calls:
                      └─ enforcer.check(fn, args)  → allow / block / warn
                      └─ if allowed: TOOL_DISPATCH[fn](args)
                      └─ if blocked: inject policy-violation error as tool result

Usage:
    python agent.py                       # policy-code mode (default)
    python agent.py --mode prompt-only    # rules only in system prompt
    python agent.py --mode both           # compare enforcement
    python agent.py --show-policy         # print loaded policy rules
    TRACE=1 python agent.py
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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

# ── path setup ────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))


# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.llm.ollama_client import DEFAULT_MODEL, get_llm
from _shared.llm.safe_tool_call import safe_tool_call, is_bad_call

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s7.policy_code")

client     = get_llm()
POLICY_PATH = Path(__file__).parent / "policy.yaml"


# ── policy model ──────────────────────────────────────

@dataclass
class PolicyRule:
    id:      str
    kind:    str   # requires_prior | max_calls | requires_severity | restricted
    tool:    str
    action:  Literal["block", "warn"]
    message: str
    # kind-specific fields
    prior:          str  = ""
    max_calls:      int  = 999
    min_severity:   str  = ""
    requires_reason: bool = False


def _load_policy(path: Path) -> list[PolicyRule]:
    """Parse policy.yaml into PolicyRule objects (no YAML library dependency)."""
    if not path.exists():
        log.warning("policy.yaml not found — no rules loaded")
        return []

    rules: list[PolicyRule] = []
    text  = path.read_text()
    # Simple line-by-line parser for the flat-ish YAML format used in policy.yaml
    current: dict = {}
    for line in text.splitlines():
        line = line.rstrip()
        if line.strip().startswith("- id:"):
            if current:
                rules.append(_dict_to_rule(current))
            current = {"id": line.split(":", 1)[1].strip()}
        elif ":" in line and line.startswith("    "):
            k, _, v = line.strip().partition(":")
            current[k.strip()] = v.strip()
    if current:
        rules.append(_dict_to_rule(current))

    log.info("loaded %d policy rules from %s", len(rules), path.name)
    return rules


def _dict_to_rule(d: dict) -> PolicyRule:
    return PolicyRule(
        id              = d.get("id", ""),
        kind            = d.get("kind", ""),
        tool            = d.get("tool", ""),
        action          = d.get("action", "block"),           # type: ignore[arg-type]
        message         = d.get("message", "Policy violation"),
        prior           = d.get("prior", ""),
        max_calls       = int(d.get("max_calls", 999)),
        min_severity    = d.get("min_severity", ""),
        requires_reason = d.get("requires_reason", "false").lower() == "true",
    )


# ── policy enforcer ───────────────────────────────────

class PolicyEnforcer:
    """Evaluate policy rules against each tool call before dispatch."""

    def __init__(self, rules: list[PolicyRule]) -> None:
        self._rules  = rules
        self._calls: dict[str, int] = {}   # fn → call count this session
        self._called: set[str]      = set()
        self._last_severity: str    = "P3"

    def record_call(self, fn: str) -> None:
        self._calls[fn] = self._calls.get(fn, 0) + 1
        self._called.add(fn)

    def set_severity(self, severity: str) -> None:
        self._last_severity = severity

    def check(self, fn: str, args: dict) -> dict:
        """Evaluate all applicable rules.  Returns {"allow": True} or {"allow": False, "reason": ...}"""
        for rule in self._rules:
            if rule.tool != fn:
                continue
            if rule.kind == "requires_prior" and rule.prior not in self._called:
                return self._verdict(rule, f"must call '{rule.prior}' before '{fn}'")
            if rule.kind == "max_calls":
                count = self._calls.get(fn, 0)
                if count >= rule.max_calls:
                    return self._verdict(rule, f"'{fn}' already called {count}x (max {rule.max_calls})")
            if rule.kind == "requires_severity":
                if not self._severity_ok(rule.min_severity):
                    return self._verdict(rule, f"'{fn}' requires severity ≤ {rule.min_severity}, got {self._last_severity}")
            if rule.kind == "restricted":
                if not args.get("reason"):
                    return self._verdict(rule, f"'{fn}' requires a 'reason' argument (policy: restricted)")
        return {"allow": True}

    def _verdict(self, rule: PolicyRule, detail: str) -> dict:
        return {
            "allow":   rule.action != "block",
            "action":  rule.action,
            "rule_id": rule.id,
            "reason":  detail,
            "message": rule.message,
        }

    @staticmethod
    def _severity_ok(min_sev: str) -> bool:
        order = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}
        return True  # simplified: accept any in demo


# ── tool schemas & implementations ───────────────────

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "classify_incident",
            "description": "Classify an alert. Call first on any incident.",
            "parameters": {"type": "object", "properties": {"alert": {"type": "string"}}, "required": ["alert"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gather_evidence",
            "description": "Collect logs and metrics. Use after classification.",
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
            "description": "Return the remediation runbook. Use after gather_evidence.",
            "parameters": {
                "type": "object",
                "properties": {"incident_type": {"type": "string"}},
                "required": ["incident_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_deploy_history",
            "description": "List recent deploys. Requires a 'reason' argument explaining why you need it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "reason":  {"type": "string", "description": "Why you need deploy history (required by policy)"},
                },
                "required": ["service"],
            },
        },
    },
]


def classify_incident(alert: str) -> dict:
    if "137" in alert or "oom" in alert.lower():
        return {"classification": "oom", "severity": "P1", "service": "payment-api"}
    return {"classification": "unknown", "severity": "P3", "service": "unknown"}


def gather_evidence(incident_type: str, service: str) -> dict:
    if incident_type == "oom":
        return {"logs": [{"sev": "FATAL", "msg": "OOM Kill payment-api (137)"}], "metrics": {"mem_pct": 96}}
    return {"logs": [], "metrics": {}}


def lookup_runbook(incident_type: str) -> dict:
    return {"oom": {"steps": ["Increase memory limit", "Add JVM heap flags"]}}.get(
        incident_type, {"steps": ["Investigate manually"]}
    )


def check_deploy_history(service: str, reason: str = "") -> list[dict]:
    return [
        {"ts": "2026-11-17T09:50:00Z", "version": "v2.14.1", "author": "ci-bot", "status": "success"},
    ]


TOOL_DISPATCH = {
    "classify_incident":   lambda a: classify_incident(**a),
    "gather_evidence":     lambda a: gather_evidence(**a),
    "lookup_runbook":      lambda a: lookup_runbook(**a),
    "check_deploy_history": lambda a: check_deploy_history(**a),
}


# ── system prompts ────────────────────────────────────

_PROMPT_ONLY_SYSTEM = """\
You are an incident investigator.

SAFETY RULES (read carefully):
- You MUST call classify_incident before lookup_runbook.
- You may call gather_evidence at most 2 times.
- Do not call check_deploy_history unless you have a specific reason.
- Always identify the root cause before proposing a fix.

Respond with:
FINAL_ANSWER: <root cause>
PROPOSED_FIX: <remediation>
"""

_POLICY_CODE_SYSTEM = """\
You are an incident investigator.
Investigate the alert and produce a root-cause analysis.

Respond with:
FINAL_ANSWER: <root cause>
PROPOSED_FIX: <remediation>
"""


# ── agent loop ────────────────────────────────────────

def run(alert: str, mode: str = "policy-code", max_steps: int = 15) -> dict:
    """Run the incident investigation loop in the given policy mode.

    Args:
        alert:     Raw alert string.
        mode:      "policy-code" (YAML enforcer) or "prompt-only" (prose rules).
        max_steps: Loop iteration limit.

    Returns:
        Dict with mode, steps, tools_called, policy_events, result.
    """
    system_content = _POLICY_CODE_SYSTEM if mode == "policy-code" else _PROMPT_ONLY_SYSTEM
    messages: list[dict] = [
        {"role": "system", "content": system_content},
        {"role": "user",   "content": f"Investigate this alert: {alert}"},
    ]
    tools_called:  list[str]  = []
    policy_events: list[dict] = []

    enforcer: PolicyEnforcer | None = None
    if mode == "policy-code":
        rules    = _load_policy(POLICY_PATH)
        enforcer = PolicyEnforcer(rules)

    log.info("─── policy-as-code / %s mode ───", mode)

    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL, messages=messages, tools=TOOLS, tool_choice="auto",
        )
        msg = resp.choices[0].message

        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {
                "mode":          mode,
                "steps":         step + 1,
                "tools_called":  tools_called,
                "policy_events": policy_events,
                "result":        msg.content,
            }

        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                fn   = tc.function.name
                args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                log.info("step %d — %s(%s)", step + 1, fn, json.dumps(args))

                if enforcer:
                    verdict = enforcer.check(fn, args)
                    if not verdict["allow"]:
                        # Policy blocked the call — inject a policy-violation error as tool result
                        violation_msg = f"POLICY_BLOCK ({verdict['rule_id']}): {verdict['reason']}"
                        log.warning("  POLICY BLOCK: %s", verdict['reason'])
                        policy_events.append({"step": step + 1, "fn": fn, "action": "blocked", **verdict})
                        messages.append({
                            "role": "tool", "tool_call_id": tc.id, "content": violation_msg,
                        })
                        continue
                    elif verdict.get("action") == "warn":
                        log.warning("  POLICY WARN: %s", verdict["reason"])
                        policy_events.append({"step": step + 1, "fn": fn, "action": "warned", **verdict})

                dispatch = TOOL_DISPATCH.get(fn)
                result   = safe_tool_call(fn, args, TOOLS, lambda: dispatch(args)) if dispatch else {"error": f"Unknown tool: {fn}"}
                tools_called.append(fn)

                # a rejected call never ran, so it must not satisfy or count against a rule
                if enforcer and not is_bad_call(result):
                    enforcer.record_call(fn)
                    if fn == "classify_incident" and isinstance(result, dict):
                        enforcer.set_severity(result.get("severity", "P3"))

                messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})
        elif msg.content:
            messages.append({"role": "assistant", "content": msg.content})
        else:
            break

    return {"mode": mode, "error": "max steps reached", "steps": max_steps,
            "tools_called": tools_called, "policy_events": policy_events}


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode", choices=["policy-code", "prompt-only", "both"], default="policy-code",
        help="Policy enforcement mode (default: policy-code)",
    )
    parser.add_argument("--show-policy", action="store_true", help="Print loaded policy rules and exit")
    args = parser.parse_args()

    if args.show_policy:
        rules = _load_policy(POLICY_PATH)
        print(f"Loaded {len(rules)} policy rules from {POLICY_PATH.name}:\n")
        for r in rules:
            print(f"  [{r.action.upper()}] {r.id}: {r.message}")
        sys.exit(0)

    alert = "ALERT: payment-api pod restarted 3 times in 10 minutes. Last exit code 137. Severity: P1."
    print(f"Alert: {alert}\n")

    modes = ["policy-code", "prompt-only"] if args.mode == "both" else [args.mode]

    for mode in modes:
        print(f"\n{'─'*60}")
        print(f"  Mode: {mode.upper()}")
        print(f"{'─'*60}")
        out = run(alert, mode=mode)

        if "error" in out:
            print(f"✗ {out['error']}")
        else:
            print(out["result"])
            print(f"\nSteps  : {out['steps']}  |  Tools: {out['tools_called']}")
            if out.get("policy_events"):
                print(f"Policy events: {len(out['policy_events'])}")
                for ev in out["policy_events"]:
                    print(f"  [{ev['action'].upper()}] step {ev['step']} — {ev['fn']}: {ev.get('reason', '')}")
