# harness-lab

**Quality × cost — the two axes of agentic infrastructure.**  
Every example maps to an evaluation dimension before it ships. Benchmark standards are how you know which side you're on.

```mermaid
flowchart LR
    FX[("golden_fixtures.json\n16 incident scenarios\n8 canonical · 5 distractor · 3 edge-case")]
    RN["benchmark.py\nsubprocess runner"]
    PR["benchmark_probe.py\ntrace-emitting agent"]
    SV["server.py\nS3 MCP server · 4 tools"]
    SC["scoring_rubric.py\nD1 · D2 · D3 · cost"]
    RP[["results table\n+ JSON output"]]

    FX -->|fixture + alert| RN
    RN -->|BENCHMARK_ALERT env| PR
    PR -->|MCP stdio| SV
    SV -->|tool results| PR
    PR -->|JSONL events| RN
    RN -->|trace dict| SC
    SC --> RP

    style FX fill:#4a7ab5,stroke:#fff,color:#fff
    style RN fill:#2e8b6e,stroke:#fff,color:#fff
    style PR fill:#2e8b6e,stroke:#fff,color:#fff
    style SV fill:#7a5ba8,stroke:#fff,color:#fff
    style SC fill:#b54a4a,stroke:#fff,color:#fff
    style RP fill:#666666,stroke:#fff,color:#fff
```

**Domain:** incident investigator agent — P1/P2/P3 alerts, 8 synthetic services, 4 MCP tools.  
**Companion repos:** [agent-bench](https://github.com/inbravo/agent-bench) · [context-lab](https://github.com/inbravo/context-lab)

---

## Run the Benchmark

```bash
# dry run — validate fixtures and config, no LLM calls
python3 _shared/benchmark.py --dry-run

# single fixture
python3 _shared/benchmark.py --fixtures FIX-001

# all canonical fixtures
python3 _shared/benchmark.py --layer canonical

# full suite with JSON output
python3 _shared/benchmark.py --out results/$(date +%F).json

# all 16 fixtures
python3 _shared/benchmark.py
```

Requires `ANTHROPIC_API_KEY`. Exit code `0` = all pass, `1` = any fail — ready to gate CI.  
See [BENCHMARKS.md](BENCHMARKS.md) for the full dimension map, benchmark standards, and gap register.

---

## Architecture Evolution

Each step adds one piece of infrastructure **and** opens a new benchmark dimension.

```mermaid
flowchart TD
    A([P1 Alert]) --> S1

    S1["S1 · Fixed Pipeline\nSequential LLM calls · D1 D4"]
    S1 --> S2

    S2["S2 · ReAct Loop\nReason → Act → Observe · D1 D4 D5p"]
    S2 --> S3

    S3["S3 · Tools + MCP\nTool design, MCP server & client · D1 D2 D3"]
    S3 --> S4

    S4["S4 · Memory\nScratchpad · Episodic · Semantic · D1 D5p"]
    S4 --> S5

    S5["S5 · Multi-Agent\nOrchestrator fans out to parallel workers · D1 D4"]
    S5 --> S6

    S6["S6 · Evals\nCode grader · LLM judge · Replay suite · D1 D2"]
    S6 --> S7

    S7["S7 · Guardrails\nBudget · Approval gate · Tracing · CI eval gate · D6"]
    S7 --> Z

    Z([Root-cause report + fix])

    style A  fill:#666666,stroke:#fff,color:#fff
    style S1 fill:#4a7ab5,stroke:#fff,color:#fff
    style S2 fill:#4a7ab5,stroke:#fff,color:#fff
    style S3 fill:#2e8b6e,stroke:#fff,color:#fff
    style S4 fill:#7a5ba8,stroke:#fff,color:#fff
    style S5 fill:#4a7ab5,stroke:#fff,color:#fff
    style S6 fill:#b54a4a,stroke:#fff,color:#fff
    style S7 fill:#c48a1a,stroke:#fff,color:#fff
    style Z  fill:#666666,stroke:#fff,color:#fff
```

---

## Benchmark Coverage by Step

| Step | Concept | Dimensions wired | Key gap |
|---|---|---|---|
| S1 | Workflow vs. Agent | D1 · D4 | D2 D3 D5 D6 (tool use not yet introduced) |
| S2 | ReAct Loop | D1 · D4 · D5p | No systematic pass^k harness |
| S3 | Tools + MCP | D1 · D2 · **D3** · D4p | D3 now wired via golden fixtures |
| S4 | Memory | D1 · D5p | No retrieval precision/recall grader |
| S5 | Multi-Agent | D1 · D4 | No parallelization efficiency metric |
| S6 | Evals | D1 · D2 | D3 grader (P1 gap) · D5 harness (P2 gap) |
| S7 | Guardrails | D6 · gates D1 | No BFCL safety-track CI integration |

Full dimension map, benchmark references, and open gap register → [BENCHMARKS.md](BENCHMARKS.md)

---

## Learning Path

Follows the [KDNuggets Agentic System Design roadmap](https://www.kdnuggets.com/agentic-system-design-a-self-study-roadmap) (Bala Priya, 2026-11-16).

| Step | Concept | Examples |
|---|---|---|
| S1 | Workflow vs. Agent | [fixed-pipeline]([s1]-[fixed-pipeline]-[hand-built]-[ollama]/) · [dynamic-agent]([s1]-[dynamic-agent]-[langgraph]-[ollama]/) · [decomposition]([s1]-[decomposition]-[hand-built]-[ollama]/) |
| S2 | Reason-Act-Observe loop | [react-loop]([s2]-[react-loop]-[hand-built]-[ollama]/) · [failure-modes]([s2]-[failure-modes]-[hand-built]-[ollama]/) · [loop-tracing]([s2]-[loop-tracing]-[hand-built]-[ollama]/) |
| S3 | Tool design + MCP | [tool-design]([s3]-[tool-design]-[hand-built]-[ollama]/) · [mcp-server]([s3]-[mcp-server]-[mcp-python]-[ollama]/) · [mcp-client]([s3]-[mcp-client]-[langgraph]-[ollama]/) |
| S4 | Memory | [scratchpad]([s4]-[scratchpad]-[hand-built]-[ollama]/) · [episodic-memory]([s4]-[episodic-memory]-[sqlite]-[ollama]/) · [semantic-memory]([s4]-[semantic-memory]-[chromadb]-[ollama]/) |
| S5 | Multi-agent | [orchestrator-worker]([s5]-[orchestrator-worker]-[langgraph]-[ollama]/) · [parallel-workers]([s5]-[parallel-workers]-[crewai]-[ollama]/) · [worker-briefs]([s5]-[worker-briefs]-[hand-built]-[ollama]/) |
| S6 | Evals | [tool-grader]([s6]-[tool-grader]-[code]-[ollama]/) · [answer-grader]([s6]-[answer-grader]-[llm-judge]-[ollama]/) · [replay-suite]([s6]-[replay-suite]-[custom]-[ollama]/) |
| S7 | Deployment guardrails | [budget-enforcer]([s7]-[budget-enforcer]-[hand-built]-[ollama]/) · [approval-gate]([s7]-[approval-gate]-[hand-built]-[ollama]/) · [tracing]([s7]-[tracing]-[jsonl]-[ollama]/) · [eval-gate]([s7]-[eval-gate]-[ci]-[ollama]/) |

---

## Environment Setup

**Prerequisites:** Python 3.11+, [Ollama](https://ollama.com) running locally, `ANTHROPIC_API_KEY` for the benchmark probe.

```bash
# 1. Clone
git clone https://github.com/inbravo/harness-lab.git
cd harness-lab

# 2. Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate          # macOS / Linux
# .venv\Scripts\activate           # Windows

# 3. Install dependencies
pip install -r requirements.txt

# 4. Pull Ollama models
ollama pull llama3.1:8b            # main agent (tool-call support required)
ollama pull qwen2.5:3b             # LLM judge (S6)
ollama pull nomic-embed-text       # embeddings (S4)

# 5. Run the first working example
python "[s1]-[fixed-pipeline]-[hand-built]-[ollama]/pipeline.py"

# 6. Dry-run the benchmark suite
python3 _shared/benchmark.py --dry-run
```

> **Note:** activate the venv (`source .venv/bin/activate`) at the start of every session.

---

## Shared Infrastructure

```
_shared/
├── ollama_client.py          # get_llm() factory (OpenAI-compatible)
├── incident_generator.py     # 30 synthetic incidents, deterministic seed
├── incident_store.py         # 8 services, logs, metrics, runbooks, deploy history
├── tracer.py                 # JSONL tracer, span model (TRACE=1 to enable)
├── grader.py                 # tool / argument / answer / trajectory graders (S1–S2 names)
├── budget.py                 # BudgetEnforcer context manager
├── benchmark_probe.py        # trace-emitting agent — invoke from benchmark.py
├── benchmark.py              # fixture runner: load → probe → score → report
└── fixtures/
    ├── golden_fixtures.json  # 16 benchmark scenarios (8 canonical · 5 distractor · 3 edge-case)
    ├── fixture_schema.json   # JSON Schema — field-level validation and documentation
    └── scoring_rubric.py     # D1 · D2 · D3 · cost graders; importable
```

---

## Folder Naming

```
[s<N>]-[concept]-[framework]-[model]/
```

`s<N>` = roadmap step · `framework` = `hand-built` | `langgraph` | `crewai` | `mcp-python` | `fastmcp` | `custom` | `code`

---

## Ollama Models

| Model | Used for |
|---|---|
| `llama3.1:8b` | Main agent (tool-call support required) |
| `qwen2.5:3b` | LLM judge in S6 (cheaper) |
| `nomic-embed-text` | Embeddings in S4 semantic memory |
