"""
backends.py — choose the model and endpoint from a config file, not from code.

Each entry in backends.json names a model, and may add:
    base_url      an OpenAI-compatible endpoint (default: the local Ollama)
    api_key_env   name of the environment variable holding its key, never the key
    params        extra request fields that this model needs

Usage:
    from _shared.llm.backends import load_backend
    backend = load_backend("llama")
    backend.client.chat.completions.create(model=backend.model, messages=...,
                                           extra_body=backend.params or None)

Call flow:
    load_backend(name)
    ├─ read_config(path)                 → the parsed JSON
    └─ get_llm(base_url, api_key)        → client for that endpoint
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
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from _shared.llm.ollama_client import get_llm

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.llm.backends")

CONFIG = Path(__file__).resolve().parent / "backends.json"


@dataclass(frozen=True)
class Backend:
    """A model, the client that reaches it, and the request fields it needs."""

    name:   str
    model:  str
    client: Any
    params: dict = field(default_factory=dict)


# ── loading ───────────────────────────────────────────

def read_config(path: Path = CONFIG) -> dict:
    """Read the backend config file."""
    return json.loads(Path(path).read_text())


def load_backend(name: str | None = None, path: Path = CONFIG) -> Backend:
    """
    Build the backend called `name`, or the config's default.

    Raises:
        SystemExit: if the name is unknown or its key variable is not set.
    """
    config = read_config(path)
    name = name or config["default"]
    if name not in config["backends"]:
        raise SystemExit(f"unknown backend '{name}'. Known: {', '.join(config['backends'])}")
    entry = config["backends"][name]
    key_env = entry.get("api_key_env")
    if key_env and not os.getenv(key_env):
        raise SystemExit(f"backend '{name}' needs the environment variable {key_env}")
    client = get_llm(entry.get("base_url"), os.getenv(key_env, "ollama") if key_env else "ollama")
    log.info("backend %s → %s", name, entry["model"])
    return Backend(name=name, model=entry["model"], client=client, params=entry.get("params", {}))


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module  # noqa: E402
trace_module(globals())
