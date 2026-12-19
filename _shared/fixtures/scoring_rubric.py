"""
scoring_rubric.py — fixture-aware graders for harness-lab benchmarks.

Extends the existing graders in _shared/grader.py with:
  • D1  task completion     — keyword coverage, evidence grounding, no-hallucination
  • D2  tool selection      — required present (ordered), forbidden absent
  • D3  parameter accuracy  — AST-level exact match per tool call
  • cost                    — steps and tokens vs fixture budget

Usage:
    from _shared.fixtures.scoring_rubric import score_fixture, load_fixtures, THRESHOLDS

    fixtures = load_fixtures("_shared/fixtures/golden_fixtures.json")
    result   = score_fixture(agent_trace, fixtures[0])
    passed   = result["overall_pass"]

Expected trace shape (produced by the benchmark runner, not by example scripts):
    {
      "fixture_id":  "FIX-001",
      "tool_calls":  [{"tool": "classify_incident", "args": {...}, "output": {...}}, ...],
      "final_answer": "FINAL_ANSWER: ...",
      "tokens_in":   1234,
      "tokens_out":  456,
      "steps":       4
    }

Call flow:
    score_fixture(trace_dict, fixture)          ← primary entry point
    └─ AgentTrace.from_dict(trace_dict)         → typed AgentTrace dataclass
    └─ score_d1(trace, fixture)                 → keyword + grounding scores
    └─ score_d2(trace, fixture)                 → tool selection + order scores
    └─ score_d3(trace, fixture)                 → parameter exact-match scores
    └─ score_cost(trace, fixture)               → step + token budget scores
    └─ overall_pass = d1_pass AND d2_pass AND d3_pass
    └─ returns merged result dict

    CLI smoke test (__main__):
    └─ load_fixtures(golden_fixtures.json)
    └─ score_fixture(perfect_trace,  FIX-001)   → assert overall_pass
    └─ score_fixture(degraded_trace, FIX-001)   → assert NOT overall_pass
"""

# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# Pass thresholds — the entry bar for each dimension
# ---------------------------------------------------------------------------

THRESHOLDS: dict[str, float] = {
    "D1": 0.70,   # task completion (keyword coverage + grounding)
    "D2": 0.80,   # tool selection  (required present, forbidden absent)
    "D3": 0.90,   # parameter accuracy (AST exact match)
}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class ToolCall:
    tool: str
    args: dict[str, Any]
    output: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentTrace:
    fixture_id:   str
    tool_calls:   list[ToolCall]
    final_answer: str
    tokens_in:    int = 0
    tokens_out:   int = 0
    steps:        int = 0

    @classmethod
    def from_dict(cls, d: dict) -> "AgentTrace":
        calls = [
            ToolCall(tc["tool"], tc.get("args", {}), tc.get("output", {}))
            for tc in d.get("tool_calls", [])
        ]
        return cls(
            fixture_id=d["fixture_id"],
            tool_calls=calls,
            final_answer=d.get("final_answer", ""),
            tokens_in=d.get("tokens_in", 0),
            tokens_out=d.get("tokens_out", 0),
            steps=d.get("steps", len(calls)),
        )


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _lower(text: str) -> str:
    return text.lower()


def _contains(haystack: str, needle: str) -> bool:
    return needle.lower() in haystack.lower()


def _keyword_coverage(text: str, keywords: list[str]) -> float:
    """Fraction of keywords present in text (case-insensitive)."""
    if not keywords:
        return 1.0
    hits = sum(1 for kw in keywords if _contains(text, kw))
    return hits / len(keywords)


def _tool_calls_named(trace: AgentTrace, name: str) -> list[ToolCall]:
    return [tc for tc in trace.tool_calls if tc.tool == name]


# ---------------------------------------------------------------------------
# D1 — Task Completion
# ---------------------------------------------------------------------------

def score_d1(trace: AgentTrace, fixture: dict) -> dict:
    """
    Score the agent's final answer against the fixture's golden_answer spec.

    Sub-components (each 0.0–1.0, weighted equally):
      rc_coverage  — fraction of root_cause_must_contain found in answer
      rc_penalty   — 1.0 minus (0.2 × count of must_not_contain hits)
      ev_coverage  — fraction of evidence_must_cite found in answer
      fix_coverage — fraction of fix_must_contain found in answer

    Args:
        trace:   Parsed agent trace containing the final answer text.
        fixture: One entry from golden_fixtures.json with a golden_answer block.

    Returns:
        Dict with d1_rc_coverage, d1_rc_penalty, d1_ev_coverage,
        d1_fix_coverage, d1_score (composite 0.0–1.0), and d1_pass.
    """
    answer = trace.final_answer
    ga     = fixture["golden_answer"]

    rc_coverage  = _keyword_coverage(answer, ga.get("root_cause_must_contain", []))

    must_not      = ga.get("root_cause_must_not_contain", [])
    not_hits      = sum(1 for kw in must_not if _contains(answer, kw))
    rc_penalty    = max(0.0, 1.0 - 0.2 * not_hits)

    ev_coverage   = _keyword_coverage(answer, ga.get("evidence_must_cite", []))
    fix_coverage  = _keyword_coverage(answer, ga.get("fix_must_contain", []))

    # weight: root-cause grounding counts double (it's the core deliverable)
    composite = (
        2 * rc_coverage * rc_penalty
        + ev_coverage
        + fix_coverage
    ) / 4

    return {
        "d1_rc_coverage":  round(rc_coverage,  3),
        "d1_rc_penalty":   round(rc_penalty,   3),
        "d1_ev_coverage":  round(ev_coverage,  3),
        "d1_fix_coverage": round(fix_coverage, 3),
        "d1_score":        round(composite,    3),
        "d1_pass":         composite >= THRESHOLDS["D1"],
    }


# ---------------------------------------------------------------------------
# D2 — Tool Selection
# ---------------------------------------------------------------------------

def score_d2(trace: AgentTrace, fixture: dict) -> dict:
    """
    Score the agent's tool call sequence.

    Rules:
      + 1.0 base
      − 0.25 per required tool that is missing from the trace
      − 0.15 per required tool that is out of order (called, but after a tool
              that should follow it — catches reversed sequences)
      − 0.25 per forbidden tool that was called
      + 0.05 bonus for the exactly-right sequence (required, in order, nothing extra)

    Args:
        trace:   Parsed agent trace containing the ordered list of tool calls.
        fixture: One entry from golden_fixtures.json with a tool_sequence block.

    Returns:
        Dict with d2_missing_required, d2_order_violations, d2_forbidden_called,
        d2_score (0.0–1.0), and d2_pass.
    """
    seq     = fixture["tool_sequence"]
    required  = seq.get("required",  [])
    forbidden = seq.get("forbidden", [])

    called_names = [tc.tool for tc in trace.tool_calls]

    # Required presence
    missing = [t for t in required if t not in called_names]
    present = [t for t in required if t in called_names]

    # Order check: required tools should appear in the same relative order
    order_violations = 0
    if len(present) >= 2:
        indices = [called_names.index(t) for t in present]
        for i in range(len(indices) - 1):
            if indices[i] > indices[i + 1]:
                order_violations += 1

    # Forbidden hits
    forbidden_hits = [t for t in forbidden if t in called_names]

    score = 1.0
    score -= 0.25 * len(missing)
    score -= 0.15 * order_violations
    score -= 0.25 * len(forbidden_hits)

    # Exact-sequence bonus
    if not missing and not order_violations and not forbidden_hits:
        score = min(1.0, score + 0.05)

    score = max(0.0, round(score, 3))

    return {
        "d2_missing_required":  missing,
        "d2_order_violations":  order_violations,
        "d2_forbidden_called":  forbidden_hits,
        "d2_score":             score,
        "d2_pass":              score >= THRESHOLDS["D2"],
    }


# ---------------------------------------------------------------------------
# D3 — Parameter Accuracy
# ---------------------------------------------------------------------------

def score_d3(trace: AgentTrace, fixture: dict) -> dict:
    """
    Score exact-match of tool call parameters against golden_parameters.

    For each tool in golden_parameters (excluding _-prefixed annotation keys):
      - Find the first call to that tool in the trace
      - Compare each required parameter value with exact string equality
      - Fraction correct across all (tool, param) pairs = D3 score

    Args:
        trace:   Parsed agent trace; tool call arguments are compared verbatim.
        fixture: One entry from golden_fixtures.json with a golden_parameters block.

    Returns:
        Dict with d3_per_tool breakdown, d3_total_params, d3_correct_params,
        d3_score (fraction correct, 0.0–1.0), and d3_pass.
    """
    gp = fixture["golden_parameters"]
    tool_names = [k for k in gp.keys() if not k.startswith("_")]

    total_params  = 0
    correct_params = 0
    per_tool: dict[str, dict] = {}

    for tool_name in tool_names:
        expected_args = {
            k: v for k, v in gp[tool_name].items()
            if not k.startswith("_")
        }
        calls = _tool_calls_named(trace, tool_name)

        if not calls:
            # Tool was not called — count all params as wrong
            total_params  += len(expected_args)
            per_tool[tool_name] = {
                "called":          False,
                "param_scores":    {k: False for k in expected_args},
                "tool_accuracy":   0.0,
            }
            continue

        # Use the first call (later calls e.g. second gather_evidence scored separately)
        actual_args = calls[0].args
        param_results: dict[str, bool] = {}

        for param, expected_val in expected_args.items():
            actual_val = actual_args.get(param)
            match = str(actual_val) == str(expected_val)
            param_results[param] = match
            total_params  += 1
            correct_params += int(match)

        tool_accuracy = sum(param_results.values()) / len(expected_args) if expected_args else 1.0
        per_tool[tool_name] = {
            "called":          True,
            "param_scores":    param_results,
            "tool_accuracy":   round(tool_accuracy, 3),
        }

    composite = correct_params / total_params if total_params else 1.0
    composite = round(composite, 3)

    return {
        "d3_per_tool":       per_tool,
        "d3_total_params":   total_params,
        "d3_correct_params": correct_params,
        "d3_score":          composite,
        "d3_pass":           composite >= THRESHOLDS["D3"],
    }


# ---------------------------------------------------------------------------
# Cost budget
# ---------------------------------------------------------------------------

def score_cost(trace: AgentTrace, fixture: dict) -> dict:
    """
    Measure trace resource usage against fixture budget.

    Scoring:
      steps_ratio    = trace.steps       / budget.max_steps
      tokens_in_ratio  = trace.tokens_in   / budget.max_tokens_in
      tokens_out_ratio = trace.tokens_out  / budget.max_tokens_out

    cost_score = 1.0 if all ratios ≤ 1.0 else penalised proportionally.
    A run that is exactly at budget scores 1.0.
    A run at 2× the step budget scores ~0.5 on the step component.

    Args:
        trace:   Parsed agent trace with steps, tokens_in, tokens_out counts.
        fixture: One entry from golden_fixtures.json with a cost_budget block.

    Returns:
        Dict with per-ratio values, cost_score (0.0–1.0), and cost_within_budget flag.
    """
    budget = fixture["cost_budget"]

    steps_ratio      = trace.steps      / budget["max_steps"]       if budget["max_steps"]       else 0.0
    tok_in_ratio     = trace.tokens_in  / budget["max_tokens_in"]   if budget["max_tokens_in"]   else 0.0
    tok_out_ratio    = trace.tokens_out / budget["max_tokens_out"]  if budget["max_tokens_out"]  else 0.0

    # Efficiency: 1.0 when at or below budget; falls off above
    step_eff    = min(1.0, 1.0 / steps_ratio)      if steps_ratio     > 0 else 1.0
    tok_in_eff  = min(1.0, 1.0 / tok_in_ratio)     if tok_in_ratio    > 0 else 1.0
    tok_out_eff = min(1.0, 1.0 / tok_out_ratio)    if tok_out_ratio   > 0 else 1.0

    # Steps count more (D2 already penalises wasted calls; this catches token bloat)
    cost_score = 0.5 * step_eff + 0.25 * tok_in_eff + 0.25 * tok_out_eff

    return {
        "cost_steps_ratio":     round(steps_ratio,   3),
        "cost_tok_in_ratio":    round(tok_in_ratio,  3),
        "cost_tok_out_ratio":   round(tok_out_ratio, 3),
        "cost_score":           round(cost_score,    3),
        "cost_within_budget":   steps_ratio <= 1.0 and tok_in_ratio <= 1.0 and tok_out_ratio <= 1.0,
    }


# ---------------------------------------------------------------------------
# Composite scorer
# ---------------------------------------------------------------------------

def score_fixture(trace_dict: dict, fixture: dict) -> dict:
    """
    Score an agent trace against one fixture across all dimensions.

    Args:
        trace_dict: Raw trace dict produced by the benchmark runner
                    (keys: fixture_id, tool_calls, final_answer, tokens_in,
                    tokens_out, steps).
        fixture:    One entry from golden_fixtures.json.

    Returns:
        Merged dict with fixture_id, layer, service, incident_type,
        all d1_*/d2_*/d3_*/cost_* sub-scores, overall_pass, and summary string.
    """
    trace = AgentTrace.from_dict(trace_dict)

    d1 = score_d1(trace, fixture)
    d2 = score_d2(trace, fixture)
    d3 = score_d3(trace, fixture)
    cost = score_cost(trace, fixture)

    overall_pass = d1["d1_pass"] and d2["d2_pass"] and d3["d3_pass"]

    summary = (
        f"D1={d1['d1_score']:.2f}({'P' if d1['d1_pass'] else 'F'})  "
        f"D2={d2['d2_score']:.2f}({'P' if d2['d2_pass'] else 'F'})  "
        f"D3={d3['d3_score']:.2f}({'P' if d3['d3_pass'] else 'F'})  "
        f"cost={cost['cost_score']:.2f}  "
        f"{'PASS' if overall_pass else 'FAIL'}"
    )

    return {
        "fixture_id":    fixture["id"],
        "layer":         fixture["layer"],
        "service":       fixture["service"],
        "incident_type": fixture["incident_type"],
        **d1, **d2, **d3, **cost,
        "overall_pass":  overall_pass,
        "summary":       summary,
    }


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

def load_fixtures(path: str) -> list[dict]:
    """Load golden_fixtures.json and return all fixtures as a list.

    Args:
        path: Absolute or cwd-relative path to golden_fixtures.json.

    Returns:
        List of fixture dicts, one per scenario.
    """
    abs_path = path if os.path.isabs(path) else os.path.join(os.getcwd(), path)
    with open(abs_path, encoding="utf-8") as fh:
        return json.load(fh)


def fixtures_by_id(path: str) -> dict[str, dict]:
    """Load fixtures and return a dict keyed by fixture id.

    Args:
        path: Path to golden_fixtures.json (absolute or cwd-relative).

    Returns:
        Dict mapping fixture id (e.g. "FIX-001") to its fixture dict.
    """
    return {f["id"]: f for f in load_fixtures(path)}


def fixtures_by_layer(path: str) -> dict[str, list[dict]]:
    """Load fixtures and group by layer.

    Args:
        path: Path to golden_fixtures.json (absolute or cwd-relative).

    Returns:
        Dict with keys "canonical", "distractor", "edge_case", each mapping
        to a list of fixture dicts in that layer.
    """
    result: dict[str, list[dict]] = {"canonical": [], "distractor": [], "edge_case": []}
    for f in load_fixtures(path):
        result.setdefault(f["layer"], []).append(f)
    return result


# ---------------------------------------------------------------------------
# CLI smoke test
# ---------------------------------------------------------------------------


# ── tracing ───────────────────────────────────────────
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent.parent))   # repo root, so `_shared` resolves when run as a script
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    import sys

    fixtures_path = os.path.join(os.path.dirname(__file__), "golden_fixtures.json")
    fixtures = load_fixtures(fixtures_path)
    print(f"Loaded {len(fixtures)} fixtures from {fixtures_path}")

    # Layers summary
    by_layer = fixtures_by_layer(fixtures_path)
    for layer, fs in by_layer.items():
        print(f"  {layer}: {len(fs)} fixtures")

    # Self-test: score a perfect synthetic trace against FIX-001
    perfect_trace = {
        "fixture_id": "FIX-001",
        "tool_calls": [
            {
                "tool": "classify_incident",
                "args": {"alert": "ALERT: payment-api memory exhausted. Last exit code 137. Severity: P1."},
                "output": {"category": "network", "severity": "P1", "affected_service": "payment-api", "confidence": 0.9}
            },
            {
                "tool": "gather_evidence",
                "args": {"service": "payment-api", "category": "network"},
                "output": {}
            },
            {
                "tool": "lookup_runbook",
                "args": {"category": "network", "service": "payment-api"},
                "output": {}
            }
        ],
        "final_answer": (
            "FINAL_ANSWER: Root cause — OOM kill (exit code 137). Payment-api process exceeded memory limit. "
            "GC overhead indicates heap at 98% utilisation. Connection pool at 498/500 is a symptom. "
            "Evidence: OOM Kill in logs, GC overhead limit reached, heap near-full. "
            "Fix: increase container memory limit, tune heap size, reduce connection pool size."
        ),
        "tokens_in":  1800,
        "tokens_out": 300,
        "steps": 3
    }

    fix001 = fixtures_by_id(fixtures_path)["FIX-001"]
    result = score_fixture(perfect_trace, fix001)
    print(f"\nSelf-test against FIX-001 (perfect trace):")
    print(f"  {result['summary']}")
    assert result["overall_pass"], f"Self-test failed: {result}"
    print("  Self-test PASSED")

    # Degraded trace — wrong gather_evidence category, calling forbidden check_deploy_history
    degraded_trace = {
        "fixture_id": "FIX-001",
        "tool_calls": [
            {
                "tool": "classify_incident",
                "args": {"alert": "ALERT: payment-api memory exhausted. Last exit code 137. Severity: P1."},
                "output": {}
            },
            {
                "tool": "gather_evidence",
                "args": {"service": "payment-api", "category": "deployment"},  # wrong category
                "output": {}
            },
            {
                "tool": "check_deploy_history",  # forbidden
                "args": {"service": "payment-api"},
                "output": {}
            },
            {
                "tool": "lookup_runbook",
                "args": {"category": "network", "service": "payment-api"},
                "output": {}
            }
        ],
        "final_answer": "FINAL_ANSWER: Looks like a network partition. Restart the service.",
        "tokens_in": 2500,
        "tokens_out": 150,
        "steps": 4
    }

    result2 = score_fixture(degraded_trace, fix001)
    print(f"\nSelf-test against FIX-001 (degraded trace — wrong params + forbidden call):")
    print(f"  {result2['summary']}")
    assert not result2["overall_pass"], "Degraded trace should not pass"
    print("  Degraded trace correctly FAILED")

    if len(sys.argv) > 1 and sys.argv[1] == "--verbose":
        import pprint
        print("\nFull result (perfect):")
        pprint.pprint(result)
        print("\nFull result (degraded):")
        pprint.pprint(result2)
