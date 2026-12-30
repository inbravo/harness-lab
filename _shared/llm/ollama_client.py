"""
ollama_client.py — OpenAI-compatible client factory pointed at a local Ollama instance.

Reads connection settings from environment variables so examples can be run
against any Ollama host without code changes.

Implements task-tiered model selection: route cheap, latency-sensitive tasks
(classify, extract, judge) to a smaller model and reserve the full model for
multi-step reasoning.  This is the open-framework equivalent of Gemini 4
Hydrogen's thinking_level knob — the same cost discipline, applied at model
selection time rather than via an API parameter.

Chat message roles:
    Every call to client.chat.completions.create() sends a list of messages.
    Each message carries a role that tells the LLM who is speaking:

        system    — sets the LLM's persona, constraints, and output format.
                    Written by the developer; sent on every call.  Models
                    give it higher weight than user messages.  Never changes
                    mid-conversation.
        user      — the actual request: the alert text, a tool result, a
                    follow-up question.  In a multi-turn ReAct loop, tool
                    results are fed back as "user" messages so the model
                    sees what each tool returned.
        assistant — the LLM's own previous reply.  Re-sent in multi-turn
                    loops so the model remembers what it decided earlier.
        tool      — (OpenAI tool-call format) structured tool result.
                    Logged below as [tol].

    Single-turn (decompose.py, pipeline.py — one round trip, two messages):
        messages = [
            {"role": "system",  "content": "You are an incident analyst…"},
            {"role": "user",    "content": "Alert: payment-api OOM. Investigate."},
        ]

    Multi-turn ReAct loop (react-loop, dynamic-agent — history re-sent every step):
        messages = [
            {"role": "system",    "content": "You are an agent. Tools: …"},
            {"role": "user",      "content": "Investigate: payment-api OOM"},
            {"role": "assistant", "content": "I'll call classify_incident"},   # step 1
            {"role": "user",      "content": "<tool result: {category:…}>"},   # observation
            {"role": "assistant", "content": "Now I'll gather evidence"},      # step 2
            {"role": "user",      "content": "<tool result: {logs:…}>"},       # observation
            …
        ]

    The full history is re-sent to the LLM on every step — this is what
    "context window fills up" means, and why the compaction pattern (S4)
    exists: once the history grows past a threshold it is summarised by
    a second LLM call and replaced with a single assistant message.

LLM call logging (opt-in):
    Set LLM_LOG=1 to log every message sent to and received from Ollama at
    INFO level on the "harness.llm" logger.  Off by default so benchmarks
    stay clean.  Example output:

        INFO  harness.llm  → qwen2.5:latest  2 msg
        INFO  harness.llm    [sys] You are an incident classifier. Respond only…
        INFO  harness.llm    [usr] Classify this incident alert. Alert: ALERT: p…
        INFO  harness.llm  ← qwen2.5:latest  {"category": "network", "severity"…  135+36 tok  2097 ms

Call flow:
    caller
    └─ get_llm()                      → LoggingClient (wraps OpenAI) when LLM_LOG=1
                                      → plain OpenAI otherwise
    └─ model_for(task)                → model name string from _TASK_MODEL map
    └─ get_chat_llm()                 → ChatOllama(model=REASON_MODEL, base_url=…)
                                           [strips /v1 suffix from OLLAMA_BASE_URL]

Usage:
    from _shared.ollama_client import get_llm, model_for, get_chat_llm

    # Task-tiered model selection (S7 cost controls)
    client = get_llm()
    response = client.chat.completions.create(
        model=model_for("classify"),   # → qwen2.5:3b  (cheap)
        messages=[...]
    )
    response = client.chat.completions.create(
        model=model_for("reason"),     # → qwen2.5:latest  (full)
        messages=[...]
    )

    # Raw OpenAI client with default model (S1–S6 examples — unchanged)
    client = get_llm()
    response = client.chat.completions.create(model=REASON_MODEL, messages=[...])

    # LangChain ChatOllama (LangGraph examples — S1 dynamic-agent and above)
    llm = get_chat_llm()

    # Enable LLM call logging
    LLM_LOG=1 python pipeline.py
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import logging
import os
import time
from openai import OpenAI

# ── llm call logger ───────────────────────────────────
_llm_log = logging.getLogger("harness.llm")
_LLM_LOG  = os.getenv("LLM_LOG", "").strip() not in ("", "0", "false", "no")
_TRUNCATE = int(os.getenv("LLM_LOG_CHARS", "120"))  # chars per message line


def _fmt(text: str) -> str:
    """Truncate and clean a message for the log line."""
    text = (text or "").replace("\n", " ").strip()
    return text[:_TRUNCATE] + "…" if len(text) > _TRUNCATE else text


class _LoggingCompletions:
    """Thin proxy around openai.resources.chat.Completions that logs I/O."""

    def __init__(self, completions):
        self._c = completions

    def create(self, *args, **kwargs):
        model    = kwargs.get("model", "?")
        messages = kwargs.get("messages", [])

        if _LLM_LOG:
            _llm_log.info("→ %s  %d msg", model, len(messages))
            role_abbr = {"system": "sys", "user": "usr", "assistant": "ast", "tool": "tol"}
            for m in messages:
                role    = role_abbr.get(m.get("role", "?"), m.get("role", "?"))
                content = m.get("content") or ""
                if isinstance(content, list):          # tool-result content blocks
                    content = " ".join(
                        (c.get("text") or "") if isinstance(c, dict) else str(c)
                        for c in content
                    )
                _llm_log.info("  [%s] %s", role, _fmt(content))

        t0       = time.monotonic()
        response = self._c.create(*args, **kwargs)
        elapsed  = int((time.monotonic() - t0) * 1000)

        if _LLM_LOG:
            choice  = response.choices[0] if response.choices else None
            content = (choice.message.content or "") if choice else ""
            usage   = response.usage
            pt      = usage.prompt_tokens     if usage else 0
            ct      = usage.completion_tokens if usage else 0
            _llm_log.info("← %s  %s  %d+%d tok  %d ms",
                          model, _fmt(content), pt, ct, elapsed)

        return response

    def __getattr__(self, name):
        return getattr(self._c, name)


class _LoggingChat:
    """Proxy for client.chat that substitutes a logging-aware completions object."""

    def __init__(self, chat):
        self._chat        = chat
        self.completions  = _LoggingCompletions(chat.completions)

    def __getattr__(self, name):
        return getattr(self._chat, name)


class LoggingClient:
    """Drop-in replacement for OpenAI that logs every chat.completions.create call.

    Activated automatically by get_llm() when LLM_LOG=1 is set.
    All other attributes delegate transparently to the underlying OpenAI client.
    """

    def __init__(self, client: OpenAI):
        self._client = client
        self.chat    = _LoggingChat(client.chat)

    def __getattr__(self, name):
        return getattr(self._client, name)

# ── connection defaults ───────────────────────────────
OLLAMA_BASE_URL  = os.getenv("OLLAMA_BASE_URL",         "http://localhost:11434/v1")
DEFAULT_MODEL    = os.getenv("OLLAMA_MODEL",             "llama3.1:8b")       # legacy alias
REASON_MODEL     = os.getenv("OLLAMA_REASON_MODEL",      "qwen2.5:latest")    # multi-step reasoning
CLASSIFY_MODEL   = os.getenv("OLLAMA_CLASSIFY_MODEL",    "qwen2.5:3b")        # classify / extract / route
JUDGE_MODEL      = os.getenv("OLLAMA_JUDGE_MODEL",       "qwen2.5:3b")        # LLM judge (S6)
EMBED_MODEL      = os.getenv("OLLAMA_EMBED_MODEL",       "nomic-embed-text")  # not used yet: S4 semantic memory uses ChromaDB's own model

# ── task → model routing ──────────────────────────────
# Dial the model down for cheap tasks; reserve the full model for reasoning.
# Override any entry via the corresponding env var above.
_TASK_MODEL: dict[str, str] = {
    "reason":   REASON_MODEL,    # multi-step ReAct loop — full model
    "classify": CLASSIFY_MODEL,  # classify_incident, route alerts — small model
    "extract":  CLASSIFY_MODEL,  # parameter extraction, slot filling — small model
    "judge":    JUDGE_MODEL,     # LLM grader in S6 — small model
}


# ── public API ────────────────────────────────────────

def get_llm(base_url: str | None = None, api_key: str = "ollama") -> OpenAI:
    """Return an OpenAI client, wired to the local Ollama endpoint unless told otherwise.

    When LLM_LOG=1 is set, returns a LoggingClient that logs every
    chat.completions.create call at INFO level on the "harness.llm" logger.
    LLM_LOG_CHARS controls the per-message truncation length (default 120).

    Args:
        base_url: another OpenAI-compatible endpoint. Default: OLLAMA_BASE_URL.
        api_key:  key for that endpoint. Ollama ignores it.

    Returns:
        LoggingClient (LLM_LOG=1) or plain OpenAI client (default).
    """
    client = OpenAI(base_url=base_url or OLLAMA_BASE_URL, api_key=api_key)
    return LoggingClient(client) if _LLM_LOG else client


def model_for(task: str = "reason") -> str:
    """Return the Ollama model name appropriate for a given task type.

    Use this alongside get_llm() to implement task-tiered model selection:
    cheap classify/extract calls go to a small model; reasoning calls go to
    the full model.  This is the open-framework equivalent of dialling
    thinking_level down for routine steps.

    Args:
        task: One of "reason", "classify", "extract", "judge".
              Falls back to REASON_MODEL for unknown task strings.

    Returns:
        Model name string suitable for chat.completions.create(model=...).
    """
    return _TASK_MODEL.get(task, REASON_MODEL)


def get_chat_llm():
    """Return a LangChain ChatOllama instance for LangGraph examples.

    Uses the native Ollama API (strips /v1 suffix from OLLAMA_BASE_URL).
    Requires langchain-ollama: pip install langchain-ollama

    Returns:
        ChatOllama instance bound to DEFAULT_MODEL.
    """
    try:
        from langchain_ollama import ChatOllama
    except ImportError as exc:
        raise ImportError(
            "langchain-ollama is required for LangGraph examples. "
            "Run: pip install langchain-ollama"
        ) from exc
    base_url = OLLAMA_BASE_URL.removesuffix("/v1")
    return ChatOllama(model=REASON_MODEL, base_url=base_url)


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())
