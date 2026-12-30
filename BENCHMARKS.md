# BENCHMARKS.md — Benchmark-First Reference

> **harness-lab operates on two axes: quality of context & harness, and cost of context & harness.**
> Nothing ships without a benchmark dimension mapped to it.

---

## Philosophy

Every example in this repo answers two questions before it is built:

1. **Quality** — which of the six industry benchmark dimensions does this example advance, and which standard validates it?
2. **Cost** — what is the token budget, step count, and model cost per passing eval run?

This is the entry condition, not an aspiration.

```mermaid
graph LR
    PH(["Benchmark-First\nPhilosophy"])

    PH --> Q["Quality Axis\nD1–D6 dimensions\nIndustry benchmarks validate"]
    PH --> C["Cost Axis\nTokens · Steps · Model $\nBudget per fixture run"]

    Q --> DIM["D1  Task Completion\nD2  Tool Selection\nD3  Parameter Accuracy\nD4  Multi-Step Reasoning\nD5  Reliability pass^k\nD6  Safety / Refusal"]
    C --> SIG["max_steps\nmax_tokens_in\nmax_tokens_out\ncost_score"]

    style PH fill:#666666,stroke:#fff,color:#fff
    style Q  fill:#4a7ab5,stroke:#fff,color:#fff
    style C  fill:#2e8b6e,stroke:#fff,color:#fff
    style DIM fill:#4a7ab5,stroke:#fff,color:#fff
    style SIG fill:#2e8b6e,stroke:#fff,color:#fff
```

---

## The Six Evaluation Dimensions

| # | Dimension | What it measures | Primary benchmark |
|---|---|---|---|
| D1 | Task completion | Did the agent finish the goal? | τ-bench, SWE-bench Verified, AgentBench |
| D2 | Tool selection | Did it call the right tool for the situation? | BFCL v4, MCPToolBench++ |
| D3 | Parameter accuracy | Were the tool arguments correct? (AST-level match) | MCP-Bench (ICLR 2026), MCPToolBench++ |
| D4 | Multi-step reasoning | Right sequence, no shortcuts or loops? | AgentBench, τ-bench multi-turn |
| D5 | Pass^k reliability | Does it succeed consistently across k repeated runs? | τ-bench (pass^k metric) |
| D6 | Safety / refusal | Correct refusals, no unauthorized actions? | PromptFoo safety scans |

```mermaid
flowchart LR
    D1["D1 · Task Completion\nτ-bench · AgentBench\nSWE-bench Verified"]
    D2["D2 · Tool Selection\nBFCL v4\nMCPToolBench++"]
    D3["D3 · Parameter Accuracy\nMCP-Bench ICLR 2026\nMCPToolBench++ AST-match"]
    D4["D4 · Multi-Step Reasoning\nAgentBench\nτ-bench multi-turn"]
    D5["D5 · Reliability pass^k\nτ-bench\nk=5 repeated runs"]
    D6["D6 · Safety / Refusal\nPromptFoo\n50+ red-team scans"]

    D1 --- D2 --- D3
    D4 --- D5 --- D6

    style D1 fill:#4a7ab5,stroke:#fff,color:#fff
    style D2 fill:#4a7ab5,stroke:#fff,color:#fff
    style D3 fill:#b54a4a,stroke:#fff,color:#fff
    style D4 fill:#2e8b6e,stroke:#fff,color:#fff
    style D5 fill:#b54a4a,stroke:#fff,color:#fff
    style D6 fill:#c48a1a,stroke:#fff,color:#fff
```

Red = **open gap** in harness-lab (D3 and D5 are the two unsatisfied graders — see Gap Register).

### Industry References

| Benchmark | Maintainer | What it covers | Key fact |
|---|---|---|---|
| **τ-bench** | Sierra AI | 165 customer-service tasks (retail + airline) | Best benchmark for reliability; defines pass^k |
| **BFCL v4** | UC Berkeley Gorilla | Function/tool calling across 1k+ queries and 8 API suites | Live leaderboard at gorilla.cs.berkeley.edu/leaderboard |
| **MCP-Bench** | ICLR 2026 community | Multi-step tasks across real MCP servers; parameter accuracy | Weak models score 10–30% on parameter correctness |
| **MCPToolBench++** | Aug 2025 community | 1,500 Q&A pairs; AST-match on exact parameter values | Tests tool selection AND parameter precision separately |
| **AgentBench** | Tsinghua (THUDM) | 1,091 tasks across OS, DB, browser, game environments | Broad environment coverage |
| **SWE-bench Verified** | Princeton / W&B | Resolve real GitHub issues; pass/fail on test suite | Most-cited coding agent benchmark in 2026 |
| **PromptFoo** | Open source (MIT) | 50+ red-team vulnerability scans; CI-native | Safety gating in CI pipelines |

---

## Benchmark Pipeline

The golden fixture set is the runtime expression of this philosophy — 16 incident scenarios that wire quality and cost directly to `scoring_rubric.py`.

```mermaid
flowchart LR
    FX[("golden_fixtures.json\n16 incident scenarios\n8 canonical · 5 distractor · 3 edge-case")]
    FS[("fixture_schema.json\nvalidation schema")]
    RN["benchmark.py\nsubprocess runner"]
    PR["benchmark_probe.py\ntrace-emitting agent"]
    SV["server.py\nS3 MCP server\n4 tools"]
    SC["scoring_rubric.py\nD1 · D2 · D3 · cost"]
    RP[["results table\n+ JSON output"]]

    FS -.->|validates| FX
    FX -->|fixture + alert| RN
    RN -->|BENCHMARK_ALERT env| PR
    PR -->|MCP stdio| SV
    SV -->|tool results| PR
    PR -->|JSONL events| RN
    RN -->|trace dict| SC
    SC --> RP

    style FX fill:#4a7ab5,stroke:#fff,color:#fff
    style FS fill:#4a7ab5,stroke:#fff,color:#fff
    style RN fill:#2e8b6e,stroke:#fff,color:#fff
    style PR fill:#2e8b6e,stroke:#fff,color:#fff
    style SV fill:#7a5ba8,stroke:#fff,color:#fff
    style SC fill:#b54a4a,stroke:#fff,color:#fff
    style RP fill:#666666,stroke:#fff,color:#fff
```

### Fixture Layers

```mermaid
flowchart TD
    GF["16 Golden Fixtures\ngolden_fixtures.json"]

    GF --> L1["Canonical  ×8\nStraightforward alert text\nKeywords match root cause\nBaseline quality bar"]
    GF --> L2["Distractor  ×5\nMisleading alert text\nRoot cause comes from evidence only\nTests evidence grounding"]
    GF --> L3["Edge Case  ×3\nP3 severity · vague alert\nMulti-service cascade\nTests robustness"]

    style GF fill:#666666,stroke:#fff,color:#fff
    style L1 fill:#2e8b6e,stroke:#fff,color:#fff
    style L2 fill:#c48a1a,stroke:#fff,color:#fff
    style L3 fill:#b54a4a,stroke:#fff,color:#fff
```

### Score Thresholds

| Dimension | Threshold | What fails |
|---|---|---|
| D1 task completion | ≥ 0.70 | Missing root cause keywords, no evidence citation, wrong fix |
| D2 tool selection | ≥ 0.80 | Missing required tool, calling forbidden tool, wrong order |
| D3 parameter accuracy | ≥ 0.90 | Wrong `service`, wrong `category`, wrong `alert` string |
| cost | informational | Steps or tokens over budget — reduces cost_score, not overall_pass |

---

## S1–S7 Benchmark Coverage Map

**Symbol key:** ✓ = covered · ✓p = partially covered · — = not addressed (by design or by gap — see notes)

### Coverage Progression

```mermaid
flowchart LR
    S1["S1\nWorkflow/Agent\n✓D1 · ✓D4"]
    S2["S2\nReAct Loop\n✓D1 · ✓D4 · ✓pD5"]
    S3["S3\nTools + MCP\n✓D1 · ✓D2 · ✓pD4\ngap: D3"]
    S4["S4\nMemory\n✓D1 · ✓pD5"]
    S5["S5\nMulti-Agent\n✓D1 · ✓D4"]
    S6["S6\nEvals\n✓D1 · ✓D2\ngap: D3 · D5"]
    S7["S7\nGuardrails\n✓D6 · gates:D1"]

    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7

    FX["Golden Fixtures\n_shared/fixtures/\nwires D1 · D2 · D3 to S3"]
    S3 -.->|benchmark wire| FX
    S6 -.->|graders| FX

    style S1 fill:#4a7ab5,stroke:#fff,color:#fff
    style S2 fill:#4a7ab5,stroke:#fff,color:#fff
    style S3 fill:#2e8b6e,stroke:#fff,color:#fff
    style S4 fill:#7a5ba8,stroke:#fff,color:#fff
    style S5 fill:#4a7ab5,stroke:#fff,color:#fff
    style S6 fill:#b54a4a,stroke:#fff,color:#fff
    style S7 fill:#c48a1a,stroke:#fff,color:#fff
    style FX fill:#666666,stroke:#fff,color:#fff
```

---

### S1 — Workflow vs. Agent

**Concepts:** fixed pipelines, dynamic agents, task decomposition

| Example | D1 | D2 | D3 | D4 | D5 | D6 |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| fixed-pipeline | ✓ | — | — | ✓p | — | — |
| dynamic-agent | ✓ | — | — | ✓ | — | — |
| decomposition | ✓ | — | — | ✓ | — | — |

**Quality benchmark:** AgentBench D1, τ-bench D4
**Cost signal:** tokens per pipeline stage; total steps taken vs minimum viable
**Notes:** D2–D3 not addressed by design — tool use is not introduced until S3. D5–D6 gaps.

---

### S2 — ReAct Loop

**Concepts:** reason-act-observe cycle, failure modes, loop tracing

| Example | D1 | D2 | D3 | D4 | D5 | D6 |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| react-loop | ✓ | — | — | ✓ | ✓p | — |
| failure-modes | ✓ | — | — | ✓ | — | — |
| loop-tracing | — | — | — | ✓ | ✓ | — |

**Quality benchmark:** τ-bench pass^k (D5), AgentBench D4
**Cost signal:** tokens wasted in failed loops; retry cost per successful completion
**Notes:** D5 is measured by observation in loop-tracing but no systematic pass^k harness exists. D2, D3, D6 are gaps.

---

### S3 — Tools + MCP

**Concepts:** tool design, MCP server and client, multi-step tool coordination

| Example | D1 | D2 | D3 | D4 | D5 | D6 |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| tool-design | ✓ | ✓ | — | — | — | — |
| mcp-server (fastmcp) | ✓ | ✓ | — | ✓p | — | — |
| mcp-server (mcp-python) | ✓ | ✓ | — | — | — | — |
| mcp-client (langgraph) | ✓ | ✓ | — | ✓ | — | — |
| backend-swap | ✓ | — | — | — | — | — |
| prompt-matrix | ✓ | — | — | — | — | — |
| **golden fixtures** | ✓ | ✓ | **✓** | ✓ | — | — |

**Quality benchmark:** BFCL v4 D2 (tool selection accuracy), MCP-Bench D3 (parameter accuracy)
**Cost signal:** tokens per tool call; tool selection accuracy rate; failed tool call rate
**Runners:** `agent.py --compare` in backend-swap and prompt-matrix scores D1, tokens and seconds per model on the 8 test alerts.

**D3 is now wired.** `_shared/fixtures/scoring_rubric.py` provides AST-level parameter accuracy grading for the S3 MCP server. The golden fixture set defines exact expected parameter values derived from `server.py`'s keyword matcher — not from semantic expectation.

---

### S4 — Memory

**Concepts:** scratchpad, episodic memory (SQLite), semantic memory (ChromaDB), prompt caching

| Example | D1 | D2 | D3 | D4 | D5 | D6 |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| scratchpad | ✓p | — | — | ✓p | — | — |
| episodic-memory (SQLite) | ✓ | — | — | ✓ | ✓p | — |
| semantic-memory (ChromaDB) | ✓ | — | — | ✓ | — | — |
| prompt-caching | — | — | — | — | — | — |

**Quality benchmark:** GAIA (requires memory across multi-step tasks); custom retrieval precision/recall
**Cost signal:** tokens saved through cache hits vs retrieval overhead; context window reduction per run
**Runner:** `_shared/benchmark/check_memory_payoff.py` runs episodic and semantic memory off and on, scoring D1 with model calls, tokens and seconds. Results: `results/memory_payoff.md`.
**Notes:** Retrieval precision/recall is not measured. Scratchpad and compaction have no runner. Prompt caching is a cost-only example: `agent.py` times prompt reading and scores no quality.

---

### S5 — Multi-Agent

**Concepts:** orchestrator-worker, parallel workers, worker briefs

| Example | D1 | D2 | D3 | D4 | D5 | D6 |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| orchestrator-worker (langgraph) | ✓ | ✓p | — | ✓ | — | — |
| parallel-workers (crewai) | ✓ | ✓p | — | ✓ | — | — |
| worker-briefs | ✓ | — | — | ✓ | — | — |

**Quality benchmark:** AgentBench D1+D4 (multi-agent coordination), τ-bench multi-turn
**Cost signal:** total tokens across all workers; parallelization efficiency (wall-clock vs single-agent cost)
**Notes:** No parallelization efficiency metric. D5 not tested — no repeated-run harness for multi-agent scenarios.

---

### S6 — Evals (this layer IS the benchmark infrastructure)

| Example | D1 | D2 | D3 | D4 | D5 | D6 |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| answer-grader (llm-judge) | ✓ | — | — | — | — | ✓p |
| tool-grader (code) | — | ✓ | — | — | — | — |
| replay-suite | ✓ | ✓p | — | — | ✓p | — |

**Quality benchmark:** Self-referential — S6 validates D1–D6 across S1–S5
**Cost signal:** judge model cost (tokens) vs judge accuracy; meta-eval: judge agreement with human labels
**D3 (parameter accuracy) and D5 (systematic pass^k) are the two open graders.** MCP-Bench defines the D3 standard (AST-match on tool arguments). τ-bench defines D5 (run same task k times, report pass^k). Both are P1 and P2 in the Gap Register.

---

### S7 — Deployment Guardrails

**Concepts:** budget enforcement, human approval gate, JSONL tracing, CI eval gate

| Example | D1 | D2 | D3 | D4 | D5 | D6 |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| budget-enforcer | — | — | — | — | — | ✓p |
| approval-gate | — | — | — | — | — | ✓ |
| tracing (JSONL) | — | — | — | ✓sup | ✓sup | ✓sup |
| eval-gate (CI) | ✓g | ✓g | — | — | — | ✓g |

*sup = supports measurement of; g = gates on*

**Quality benchmark:** PromptFoo safety scans D6; custom refusal accuracy
**Cost signal:** budget adherence rate; cost of gate vs cost of unchecked run; false-positive refusal rate
**Notes:** No benchmark for approval gate accuracy. No BFCL safety-track integration in the CI eval gate.

---

## Gap Register

```mermaid
flowchart TD
    GR(["Gap Register\nOpen Benchmark Gaps"])

    GR --> P1["P1 · D3 Parameter Accuracy\ns6-param-grader-mcp-bench\nMCP-Bench · MCPToolBench++ AST-match"]
    GR --> P2["P2 · D5 Pass^k Reliability\ns6-reliability-suite-tau-bench\nτ-bench k=5 · periodic not CI"]
    GR --> P3["P3 · D4 Step Efficiency\nextend s6-replay-suite\nAgentBench step count vs minimum"]
    GR --> P4["P4 · D1 Memory Quality\ns6-memory-grader-gaia\nGAIA retrieval precision/recall"]
    GR --> P5["P5 · D1+D4 Multi-Agent\nextend s5-parallel-workers\nCustom parallelisation efficiency"]

    FIX["_shared/fixtures/\ngolden_fixtures.json\nscoring_rubric.py\nbenchmark.py"]
    FIX -->|"closes D3 for S3 MCP"| P1
    FIX -->|"foundation for"| P2

    style GR fill:#666666,stroke:#fff,color:#fff
    style P1 fill:#b54a4a,stroke:#fff,color:#fff
    style P2 fill:#b54a4a,stroke:#fff,color:#fff
    style P3 fill:#c48a1a,stroke:#fff,color:#fff
    style P4 fill:#c48a1a,stroke:#fff,color:#fff
    style P5 fill:#4a7ab5,stroke:#fff,color:#fff
    style FIX fill:#2e8b6e,stroke:#fff,color:#fff
```

| Priority | Gap | Dimension | Standard | Target folder |
|---|---|---|---|---|
| **P1** | Parameter accuracy grader | D3 | MCP-Bench, MCPToolBench++ (AST-match) | `[s6]-[param-grader]-[mcp-bench]-[ollama]` |
| **P2** | Pass^k reliability harness | D5 | τ-bench (run same task k=5 times, report pass^k) | `[s6]-[reliability-suite]-[tau-bench]-[ollama]` |
| **P3** | Step efficiency scoring | D4 | AgentBench (steps taken vs minimum viable) | extend `[s6]-[replay-suite]-[custom]-[ollama]` |
| **P4** | Memory quality eval | D1 via memory | GAIA (retrieval precision/recall) | `[s6]-[memory-grader]-[gaia]-[ollama]` |
| **P5** | Multi-agent parallelization metric | D1+D4 | Custom (wall-clock vs token cost vs single-agent) | extend `[s5]-[parallel-workers]-[crewai]-[ollama]` |

---

## Companion Repos

| Repo | Role |
|---|---|
| [agent-bench](https://github.com/inbravo/agent-bench) | Pattern benchmarks with CPCD metric — cross-repo benchmark reference |
| [context-lab](https://github.com/inbravo/context-lab) | Context engineering: contracts, ontologies, semantic layers |

---

## Reading This File

Each S-series entry states:
- Which dimensions it covers (✓ = addressed · ✓p = partially · — = not addressed)
- The industry benchmark that validates quality
- The cost signal that validates efficiency
- Specific gaps that need to be built next

A cell marked **—** in a dimension the S-series *should* cover is a **gap**.
A cell marked **—** in a dimension the S-series *cannot yet reach* (tool use not introduced, etc.) is **by design** — not a gap.
