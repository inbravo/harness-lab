# S2 — Loop Tracing (hand-built, Ollama)

Same ReAct loop as `[s2]-[react-loop]` with `TRACE=1` enabled by default.
Adds a `viewer.py` that reads the JSONL trace and renders a call tree to stdout.

```
run s2-react-loop-abc123
├── step_0  reasoning          12 ms
├── step_1  search_logs        34 ms   keyword=OOM
├── step_2  check_metrics      28 ms   service=payment-api
└── step_3  final_answer       45 ms
```


## Step Diagram

```mermaid
flowchart LR
    A([P1 Alert]) --> B[ReAct Loop]
    B --> C[JSONL Tracer]
    C --> D[(trace.jsonl)]
    D --> E[viewer.py]
    E --> F([Call tree stdout])

    style A fill:#666666,stroke:#fff,color:#fff
    style B fill:#4a7ab5,stroke:#fff,color:#fff
    style C fill:#2e8b6e,stroke:#fff,color:#fff
    style D fill:#7a5ba8,stroke:#fff,color:#fff
    style E fill:#2e8b6e,stroke:#fff,color:#fff
    style F fill:#666666,stroke:#fff,color:#fff
```

> Same ReAct loop with TRACE=1 — every thought, action and observation written to JSONL, rendered as a call tree.

## Files

| File | Purpose |
|---|---|
| `agent.py` | ReAct loop — TRACE always on, writes `logs/trace_<run_id>.jsonl` |
| `viewer.py` | Reads a JSONL trace and renders a call tree to stdout |

## Run

```bash
cd [s2]-[loop-tracing]-[hand-built]-[ollama]
python agent.py                   # run investigation, writes trace file
python viewer.py                  # render latest trace as call tree
```

```bash
python viewer.py logs/trace_abc123.jsonl   # render a specific trace
```

**viewer.py output:**

```
  run abc12345
  alert: ALERT: payment-api pod restarted 3 times ...
  total: 3 steps · 4.2 s

  ├── step_00  llm_response            234 ms    512+88 tok
  ├── step_01  search_logs             12 ms     keyword=OOM
  ├── step_01  check_metrics           8 ms      service=payment-api
  └── step_02  final_answer            189 ms    FINAL_ANSWER: OOM kill ...
```

## What each JSONL event type means

| Event | When emitted |
|---|---|
| `run_start` | Before the first LLM call |
| `llm_response` | After every Ollama response — includes token counts and tool calls |
| `tool_call` | After each tool is dispatched — includes args and result |
| `reasoning` | When the model outputs text with no tool call |
| `final_answer` | When `FINAL_ANSWER:` is detected |
| `max_steps_reached` | Safety exit when no answer after N steps |

## Status

`Ready` — `agent.py` and `viewer.py` implemented
