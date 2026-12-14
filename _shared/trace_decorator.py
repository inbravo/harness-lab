"""
trace_decorator.py — Entry/exit tracing for every function in harness-lab.

Activate with TRACE=1. Add one line at the bottom of any module (after all
definitions, before the if __name__ == "__main__": guard):

    from trace_decorator import trace_module
    trace_module(globals())

Logs at INFO on the "harness.trace" logger so traces appear on the console
alongside regular pipeline output without any extra config.

Output format:
    INFO  harness.trace  ENTER  pipeline.py         _call          step='classify', budget=<BudgetEnforcer>
    INFO  harness.trace  EXIT   pipeline.py         _call          221 ms
    INFO  harness.trace  EXIT✗  pipeline.py         _call          BudgetExceeded  18 ms

What gets wrapped:
    - Every module-level function defined in that file (not imported ones)
    - Every method on every class defined in that file
    - Both sync (def) and async (async def) functions

What is skipped:
    - __dunder__ functions / methods
    - Functions defined elsewhere (stdlib, third-party) but imported in
    - @contextmanager decorators (inspect sees contextlib internals — acceptable)
    - trace_decorator.py itself (never call trace_module from this file)

Usage:
    TRACE=1 python pipeline.py
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import functools
import inspect
import logging
import os
import time

# ── activation ───────────────────────────────────────
_TRACE = os.getenv("TRACE", "").strip() not in ("", "0", "false", "no")


# ── public API ────────────────────────────────────────

def trace_module(globs: dict) -> None:
    """Wrap every function and class method defined in the calling module.

    Call once at the bottom of a module after all definitions.
    No-op when TRACE is not set or is 0/false/no.

    Args:
        globs: The calling module's globals() dict.
    """
    if not _TRACE:
        return

    module_name = globs.get("__name__", "")
    short_file  = os.path.basename(globs.get("__file__", "?"))

    for name, obj in list(globs.items()):
        if name.startswith("__"):
            continue

        if inspect.isfunction(obj) and obj.__globals__ is globs:
            globs[name] = _wrap(obj, short_file)

        elif inspect.isclass(obj) and obj.__module__ == module_name:
            _wrap_class(obj, short_file)


# ── internals ─────────────────────────────────────────

def _wrap_class(cls, short_file: str) -> None:
    """Wrap all non-dunder methods on a class in-place."""
    for attr_name in list(vars(cls)):
        if attr_name.startswith("__"):
            continue
        method = vars(cls)[attr_name]
        if inspect.isfunction(method):
            setattr(cls, attr_name, _wrap(method, short_file))


def _wrap(fn, short_file: str):
    """Return a logging wrapper (sync or async) around fn."""
    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def _async_wrapper(*args, **kwargs):
            log = logging.getLogger("harness.trace")
            log.info("ENTER  %-22s  %-26s  %s",
                     short_file, fn.__name__, _fmt_args(fn, args, kwargs))
            t0 = time.monotonic()
            try:
                result = await fn(*args, **kwargs)
                log.info("EXIT   %-22s  %-26s  %d ms",
                         short_file, fn.__name__, int((time.monotonic() - t0) * 1000))
                return result
            except Exception as exc:
                log.info("EXIT✗  %-22s  %-26s  %s  %d ms",
                         short_file, fn.__name__,
                         type(exc).__name__, int((time.monotonic() - t0) * 1000))
                raise
        return _async_wrapper
    else:
        @functools.wraps(fn)
        def _sync_wrapper(*args, **kwargs):
            log = logging.getLogger("harness.trace")
            log.info("ENTER  %-22s  %-26s  %s",
                     short_file, fn.__name__, _fmt_args(fn, args, kwargs))
            t0 = time.monotonic()
            try:
                result = fn(*args, **kwargs)
                log.info("EXIT   %-22s  %-26s  %d ms",
                         short_file, fn.__name__, int((time.monotonic() - t0) * 1000))
                return result
            except Exception as exc:
                log.info("EXIT✗  %-22s  %-26s  %s  %d ms",
                         short_file, fn.__name__,
                         type(exc).__name__, int((time.monotonic() - t0) * 1000))
                raise
        return _sync_wrapper


def _fmt_args(fn, args: tuple, kwargs: dict) -> str:
    """Format call arguments as a short, readable string."""
    try:
        sig   = inspect.signature(fn)
        bound = sig.bind(*args, **kwargs)
        bound.apply_defaults()
        parts = []
        for k, v in bound.arguments.items():
            if k == "self":
                parts.append(f"self=<{type(v).__name__}>")
            else:
                parts.append(f"{k}={_repr(v)}")
        return ", ".join(parts)
    except TypeError:
        return repr(args)[:80]


def _repr(value) -> str:
    """Short, safe repr — truncates long values."""
    r = repr(value)
    return r[:60] + "…" if len(r) > 60 else r
