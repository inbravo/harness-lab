# S7 — Policy-as-Code (hand-built, Ollama)

All 4 provider-native production harnesses (Claude Code, Codex CLI, Gemini CLI, Mistral Vibe) encode safety rules as executable configuration — not as prose in the system prompt. This example demonstrates both approaches side by side.

| Mode | Safety enforcement | Change requires |
|---|---|---|
| prompt-only | Rules embedded in system prompt text | Code + redeployment |
| policy-code | Rules in `policy.yaml`, evaluated by `PolicyEnforcer` | YAML edit only |

The `PolicyEnforcer` class intercepts every tool call before dispatch, evaluates it against `policy.yaml`, and either blocks the call with a policy-violation error (action: block) or logs a warning (action: warn).

## Policy rules in `policy.yaml`

| Rule | Kind | Action |
|---|---|---|
| Must call `classify_incident` before `gather_evidence` | requires_prior | block |
| Must call `classify_incident` before `lookup_runbook` | requires_prior | block |
| `gather_evidence` max 2 calls per session | max_calls | warn |
| `check_deploy_history` requires `reason` argument | restricted | block |

## Step Diagram

```mermaid
flowchart TD
    A([Alert]) --> B[Agent: tool call request]
    B --> C{PolicyEnforcer.check}
    C -- ALLOW --> D[TOOL_DISPATCH fn args]
    C -- BLOCK --> E[Inject POLICY_BLOCK error\nas tool result]
    C -- WARN --> F[Log warning\nthen allow]
    D --> G[Tool result → agent]
    F --> D
    E --> G
    G --> H([FINAL_ANSWER])

    style A fill:#666666,stroke:#fff,color:#fff
    style H fill:#2d6a4f,stroke:#fff,color:#fff
    style C fill:#4a7ab5,stroke:#fff,color:#fff
    style E fill:#b54a4a,stroke:#fff,color:#fff
```

## Files

| File | Purpose |
|---|---|
| `agent.py` | PolicyEnforcer class, two-mode loop, YAML rule parser |
| `policy.yaml` | Declarative policy rules |

## Run

```bash
cd "[s7]-[policy-as-code]-[hand-built]-[ollama]"
python agent.py --show-policy      # print loaded rules
```

```bash
python agent.py                    # policy-code mode (default)
python agent.py --mode prompt-only # rules only in system prompt
python agent.py --mode both        # compare enforcement
```

**Output (policy-code mode):**
```
Steps  : 6  |  Tools: ['classify_incident', 'gather_evidence', 'lookup_runbook']
Policy events: 0
```

**What happens if the agent tries to skip classification:**
```
Policy events: 1
  [BLOCKED] step 2 — gather_evidence: must call 'classify_incident' before 'gather_evidence'
```

## What to look for

- In `prompt-only` mode: does the model always follow the written rules? Try a tricky alert.
- In `policy-code` mode: when the model tries to skip a step, does `PolicyEnforcer` block it?
- Edit `policy.yaml` to add a new rule (e.g. max 1 `lookup_runbook` call). Does it take effect without touching `agent.py`?
- Compare the system prompts in both modes: `policy-code` has fewer instructions.

## Pattern

**Policy-as-Code** — All 4 provider-native production harnesses. Source: Barbaste et al., "Harness Engineering", arXiv 2609.00006, 2026.

## Status

`Ready` — `agent.py` + `policy.yaml` implemented
