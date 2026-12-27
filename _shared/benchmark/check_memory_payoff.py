"""
check_memory_payoff.py — does S4 memory earn its cost?

Runs the episodic and semantic memory agents on the same golden alerts with
memory off and then on, and compares answer quality with what each run cost.

    Learn  the episodic agent answers the 8 canonical alerts, memory off. Those
           answers, right or wrong, are what it remembers.
    Test   both agents answer the 8 distractor and edge-case alerts, off and on.
           The episodic memory is reset before every run, so test alerts never
           learn from each other.

Quality is D1 (task completion) from scoring_rubric.py. Cost is model calls,
tokens, tool calls and seconds. Temperature 0 and a fixed seed. Memory lives in
a temporary folder, so logs/episodes.db is not touched.

Usage:
    python _shared/benchmark/check_memory_payoff.py
    python _shared/benchmark/check_memory_payoff.py --limit 2          # quick try
    python _shared/benchmark/check_memory_payoff.py --agents episodic
    OLLAMA_REASON_MODEL=qwen3.5:9b python _shared/benchmark/check_memory_payoff.py

Writes results/memory_payoff.json and results/memory_payoff.md.

Call flow:
    __main__
    └─ main()
          ├─ load_agent(name)                    → the agent module, metered
          ├─ run_one(agent, fixture, use_memory) → score and cost of one run
          │       └─ score_d1(trace, fixture)
          ├─ summarise(rows)                     → one line per agent and arm
          └─ write_report(rows, meta)
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import shutil
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

# ── path setup ────────────────────────────────────────
LAB = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(LAB))

from _shared.fixtures.scoring_rubric import THRESHOLDS, AgentTrace, load_fixtures, score_d1  # noqa: E402

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.benchmark.memory-payoff")

FIXTURES = LAB / "_shared" / "fixtures" / "golden_fixtures.json"
RESULTS  = LAB / "results"
FOLDERS  = {"episodic": "[episodic-memory]", "semantic": "[semantic-memory]"}


# ── agents ────────────────────────────────────────────

def load_agent(name: str, store: Path):
    """Load an S4 agent, point its memory at the temporary folder and count its model calls."""
    folder = next(p for p in LAB.iterdir() if p.name.startswith("[s4]") and FOLDERS[name] in p.name)
    spec = importlib.util.spec_from_file_location(f"{name}_agent", folder / "agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.DB_PATH = store / "episodes.db" if name == "episodic" else str(store / "chromadb")
    module.used = {"calls": 0, "tokens_in": 0, "tokens_out": 0}
    create = module.client.chat.completions.create

    def metered(*args, **kwargs):
        response = create(*args, temperature=0, seed=7, **kwargs)
        module.used["calls"] += 1
        if response.usage:
            module.used["tokens_in"] += response.usage.prompt_tokens
            module.used["tokens_out"] += response.usage.completion_tokens
        return response

    module.client.chat.completions.create = metered
    return module


# ── one run ───────────────────────────────────────────

def run_one(name: str, module, fixture: dict, use_memory: bool) -> dict:
    """Run one agent on one alert and return its score and cost."""
    module.used.update(calls=0, tokens_in=0, tokens_out=0)
    started = time.time()
    try:
        out = module.run(fixture["alert"], use_memory=use_memory)
    except Exception as error:  # one failed run must not lose the rest
        log.error("%s %s failed: %s", name, fixture["id"], error)
        out = {"error": str(error), "tools_called": []}
    answer = out.get("result", "")
    d1 = score_d1(AgentTrace(fixture["id"], [], answer), fixture)
    return {
        "agent": name, "memory": "on" if use_memory else "off",
        "fixture": fixture["id"], "layer": fixture["layer"], "incident": fixture["incident_type"],
        "answered": bool(answer), "d1": d1["d1_score"], "d1_pass": d1["d1_pass"],
        "root_cause": d1["d1_rc_coverage"],
        **module.used, "tool_calls": len(out.get("tools_called", [])),
        "seconds": round(time.time() - started, 1),
        "recalled": out.get("past_episodes_used", out.get("retrieved_runbook")),
        "answer": answer,
    }


# ── report ────────────────────────────────────────────

def summarise(rows: list[dict]) -> list[dict]:
    """Average quality and cost for each agent with memory off and on."""
    summary = []
    for name in FOLDERS:
        for memory in ("off", "on"):
            group = [r for r in rows if r["agent"] == name and r["memory"] == memory]
            if not group:
                continue
            n = len(group)
            summary.append({
                "agent": name, "memory": memory, "runs": n,
                "answered": sum(r["answered"] for r in group),
                "passed": sum(r["d1_pass"] for r in group),
                **{k: round(sum(r[k] for r in group) / n, 3) for k in ("d1", "root_cause")},
                **{k: round(sum(r[k] for r in group) / n, 1) for k in ("calls", "tool_calls", "seconds")},
                "tokens": round(sum(r["tokens_in"] + r["tokens_out"] for r in group) / n),
            })
    return summary


def write_report(test: list[dict], learn: list[dict], model: str) -> str:
    """Write the JSON and Markdown results and return the Markdown."""
    summary = summarise(test)
    lines = [
        "# S4 memory payoff", "",
        f"Model `{model}` (Ollama, temperature 0, seed 7) · {date.today()} · "
        f"{len({r['fixture'] for r in test})} test alerts · D1 passes at {THRESHOLDS['D1']:.2f}", "",
        "| Agent | Memory | Answered | D1 passed | Mean D1 | Root cause | Model calls | Tool calls | Tokens | Seconds |",
        "|---|---|---|---|---|---|---|---|---|---|",
        *(f"| {s['agent']} | {s['memory']} | {s['answered']}/{s['runs']} | {s['passed']}/{s['runs']} | {s['d1']:.3f} | "
          f"{s['root_cause']:.2f} | {s['calls']} | {s['tool_calls']} | {s['tokens']:,} | {s['seconds']} |"
          for s in summary),
        "", "## Each alert", "",
        "| Agent | Alert | Incident | D1 off | D1 on | Tokens off | Tokens on | Recalled when on |",
        "|---|---|---|---|---|---|---|---|",
    ]
    on = {(r["agent"], r["fixture"]): r for r in test if r["memory"] == "on"}
    for r in (r for r in test if r["memory"] == "off"):
        other = on.get((r["agent"], r["fixture"]))
        if other:
            lines.append(f"| {r['agent']} | {r['fixture']} ({r['layer']}) | {r['incident']} | {r['d1']:.2f} | "
                         f"{other['d1']:.2f} | {r['tokens_in'] + r['tokens_out']:,} | "
                         f"{other['tokens_in'] + other['tokens_out']:,} | {other['recalled']} |")
    if learn:
        lines += ["", f"Learning set (episodic, memory off): {sum(r['d1_pass'] for r in learn)}/{len(learn)} "
                      f"passed, mean D1 {sum(r['d1'] for r in learn) / len(learn):.3f}. "
                      "These answers are what the episodic agent remembered."]
    report = "\n".join(lines) + "\n"
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "memory_payoff.json").write_text(
        json.dumps({"model": model, "date": str(date.today()), "summary": summary, "test": test, "learn": learn}, indent=1) + "\n")
    (RESULTS / "memory_payoff.md").write_text(report)
    return report


# ── entrypoint ────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="S4 memory off and on, quality and cost")
    parser.add_argument("--agents", nargs="+", choices=list(FOLDERS), default=list(FOLDERS))
    parser.add_argument("--limit", type=int, help="use only the first N learning and N test alerts")
    args = parser.parse_args()

    fixtures = load_fixtures(str(FIXTURES))
    canonical = [f for f in fixtures if f["layer"] == "canonical"][: args.limit]
    held_out = [f for f in fixtures if f["layer"] != "canonical"][: args.limit]

    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp)
        agents = {name: load_agent(name, store) for name in args.agents}
        learn, test = [], []

        if "episodic" in agents:
            for f in canonical:
                learn.append(run_one("episodic", agents["episodic"], f, use_memory=False))
                log.info("learn %s D1=%.2f", f["id"], learn[-1]["d1"])
            db, learned = store / "episodes.db", store / "learned.db"
            shutil.copy(db, learned)

        for name, module in agents.items():
            for f in held_out:
                for use_memory in (False, True):
                    if name == "episodic":
                        shutil.copy(learned, db)
                    test.append(run_one(name, module, f, use_memory))
                    log.info("test %s %s memory=%s D1=%.2f", name, f["id"], use_memory, test[-1]["d1"])

        model = next(iter(agents.values())).REASON_MODEL
        print(write_report(test, learn, model))


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module  # noqa: E402
trace_module(globals())

if __name__ == "__main__":
    main()
