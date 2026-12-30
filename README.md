# InBravo's Agent Harness & Eval Lab

Every agentic system lives or dies on two numbers: the **Quality of its answers** and the **Cost of producing them**. Everything in harness-lab maps back to those two.

harness-lab is a learning lab for AI agents. It teaches you how to build, improve, and measure them — using one fixed real-world scenario across seven progressively more capable agent architectures. The scenario never changes. Only the agent changes. That makes the trade-offs visible.

**Companion repos:** [agent-bench](https://github.com/inbravo/agent-bench) · [context-lab](https://github.com/inbravo/context-lab)

---

## How to follow this repo

If you are new here, do not start by running code. Start by understanding the shape of the journey.

```mermaid
graph LR
    W1[Week 1\nFixed Pipeline] --> W2[Week 2\nReAct Loop]
    W2 --> W3[Week 3\nMCP Protocol]
    W3 --> W4[Week 4\nBenchmark]
    W4 --> W5[Week 5\nMemory & Multi-Agent]
    W5 --> W6[Week 6\nEvals & Domain Extension]
    W6 --> W7[Week 7\nProduction Patterns]
```

Each week builds on the last. The scenario never changes — only the agent architecture changes. That is what makes the trade-offs visible.

| Week | What you learn | Key question it answers |
|---|---|---|
| 1 | Fixed pipeline | Why does tool order matter? |
| 2 | ReAct loop | How does an agent decide what to do next? |
| 3 | MCP protocol | Why do tools need to be services, not functions? |
| 4 | Benchmarking | How do you measure whether the agent actually improved? |
| 5 | Memory + multi-agent | When does one agent hit its limits? |
| 6 | Evals, guardrails, domain packs | How do you take this to a new industry? |
| 7 | Production runtime patterns | What do production harnesses actually do that demos and frameworks skip? |

**→ Full day-by-day plan with commands and checkpoints: [LEARNING_PLAN.md](LEARNING_PLAN.md)**

---

## The Scenario

A production system fires an alert at 2 a.m.:

```
ALERT: payment-api memory exhausted. Last exit code 137. Severity: P1.
```

An on-call engineer needs three things fast: what broke, what the evidence says, and what to do about it. In harness-lab, an AI agent answers those questions by calling four tools in the right order against a synthetic data store of 8 microservices.

| Tool | What it does |
|---|---|
| `classify_incident` | Reads the alert text and assigns a category (network / database / deployment) and severity |
| `gather_evidence` | Pulls logs and metrics for the affected service |
| `lookup_runbook` | Retrieves the playbook for this category and service |
| `check_deploy_history` | Checks recent deployments — called **only** when evidence suggests a deploy caused the issue |

A well-built agent produces:

> **Root cause:** OOM kill — heap exhausted under sustained transaction load  
> **Evidence:** 847 OOM Kill events, GC overhead 94%, heap usage 98%  
> **Fix:** Increase memory limit to 2 Gi, reduce connection pool size from 50 to 20

A poorly-built agent calls tools in the wrong order, passes wrong parameters, or writes a vague answer that does not cite evidence. The benchmark measures which kind you have — and by how much.

```mermaid
flowchart TD
    A([P1 Alert])
    A --> C

    C["classify_incident\nassign category + severity"]
    C --> G

    G["gather_evidence\nlogs + metrics"]
    G --> R

    R["lookup_runbook\nplaybook for this category"]
    R -->|deploy signal in logs?| D
    R --> AN

    D["check_deploy_history\nconditional"]
    D --> AN

    AN(["FINAL_ANSWER\nroot cause · evidence · fix"])

    style A  fill:#666,stroke:#fff,color:#fff
    style C  fill:#4a7ab5,stroke:#fff,color:#fff
    style G  fill:#4a7ab5,stroke:#fff,color:#fff
    style R  fill:#4a7ab5,stroke:#fff,color:#fff
    style D  fill:#7a5ba8,stroke:#fff,color:#fff
    style AN fill:#2e8b6e,stroke:#fff,color:#fff
```

---

## Quick Start

**Prerequisites:** Python 3.11+, [Ollama](https://ollama.com) running locally.

```bash
git clone https://github.com/inbravo/harness-lab.git
cd harness-lab
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Pull the models you need:

```bash
ollama pull qwen2.5:latest        # best tool-call accuracy in this repo
ollama pull llama3.1:8b           # lighter alternative
ollama pull gemma4:12b            # only for the backend swap and prompt matrix
```

Run the first working example:

```bash
python3 "[s1]-[fixed-pipeline]-[hand-built]-[ollama]/pipeline.py"
```

Dry-run the benchmark (no LLM calls — validates wiring):

```bash
python3 _shared/benchmark/benchmark.py --probe _shared/benchmark/benchmark_probe_ollama.py --dry-run
```

> Activate the venv (`source .venv/bin/activate`) at the start of every session.

---

## The Seven Patterns

Each step adds one architectural concept to the same incident investigator. The data, tools, and scenario stay fixed. Only the agent architecture changes — which makes the differences measurable.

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

| Step | Concept | What you learn |
|---|---|---|
| S1 | Workflow vs. Agent | When a fixed pipeline beats an LLM-driven one — and when it doesn't |
| S2 | Reason-Act-Observe loop | How to build the ReAct loop from scratch instead of hiding it inside a framework |
| S3 | Tool Design + MCP | How tool docstrings shape LLM behaviour; how MCP decouples tools from agents |
| S4 | Memory | How scratchpad, episodic, and semantic memory change what the agent can reason about |
| S5 | Multi-agent | When parallel workers beat a single agent; how to write a brief that keeps workers on task |
| S6 | Evals | How to grade tool selection, parameter accuracy, and answer quality without an LLM judge |
| S7 | Deployment Guardrails | Budget limits, approval gates, JSONL tracing, a CI eval gate, task-tiered model selection, consecutive failure stops, and context pruning |

Full learning path with example links:

| Step | Examples |
|---|---|
| S1 | [fixed-pipeline]([s1]-[fixed-pipeline]-[hand-built]-[ollama]/) · [dynamic-agent]([s1]-[dynamic-agent]-[langgraph]-[ollama]/) · [decomposition]([s1]-[decomposition]-[hand-built]-[ollama]/) |
| S2 | [react-loop]([s2]-[react-loop]-[hand-built]-[ollama]/) · [failure-modes]([s2]-[failure-modes]-[hand-built]-[ollama]/) · [loop-tracing]([s2]-[loop-tracing]-[hand-built]-[ollama]/) · [content-taint]([s2]-[content-taint]-[hand-built]-[ollama]/) |
| S3 | [tool-design]([s3]-[tool-design]-[hand-built]-[ollama]/) · [mcp-server]([s3]-[mcp-server]-[mcp-python]-[ollama]/) · [mcp-client]([s3]-[mcp-client]-[langgraph]-[ollama]/) · [deferred-tools]([s3]-[deferred-tools]-[hand-built]-[ollama]/) · [skills-pattern]([s3]-[skills-pattern]-[hand-built]-[ollama]/) · [backend-swap]([s3]-[backend-swap]-[hand-built]-[ollama]/) · [prompt-matrix]([s3]-[prompt-matrix]-[hand-built]-[ollama]/) |
| S4 | [scratchpad]([s4]-[scratchpad]-[hand-built]-[ollama]/) · [episodic-memory]([s4]-[episodic-memory]-[sqlite]-[ollama]/) · [semantic-memory]([s4]-[semantic-memory]-[chromadb]-[ollama]/) · [compaction]([s4]-[compaction]-[hand-built]-[ollama]/) · [prompt-caching]([s4]-[prompt-caching]-[hand-built]-[ollama]/) |
| S5 | [orchestrator-worker]([s5]-[orchestrator-worker]-[langgraph]-[ollama]/) · [parallel-workers]([s5]-[parallel-workers]-[crewai]-[ollama]/) · [worker-briefs]([s5]-[worker-briefs]-[hand-built]-[ollama]/) |
| S6 | [tool-grader]([s6]-[tool-grader]-[code]-[ollama]/) · [answer-grader]([s6]-[answer-grader]-[llm-judge]-[ollama]/) · [replay-suite]([s6]-[replay-suite]-[custom]-[ollama]/) · [outer-verify]([s6]-[outer-verify]-[hand-built]-[ollama]/) |
| S7 | [budget-enforcer]([s7]-[budget-enforcer]-[hand-built]-[ollama]/) · [approval-gate]([s7]-[approval-gate]-[hand-built]-[ollama]/) · [tracing]([s7]-[tracing]-[jsonl]-[ollama]/) · [eval-gate]([s7]-[eval-gate]-[ci]-[ollama]/) · [policy-as-code]([s7]-[policy-as-code]-[hand-built]-[ollama]/) · `model_for(task)` · `HardStop` · `prune_tool_outputs()` |

Follows the [KDNuggets Agentic System Design roadmap](https://www.kdnuggets.com/agentic-system-design-a-self-study-roadmap) (Bala Priya, 2026-11-16).

---

## How Harnesses Are Built

Based on a source-code study of 11 production coding harnesses (~4 million lines), every system converges on the same 7 subsystems — regardless of language, cloud provider, or task type. The S1–S7 progression maps onto these subsystems: each step adds one or two of them. Understanding the subsystems tells you *why* each step matters.

**Reference:** Barbaste et al., "Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents", arXiv 2609.00006, 2026.

| Subsystem | Minimal form | Full production form |
|---|---|---|
| Agent Loop | `while not done: llm() → tools()` | Turn-level checkpoint, stuck detection, HardStop on consecutive failures |
| LLM Integration | Direct API call | Model-for-task tiering, retry with backoff, streaming, token counting |
| Tools & Actions | Python functions passed as schemas | MCP server, deferred loading, skills/conditional activation, syntax-aware permissioning |
| Memory & Context | Full message history | LLM summarisation at threshold, agent-maintained memory, JIT repo context |
| Safety & Permissions | Prompt-level rules | Policy-as-code (YAML enforcer), untrusted-content delimiting, approval gate, budget cap |
| Orchestration | Single agent | Coordinator–worker, context forking, parallel sub-agents, outer verification loop |
| Extensibility | Hard-coded tools | Skills registry, hooks, middleware pipeline, switching-cost importers |

### Two things no production harness does

| Absence | What they use instead |
|---|---|
| General-purpose framework (LangChain, LangGraph, CrewAI, AutoGen) | Hand-built loops — 7 of 11 systems; 0 of 11 provider-native harnesses use a framework at runtime |
| Vector-embedding RAG as primary memory | LLM summarisation (7/11), agent-maintained memory (5/11), lineage compaction (3/11); vector RAG appears only as an optional add-on |

Both absences are intentional. Frameworks add switching cost and unpredictable tool call behaviour. Vector RAG for conversation history adds latency and embedding drift without meaningful recall gains over threshold-triggered summarisation.

### The two dimensions everything maps to

```
Quality (D1–D3)      Does the agent find the right answer, with the right tools, in the right order?
Cost (D-cost + D6)   How many tokens, steps, and wall-clock seconds did it take?
```

Every architectural choice in this lab — fixed pipeline vs. ReAct, eager vs. deferred tools, truncation vs. summarisation, prompt rules vs. policy-as-code — is a trade-off between these two. The benchmark measures both.

---

## Adapting to Your Domain

harness-lab is a framework, not just a demo. The incident investigation scenario is the carrier wave — the seven architectural patterns, the benchmark infrastructure, and the scoring rubric all transfer to any domain where an agent must call tools in the right order and produce a grounded answer.

**What stays the same (the framework):**

```
_shared/fixtures/scoring_rubric.py   D1 · D2 · D3 · cost graders — domain-agnostic
_shared/benchmark/benchmark.py       subprocess runner — works with any probe
_shared/observability/tracer.py      JSONL span tracer
_shared/context/budget.py            BudgetEnforcer context manager
All seven step folders      architectural patterns — unchanged
```

**What you replace (three files):**

| File | Replace with |
|---|---|
| `_shared/fixtures/incident_store.py` | Your domain data: records, histories, policies, playbooks |
| `[s3]-[mcp-server]-[fastmcp]-[ollama]/server.py` | Your 3–5 MCP tools that answer the domain's questions |
| `_shared/fixtures/golden_fixtures.json` | Your 16 test scenarios with golden tool sequences and answers |

**Example adaptations:**

| Domain | Your data store | Your tools | The agent investigates |
|---|---|---|---|
| Financial ops | Trade blotter, positions, settlement rules | `classify_exception` · `fetch_positions` · `lookup_settlement_rule` | Trade settlement failures |
| Customer support | Account history, SLA policies, resolution playbooks | `classify_complaint` · `fetch_account_history` · `lookup_resolution` | Customer escalations |
| Healthcare ops | Patient vitals, drug interactions, treatment protocols | `classify_alert` · `gather_vitals` · `lookup_protocol` | Patient monitoring alerts |
| Data quality | Pipeline lineage, DQ rules, anomaly history | `classify_anomaly` · `fetch_lineage` · `lookup_dq_rule` | Pipeline data failures |
| Legal & compliance | Contract clauses, regulatory rules, precedents | `classify_obligation` · `fetch_clauses` · `lookup_regulation` | Contract review flags |

The scoring rubric adapts automatically — update the keyword lists in your golden fixtures and the D1 / D2 / D3 graders work without code changes.

---

## How the Agent Talks to the LLM

Every LLM call in harness-lab sends a list of **messages**, each with a role:

| Role | Who writes it | What it carries |
|---|---|---|
| `system` | Developer | Persona, output format, constraints. Sent on every call. Models give it higher weight than the user message. |
| `user` | Your code | The alert text, tool results, follow-up inputs. In a ReAct loop, each tool result is fed back as a new `user` message. |
| `assistant` | The LLM | Its own previous reply. Re-sent in multi-turn loops so the model remembers what it decided. |

**Single-turn** (pipeline.py, decompose.py) — one round trip, two messages:
```python
messages = [
    {"role": "system", "content": "You are an incident analyst. Output JSON only."},
    {"role": "user",   "content": "Alert: payment-api OOM. Investigate."},
]
```

**Multi-turn ReAct loop** (react-loop, dynamic-agent) — the full history is re-sent to the LLM on every step:
```python
messages = [
    {"role": "system",    "content": "You are an agent. Tools: …"},
    {"role": "user",      "content": "Investigate: payment-api OOM"},
    {"role": "assistant", "content": "I'll call classify_incident"},   # step 1
    {"role": "user",      "content": "<tool result: {category:…}>"},   # observation
    {"role": "assistant", "content": "Now I'll gather evidence"},      # step 2
    {"role": "user",      "content": "<tool result: {logs:…}>"},       # observation
]
```

The history growing on every step is what "context window fills up" means — and why S4 compaction exists. Set `LLM_LOG=1` to see every message in the logs.

---

## The Benchmark

```mermaid
flowchart TD
    FX[("golden_fixtures.json\n16 scenarios\n8 canonical · 5 distractor · 3 edge-case")]
    RN["benchmark.py\nsubprocess runner"]
    SC["scoring_rubric.py\nD1 · D2 · D3 · cost"]
    RP[["results table\n+ JSON output"]]

    subgraph loop["ReAct loop — once per fixture"]
        PR["benchmark_probe.py\ntrace-emitting agent"]
        SV["server.py\nS3 MCP server · 4 tools"]
        PR -->|MCP stdio| SV
        SV -->|tool results| PR
    end

    FX -->|fixture + alert| RN
    RN -->|BENCHMARK_ALERT env| loop
    loop -->|JSONL events| RN
    RN -->|trace dict| SC
    SC --> RP

    style FX fill:#4a7ab5,stroke:#fff,color:#fff
    style RN fill:#2e8b6e,stroke:#fff,color:#fff
    style PR fill:#2e8b6e,stroke:#fff,color:#fff
    style SV fill:#7a5ba8,stroke:#fff,color:#fff
    style SC fill:#b54a4a,stroke:#fff,color:#fff
    style RP fill:#666666,stroke:#fff,color:#fff
```

```bash
# Ollama probe (no API key needed)
python3 _shared/benchmark/benchmark.py --probe _shared/benchmark/benchmark_probe_ollama.py --layer canonical

# Anthropic probe (requires ANTHROPIC_API_KEY)
python3 _shared/benchmark/benchmark.py --layer canonical

# Single fixture
python3 _shared/benchmark/benchmark.py --fixtures FIX-001

# Full suite with JSON output
python3 _shared/benchmark/benchmark.py --out results/$(date +%F).json
```

Exit code `0` = all pass · `1` = any fail — ready to gate CI.

| Dimension | Measures | Threshold |
|---|---|---|
| D1 | Answer quality — root cause, evidence, fix keyword coverage | ≥ 0.70 |
| D2 | Tool selection — right tools, right order, no forbidden calls | ≥ 0.80 |
| D3 | Parameter accuracy — exact match against golden parameters | ≥ 0.90 |
| Cost | Step and token budget adherence | informational |

See [BENCHMARKS.md](BENCHMARKS.md) for the full dimension map, fixture layer design, benchmark standards, and open gap register.

See [BENCHMARK_RADAR.md](BENCHMARK_RADAR.md) for the landscape of open benchmarks harness-lab draws from — including MCPAgentBench, OntologyBench, UNDERWRITE (insurance), and BankerToolBench (BFSI) — and the gap in the field that harness-lab is positioned to fill.

| Step | Dimensions wired | Key gap |
|---|---|---|
| S1 | D1 · D4 | D2 D3 not measurable before tools introduced |
| S2 | D1 · D4 · D5p | No systematic pass^k harness |
| S3 | D1 · D2 · **D3** | D3 now wired via golden fixtures |
| S4 | D1 · D5p | Memory off/on runner: `check_memory_payoff.py` · no retrieval precision/recall grader |
| S5 | D1 · D4 | No parallelisation efficiency metric |
| S6 | D1 · D2 | D3 grader (P1) · D5 harness (P2) |
| S7 | D6 · D-cost · gates D1 | No BFCL safety-track CI integration |

---

## Shared Infrastructure

```
_shared/
├── llm/
│   ├── ollama_client.py          # get_llm() + model_for(task) — task-tiered model selection
│   ├── backends.json             # model, endpoint and request fields per backend
│   └── backends.py               # load_backend(name) from that file
├── context/
│   ├── budget.py                 # BudgetEnforcer — step, time, cost + consecutive failure cap (HardStop)
│   ├── context_pruner.py        # prune_tool_outputs() — truncate stale tool results to prevent loop bloat
│   ├── finish_rule.py           # when an agent loop must stop calling tools and answer
│   ├── investigate_loop.py      # one ReAct loop, so only the model or prompt changes
│   └── prompt_layouts.py        # the same prompt as plain, markdown and XML
├── fixtures/
│   ├── incident_store.py         # 8 synthetic services: logs, metrics, runbooks, deploy history
│   ├── evidence_tools.py         # search_logs and check_metrics over the incident store
│   ├── incident_generator.py     # 30 synthetic incidents, deterministic seed
│   ├── golden_fixtures.json      # 16 benchmark scenarios (8 canonical · 5 distractor · 3 edge-case)
│   ├── fixture_schema.json       # JSON Schema — field-level validation
│   └── scoring_rubric.py         # D1 · D2 · D3 · cost graders; importable
├── observability/
│   ├── tracer.py                 # JSONL span tracer (TRACE=1 to enable)
│   ├── logging_config.py         # structured logging for the harness.* hierarchy
│   └── trace_decorator.py        # @trace_module — ENTER/EXIT logging on every function
└── benchmark/
    ├── grader.py                 # tool / argument / answer graders (S1–S2 tool names)
    ├── benchmark_probe.py        # Anthropic-backed trace-emitting agent
    ├── benchmark_probe_ollama.py # Ollama-backed trace-emitting agent
    ├── benchmark.py             # fixture runner: load → probe → score → report
    ├── check_memory_payoff.py   # S4 memory off and on: quality and cost
    └── fixture_runs.py          # score runs on the learning and test alerts
```

---

## Folder Naming

```
[s<N>]-[concept]-[framework]-[model]/
```

`s<N>` = roadmap step · `framework` = `hand-built` | `langgraph` | `crewai` | `mcp-python` | `fastmcp` | `custom` | `code` | `ci`

---

## Ollama Models

| Model | Used for | Why |
|---|---|---|
| `qwen2.5:latest` | Main agent | Best tool-call accuracy of available local models |
| `llama3.1:8b` | Main agent (lighter) | Good tool-call support, lower memory |
| `gemma4:12b` | Backend swap and prompt matrix | A third model family; run with thinking off |
| `qwen2.5:3b` | LLM judge in S6 | Cheaper; sufficient for grading |
