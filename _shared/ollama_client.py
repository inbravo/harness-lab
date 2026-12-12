"""
ollama_client.py — OpenAI-compatible client factory pointed at a local Ollama instance.

Reads connection settings from environment variables so examples can be run
against any Ollama host without code changes.

Implements task-tiered model selection: route cheap, latency-sensitive tasks
(classify, extract, judge) to a smaller model and reserve the full model for
multi-step reasoning.  This is the open-framework equivalent of Gemini 4
Hydrogen's thinking_level knob — the same cost discipline, applied at model
selection time rather than via an API parameter.

Call flow:
    caller
    └─ get_llm()                      → OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")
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
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import os
from openai import OpenAI

# ── connection defaults ───────────────────────────────
OLLAMA_BASE_URL  = os.getenv("OLLAMA_BASE_URL",         "http://localhost:11434/v1")
DEFAULT_MODEL    = os.getenv("OLLAMA_MODEL",             "llama3.1:8b")       # legacy alias
REASON_MODEL     = os.getenv("OLLAMA_REASON_MODEL",      "qwen2.5:latest")    # multi-step reasoning
CLASSIFY_MODEL   = os.getenv("OLLAMA_CLASSIFY_MODEL",    "qwen2.5:3b")        # classify / extract / route
JUDGE_MODEL      = os.getenv("OLLAMA_JUDGE_MODEL",       "qwen2.5:3b")        # LLM judge (S6)
EMBED_MODEL      = os.getenv("OLLAMA_EMBED_MODEL",       "nomic-embed-text")  # embeddings (S4)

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

def get_llm() -> OpenAI:
    """Return an OpenAI client wired to the local Ollama endpoint.

    Returns:
        Configured OpenAI client instance (model is chosen at call time via model_for).
    """
    return OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")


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
