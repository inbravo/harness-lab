"""
agent.py — S3: model-family prompt matrix, a prompt layout chosen per model (hand-built, Ollama).

A matrix is a small table: model → the prompt layout to send it. Here the table
is chosen by measurement, not by guess.

    --build    score every layout on every model using the 8 learning alerts,
               keep the best one per model, write matrix.json
    --compare  on the other 8 alerts, score each model with the shared plain
               prompt and with its own layout from matrix.json

The layouts hold the same sentences and differ only in formatting, so a change
in score comes from the format. A model keeps the plain layout unless another
scores strictly higher.

Pattern  : Model-Family Prompt Matrix
Step     : S3
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ main()
          ├─ build(names)                 [--build]
          │     ├─ run_alerts(backend, render(layout), "learn")
          │     └─ pick(scores)           → best layout per model → matrix.json
          ├─ compare(names)               [--compare]
          │     ├─ run_alerts(..., "test") shared prompt, then the matrix layout
          │     └─ save(rows)             → results/prompt_matrix.md and .json
          └─ investigate(backend, render(matrix[name]), alert)

Usage:
    python agent.py --build
    python agent.py --compare
    python agent.py --backend llama          # one alert with that model's layout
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
from _shared.context.prompt_layouts import LAYOUTS, render  # noqa: E402
from _shared.llm.backends import CONFIG, load_backend, read_config  # noqa: E402

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s3.prompt-matrix")

MATRIX = Path(__file__).resolve().parent / "matrix.json"


# ── matrix ────────────────────────────────────────────

def load_matrix() -> dict:
    """The chosen layouts, or an empty table before --build has run."""
    return json.loads(MATRIX.read_text()) if MATRIX.exists() else {}


def pick(scores: dict[str, float]) -> str:
    """The best layout. Plain wins ties, so a change needs a strictly higher score."""
    best = max(LAYOUTS, key=lambda layout: scores[layout])
    return best if scores[best] > scores["plain"] else "plain"


def build(names: list[str], limit: int | None) -> str:
    """Score each layout on the learning alerts and write the winning table."""
    matrix, lines = {}, ["| Backend | " + " | ".join(LAYOUTS) + " | Chosen |", "|---|" + "---|" * (len(LAYOUTS) + 1)]
    for name in names:
        backend = load_backend(name)
        scores = {layout: summarise(run_alerts(backend, render(layout), "learn", limit))["d1"]
                  for layout in LAYOUTS}
        matrix[name] = {"model": backend.model, "layout": pick(scores), "learn_d1": scores}
        lines.append(f"| {name} | " + " | ".join(f"{scores[x]:.3f}" for x in LAYOUTS) + f" | {matrix[name]['layout']} |")
    MATRIX.write_text(json.dumps(matrix, indent=2) + "\n")
    return "Mean D1 on the learning alerts\n\n" + "\n".join(lines)


# ── comparison ────────────────────────────────────────

def compare(names: list[str], limit: int | None) -> str:
    """Score the shared prompt against each model's own layout on the test alerts."""
    matrix = load_matrix()
    missing = [n for n in names if n not in matrix]
    if missing:
        raise SystemExit(f"no layout for {', '.join(missing)}: run --build first")
    rows = []
    for name in names:
        backend, layout = load_backend(name), matrix[name]["layout"]
        shared = [{**r, "arm": "shared"} for r in run_alerts(backend, render("plain"), "test", limit)]
        # same prompt, seed and temperature: nothing new to run when the matrix chose plain
        own = shared if layout == "plain" else run_alerts(backend, render(layout), "test", limit)
        rows += shared + [{**r, "arm": "matrix"} for r in own]
    return save(rows, names, matrix)


def save(rows: list[dict], names: list[str], matrix: dict) -> str:
    """Write the results and return the Markdown."""
    lines = [
        "# S3 model-family prompt matrix", "",
        f"Ollama, temperature 0, seed 7 · {date.today()} · {len({r['fixture'] for r in rows})} test alerts, "
        "none used to choose the layouts · D1 passes at 0.70", "",
        "## Layout chosen on the 8 learning alerts (mean D1)", "",
        "| Backend | Model | " + " | ".join(LAYOUTS) + " | Chosen |",
        "|---|---|" + "---|" * (len(LAYOUTS) + 1),
        *(f"| {n} | {matrix[n]['model']} | " + " | ".join(f"{matrix[n]['learn_d1'][x]:.3f}" for x in LAYOUTS)
          + f" | {matrix[n]['layout']} |" for n in names),
        "", "## On the test alerts", "",
        "| Backend | Prompt | Answered | D1 passed | Mean D1 | Tool calls | Tokens | Seconds |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name in names:
        for arm in ("shared", "matrix"):
            s = summarise([r for r in rows if r["backend"] == name and r["arm"] == arm])
            label = "shared (plain)" if arm == "shared" else (
                "same as shared" if matrix[name]["layout"] == "plain" else f"own ({matrix[name]['layout']})")
            lines.append(f"| {name} | {label} | {s['answered']}/{s['runs']} | {s['passed']}/{s['runs']} | "
                         f"{s['d1']:.3f} | {s['tool_calls']} | {s['tokens']:,} | {s['seconds']} |")
    report = "\n".join(lines) + "\n"
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "prompt_matrix.md").write_text(report)
    (RESULTS / "prompt_matrix.json").write_text(
        json.dumps({"date": str(date.today()), "matrix": matrix, "runs": rows}, indent=1) + "\n")
    return report


# ── entrypoint ────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Choose and test a prompt layout per model")
    parser.add_argument("alert", nargs="?",
                        default="ALERT: payment-api pod restarted 3 times. Last exit code 137. Severity: P1.")
    parser.add_argument("--backend", help="entry in _shared/llm/backends.json")
    parser.add_argument("--build", action="store_true", help="choose a layout per model on the learning alerts")
    parser.add_argument("--compare", action="store_true", help="shared prompt against the matrix on the test alerts")
    parser.add_argument("--limit", type=int, help="with --build or --compare, only the first N alerts")
    args = parser.parse_args()
    names = read_config(CONFIG)["compare"]

    if args.build:
        print(build(names, args.limit))
    if args.compare:
        print(compare(names, args.limit))
    if args.build or args.compare:
        return

    backend = load_backend(args.backend)
    layout = load_matrix().get(backend.name, {}).get("layout", "plain")
    run = investigate(backend, render(layout), args.alert)
    print(run["answer"] or f"no answer {run['error']}")
    print(f"\nLayout: {layout}  |  Tools: {run['tools_called']}  |  {run['seconds']}s")


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module  # noqa: E402
trace_module(globals())

if __name__ == "__main__":
    main()
