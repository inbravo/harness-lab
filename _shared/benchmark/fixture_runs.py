"""
fixture_runs.py — score investigator runs on the golden alerts and average them.

The alerts are split in two so that anything chosen on one half is judged on the
other: "learn" is the 8 canonical alerts, "test" is the 8 distractor and
edge-case alerts.

Quality is D1 (task completion) from scoring_rubric.py, which counts expected
keywords in the answer. Cost is model calls, tokens and seconds.

Usage:
    from _shared.benchmark.fixture_runs import alerts, run_alerts, summarise

Call flow:
    alerts(group)                        → the fixtures of that half
    run_alerts(backend, system, group)   → one scored row per alert
    └─ investigate(...) then score_d1(...)
    summarise(rows)                      → the average of those rows
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import logging
from pathlib import Path

from _shared.context.investigate_loop import investigate
from _shared.fixtures.scoring_rubric import AgentTrace, load_fixtures, score_d1
from _shared.llm.backends import Backend

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.benchmark.fixture-runs")

LAB      = Path(__file__).resolve().parents[2]
FIXTURES = LAB / "_shared" / "fixtures" / "golden_fixtures.json"
RESULTS  = LAB / "results"


# ── runs ──────────────────────────────────────────────

def alerts(group: str, limit: int | None = None) -> list[dict]:
    """The golden fixtures of one half: "learn" or "test"."""
    fixtures = load_fixtures(str(FIXTURES))
    wanted = [f for f in fixtures if (f["layer"] == "canonical") == (group == "learn")]
    return wanted[:limit]


def warm_up(backend: Backend) -> None:
    """Load the model before timing, so the first alert does not pay for it."""
    backend.client.chat.completions.create(
        model=backend.model, messages=[{"role": "user", "content": "ready?"}],
        max_tokens=5, extra_body=backend.params or None)


def run_alerts(backend: Backend, system: str, group: str, limit: int | None = None) -> list[dict]:
    """Investigate every alert of one half and score each answer."""
    warm_up(backend)
    rows = []
    for fixture in alerts(group, limit):
        run = investigate(backend, system, fixture["alert"])
        d1 = score_d1(AgentTrace(fixture["id"], [], run["answer"]), fixture)
        rows.append({
            "backend": backend.name, "model": backend.model, "fixture": fixture["id"],
            "answered": bool(run["answer"]), "d1": d1["d1_score"], "d1_pass": d1["d1_pass"],
            "calls": run["calls"], "tool_calls": len(run["tools_called"]),
            "tokens": run["tokens_in"] + run["tokens_out"], "seconds": run["seconds"],
            "error": run["error"], "answer": run["answer"],
        })
        log.info("%s %s D1=%.2f %.0fs", backend.name, fixture["id"], d1["d1_score"], run["seconds"])
    return rows


def summarise(rows: list[dict]) -> dict:
    """Average quality and cost over some rows."""
    n = len(rows)
    return {
        "runs": n,
        "answered": sum(r["answered"] for r in rows),
        "passed": sum(r["d1_pass"] for r in rows),
        "d1": round(sum(r["d1"] for r in rows) / n, 3),
        "tool_calls": round(sum(r["tool_calls"] for r in rows) / n, 1),
        "tokens": round(sum(r["tokens"] for r in rows) / n),
        "seconds": round(sum(r["seconds"] for r in rows) / n, 1),
    }


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module  # noqa: E402
trace_module(globals())
