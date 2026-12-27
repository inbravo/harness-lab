"""
benchmark.py — harness-lab fixture runner.

Runs the benchmark probe as a subprocess for each selected fixture,
parses the JSONL trace from stdout, scores with scoring_rubric.py,
and reports a results table.

Usage:
    # Run all 16 fixtures against the default probe + server
    python _shared/benchmark/benchmark.py

    # Run only specific fixtures
    python _shared/benchmark/benchmark.py --fixtures FIX-001,FIX-005,FIX-009

    # Run only one layer
    python _shared/benchmark/benchmark.py --layer canonical

    # Custom probe or server
    python _shared/benchmark/benchmark.py --probe /path/to/probe.py --server /path/to/server.py

    # Save full results to JSON
    python _shared/benchmark/benchmark.py --out results/benchmark_run.json

    # Quick dry-run (validate fixtures + config, no LLM calls)
    python _shared/benchmark/benchmark.py --dry-run

Environment:
    ANTHROPIC_API_KEY   Required for probe to call Claude.

Exit codes:
    0  All selected fixtures passed
    1  One or more fixtures failed
    2  Configuration error (missing files, bad args)

Call flow:
    __main__
    └─ main()
          └─ _parse_args()                            → argparse Namespace
          └─ load_fixtures(path)                      → list[dict]
          └─ [filter by --layer / --fixtures]
          └─ for fixture in all_fixtures:
                └─ run_fixture(fixture, probe, server, dry_run)
                      └─ subprocess.run(probe, env=BENCHMARK_*)  → stdout JSONL
                      └─ _parse_trace(fixture_id, stdout)        → trace dict
                      └─ score_fixture(trace_dict, fixture)       → scored result dict
          └─ print_report(results)                   → console table
          └─ [optional] json.dump                    → --out file
"""

# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

# ── paths ─────────────────────────────────────────────
_HERE         = Path(__file__).resolve().parent          # _shared/benchmark/
_ROOT         = _HERE.parent.parent                      # repo root
_FIXTURES_PATH = _HERE.parent / "fixtures" / "golden_fixtures.json"
_DEFAULT_PROBE  = _HERE / "benchmark_probe.py"
_DEFAULT_SERVER = (
    _ROOT
    / "[s3]-[mcp-server]-[fastmcp]-[ollama]"
    / "server.py"
)

# ── scoring rubric ────────────────────────────────────
sys.path.insert(0, str(_ROOT))   # allow `from _shared.fixtures.scoring_rubric`
from _shared.fixtures.scoring_rubric import (   # noqa: E402
    load_fixtures,
    score_fixture,
    THRESHOLDS,
    AgentTrace,
)

# ── timeouts ──────────────────────────────────────────
PROBE_TIMEOUT_S = 120   # max seconds per fixture run


# ── ANSI colours (disabled when not a tty) ────────────
_COLOUR = sys.stdout.isatty()

def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOUR else text

def _green(t: str)  -> str: return _c("32", t)
def _red(t: str)    -> str: return _c("31", t)
def _yellow(t: str) -> str: return _c("33", t)
def _bold(t: str)   -> str: return _c("1",  t)
def _dim(t: str)    -> str: return _c("2",  t)


# ── trace parsing ─────────────────────────────────────

def _parse_trace(fixture_id: str, stdout_text: str) -> dict:
    """Parse JSONL lines from probe stdout into a trace dict.

    Args:
        fixture_id:  Fixture ID string used to populate the trace's fixture_id field.
        stdout_text: Full captured stdout from the probe subprocess.

    Returns:
        Trace dict compatible with AgentTrace.from_dict(), or a dict with
        "_errors" key if the probe emitted error events.
    """
    tool_calls: list[dict] = []
    final_answer            = ""
    total_tokens_in         = 0
    total_tokens_out        = 0
    steps                   = 0
    errors: list[str]       = []

    for raw_line in stdout_text.splitlines():
        line = raw_line.strip()
        if not line.startswith("{"):
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue

        event = rec.get("event")

        if event == "tool_call":
            tool_calls.append({
                "tool":   rec.get("tool", ""),
                "args":   rec.get("args", {}),
                "output": rec.get("output", {}),
            })

        elif event == "final_answer":
            final_answer = rec.get("text", "")

        elif event == "run_complete":
            total_tokens_in  = rec.get("total_tokens_in",  0)
            total_tokens_out = rec.get("total_tokens_out", 0)
            steps            = rec.get("steps", len(tool_calls))

        elif event == "error":
            errors.append(rec.get("message", "unknown error"))

    if errors:
        return {"_errors": errors, "fixture_id": fixture_id}

    return {
        "fixture_id":   fixture_id,
        "tool_calls":   tool_calls,
        "final_answer": final_answer,
        "tokens_in":    total_tokens_in,
        "tokens_out":   total_tokens_out,
        "steps":        steps or len(tool_calls),
    }


# ── run one fixture ───────────────────────────────────

def run_fixture(
    fixture: dict,
    probe: Path,
    server: Path,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Invoke the probe as a subprocess for one fixture and return scored results.

    Args:
        fixture:  One fixture dict from golden_fixtures.json.
        probe:    Path to the probe script (benchmark_probe.py or variant).
        server:   Path to the MCP server.py script.
        dry_run:  When True, skip LLM calls and return a dry-run placeholder.

    Returns:
        Result dict with d1/d2/d3/cost scores and overall_pass, or an error
        dict with "_error" key if the probe failed or timed out.
    """
    fid   = fixture["id"]
    alert = fixture["alert"]

    if dry_run:
        return {
            "fixture_id":    fid,
            "layer":         fixture["layer"],
            "service":       fixture["service"],
            "incident_type": fixture["incident_type"],
            "dry_run":       True,
            "summary":       f"DRY-RUN  {fid}  {fixture['layer']}",
        }

    env = {
        **os.environ,
        "BENCHMARK_ALERT":   alert,
        "BENCHMARK_FIXTURE": fid,
        "BENCHMARK_SERVER":  str(server),
    }

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, str(probe)],
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT_S,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {
            "fixture_id": fid,
            "layer":      fixture["layer"],
            "service":    fixture["service"],
            "incident_type": fixture["incident_type"],
            "_error":     f"probe timed out after {PROBE_TIMEOUT_S}s",
            "overall_pass": False,
            "summary":    f"D1=---  D2=---  D3=---  cost=---  TIMEOUT",
        }
    elapsed = time.monotonic() - t0

    trace_dict = _parse_trace(fid, proc.stdout)

    # probe returned an error event or non-zero exit
    if "_errors" in trace_dict or (proc.returncode != 0 and not trace_dict.get("tool_calls")):
        errors = trace_dict.get("_errors") or [f"exit code {proc.returncode}"]
        # surface first 500 chars of stderr for diagnosis
        stderr_excerpt = proc.stderr.strip()[:500] if proc.stderr else ""
        return {
            "fixture_id":    fid,
            "layer":         fixture["layer"],
            "service":       fixture["service"],
            "incident_type": fixture["incident_type"],
            "_error":        "; ".join(errors),
            "_stderr":       stderr_excerpt,
            "overall_pass":  False,
            "summary":       f"D1=---  D2=---  D3=---  cost=---  ERROR",
        }

    result = score_fixture(trace_dict, fixture)
    result["_elapsed_s"] = round(elapsed, 1)
    result["_stderr_lines"] = proc.stderr.count("\n") if proc.stderr else 0
    return result


# ── reporting ─────────────────────────────────────────

_LAYER_ORDER = ["canonical", "distractor", "edge_case"]


def _layer_label(layer: str) -> str:
    labels = {"canonical": "canonical", "distractor": "distractor", "edge_case": "edge-case"}
    return labels.get(layer, layer)


def print_report(results: list[dict]) -> None:
    """Print a formatted benchmark results table to stdout, grouped by layer.

    Args:
        results: List of result dicts from run_fixture(), one per fixture.
    """
    passed = sum(1 for r in results if r.get("overall_pass"))
    total  = len(results)

    print()
    print(_bold("── Benchmark Results ─────────────────────────────────────────────"))

    # group by layer
    by_layer: dict[str, list[dict]] = {k: [] for k in _LAYER_ORDER}
    for r in results:
        by_layer.setdefault(r.get("layer", "?"), []).append(r)

    for layer in _LAYER_ORDER:
        group = by_layer.get(layer, [])
        if not group:
            continue
        layer_pass = sum(1 for r in group if r.get("overall_pass"))
        print(f"\n{_bold(_layer_label(layer).upper())}  {layer_pass}/{len(group)} passed")
        print(f"  {'ID':<10}  {'Service':<22}  {'D1':>5}  {'D2':>5}  {'D3':>5}  {'Cost':>5}  Status")
        print(f"  {'─'*10}  {'─'*22}  {'─'*5}  {'─'*5}  {'─'*5}  {'─'*5}  {'─'*6}")
        for r in group:
            status = _green("PASS") if r.get("overall_pass") else _red("FAIL")
            if r.get("dry_run"):
                status = _yellow("DRY")
            if "_error" in r:
                status = _red("ERR ")
            d1   = f"{r['d1_score']:.2f}"   if "d1_score"   in r else "  ---"
            d2   = f"{r['d2_score']:.2f}"   if "d2_score"   in r else "  ---"
            d3   = f"{r['d3_score']:.2f}"   if "d3_score"   in r else "  ---"
            cost = f"{r['cost_score']:.2f}" if "cost_score" in r else "  ---"
            svc  = r.get("service", "?")
            inc  = r.get("incident_type", "")
            label = f"{svc}/{inc}"[:22]
            elapsed = f"  {r['_elapsed_s']}s" if "_elapsed_s" in r else ""
            print(f"  {r['fixture_id']:<10}  {label:<22}  {d1:>5}  {d2:>5}  {d3:>5}  {cost:>5}  {status}{elapsed}")

    # dimension aggregate
    scored = [r for r in results if "d1_score" in r]
    if scored:
        avg_d1   = sum(r["d1_score"]   for r in scored) / len(scored)
        avg_d2   = sum(r["d2_score"]   for r in scored) / len(scored)
        avg_d3   = sum(r["d3_score"]   for r in scored) / len(scored)
        avg_cost = sum(r["cost_score"] for r in scored) / len(scored)
        print()
        print(_bold("── Aggregate ──────────────────────────────────────────────────────"))
        print(f"  Fixtures run:    {total}")
        print(f"  Overall pass:    {passed}/{total}  ({100*passed//total if total else 0}%)")
        threshold_line = "  Thresholds:      " + "  ".join(
            f"{k}≥{v:.2f}" for k, v in THRESHOLDS.items()
        )
        print(threshold_line)
        print(f"  Avg D1 (task):   {avg_d1:.3f}  {'✓' if avg_d1 >= THRESHOLDS['D1'] else '✗'}")
        print(f"  Avg D2 (select): {avg_d2:.3f}  {'✓' if avg_d2 >= THRESHOLDS['D2'] else '✗'}")
        print(f"  Avg D3 (params): {avg_d3:.3f}  {'✓' if avg_d3 >= THRESHOLDS['D3'] else '✗'}")
        print(f"  Avg cost:        {avg_cost:.3f}")
    print()


# ── arg parsing ───────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="harness-lab benchmark runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--fixtures", default="all",
                   help="Comma-separated fixture IDs (FIX-001,FIX-002) or 'all' (default)")
    p.add_argument("--layer",    default=None,
                   choices=["canonical", "distractor", "edge_case"],
                   help="Run only fixtures in this layer")
    p.add_argument("--probe",    default=str(_DEFAULT_PROBE),
                   help="Path to benchmark_probe.py")
    p.add_argument("--server",   default=str(_DEFAULT_SERVER),
                   help="Path to MCP server.py")
    p.add_argument("--out",      default=None,
                   help="Write full JSON results to this path")
    p.add_argument("--dry-run",  action="store_true",
                   help="Validate config and fixture set without making LLM calls")
    p.add_argument("--timeout",  type=int, default=PROBE_TIMEOUT_S,
                   help=f"Seconds per fixture (default {PROBE_TIMEOUT_S})")
    return p.parse_args()


# ── entry point ───────────────────────────────────────

def main() -> int:
    """Parse CLI args, run selected fixtures, print report, and return exit code.

    Returns:
        0 if all fixtures passed, 1 if any failed, 2 on configuration error.
    """
    global PROBE_TIMEOUT_S

    args   = _parse_args()
    probe  = Path(args.probe)
    server = Path(args.server)
    PROBE_TIMEOUT_S = args.timeout

    # ── preflight checks ──────────────────────────────
    errors: list[str] = []
    if not _FIXTURES_PATH.exists():
        errors.append(f"fixtures file not found: {_FIXTURES_PATH}")
    if not probe.exists():
        errors.append(f"probe not found: {probe}")
    if not server.exists() and not args.dry_run:
        errors.append(f"server not found: {server}")
    # API key check only applies to the Anthropic probe, not Ollama variants
    _needs_anthropic = "ollama" not in probe.name.lower()
    if not args.dry_run and _needs_anthropic and not os.getenv("ANTHROPIC_API_KEY"):
        errors.append("ANTHROPIC_API_KEY is not set (required for probe)")

    if errors:
        for e in errors:
            print(f"[error] {e}", file=sys.stderr)
        return 2

    # ── load and filter fixtures ──────────────────────
    all_fixtures = load_fixtures(str(_FIXTURES_PATH))

    if args.layer:
        all_fixtures = [f for f in all_fixtures if f["layer"] == args.layer]

    if args.fixtures != "all":
        ids = {fid.strip() for fid in args.fixtures.split(",")}
        all_fixtures = [f for f in all_fixtures if f["id"] in ids]
        missing = ids - {f["id"] for f in all_fixtures}
        if missing:
            print(f"[warn] unknown fixture IDs: {', '.join(sorted(missing))}", file=sys.stderr)

    if not all_fixtures:
        print("[error] no fixtures selected", file=sys.stderr)
        return 2

    # ── header ────────────────────────────────────────
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    print(_bold(f"\nharness-lab benchmark  {ts}"))
    print(f"  probe:    {probe}")
    print(f"  server:   {server}")
    print(f"  fixtures: {len(all_fixtures)} selected")
    print(f"  timeout:  {PROBE_TIMEOUT_S}s per fixture")
    if args.dry_run:
        print(_yellow("  mode:     DRY RUN — no LLM calls"))
    print()

    # ── run ───────────────────────────────────────────
    results: list[dict] = []
    for i, fixture in enumerate(all_fixtures, start=1):
        fid = fixture["id"]
        print(f"  [{i:02d}/{len(all_fixtures):02d}]  {fid}  {fixture['layer']}  {fixture['service']}", end="", flush=True)
        result = run_fixture(fixture, probe, server, dry_run=args.dry_run)
        results.append(result)

        if result.get("dry_run"):
            print(f"  → {_yellow('skip')}")
        elif "_error" in result:
            print(f"  → {_red('ERR')}  {result['_error'][:60]}")
        else:
            status = _green("PASS") if result.get("overall_pass") else _red("FAIL")
            d1 = result.get("d1_score", 0.0)
            d2 = result.get("d2_score", 0.0)
            d3 = result.get("d3_score", 0.0)
            elapsed = result.get("_elapsed_s", 0)
            print(f"  → {status}  D1={d1:.2f} D2={d2:.2f} D3={d3:.2f}  {elapsed}s")

    # ── report ────────────────────────────────────────
    print_report(results)

    # ── optional JSON output ──────────────────────────
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w") as f:
            json.dump({
                "run_at":    ts,
                "probe":     str(probe),
                "server":    str(server),
                "fixtures":  len(results),
                "passed":    sum(1 for r in results if r.get("overall_pass")),
                "results":   results,
                "thresholds": THRESHOLDS,
            }, f, indent=2)
        print(f"Results written to: {out_path}")

    # ── exit code: 0 if all passed, 1 if any failed ──
    any_failed = any(not r.get("overall_pass") for r in results if not r.get("dry_run"))
    return 1 if any_failed else 0



# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    sys.exit(main())
