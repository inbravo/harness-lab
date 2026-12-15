# S3 — Skills / SKILL.md Pattern (hand-built, Ollama)

Demonstrates the most-adopted extensibility mechanism in production harnesses (9 of 11 systems). Skills are YAML-frontmatter markdown files in a `skills/` directory. The harness scans them, evaluates activation conditions, and injects only the relevant tool schemas and instructions.

| File | Activation condition | Tools |
|---|---|---|
| `skills/incident-triage.md` | Alert severity P1 | classify_incident, gather_evidence |
| `skills/runbook-lookup.md` | Always | lookup_runbook |
| `skills/deploy-check.md` | Alert mentions "deploy" or "rollback" | check_deploy_history, rollback_deploy |

For a P1 OOM alert, only `incident-triage` and `runbook-lookup` activate → 3 tools injected.
For a deploy rollback alert, all three activate → 5 tools injected.

## Step Diagram

```mermaid
flowchart TD
    A([Alert]) --> B[load_skills skills/]
    B --> C[evaluate_activation alert]
    C --> D{Which skills match?}
    D -- P1 OOM --> E[incident-triage\nrunbook-lookup]
    D -- deploy/rollback --> F[incident-triage\nrunbook-lookup\ndeploy-check]
    E --> G[build_tool_list\n3 tools]
    F --> H[build_tool_list\n5 tools]
    G --> I[ReAct loop\nfiltered schemas]
    H --> I
    I --> J([FINAL_ANSWER])

    style A fill:#666666,stroke:#fff,color:#fff
    style J fill:#2d6a4f,stroke:#fff,color:#fff
    style E fill:#4a7ab5,stroke:#fff,color:#fff
    style F fill:#c48a1a,stroke:#fff,color:#fff
```

## Files

| File | Purpose |
|---|---|
| `agent.py` | Skills loader, activation evaluator, ReAct loop |
| `skills/incident-triage.md` | Triage skill: classify + gather |
| `skills/runbook-lookup.md` | Runbook skill: always active |
| `skills/deploy-check.md` | Deploy skill: activated on deploy alerts |

## Run

```bash
cd "[s3]-[skills-pattern]-[hand-built]-[ollama]"
python agent.py --list-skills      # show loaded skills and their activation conditions
```

```bash
python agent.py                                           # default OOM alert (P1)
python agent.py "ALERT: deploy rollback needed on payment-api v2.14.1"
```

**Output:**
```
Alert: ALERT: payment-api pod restarted 3 times. Last exit code 137. Severity: P1.
Active skills: ['incident-triage', 'runbook-lookup']
Tools loaded : ['classify_incident', 'gather_evidence', 'lookup_runbook']

FINAL_ANSWER: OOM kill caused by insufficient memory limit ...
```

## What to look for

- Change the alert text to mention "deploy" — does the `deploy-check` skill activate?
- Add a new skill file (e.g. `skills/db-specialist.md`) and check that it loads automatically.
- Compare token counts: OOM alert (3 tools) vs. deploy alert (5 tools).

## Pattern

**Skills / Conditional Activation** — Source: Barbaste et al., "Harness Engineering", arXiv 2609.00006, 2026.

## Status

`Ready` — `agent.py` + 3 SKILL.md files implemented
