"""
viewer.py — Render a JSONL trace file as an annotated call tree.

Reads the trace written by agent.py and prints a tree like:

  run s2-loop-abc123  (3 steps · 4.2 s)
  ├── step_00  llm_response      234 ms  [reasoning]
  ├── step_01  search_logs       12 ms   keyword=OOM
  ├── step_01  check_metrics     8 ms    service=payment-api
  └── step_02  final_answer      189 ms

Usage:
    python viewer.py                           # latest trace in logs/
    python viewer.py logs/trace_abc123.jsonl   # specific trace file
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from pathlib import Path

LOG_DIR = Path(__file__).parent.parent / "logs"


def _load(path: Path) -> list[dict]:
    events = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return events


def _latest_trace() -> Path | None:
    files = sorted(LOG_DIR.glob("trace_*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def render(path: Path) -> None:
    events = _load(path)
    if not events:
        print(f"No events in {path}")
        return

    start = next((e for e in events if e["event"] == "run_start"), {})
    end   = next((e for e in events if e["event"] in ("final_answer", "max_steps_reached")), {})

    total_steps = end.get("step", "?")
    elapsed     = end.get("elapsed_s", "?")
    alert_short = (start.get("alert", "")[:60] + "…") if len(start.get("alert", "")) > 60 else start.get("alert", "")
    run_id      = start.get("run_id", path.stem)

    print(f"\n  run {run_id}")
    print(f"  alert: {alert_short}")
    if elapsed != "?":
        print(f"  total: {total_steps} steps · {elapsed} s\n")

    # ── group events by step ──────────────────────────
    by_step: dict[int, list[dict]] = {}
    for e in events:
        s = e.get("step", -1)
        by_step.setdefault(s, []).append(e)

    all_steps = sorted(k for k in by_step if k >= 0)
    for i, step in enumerate(all_steps):
        prefix = "└──" if i == len(all_steps) - 1 else "├──"
        for e in by_step[step]:
            ev  = e["event"]
            ms  = e.get("elapsed_ms", "")
            ms_str = f"{ms} ms" if ms != "" else ""

            if ev == "tool_call":
                args_str = ", ".join(f"{k}={v}" for k, v in e.get("args", {}).items())
                result   = e.get("result", {})
                r_str    = f"→ {len(result)} item(s)" if isinstance(result, list) else ""
                print(f"  {prefix} step_{step:02d}  {e['tool']:<22} {ms_str:<10} {args_str} {r_str}")

            elif ev == "llm_response":
                tc = e.get("tool_calls", [])
                content = e.get("content", "")
                note    = f"[reasoning: {content[:40]}…]" if content and not tc else ""
                pt, ct  = e.get("prompt_tokens", 0), e.get("completion_tokens", 0)
                print(f"  {prefix} step_{step:02d}  {'llm_response':<22} {ms_str:<10} {pt}+{ct} tok  {note}")

            elif ev == "final_answer":
                content = e.get("content", "")
                fa_line = next((l for l in content.split("\n") if "FINAL_ANSWER:" in l), content[:60])
                print(f"  {prefix} step_{step:02d}  {'final_answer':<22} {ms_str:<10} {fa_line.strip()[:70]}")

            elif ev == "reasoning":
                snippet = e.get("content", "")[:50]
                print(f"  {prefix} step_{step:02d}  {'reasoning':<22}            {snippet}…")

    if end.get("event") == "max_steps_reached":
        print(f"\n  ✗ max steps reached — no FINAL_ANSWER")
    else:
        content = end.get("content", "")
        lines   = [l for l in content.split("\n") if l.strip()]
        print(f"\n  {'─'*58}")
        for line in lines[:3]:
            print(f"  {line}")
    print()



# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    if len(sys.argv) > 1:
        trace_path = Path(sys.argv[1])
    else:
        trace_path = _latest_trace()
        if trace_path is None:
            print("No trace files found in logs/. Run agent.py first.")
            sys.exit(1)
        print(f"Latest trace: {trace_path.name}")

    render(trace_path)
