"""
budget.py — BudgetEnforcer context manager for harness-lab step loops. Caps four dimensions simultaneously:
- step count
- wall-clock time
- estimated token cost
- Consecutive tool failures:

The failure cap stop after N consecutive tool errors rather than burning budget on a broken tool path.

Call flow:
    caller
    └─ with BudgetEnforcer(max_steps, max_seconds, max_cost_usd,
                            max_consecutive_failures) as budget
          └─ __enter__()                       → records wall-clock start time
          └─ budget.tick(pt, ct)               → steps + cost; raises BudgetExceeded if cap hit
          └─ budget.record_tool_result(ok)     → resets / increments failure streak;
                                                 raises HardStop after N consecutive failures
          └─ budget.summary                    → {steps, elapsed_s, estimated_cost_usd,
                                                   consecutive_failures}
          └─ __exit__()                        → no-op (cleanup handled by caller)

Usage:
    from _shared.budget import BudgetEnforcer, BudgetExceeded, HardStop
    with BudgetEnforcer(max_steps=25, max_consecutive_failures=2) as budget:
        for step in range(100):
            budget.tick(prompt_tokens=pt, completion_tokens=ct)
            try:
                result = call_tool(...)
                budget.record_tool_result(success=True)
            except Exception:
                budget.record_tool_result(success=False)   # raises HardStop after 2 failures
    print(budget.summary)
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import time
from dataclasses import dataclass, field

# ── cost proxy ────────────────────────────────────────
# $0 real cost on Ollama; useful for relative comparisons and cloud porting.
COST_PER_PROMPT_TOKEN      = 0.000_003   # $3 / 1M tokens (GPT-4o equivalent proxy)
COST_PER_COMPLETION_TOKEN  = 0.000_015   # $15 / 1M tokens


# ── exceptions ────────────────────────────────────────

class BudgetExceeded(Exception):
    """Raised when any budget dimension is exceeded."""


class HardStop(BudgetExceeded):
    """Raised when consecutive tool failures hit max_consecutive_failures.

    Subclasses BudgetExceeded so benchmark.py error handling catches it
    without code changes — a failure streak is a form of budget exhaustion.
    """


# ── enforcer ─────────────────────────────────────────

@dataclass
class BudgetEnforcer:
    """Context manager that enforces step, time, cost, and failure caps on an agent loop.

    Args:
        max_steps:               Maximum loop iterations before raising BudgetExceeded.
        max_seconds:             Wall-clock time cap in seconds.
        max_cost_usd:            Estimated token cost cap in USD (proxy; $0 real on Ollama).
        max_consecutive_failures: Consecutive tool-error cap before raising HardStop.
    """

    max_steps:               int   = 25
    max_seconds:             float = 300.0
    max_cost_usd:            float = 0.50
    max_consecutive_failures: int  = 2

    _steps:                int   = field(default=0,   init=False)
    _start:                float = field(default=0.0, init=False)
    _cost:                 float = field(default=0.0, init=False)
    _consecutive_failures: int   = field(default=0,   init=False)

    def __enter__(self) -> BudgetEnforcer:
        self._start = time.monotonic()
        return self

    def __exit__(self, *_) -> None:
        pass

    def tick(self, prompt_tokens: int = 0, completion_tokens: int = 0) -> None:
        """Record one step and accumulate token cost; raise BudgetExceeded if any cap is hit.

        Args:
            prompt_tokens:     Tokens consumed in the prompt for this step.
            completion_tokens: Tokens produced in the completion for this step.

        Raises:
            BudgetExceeded: When steps, elapsed time, or estimated cost exceeds its cap.
        """
        self._steps += 1
        self._cost  += (
            prompt_tokens     * COST_PER_PROMPT_TOKEN
            + completion_tokens * COST_PER_COMPLETION_TOKEN
        )
        elapsed = time.monotonic() - self._start

        if self._steps > self.max_steps:
            raise BudgetExceeded(f"step cap reached: {self._steps} > {self.max_steps}")
        if elapsed > self.max_seconds:
            raise BudgetExceeded(f"time cap reached: {elapsed:.1f}s > {self.max_seconds}s")
        if self._cost > self.max_cost_usd:
            raise BudgetExceeded(f"cost cap reached: ${self._cost:.4f} > ${self.max_cost_usd}")

    def record_tool_result(self, success: bool) -> None:
        """Record a tool call outcome; raise HardStop after N consecutive failures.

        A successful call resets the failure streak. A failing call increments
        it and raises HardStop once max_consecutive_failures is reached.

        Args:
            success: True if the tool returned a valid result, False on error.

        Raises:
            HardStop: When the consecutive failure streak hits the cap.
        """
        if success:
            self._consecutive_failures = 0
        else:
            self._consecutive_failures += 1
            if self._consecutive_failures >= self.max_consecutive_failures:
                raise HardStop(
                    f"hard stop: {self._consecutive_failures} consecutive tool failures"
                )

    @property
    def summary(self) -> dict:
        """Return a snapshot of steps, elapsed time, estimated cost, and failure streak.

        Returns:
            Dict with keys: steps, elapsed_s, estimated_cost_usd, consecutive_failures.
        """
        return {
            "steps":                self._steps,
            "elapsed_s":            round(time.monotonic() - self._start, 2),
            "estimated_cost_usd":   round(self._cost, 6),
            "consecutive_failures": self._consecutive_failures,
        }
