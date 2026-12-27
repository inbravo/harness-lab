"""
agent.py — S4: ReAct agent with ChromaDB semantic memory (hand-built, Ollama).

Stores runbooks as vector embeddings in a local ChromaDB collection. When an alert
arrives, the agent retrieves the most semantically similar runbook before calling
any tools — giving it curated investigation context from the start.

This is the retrieval-augmented approach: instead of searching by exact keyword,
the agent finds runbooks by meaning. A "heap exhausted" alert retrieves the
"memory-exhaustion" runbook even if that phrase never appears in the alert text.

Memory store: .chromadb/  (created automatically in this folder)

Contrast:
  S4 scratchpad    — in-run only
  S4 episodic      — SQLite: past incidents, exact service/category match
  S4 semantic      — ChromaDB: runbooks retrieved by vector similarity

Pattern  : ReAct + Semantic Memory (ChromaDB)
Step     : S4
Framework: hand-built (no LangChain / CrewAI)
Backend  : Ollama (local)

Call flow:
    __main__
    └─ run(alert)
          └─ _ensure_runbook_index()          → ChromaDB collection (seed once)
          └─ _retrieve_runbook(alert)         → most similar runbook text
          └─ [inject retrieved runbook into system prompt]
          └─ for step in range(max_steps):    [ReAct loop]
                └─ client.chat.completions.create(messages, tools)
                └─ dispatch tool call              (shared evidence tools)
                └─ six calls, a repeat or an empty reply → ask for the answer, no tools
                └─ if FINAL_ANSWER → return

Usage:
    python agent.py
    python agent.py "ALERT: auth-service returning 401. Severity: P1."
    python agent.py --list-runbooks    # show what is indexed
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

# ── path setup ────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))


# ── shared setup ──────────────────────────────────────
import _shared.observability.logging_config as logging_config
logging_config.setup()

from _shared.context.finish_rule import FINISH_PROMPT, MAX_TOOL_CALLS
from _shared.fixtures.evidence_tools import DISPATCH, TOOLS
from _shared.llm.ollama_client import REASON_MODEL, get_llm
from _shared.llm.safe_tool_call import safe_tool_call

# ── logging ───────────────────────────────────────────
log = logging.getLogger("harness.s4.semantic-memory")

client  = get_llm()
DB_PATH = str(Path(__file__).parent / ".chromadb")

# ── runbook corpus (seeded into ChromaDB on first run) ─
RUNBOOKS = [
    {
        "id": "rb-oom",
        "title": "Memory Exhaustion / OOM Kill",
        "text": (
            "Triggered by: heap exhausted, OOM Kill, exit code 137, GC overhead. "
            "Steps: 1. Check heap usage and GC logs. "
            "2. Review memory limit vs. peak usage trend. "
            "3. Increase memory limit or reduce connection pool size. "
            "4. Page SRE-on-call if service does not recover within 5 minutes. "
            "Escalation: sre-oncall@example.com"
        ),
    },
    {
        "id": "rb-db-replication",
        "title": "Database Replication Lag",
        "text": (
            "Triggered by: replication lag, replica behind, WAL backlog. "
            "Steps: 1. Check replica lag in seconds. "
            "2. Inspect write throughput on primary — high write load is the common cause. "
            "3. Check for long-running transactions blocking replication. "
            "4. If lag > 60 seconds, failover to standby. "
            "Escalation: dba-team@example.com"
        ),
    },
    {
        "id": "rb-network",
        "title": "Network / Connection Refused",
        "text": (
            "Triggered by: connection refused, timeout, DNS resolution failure, 502 Bad Gateway. "
            "Steps: 1. Check pod readiness and liveness probes. "
            "2. Verify service mesh / Ingress routing. "
            "3. Check upstream dependency health (downstream timeouts cascade). "
            "4. Roll back if a recent deploy changed routing config. "
            "Escalation: network-oncall@example.com"
        ),
    },
    {
        "id": "rb-deploy",
        "title": "Bad Deployment / Rollback",
        "text": (
            "Triggered by: CrashLoopBackOff, ImagePullBackOff, failed readiness probe, "
            "elevated error rate after deploy. "
            "Steps: 1. Check deploy timestamp vs. alert timestamp. "
            "2. Compare current image tag to last-known-good. "
            "3. Run kubectl rollout undo if error rate > 5%. "
            "4. Notify release lead. "
            "Escalation: release-team@example.com"
        ),
    },
    {
        "id": "rb-auth",
        "title": "Authentication / Authorization Failure",
        "text": (
            "Triggered by: 401 Unauthorized, 403 Forbidden, token expired, JWT invalid. "
            "Steps: 1. Check token expiry and clock skew between services. "
            "2. Verify identity provider (IdP) is reachable. "
            "3. Rotate secrets if token leakage is suspected. "
            "4. Check recent certificate or key rotation. "
            "Escalation: security-oncall@example.com"
        ),
    },
]


# ── chromadb helpers ──────────────────────────────────

def _get_collection():
    try:
        import chromadb
    except ImportError as exc:
        raise ImportError("chromadb required: pip install chromadb") from exc

    chroma = chromadb.PersistentClient(path=DB_PATH)
    return chroma.get_or_create_collection(name="runbooks")


def _ensure_runbook_index() -> None:
    col = _get_collection()
    if col.count() == 0:
        log.info("seeding ChromaDB with %d runbooks", len(RUNBOOKS))
        col.add(
            ids=[rb["id"] for rb in RUNBOOKS],
            documents=[rb["text"] for rb in RUNBOOKS],
            metadatas=[{"title": rb["title"]} for rb in RUNBOOKS],
        )
    else:
        log.info("ChromaDB already seeded (%d runbooks)", col.count())


def _retrieve_runbook(alert: str, n: int = 1) -> list[dict]:
    col     = _get_collection()
    results = col.query(query_texts=[alert], n_results=n)
    hits = []
    for i, doc in enumerate(results["documents"][0]):
        hits.append({
            "title":    results["metadatas"][0][i]["title"],
            "text":     doc,
            "distance": results["distances"][0][i] if "distances" in results else None,
        })
    return hits




# ── public API ────────────────────────────────────────

def run(alert: str, max_steps: int = 20, use_memory: bool = True) -> dict:
    """
    Retrieve the most relevant runbook, then run the ReAct loop.

    Args:
        alert:      the alert text
        max_steps:  most model calls in the loop
        use_memory: False skips retrieval, to compare with and without a runbook.
    """
    log.info("─── s4 / semantic-memory starting ───")
    if use_memory:
        _ensure_runbook_index()

    hits = _retrieve_runbook(alert) if use_memory else []
    retrieved = hits[0] if hits else None
    if retrieved:
        log.info("retrieved runbook: '%s' (distance=%.3f)",
                 retrieved["title"], retrieved.get("distance") or 0)
        runbook_context = (
            f"\n\nRetrieved runbook (semantically matched to this alert):\n"
            f"Title: {retrieved['title']}\n{retrieved['text']}\n\n"
            "Use this runbook as your investigation guide."
        )
    else:
        runbook_context = ""
        log.info("running without a runbook")

    system = (
        "You are an incident investigator. "
        "Use tools to gather evidence, then write:\n"
        "FINAL_ANSWER: <root cause>\nEVIDENCE: <tools used>\nPROPOSED_FIX: <fix>"
        + runbook_context
    )

    messages = [
        {"role": "system", "content": system},
        {"role": "user",   "content": f"Investigate this alert: {alert}"},
    ]
    tools_called: list[str] = []
    seen: set[str] = set()
    finishing = False

    for step in range(max_steps):
        offer = {} if finishing else {"tools": TOOLS, "tool_choice": "auto"}
        resp = client.chat.completions.create(model=REASON_MODEL, messages=messages, **offer)
        msg = resp.choices[0].message

        if msg.tool_calls and not finishing:
            messages.append(msg)
            repeats = 0
            for tc in msg.tool_calls:
                fn   = tc.function.name
                args = json.loads(tc.function.arguments)
                tools_called.append(fn)
                repeats += f"{fn} {tc.function.arguments}" in seen
                seen.add(f"{fn} {tc.function.arguments}")
                result = safe_tool_call(fn, args, TOOLS, lambda: DISPATCH[fn](**args))
                log.info("step %02d  %s", step + 1, fn)
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)})
            if repeats == len(msg.tool_calls) or len(tools_called) >= MAX_TOOL_CALLS:
                finishing = True
                messages.append({"role": "user", "content": FINISH_PROMPT})
            continue

        if msg.content and (finishing or "FINAL_ANSWER" in msg.content):
            return {"result": msg.content, "tools_called": tools_called,
                    "retrieved_runbook": retrieved["title"] if retrieved else None,
                    "steps": step + 1}
        if finishing:
            break
        # an empty reply, or text that is not an answer: ask for the answer, without tools
        if msg.content:
            messages.append({"role": "assistant", "content": msg.content})
        messages.append({"role": "user", "content": FINISH_PROMPT})
        finishing = True

    return {"error": "no answer", "steps": step + 1,
            "tools_called": tools_called,
            "retrieved_runbook": retrieved["title"] if retrieved else None}


# ── entrypoint ────────────────────────────────────────


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("alert", nargs="?",
                   default="ALERT: payment-api pod restarted 3 times. Last exit code 137. Severity: P1.")
    p.add_argument("--list-runbooks", action="store_true",
                   help="Print all indexed runbooks and exit")
    args = p.parse_args()

    if args.list_runbooks:
        _ensure_runbook_index()
        col = _get_collection()
        docs = col.get(include=["metadatas", "documents"])
        print(f"\nIndexed runbooks ({col.count()}):")
        for meta, doc in zip(docs["metadatas"], docs["documents"]):
            print(f"\n  [{meta['title']}]")
            print(f"  {doc[:120]}…")
        sys.exit(0)

    print(f"Alert: {args.alert}\n")
    output = run(args.alert)

    if "error" in output:
        print(f"\n✗ {output['error']}")
    else:
        print("\n── result ──────────────────────────────────────")
        print(output["result"])

    if output.get("retrieved_runbook"):
        print(f"\nRunbook retrieved from ChromaDB: {output['retrieved_runbook']}")
    print(f"Steps: {output.get('steps')}  |  Tools: {output.get('tools_called', [])}")
