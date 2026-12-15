# S6 — Outer Verification Loop (hand-built, Ollama)

Demonstrates a harness-level judge that runs OUTSIDE the agent turn loop. This is different from Reflexion (the agent critiques itself) — the verifier is a separate LLM call, invisible to the agent, that acts as a gate before the answer is returned.

| Approach | Who verifies | Where in the loop |
|---|---|---|
| Agent Reflexion | The agent itself | Inside the turn loop |
| **Outer Verification** | An independent verifier LLM | After the loop, before returning |

The harness runs the main agent, then passes the answer + tool trace to a Verifier with a different system prompt. If the Verifier fails the answer, the harness retries the main agent with the critique as a hint (up to `MAX_RETRIES = 2`).

## Verifier criteria

| Criterion | What it checks |
|---|---|
| COMPLETENESS | Does the answer include FINAL_ANSWER, EVIDENCE, and PROPOSED_FIX? |
| GROUNDEDNESS | Is the answer consistent with the tool call results? |
| CORRECTNESS | Does the fix make sense for the identified root cause? |

## Step Diagram

```mermaid
flowchart TD
    A([Alert]) --> B[Inner agent loop]
    B --> C[Tool calls + results]
    C --> D[Agent: FINAL_ANSWER]
    D --> E[Outer Verifier LLM]
    E --> F{Verdict?}
    F -- PASS --> G([Return answer])
    F -- FAIL --> H[Inject critique as hint]
    H --> B

    style A fill:#666666,stroke:#fff,color:#fff
    style G fill:#2d6a4f,stroke:#fff,color:#fff
    style E fill:#4a7ab5,stroke:#fff,color:#fff
    style H fill:#c48a1a,stroke:#fff,color:#fff
```

## Files

| File | Purpose |
|---|---|
| `agent.py` | Inner agent + outer verifier + retry harness |

## Run

```bash
cd "[s6]-[outer-verify]-[hand-built]-[ollama]"
python agent.py                     # with outer verification (default)
```

```bash
python agent.py --no-verify         # without outer loop (compare)
python agent.py --show-verify       # print verifier output at each attempt
```

**Output (--show-verify):**
```
── running WITH outer verification loop ──
  [verifier attempt 1] PASS  issues=none

FINAL_ANSWER: OOM kill caused by insufficient memory limit ...
Attempts : 1
Passed   : True
Verdicts : ['PASS']
```

## What to look for

- Run with `--show-verify` and read the verifier's criteria.
- Compare `--no-verify` vs. the default: does the outer loop improve the answer quality?
- Look at the verifier's SYSTEM prompt vs. the agent's: they are explicitly different to avoid sycophancy.
- If the verifier fails: does the retry with the critique hint produce a better answer?

## Pattern

**Outer Verification Loop** — 5 of 11 production harnesses. Source: Barbaste et al., "Harness Engineering", arXiv 2609.00006, 2026.

## Status

`Ready` — `agent.py` implemented
