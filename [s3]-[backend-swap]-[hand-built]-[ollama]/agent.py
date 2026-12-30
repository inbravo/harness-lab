"""
agent.py — S3: backend swap, the same agent on a different model by config (hand-built, Ollama).

The agent code never names a model. _shared/llm/backends.json does, along with
the endpoint and any request field that model needs. --backend picks an entry.

Every model gets the same prompt (the plain layout) and the same tools, so
--compare shows what swapping the model alone changes in quality and cost.
The prompt-matrix example asks the next question: does each model do better
with its own prompt layout?

Pattern  : Backend Swap
Step     : S3
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local); any OpenAI-compatible endpoint can be added

Call flow:
    __main__
    └─ main()
          ├─ load_backend(name)                     → model, client, params
          ├─ investigate(backend, render("plain"), alert)
          └─ compare(names)                          [--compare]
                ├─ run_alerts(backend, system, "test")
                └─ save(rows)                        → results/backend_swap.md and .json

Usage:
    python agent.py                          # default backend, one alert
    python agent.py --backend llama
    python agent.py --backend gemma "ALERT: auth-service returning 401. Severity: P1."
    python agent.py --compare                # every backend in "compare", 8 test alerts each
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
from datetime import date
from pathlib import Path

# ── path setup ────────────────────────────────────────
LAB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB))

# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config  # noqa: E402
logging_config.setup()

from _shared.benchmark.fixture_runs import RESULTS, run_alerts, summarise  # noqa: E402
from _shared.context.investigate_loop import investigate  # noqa: E402
from _shared.context.prompt_layouts import render  # noqa: E402
from _shared.llm.backends import CONFIG, load_backend, read_config  # noqa: E402

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s3.backend-swap")


# ── comparison ────────────────────────────────────────

def compare(names: list[str], config: Path, limit: int | None) -> str:
    """Run the same prompt and alerts on each backend and write the results."""
    rows = []
    for name in names:
        rows += run_alerts(load_backend(name, config), render("plain"), "test", limit)
    return save(rows, names)


def save(rows: list[dict], names: list[str]) -> str:
    """Write the results and return the Markdown."""
    lines = [
        "# S3 backend swap", "",
        f"Same agent, prompt and tools; only the config entry changes · Ollama, temperature 0, seed 7 · "
        f"{date.today()} · {len({r['fixture'] for r in rows})} test alerts · D1 passes at 0.70", "",
        "| Backend | Model | Answered | D1 passed | Mean D1 | Tool calls | Tokens | Seconds |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name in names:
        group = [r for r in rows if r["backend"] == name]
        s = summarise(group)
        lines.append(f"| {name} | {group[0]['model']} | {s['answered']}/{s['runs']} | {s['passed']}/{s['runs']} | "
                     f"{s['d1']:.3f} | {s['tool_calls']} | {s['tokens']:,} | {s['seconds']} |")
    report = "\n".join(lines) + "\n"
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "backend_swap.md").write_text(report)
    (RESULTS / "backend_swap.json").write_text(json.dumps({"date": str(date.today()), "runs": rows}, indent=1) + "\n")
    return report


# ── entrypoint ────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Run one investigator on the model named in a config file")
    parser.add_argument("alert", nargs="?",
                        default="ALERT: payment-api pod restarted 3 times. Last exit code 137. Severity: P1.")
    parser.add_argument("--backend", help="entry in the config (default: its 'default')")
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--compare", action="store_true", help="score every backend on the test alerts")
    parser.add_argument("--limit", type=int, help="with --compare, only the first N alerts")
    args = parser.parse_args()

    if args.compare:
        print(compare(read_config(args.config)["compare"], args.config, args.limit))
        return

    run = investigate(load_backend(args.backend, args.config), render("plain"), args.alert)
    print(run["answer"] or f"no answer {run['error']}")
    print(f"\nTools: {run['tools_called']}  |  Tokens: {run['tokens_in'] + run['tokens_out']:,}  |  {run['seconds']}s")


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module  # noqa: E402
trace_module(globals())

if __name__ == "__main__":
    main()
