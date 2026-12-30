"""
agent.py — S4: prompt caching, keeping the start of the prompt unchanged (hand-built, Ollama).

Ollama keeps the last prompt it read. If the next prompt starts the same way, it
only reads what is new. One changing line at the top throws that away, and the
whole prompt is read again.

The same content is sent three ways:
  stable       instructions + reference, the alert in the user message
  stamp_first  a changing request line at the top of the system prompt
  stamp_last   the same line moved to the end of the system prompt

Only prompt reading time is measured. Ollama reports the same prompt token count
whether or not it reused the prefix, so tokens do not show the effect, and a
local model has no price per token. Cloud providers bill cached tokens at a
lower rate; this example does not measure that.

The native /api/chat endpoint is used because it returns prompt_eval_duration.
The OpenAI-compatible endpoint does not.

Pattern  : Prompt Caching (stable, append-only prefix)
Step     : S4
Framework: hand-built (standard library only)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ main()
          ├─ reference_pack()                  → runbooks, deploys, logs as text
          ├─ measure(model, layout, alerts)    → one call per alert
          │       └─ chat(model, system, user) → tokens and prompt time
          ├─ summarise(rows)                   → median of calls 2..N per layout
          └─ save(rows, summary)               → results/prompt_caching.md and .json

Usage:
    python agent.py                        # 5 calls per layout
    python agent.py --calls 8
    python agent.py --model llama3.1:8b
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
import statistics
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

# ── path setup ────────────────────────────────────────
LAB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB))

# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config  # noqa: E402
logging_config.setup()

from _shared.fixtures.incident_store import DEPLOY_HISTORY, LOGS, RUNBOOKS  # noqa: E402
from _shared.fixtures.scoring_rubric import load_fixtures  # noqa: E402
from _shared.llm.ollama_client import OLLAMA_BASE_URL, REASON_MODEL  # noqa: E402
from _shared.observability.tracer import Tracer  # noqa: E402

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s4.prompt-caching")

CHAT_URL = OLLAMA_BASE_URL.removesuffix("/v1") + "/api/chat"
FIXTURES = LAB / "_shared" / "fixtures" / "golden_fixtures.json"
RESULTS  = LAB / "results"
LAYOUTS  = ("stable", "stamp_first", "stamp_last")

INSTRUCTIONS = (
    "You are an incident investigator. Use the reference material below. "
    "Name the most likely root cause in one sentence."
)


# ── prompt ────────────────────────────────────────────

def reference_pack() -> str:
    """The large, unchanging part of the prompt: runbooks, deploy history and logs."""
    return "\n\n".join(
        f"## {title}\n{json.dumps(data, indent=1)}"
        for title, data in (("Runbooks", RUNBOOKS), ("Deploy history", DEPLOY_HISTORY), ("Logs", LOGS))
    )


def system_prompt(layout: str, stamp: str) -> str:
    """Build the system prompt. Only the position of the changing line differs."""
    body = f"{INSTRUCTIONS}\n\n{reference_pack()}"
    if layout == "stamp_first":
        return f"Request {stamp}\n\n{body}"
    if layout == "stamp_last":
        return f"{body}\n\nRequest {stamp}"
    return body


# ── one call ──────────────────────────────────────────

def chat(model: str, system: str, user: str) -> dict:
    """Send one request and return the prompt token count and reading time."""
    body = json.dumps({
        "model": model, "stream": False, "keep_alive": "10m",
        "options": {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_predict": 40},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }).encode()
    request = urllib.request.Request(CHAT_URL, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=600) as response:
        reply = json.load(response)
    return {
        "prompt_tokens": reply.get("prompt_eval_count", 0),
        "prompt_seconds": round(reply.get("prompt_eval_duration", 0) / 1e9, 3),
        "total_seconds": round(reply.get("total_duration", 0) / 1e9, 3),
    }


# ── measurement ───────────────────────────────────────

def measure(model: str, layout: str, alerts: list[str], tracer: Tracer) -> list[dict]:
    """Send one request per alert using one layout."""
    rows = []
    for number, alert in enumerate(alerts, 1):
        with tracer.span(f"{layout}_{number}") as span:
            row = {"layout": layout, "call": number,
                   **chat(model, system_prompt(layout, str(time.time_ns())), alert)}
            span.set("prompt_seconds", row["prompt_seconds"])
        log.info("%-11s call %d  %4d tokens  prompt %.2fs", layout, number,
                 row["prompt_tokens"], row["prompt_seconds"])
        rows.append(row)
    return rows


def summarise(rows: list[dict]) -> list[dict]:
    """Median of the calls after the first. The first call has nothing of its own to reuse."""
    summary = []
    for layout in LAYOUTS:
        later = [r for r in rows if r["layout"] == layout and r["call"] > 1]
        summary.append({
            "layout": layout,
            "prompt_tokens": round(statistics.median(r["prompt_tokens"] for r in later)),
            "prompt_seconds": round(statistics.median(r["prompt_seconds"] for r in later), 2),
            "total_seconds": round(statistics.median(r["total_seconds"] for r in later), 2),
        })
    return summary


def save(model: str, rows: list[dict], summary: list[dict]) -> str:
    """Write the results and return the Markdown."""
    calls = max(r["call"] for r in rows)
    lines = [
        "# S4 prompt caching", "",
        f"Model `{model}` (Ollama, temperature 0, seed 7) · {date.today()} · "
        f"{calls} calls per layout, median of calls 2 to {calls}", "",
        "| Layout | Prompt tokens | Prompt reading (s) | Whole call (s) |",
        "|---|---|---|---|",
        *(f"| {s['layout']} | {s['prompt_tokens']:,} | {s['prompt_seconds']} | {s['total_seconds']} |" for s in summary),
        "", "The reply is capped at 40 tokens, so the whole call is mostly the time to start and write a short answer.",
    ]
    report = "\n".join(lines) + "\n"
    RESULTS.mkdir(exist_ok=True)
    stem = "prompt_caching_" + model.replace(":", "_").replace("/", "_")
    (RESULTS / f"{stem}.md").write_text(report)
    (RESULTS / f"{stem}.json").write_text(
        json.dumps({"model": model, "date": str(date.today()), "summary": summary, "calls": rows}, indent=1) + "\n")
    return report


# ── entrypoint ────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Prompt prefix reuse: three layouts of the same content")
    parser.add_argument("--model", default=REASON_MODEL)
    parser.add_argument("--calls", type=int, default=5, help="calls per layout, at least 2")
    args = parser.parse_args()
    if args.calls < 2:
        parser.error("--calls must be at least 2")

    alerts = [f["alert"] for f in load_fixtures(str(FIXTURES))][: args.calls]
    tracer = Tracer()
    rows = [row for layout in LAYOUTS for row in measure(args.model, layout, alerts, tracer)]
    print(save(args.model, rows, summarise(rows)))


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module  # noqa: E402
trace_module(globals())

if __name__ == "__main__":
    main()
