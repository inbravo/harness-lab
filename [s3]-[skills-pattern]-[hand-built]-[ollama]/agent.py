"""
agent.py — S3: Skills / SKILL.md Pattern (hand-built, Ollama)

Demonstrates the most-adopted extensibility mechanism in production harnesses
(9 of 11 systems, Barbaste et al. 2026).  A skills/ directory contains SKILL.md
files with YAML frontmatter.  The harness:

  1. Scans skills/ at startup and parses each SKILL.md.
  2. Evaluates activation conditions against the incoming alert.
  3. Injects ONLY the active skills' tool schemas and instructions.
  4. Runs the ReAct loop with the filtered tool set.

This keeps the initial prompt lean and makes the harness extensible — a new
domain is a new skills/ directory, no code changes.

Pattern  : Skills / Conditional Activation (Barbaste et al. 2026, arXiv 2609.00006, §5)
Step     : S3
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ main(alert)
          └─ load_skills("skills/")
          └─ evaluate_activation(skills, alert)   → active skills
          └─ build_tool_list(active_skills)        → filtered schemas
          └─ run(alert, tools, instructions)       → ReAct loop

Usage:
    python agent.py                                # default alert
    python agent.py "ALERT: deploy rollback needed on payment-api v2.14.1"
    python agent.py --list-skills                  # show loaded skills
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

# ── path setup ────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))


# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.llm.ollama_client import DEFAULT_MODEL, get_llm
from _shared.llm.safe_tool_call import safe_tool_call

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s3.skills")

client = get_llm()

SKILLS_DIR = Path(__file__).parent / "skills"


# ── SKILL.md parser ───────────────────────────────────

@dataclass
class Skill:
    name:         str
    description:  str
    tools:        list[str]
    activation:   str
    instructions: str


def _parse_skill_md(path: Path) -> Skill:
    """Parse a SKILL.md file with YAML frontmatter."""
    text  = path.read_text()
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError(f"Invalid SKILL.md (no YAML frontmatter): {path}")
    _empty, yaml_block, body = parts

    meta: dict = {}
    for line in yaml_block.strip().splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            k = k.strip()
            v = v.strip()
            if k == "tools":
                # Tools is a list; following lines starting with "  -" are items.
                meta[k] = []
            elif k and v:
                meta[k] = v

    # Re-parse tools list (simple line-by-line)
    tools: list[str] = []
    in_tools = False
    for line in yaml_block.strip().splitlines():
        if line.strip().startswith("tools:"):
            in_tools = True
            continue
        if in_tools:
            stripped = line.strip()
            if stripped.startswith("- "):
                tools.append(stripped[2:].strip())
            elif stripped and not stripped.startswith("#"):
                in_tools = False
    meta["tools"] = tools

    return Skill(
        name         = meta.get("name", path.stem),
        description  = meta.get("description", ""),
        tools        = meta.get("tools", []),
        activation   = meta.get("activation", "always"),
        instructions = body.strip(),
    )


def load_skills(skills_dir: Path) -> list[Skill]:
    """Scan a directory and parse all SKILL.md files."""
    if not skills_dir.exists():
        log.warning("skills/ directory not found: %s", skills_dir)
        return []
    skills = []
    for md_file in sorted(skills_dir.glob("*.md")):
        try:
            skill = _parse_skill_md(md_file)
            log.info("loaded skill: %s  tools=%s", skill.name, skill.tools)
            skills.append(skill)
        except Exception as exc:
            log.warning("failed to parse %s: %s", md_file.name, exc)
    return skills


def evaluate_activation(skills: list[Skill], alert: str) -> list[Skill]:
    """Evaluate which skills should activate for the given alert.

    Activation rules (simple keyword matching for this example):
      "always"               → always activate
      "severity: P1"         → activate if 'P1' in alert
      "incident type: oom"   → activate if 'oom' or '137' in alert
      "deploy"               → activate if 'deploy' or 'rollback' in alert
    """
    alert_lower = alert.lower()
    active = []
    for skill in skills:
        rule = skill.activation.lower()
        if rule == "always":
            active.append(skill)
        elif "p1" in rule and "p1" in alert_lower:
            active.append(skill)
        elif "oom" in rule and ("oom" in alert_lower or "137" in alert_lower or "memory" in alert_lower):
            active.append(skill)
        elif "deploy" in rule and ("deploy" in alert_lower or "rollback" in alert_lower):
            active.append(skill)
        elif "db" in rule and ("db" in alert_lower or "connection" in alert_lower or "timeout" in alert_lower):
            active.append(skill)
        log.debug("skill '%s' — activation='%s' — active=%s", skill.name, skill.activation, skill in active)
    return active


# ══════════════════════════════════════════════════════
# Full tool registry — keyed by tool name
# Skills declare which tools they activate by name.
# ══════════════════════════════════════════════════════

_ALL_TOOL_SCHEMAS: dict[str, dict] = {
    "classify_incident": {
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
    "gather_evidence": {
        "type": "function",
        "function": {
            "name": "gather_evidence",
            "description": "Collect logs and metrics for a classified incident.",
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
    "lookup_runbook": {
        "type": "function",
        "function": {
            "name": "lookup_runbook",
            "description": "Return the remediation runbook for an incident type.",
            "parameters": {
                "type": "object",
                "properties": {"incident_type": {"type": "string"}},
                "required": ["incident_type"],
            },
        },
    },
    "check_deploy_history": {
        "type": "function",
        "function": {
            "name": "check_deploy_history",
            "description": "List recent deployments for a service. Use when a deploy may have caused the incident.",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "hours":   {"type": "integer", "default": 24},
                },
                "required": ["service"],
            },
        },
    },
    "rollback_deploy": {
        "type": "function",
        "function": {
            "name": "rollback_deploy",
            "description": "Trigger a deployment rollback to the previous stable version.",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "version": {"type": "string", "description": "Version to roll back to"},
                },
                "required": ["service", "version"],
            },
        },
    },
}


def build_tool_list(active_skills: list[Skill]) -> list[dict]:
    """Return the tool schemas for all tools declared by active skills."""
    tool_names: set[str] = set()
    for skill in active_skills:
        tool_names.update(skill.tools)
    schemas = [_ALL_TOOL_SCHEMAS[name] for name in tool_names if name in _ALL_TOOL_SCHEMAS]
    log.info("active tools (%d): %s", len(schemas), sorted(tool_names & set(_ALL_TOOL_SCHEMAS)))
    return schemas


# ── tool implementations ──────────────────────────────

def classify_incident(alert: str) -> dict:
    alert_l = alert.lower()
    if "137" in alert or "oom" in alert_l or "memory" in alert_l:
        return {"classification": "oom", "severity": "P1", "service": "payment-api"}
    if "rollback" in alert_l or "deploy" in alert_l:
        return {"classification": "deploy-failure", "severity": "P2", "service": "payment-api"}
    if "connection" in alert_l or "timeout" in alert_l:
        return {"classification": "db", "severity": "P2", "service": "db-primary"}
    return {"classification": "unknown", "severity": "P3", "service": "unknown"}


def gather_evidence(incident_type: str, service: str) -> dict:
    data = {
        "oom": {"logs": [{"sev": "FATAL", "msg": "OOM Kill payment-api (137)"}], "metrics": {"mem_pct": 96}},
        "deploy-failure": {"logs": [{"sev": "ERROR", "msg": "Startup probe failed after deploy v2.14.1"}], "metrics": {}},
        "db": {"logs": [{"sev": "WARN", "msg": "Connection pool exhausted (498/500)"}], "metrics": {}},
    }
    return data.get(incident_type, {"logs": [], "metrics": {}})


def lookup_runbook(incident_type: str) -> dict:
    return {
        "oom":          {"steps": ["Increase memory limit", "Check for leaks"]},
        "deploy-failure": {"steps": ["Roll back to previous version", "Review startup probe config"]},
        "db":           {"steps": ["Increase pool limit", "Add read replica"]},
    }.get(incident_type, {"steps": ["Investigate manually"]})


def check_deploy_history(service: str, hours: int = 24) -> list[dict]:
    return [
        {"ts": "2026-11-17T09:50:00Z", "version": "v2.14.1", "author": "ci-bot",    "status": "success"},
        {"ts": "2026-11-17T09:30:00Z", "version": "v2.14.0", "author": "alice@co",  "status": "success"},
    ]


def rollback_deploy(service: str, version: str) -> dict:
    return {"status": "triggered", "service": service, "rolling_back_to": version, "eta_minutes": 5}


TOOL_DISPATCH = {
    "classify_incident":   lambda a: classify_incident(**a),
    "gather_evidence":     lambda a: gather_evidence(**a),
    "lookup_runbook":      lambda a: lookup_runbook(**a),
    "check_deploy_history": lambda a: check_deploy_history(**a),
    "rollback_deploy":     lambda a: rollback_deploy(**a),
}


# ── agent loop ────────────────────────────────────────

def run(alert: str, tools: list[dict], skill_instructions: str, max_steps: int = 20) -> dict:
    """Run the ReAct loop with skills-filtered tools and injected instructions.

    Args:
        alert:              Raw alert string.
        tools:              Pre-filtered tool schemas from active skills.
        skill_instructions: Instructions from active skills, injected into system prompt.
        max_steps:          Loop iteration limit.

    Returns:
        Dict with steps, tools_called, result.
    """
    system = (
        "You are an incident investigator. Investigate the given alert.\n\n"
        + skill_instructions + "\n\n"
        "When done, respond with:\nFINAL_ANSWER: <root cause>\nPROPOSED_FIX: <remediation>"
    )

    messages: list[dict] = [
        {"role": "system", "content": system},
        {"role": "user",   "content": f"Investigate this alert: {alert}"},
    ]
    tools_called: list[str] = []

    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=DEFAULT_MODEL,
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )
        msg = resp.choices[0].message

        if msg.content and "FINAL_ANSWER:" in msg.content:
            return {"steps": step + 1, "tools_called": tools_called, "result": msg.content}

        if msg.tool_calls:
            messages.append(msg)
            for tc in msg.tool_calls:
                fn   = tc.function.name
                args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                tools_called.append(fn)
                log.info("step %d — %s(%s)", step + 1, fn, json.dumps(args))
                dispatch = TOOL_DISPATCH.get(fn)
                result   = safe_tool_call(fn, args, list(_ALL_TOOL_SCHEMAS.values()),
                                          lambda: dispatch(args)) if dispatch else {"error": f"Unknown tool: {fn}"}
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})
        elif msg.content:
            messages.append({"role": "assistant", "content": msg.content})
        else:
            break

    return {"error": "max steps reached", "steps": max_steps, "tools_called": tools_called}


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("alert", nargs="?",
                        default="ALERT: payment-api pod restarted 3 times. Last exit code 137. Severity: P1.")
    parser.add_argument("--list-skills", action="store_true", help="Show loaded skills and exit")
    args = parser.parse_args()

    skills = load_skills(SKILLS_DIR)

    if args.list_skills:
        print(f"Loaded {len(skills)} skills from {SKILLS_DIR}:\n")
        for s in skills:
            print(f"  {s.name}")
            print(f"    activation : {s.activation}")
            print(f"    tools      : {s.tools}")
            print(f"    description: {s.description}\n")
        sys.exit(0)

    alert         = args.alert
    active_skills = evaluate_activation(skills, alert)
    tool_schemas  = build_tool_list(active_skills)
    instructions  = "\n\n".join(s.instructions for s in active_skills)

    print(f"Alert: {alert}")
    print(f"Active skills: {[s.name for s in active_skills]}")
    print(f"Tools loaded : {[t['function']['name'] for t in tool_schemas]}\n")

    out = run(alert, tool_schemas, instructions)

    if "error" in out:
        print(f"✗ {out['error']}")
    else:
        print(out["result"])
        print(f"\nSteps: {out['steps']}  |  Tools: {out['tools_called']}")
