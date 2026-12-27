# S4 — Context Compaction with LLM Summarisation (hand-built, Ollama)

Production harnesses (7 of 11) manage long conversations by calling the LLM to summarise history when the token count exceeds a threshold — not by truncating messages. This example demonstrates both strategies across a synthetic 8-turn incident response session.

| Strategy | When tokens > threshold | Information preserved |
|---|---|---|
| truncate | Drop oldest messages | Partial — recent turns only |
| summarise | LLM condenses history → compact summary → continue | Older turns as a summary; detail can be lost |

At the default (`MAX_TOKENS = 4096`, compact at 70%, so 2,867 tokens) **compaction does not trigger**: the history
ends near 1,550 estimated tokens. To see it, set `MAX_TOKENS = 1500` in `agent.py`. The size is checked at the
start of each turn.

## Compaction event

When the threshold fires:
1. Take all messages except the most recent `KEEP_RECENT = 2`
2. Call the LLM: *"Summarise this incident response conversation compactly — incidents, root causes, actions, current status"*
3. Replace the old messages with one `[COMPACTED HISTORY]` system message
4. Keep the 2 recent messages as working context
5. Continue the conversation from this compact state

## Step Diagram

```mermaid
flowchart TD
    A([Turn 1–N]) --> B{Tokens > threshold?}
    B -- no --> C[LLM call with full history]
    B -- yes: truncate --> D[Drop oldest messages]
    B -- yes: summarise --> E[LLM: summarise history]
    E --> F[Replace history with compact summary]
    D --> C
    F --> C
    C --> G[Tool calls → results]
    G --> H([Next turn])

    style A fill:#666666,stroke:#fff,color:#fff
    style H fill:#2d6a4f,stroke:#fff,color:#fff
    style E fill:#4a7ab5,stroke:#fff,color:#fff
    style D fill:#b54a4a,stroke:#fff,color:#fff
```

## Files

| File | Purpose |
|---|---|
| `agent.py` | Multi-turn session with compaction; two strategies + comparison |

## Run

```bash
cd "[s4]-[compaction]-[hand-built]-[ollama]"
python agent.py                         # LLM summarisation mode (default)
```

```bash
python agent.py --mode truncate         # naive truncation
python agent.py --mode both             # compare results
python agent.py --show-compaction       # print each compaction event
```

**Output (both mode), with `MAX_TOKENS = 1500`, `llama3.1:8b`, one run on 2026-12-27:**

```
── Compaction mode: SUMMARISE ──
Turns completed   : 8
Compaction events : 1
Final messages    : 11
Final token est.  : 685

── Compaction mode: TRUNCATE ──
Turns completed   : 8
Compaction events : 2
Final messages    : 27
Final token est.  : 1233
```

## What to look for

- How many compaction events fire for each strategy?
- With `--show-compaction`: read the generated summaries. Do they preserve the key facts?
- With the lower limit, does the agent still answer correctly about incidents from the early turns?

## Pattern

**LLM Summarisation / Lineage Compaction** — 7 of 11 production harnesses. Source: Barbaste et al., "Harness Engineering", arXiv 2609.00006, 2026.

## Status

`Ready` — `agent.py` implemented
