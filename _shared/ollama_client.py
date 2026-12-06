"""
ollama_client.py — OpenAI-compatible client factory pointed at a local Ollama instance.

Reads connection settings from environment variables so examples can be run
against any Ollama host without code changes.

Call flow:
    caller
    └─ get_llm()                      → OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")
    └─ get_chat_llm()                 → ChatOllama(model=DEFAULT_MODEL, base_url=…)
                                           [strips /v1 suffix from OLLAMA_BASE_URL]

Usage:
    from _shared.ollama_client import get_llm, get_chat_llm, DEFAULT_MODEL

    # Raw OpenAI client (S1 fixed-pipeline, S2 ReAct loop)
    client = get_llm()
    response = client.chat.completions.create(model=DEFAULT_MODEL, messages=[...])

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
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
DEFAULT_MODEL   = os.getenv("OLLAMA_MODEL",       "llama3.1:8b")
JUDGE_MODEL     = os.getenv("OLLAMA_JUDGE_MODEL",  "qwen2.5:3b")
EMBED_MODEL     = os.getenv("OLLAMA_EMBED_MODEL",  "nomic-embed-text")


# ── public API ────────────────────────────────────────

def get_llm() -> OpenAI:
    """Return an OpenAI client wired to the local Ollama endpoint.

    Returns:
        Configured OpenAI client instance.
    """
    return OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")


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
    return ChatOllama(model=DEFAULT_MODEL, base_url=base_url)
