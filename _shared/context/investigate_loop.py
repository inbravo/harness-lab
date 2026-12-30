"""
investigate_loop.py — the ReAct loop shared by examples that change only the model or the prompt.

The backend swap and prompt matrix examples must run exactly the same agent, so
that a difference in result comes from the model or the prompt. That agent is here.

Usage:
    from _shared.context.investigate_loop import investigate
    run = investigate(load_backend("qwen"), render("plain"), "ALERT: ...")
    run["answer"], run["tools_called"], run["tokens_in"], run["seconds"]

Call flow:
    investigate(backend, system, alert)
    └─ for step in range(max_steps):                  [ReAct loop]
          ├─ backend.client.chat.completions.create(messages, tools)
          ├─ safe_tool_call(...)                       (shared evidence tools)
          ├─ six calls, a repeat or an empty reply → ask for the answer, no tools
          └─ answer → return
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import json
import logging
import time

from _shared.context.budget import BudgetEnforcer
from _shared.context.finish_rule import FINISH_PROMPT, MAX_TOOL_CALLS
from _shared.fixtures.evidence_tools import DISPATCH, TOOLS
from _shared.llm.backends import Backend
from _shared.llm.safe_tool_call import safe_tool_call
from _shared.observability.tracer import Tracer

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.context.investigate-loop")

MAX_STEPS = 25


# ── loop ──────────────────────────────────────────────

def investigate(backend: Backend, system: str, alert: str, max_steps: int = MAX_STEPS) -> dict:
    """
    Investigate one alert.

    Args:
        backend:   model, client and request fields
        system:    system prompt
        alert:     the alert text
        max_steps: most model calls, never above MAX_STEPS
    Returns:
        dict: answer ("" if none), error, tools_called, calls, tokens_in,
              tokens_out, seconds
    """
    max_steps = min(max_steps, MAX_STEPS)
    tracer = Tracer()
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Investigate this alert: {alert}"},
    ]
    run = {"answer": "", "error": "", "tools_called": [], "calls": 0, "tokens_in": 0, "tokens_out": 0}
    seen: set[str] = set()
    finishing = False
    started = time.time()

    try:
        with BudgetEnforcer(max_steps=max_steps, max_seconds=900) as budget:
            for step in range(max_steps):
                offer = {} if finishing else {"tools": TOOLS, "tool_choice": "auto"}
                with tracer.span(f"step_{step}") as span:
                    response = backend.client.chat.completions.create(
                        model=backend.model, messages=messages, temperature=0, seed=7,
                        extra_body=backend.params or None, **offer)
                    usage = response.usage
                    used = (usage.prompt_tokens, usage.completion_tokens) if usage else (0, 0)
                    span.set("tokens", used)
                run["calls"] += 1
                run["tokens_in"] += used[0]
                run["tokens_out"] += used[1]
                budget.tick(*used)
                message = response.choices[0].message

                if message.tool_calls and not finishing:
                    messages.append(message)
                    repeats = 0
                    for call in message.tool_calls:
                        name, raw = call.function.name, call.function.arguments
                        run["tools_called"].append(name)
                        repeats += f"{name} {raw}" in seen
                        seen.add(f"{name} {raw}")
                        try:
                            args = json.loads(raw)
                        except json.JSONDecodeError:
                            args = {}
                        result = safe_tool_call(name, args, TOOLS, lambda: DISPATCH[name](**args))
                        log.info("step %02d  %s", step + 1, name)
                        messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
                    if repeats == len(message.tool_calls) or len(run["tools_called"]) >= MAX_TOOL_CALLS:
                        finishing = True
                        messages.append({"role": "user", "content": FINISH_PROMPT})
                    continue

                if message.content and (finishing or "FINAL_ANSWER" in message.content):
                    run["answer"] = message.content
                    break
                if finishing:
                    break
                # an empty reply, or text that is not an answer: ask for the answer, without tools
                if message.content:
                    messages.append({"role": "assistant", "content": message.content})
                messages.append({"role": "user", "content": FINISH_PROMPT})
                finishing = True
    except Exception as error:  # one failed run must not stop a comparison
        log.error("run failed: %s", error)
        run["error"] = str(error)

    run["seconds"] = round(time.time() - started, 1)
    return run


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module  # noqa: E402
trace_module(globals())
