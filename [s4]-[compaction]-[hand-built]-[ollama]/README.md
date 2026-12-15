# S4 — Context Compaction with LLM Summarisation (hand-built, Ollama)

Production harnesses (7 of 11) manage long conversations by calling the LLM to summarise history when the token count exceeds a threshold — not by truncating messages. This example demonstrates both strategies across a synthetic 8-turn incident response session.

| Strategy | When tokens > threshold | Information preserved |
|---|---|---|
| truncate | Drop oldest messages | Partial — recent turns only |
| summarise | LLM condenses history → compact summary → continue | Full — no information dropped |

The token threshold is intentionally small (`MAX_TOKENS = 4096`, compact at 70%) to trigger compaction within the 8-turn session.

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

**Output (both mode):**
```
── Compaction mode: SUMMARISE ──
Turns completed   : 8
Compaction events : 2
Final messages    : 6
Final token est.  : 980

── Compaction mode: TRUNCATE ──
Turns completed   : 8
Compaction events : 3
Final messages    : 5
Final token est.  : 820
```

## What to look for

- How many compaction events fire for each strategy?
- With `--show-compaction`: read the generated summaries. Do they preserve the key facts?
- Try setting `MAX_TOKENS = 2048` — does the agent still produce coherent answers across all 8 turns?

## Pattern

**LLM Summarisation / Lineage Compaction** — 7 of 11 production harnesses. Source: Barbaste et al., "Harness Engineering", arXiv 2609.00006, 2026.

## Status

`Ready` — `agent.py` implemented
