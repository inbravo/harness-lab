# harness-lab — 6-Week Learning Plan

A hands-on, day-by-day plan for going from zero to running, benchmarking, and extending agentic AI systems. No prior agent experience needed. You need Python, Ollama, and 1–2 hours a day.

**What you will be able to do by the end:**
- Explain what an agentic AI system is and why tool order matters
- Run seven architectural patterns from fixed pipelines to multi-agent systems
- Benchmark any agent and interpret D1/D2/D3 results
- Extend harness-lab to a new domain (insurance, finance, etc.)

---

## Progression map

```mermaid
graph LR
    W1[Week 1\nFixed Pipeline\nS1] --> W2[Week 2\nReAct Loop\nS1 dynamic · S2]
    W2 --> W3[Week 3\nMCP Protocol\nS3]
    W3 --> W4[Week 4\nBenchmark\nD1 · D2 · D3]
    W4 --> W5[Week 5\nMemory & Multi-Agent\nS4 · S5]
    W5 --> W6[Week 6\nEvals & Extension\nS6 · S7 · Domain packs]
    W6 --> W7[Week 7\nProduction Patterns\narXiv 2609.00006]
```

---

## Setup (before Week 1)

```bash
# 1. Clone
git clone https://github.com/inbravo/harness-lab.git
cd harness-lab

# 2. Virtual environment
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. Ollama — pull a small model
ollama pull qwen2.5:7b        # ~4 GB, fast enough for all examples
ollama serve                   # keep running in a separate terminal

# 4. Verify
python3 _shared/benchmark/benchmark.py --dry-run
```

---

## Week 1 — The Fixed Pipeline (S1)

**Theme:** Understand what an agent is, what a tool is, and why the order of tool calls matters.

### Day 1 — Read the scenario
- Read [README.md](README.md) fully (20 min)
- Read [_shared/fixtures/incident_store.py](_shared/fixtures/incident_store.py) — this is the synthetic data the agent works with
- **Question to answer:** What are the 4 tools? What does each return?

### Day 2 — Run the fixed pipeline

→ Read first: [[s1]-[fixed-pipeline] README]([s1]-[fixed-pipeline]-[hand-built]-[ollama]/README.md)

```bash
cd [s1]-[fixed-pipeline]-[hand-built]-[ollama]
python3 pipeline.py
```

Code: [[s1]-[fixed-pipeline]-[hand-built]-[ollama]/pipeline.py]([s1]-[fixed-pipeline]-[hand-built]-[ollama]/pipeline.py)

Read the code before running. Trace the tool call sequence in your head first.
**Question to answer:** What happens if the alert is about a database issue but the pipeline always calls `lookup_runbook("network")`?

### Day 3 — Break it intentionally
- Edit [pipeline.py]([s1]-[fixed-pipeline]-[hand-built]-[ollama]/pipeline.py): in `run()`, call `step_symptoms` before `step_classify` (move the `step_symptoms` call up, before `c =` is assigned)
- Run again. What breaks? Why?
- Restore the original order.
- **Insight:** `step_symptoms` receives `c` (the classify output) as an argument — it cannot run before `step_classify` produces it. Fixed pipelines are brittle because step order is hard-coded, not reasoned.

### Day 4 — Read the decomposition variant

→ Read first: [[s1]-[decomposition] README]([s1]-[decomposition]-[hand-built]-[ollama]/README.md)

```bash
cd [s1]-[decomposition]-[hand-built]-[ollama]
python3 decompose.py
```

Code: [[s1]-[decomposition]-[hand-built]-[ollama]/decompose.py]([s1]-[decomposition]-[hand-built]-[ollama]/decompose.py)

Compare to the fixed pipeline. What is different about how the task is broken down? Look for the `■`/`○` labels in the output — those are "fixed" vs "open-ended" tasks.

### Day 5 — Week 1 checkpoint
Write (in a text file or notebook) answers to:
1. What is a tool in the context of an agent?
2. Why does the fixed pipeline fail on edge cases?
3. What would a better pipeline need to do?

**Done when:** You can explain the fixed pipeline's failure mode in one sentence.

---

## Week 2 — The ReAct Loop (S1 dynamic + S2)

**Theme:** The agent decides which tool to call next based on what it has seen so far — not a pre-written script.

### Day 1 — Run the dynamic agent

→ Read first: [[s1]-[dynamic-agent] README]([s1]-[dynamic-agent]-[langgraph]-[ollama]/README.md)

```bash
cd [s1]-[dynamic-agent]-[langgraph]-[ollama]
python3 agent.py
```

Code: [[s1]-[dynamic-agent]-[langgraph]-[ollama]/agent.py]([s1]-[dynamic-agent]-[langgraph]-[ollama]/agent.py)

Watch the tool calls appear one by one. The model is deciding each step.
Find where the LLM decides the next tool.

### Day 2 — Trace the loop manually
- Run again with a different alert (edit the input string in `agent.py`)
- Draw the loop on paper: Thought → Action → Observation → Thought …
- **Question:** How does the agent know when to stop?

### Day 3 — The raw ReAct loop (no framework)

→ Read first: [[s2]-[react-loop] README]([s2]-[react-loop]-[hand-built]-[ollama]/README.md)

```bash
cd [s2]-[react-loop]-[hand-built]-[ollama]
python3 agent.py
```

Code: [[s2]-[react-loop]-[hand-built]-[ollama]/agent.py]([s2]-[react-loop]-[hand-built]-[ollama]/agent.py)

This does the same thing as S1 dynamic but without LangGraph.
Compare the two implementations. What does LangGraph give you for free?

### Day 4 — Failure modes

→ Read first: [[s2]-[failure-modes] README]([s2]-[failure-modes]-[hand-built]-[ollama]/README.md)

```bash
cd [s2]-[failure-modes]-[hand-built]-[ollama]
python3 failure_modes.py           # run all 5 failure modes
python3 failure_modes.py --mode F3 # early final answer only
```

Code: [[s2]-[failure-modes]-[hand-built]-[ollama]/failure_modes.py]([s2]-[failure-modes]-[hand-built]-[ollama]/failure_modes.py)

Read the code before running. What failure is each mode demonstrating?
**Common failures:** hallucinated tool calls, infinite loops, wrong parameters.

### Day 5 — Loop tracing

→ Read first: [[s2]-[loop-tracing] README]([s2]-[loop-tracing]-[hand-built]-[ollama]/README.md)

```bash
cd [s2]-[loop-tracing]-[hand-built]-[ollama]
python3 agent.py        # run investigation, writes trace file
python3 viewer.py       # render the latest trace as a call tree
```

Code: [[s2]-[loop-tracing]-[hand-built]-[ollama]/agent.py]([s2]-[loop-tracing]-[hand-built]-[ollama]/agent.py) · [viewer.py]([s2]-[loop-tracing]-[hand-built]-[ollama]/viewer.py)

**Week 2 checkpoint:** Can you read the call tree and say at each step: what did the model think, what did it do, and what did it observe?

---

## Week 3 — MCP: The Protocol Layer (S3)

**Theme:** Tools become services. Any client — not just this Python script — can call them.

### Day 1 — What is MCP?

→ Read first: [[s3]-[mcp-server]-[fastmcp] README]([s3]-[mcp-server]-[fastmcp]-[ollama]/README.md)

Read the top of [server.py]([s3]-[mcp-server]-[fastmcp]-[ollama]/server.py) (the docstring only).
Key concepts: stdio transport · JSON-RPC · tool descriptors · `@mcp.tool()`
**Question:** What is the difference between calling a Python function and calling an MCP tool?

### Day 2 — Run the MCP server and client

```bash
# List tools without starting a client
cd [s3]-[mcp-server]-[fastmcp]-[ollama]
python3 server.py --list-tools
```

```bash
# Run the LangGraph client — it auto-launches the server
cd [s3]-[mcp-client]-[langgraph]-[ollama]
python3 agent.py
```

→ Read first: [[s3]-[mcp-client] README]([s3]-[mcp-client]-[langgraph]-[ollama]/README.md)

Code: [[s3]-[mcp-server]-[fastmcp]-[ollama]/server.py]([s3]-[mcp-server]-[fastmcp]-[ollama]/server.py) · [[s3]-[mcp-client]-[langgraph]-[ollama]/agent.py]([s3]-[mcp-client]-[langgraph]-[ollama]/agent.py)

The client does not import `server.py` — it launches it as a subprocess and talks to it over stdio.

### Day 3 — Tool design matters

→ Read first: [[s3]-[tool-design] README]([s3]-[tool-design]-[hand-built]-[ollama]/README.md)

```bash
cd [s3]-[tool-design]-[hand-built]-[ollama]
python3 tool_design.py
```

Code: [[s3]-[tool-design]-[hand-built]-[ollama]/tool_design.py]([s3]-[tool-design]-[hand-built]-[ollama]/tool_design.py)

Compare tool descriptions: name-only (v1) vs. what-it-does (v2) vs. what+when+returns (v3).
**Insight:** The tool's docstring is part of the prompt. Write it like instructions, not documentation.

### Day 4 — The distractor server

→ Read the tool list: [[s3]-[mcp-server]-[fastmcp] README]([s3]-[mcp-server]-[fastmcp]-[ollama]/README.md)

```bash
python3 "[s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py" --list-tools
```

Code: [[s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py]([s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py)

Read the 6 distractor tools. Why is each one plausible but wrong?
**Question:** Which distractor is most dangerous? (Most likely to fool the model?)

### Day 5 — MCP Python SDK variant

→ Read first: [[s3]-[mcp-server]-[mcp-python] README]([s3]-[mcp-server]-[mcp-python]-[ollama]/README.md)

```bash
cd [s3]-[mcp-server]-[mcp-python]-[ollama]
python3 server.py --list-tools
```

Code: [[s3]-[mcp-server]-[mcp-python]-[ollama]/server.py]([s3]-[mcp-server]-[mcp-python]-[ollama]/server.py)

Compare to the FastMCP version. Same tools, different SDK. What changes?
**Week 3 checkpoint:** You can explain what MCP is to someone who knows Python but not agents.

---

## Week 4 — Benchmarking: Measure Everything (D1 · D2 · D3)

**Theme:** You cannot improve what you cannot measure. Run the benchmark, read the numbers, understand what each dimension tests.

### Day 1 — Read the scoring rubric
- Read [BENCHMARKS.md](BENCHMARKS.md) and [BENCHMARK_RADAR.md](BENCHMARK_RADAR.md)
- Read [_shared/fixtures/scoring_rubric.py](_shared/fixtures/scoring_rubric.py) (docstring and Call flow only — skip the implementation for now)
- **Key question:** What is the difference between D1, D2, and D3?

### Day 2 — Read the fixtures

```bash
cat _shared/fixtures/golden_fixtures.json | python3 -m json.tool | head -60
```

Code: [_shared/fixtures/golden_fixtures.json](_shared/fixtures/golden_fixtures.json)

Pick one fixture. Read its `alert`, `expected_tools`, `golden_parameters`, `fix_must_contain`.
**Question:** For this fixture, what would a perfect agent trace look like?

### Day 3 — Run the benchmark

```bash
# Dry run — no LLM calls, validates wiring
python3 _shared/benchmark/benchmark.py --probe _shared/benchmark/benchmark_probe_ollama.py --dry-run

# Live run
python3 _shared/benchmark/benchmark.py --probe _shared/benchmark/benchmark_probe_ollama.py --out results/week4-baseline.json
```

Code: [_shared/benchmark/benchmark.py](_shared/benchmark/benchmark.py) · [_shared/benchmark/benchmark_probe_ollama.py](_shared/benchmark/benchmark_probe_ollama.py)

Write down your D1, D2, D3 scores before reading the analysis.

### Day 4 — Distractor experiment

```bash
python3 _shared/benchmark/benchmark.py \
  --probe _shared/benchmark/benchmark_probe_ollama.py \
  --server "[s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py" \
  --out results/week4-distractor.json
```

Compare your D2 score clean vs. distractor.
Read [results/FINDINGS.md](results/FINDINGS.md) — EXP-001. Do your numbers match?

### Day 5 — Interpret and document
- For each failing fixture, read the trace output and answer: which dimension failed and why?
- **Week 4 checkpoint:** You can look at a D1/D2/D3 result and name one concrete change that would improve each failing dimension.

---

## Week 5 — Memory and Multi-Agent (S4 · S5)

**Theme:** Single agents with no memory are stateless. Real systems remember and delegate.

### Day 1 — Scratchpad memory

→ Read first: [[s4]-[scratchpad] README]([s4]-[scratchpad]-[hand-built]-[ollama]/README.md)

```bash
cd [s4]-[scratchpad]-[hand-built]-[ollama]
python3 agent.py
```

Code: [[s4]-[scratchpad]-[hand-built]-[ollama]/agent.py]([s4]-[scratchpad]-[hand-built]-[ollama]/agent.py)

The agent writes to a scratchpad during the loop. Read what it writes.
**Question:** What information does it choose to remember? Is that the right choice?

### Day 2 — Episodic memory (SQLite)

→ Read first: [[s4]-[episodic-memory] README]([s4]-[episodic-memory]-[sqlite]-[ollama]/README.md)

```bash
cd [s4]-[episodic-memory]-[sqlite]-[ollama]
python3 agent.py               # first run — no memory yet, stores result
python3 agent.py               # second run — recalls first run
python3 agent.py --show-memory # list all stored episodes
```

Code: [[s4]-[episodic-memory]-[sqlite]-[ollama]/agent.py]([s4]-[episodic-memory]-[sqlite]-[ollama]/agent.py)

**Insight:** Episodic memory lets the agent say "I've seen this before."

### Day 3 — Semantic memory (ChromaDB)

→ Read first: [[s4]-[semantic-memory] README]([s4]-[semantic-memory]-[chromadb]-[ollama]/README.md)

```bash
cd [s4]-[semantic-memory]-[chromadb]-[ollama]
python3 agent.py --list-runbooks  # see what is indexed
python3 agent.py                  # investigate with retrieved runbook
```

Code: [[s4]-[semantic-memory]-[chromadb]-[ollama]/agent.py]([s4]-[semantic-memory]-[chromadb]-[ollama]/agent.py)

Semantic memory retrieves by meaning, not by exact match.
**Question:** When would you use episodic vs. semantic memory?

### Day 4 — Orchestrator-worker (LangGraph)

> **Note:** `agent.py` is not yet implemented — this directory contains a README stub only.

→ Read [[s5]-[orchestrator-worker] README]([s5]-[orchestrator-worker]-[langgraph]-[ollama]/README.md)

One orchestrator agent delegates to specialist workers. Read the README and draw the intended architecture on paper: who calls whom, what each worker's scope is, and what the orchestrator's decision logic looks like.
**Question:** What information must the orchestrator pass to each worker? What must come back?

### Day 5 — Parallel workers (CrewAI)

> **Note:** `agent.py` is not yet implemented — this directory contains a README stub only.

→ Read [[s5]-[parallel-workers] README]([s5]-[parallel-workers]-[crewai]-[ollama]/README.md)

Workers run in parallel. When does parallel help? When does it hurt?
**Week 5 checkpoint:** You can describe three different memory strategies and name a scenario where each is the right choice.

---

## Week 6 — Evals, Guardrails, and Domain Extension (S6 · S7)

**Theme:** Production agents need evals that run in CI, guardrails that catch bad behaviour, and the ability to be adapted to new domains without rewriting the core.

### Day 1 — LLM-as-judge eval

> **Note:** `grader.py` is not yet implemented — this directory contains a README stub only.

→ Read [[s6]-[answer-grader] README]([s6]-[answer-grader]-[llm-judge]-[ollama]/README.md)

The model grades the model's own output. What can go wrong with this approach?
Compare to the D1 keyword scorer in [_shared/fixtures/scoring_rubric.py](_shared/fixtures/scoring_rubric.py). When is each appropriate?

### Day 2 — Replay suite and tool grader

> **Note:** `replay.py` and `grader.py` are not yet implemented — these directories contain README stubs only.

→ Read [[s6]-[replay-suite] README]([s6]-[replay-suite]-[custom]-[ollama]/README.md)
→ Read [[s6]-[tool-grader] README]([s6]-[tool-grader]-[code]-[ollama]/README.md)

**Question:** What is the difference between evaluating the final answer vs. evaluating the tool calls?

### Day 3 — Guardrails (S7)

> **Note:** `agent.py` for approval-gate and budget-enforcer is not yet implemented — these directories contain README stubs only.

→ Read [[s7]-[approval-gate] README]([s7]-[approval-gate]-[hand-built]-[ollama]/README.md)
→ Read [[s7]-[budget-enforcer] README]([s7]-[budget-enforcer]-[hand-built]-[ollama]/README.md)

Approval gate: human-in-the-loop before high-risk tool calls.
Budget enforcer: agent stops before exceeding step or token limits.

### Day 4 — Insurance domain fixtures

```bash
# Generate 16 insurance fixtures from HuggingFace
python3 _shared/fixtures/fetch_insurance_fixtures.py --n 16

# Read 3-4 fixtures from the output
cat _domains/insurance/fixtures_hf_sample.json | python3 -m json.tool | head -80
```

Code: [_shared/fixtures/fetch_insurance_fixtures.py](_shared/fixtures/fetch_insurance_fixtures.py) · [_domains/insurance/fixtures_hf_sample.json](_domains/insurance/fixtures_hf_sample.json)

Compare an insurance fixture to an IT ops fixture. What is structurally the same? What differs?
**Question:** What 4 MCP tools would an insurance domain server need?

### Day 5 — Design your own experiment
- Read [results/FINDINGS.md](results/FINDINGS.md) — the three suggested next experiments (EXP-002, EXP-003, EXP-004).
- Pick one. Write a one-paragraph brief:
  - What are you testing?
  - What do you expect to find?
  - What would change in harness-lab to run it?
- **Week 6 checkpoint:** You have a written experiment brief. You understand the whole stack well enough to propose a new test.

---

## Week 7 — Production Runtime Patterns (arXiv 2609.00006)

**Theme:** What production coding harnesses actually do — findings from a source-code study of 11 systems (~4 million lines). Six new examples, one per gap identified against the paper. All are hand-built with Ollama.

**Reference:** Barbaste et al., "Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents", arXiv 2609.00006, 2026.

---

### Day 1 — Untrusted-Content Delimiting (S2 add-on)

**Why:** All 4 provider-native harnesses taint-mark tool results. Without it, an adversary can embed instructions in log data or web scrapes and hijack the agent.

→ Read first: [[s2]-[content-taint] README]([s2]-[content-taint]-[hand-built]-[ollama]/README.md)

```bash
cd "[s2]-[content-taint]-[hand-built]-[ollama]"
python agent.py --mode both
```

Code: [[s2]-[content-taint]-[hand-built]-[ollama]/agent.py]([s2]-[content-taint]-[hand-built]-[ollama]/agent.py)

**Question to answer:** In naive mode, does the model follow the injection? What specifically in the taint system prompt prevents it?

---

### Day 2 — Deferred Tool Loading (S3 add-on)

**Why:** 8 of 9 skills-adopting harnesses hide tool schemas behind a discovery step. Injecting 40 schemas upfront wastes 2,000–8,000 prompt tokens and reduces model selection accuracy.

→ Read first: [[s3]-[deferred-tools] README]([s3]-[deferred-tools]-[hand-built]-[ollama]/README.md)

```bash
cd "[s3]-[deferred-tools]-[hand-built]-[ollama]"
python agent.py --mode both
```

Code: [[s3]-[deferred-tools]-[hand-built]-[ollama]/agent.py]([s3]-[deferred-tools]-[hand-built]-[ollama]/agent.py)

**Question to answer:** How many extra tool calls does deferred mode require vs. eager mode? Is that overhead worth the token saving?

---

### Day 3 — Skills / SKILL.md Pattern (S3 add-on)

**Why:** 9 of 11 production harnesses use a skills pattern. It is the most-adopted extensibility mechanism — a new domain is a new skills/ directory, no code changes.

→ Read first: [[s3]-[skills-pattern] README]([s3]-[skills-pattern]-[hand-built]-[ollama]/README.md)

```bash
cd "[s3]-[skills-pattern]-[hand-built]-[ollama]"
python agent.py --list-skills
python agent.py
python agent.py "ALERT: deploy rollback needed on payment-api v2.14.1"
```

Code: [[s3]-[skills-pattern]-[hand-built]-[ollama]/agent.py]([s3]-[skills-pattern]-[hand-built]-[ollama]/agent.py)

Add a new SKILL.md to `skills/` and verify it loads automatically without touching `agent.py`.
**Insight:** Conditional activation means the initial prompt shrinks or grows based on context — not based on code.

---

### Day 4 — Context Compaction with LLM Summarisation (S4 add-on)

**Why:** 7 of 11 production harnesses use threshold-triggered LLM summarisation. Truncation loses information silently. No production harness uses vector-embedding as its primary memory strategy.

→ Read first: [[s4]-[compaction] README]([s4]-[compaction]-[hand-built]-[ollama]/README.md)

```bash
cd "[s4]-[compaction]-[hand-built]-[ollama]"
python agent.py --mode both --show-compaction
```

Code: [[s4]-[compaction]-[hand-built]-[ollama]/agent.py]([s4]-[compaction]-[hand-built]-[ollama]/agent.py)

**Question to answer:** Read the generated summaries. Do they preserve incident IDs, root causes, and actions taken? What does truncation lose that summarisation keeps?

---

### Day 5 — Outer Verification Loop (S6 add-on)

**Why:** 5 of 11 harnesses wrap the agent output in an independent harness-level judge before returning. This is different from Reflexion — the verifier is invisible to the agent and uses a different system prompt.

→ Read first: [[s6]-[outer-verify] README]([s6]-[outer-verify]-[hand-built]-[ollama]/README.md)

```bash
cd "[s6]-[outer-verify]-[hand-built]-[ollama]"
python agent.py --show-verify
python agent.py --no-verify      # compare without outer loop
```

Code: [[s6]-[outer-verify]-[hand-built]-[ollama]/agent.py]([s6]-[outer-verify]-[hand-built]-[ollama]/agent.py)

**Question to answer:** Why does the verifier use a different system prompt from the agent? What would happen if it used the same prompt?

---

### Day 6 — Policy-as-Code (S7 add-on)

**Why:** All 4 provider-native harnesses encode safety rules as executable config, not prompt prose. Prompt rules can be ignored or overridden by a clever prompt; policy rules are enforced by the harness before tool dispatch.

→ Read first: [[s7]-[policy-as-code] README]([s7]-[policy-as-code]-[hand-built]-[ollama]/README.md)

```bash
cd "[s7]-[policy-as-code]-[hand-built]-[ollama]"
python agent.py --show-policy
python agent.py --mode both
```

Code: [[s7]-[policy-as-code]-[hand-built]-[ollama]/agent.py]([s7]-[policy-as-code]-[hand-built]-[ollama]/agent.py) · [policy.yaml]([s7]-[policy-as-code]-[hand-built]-[ollama]/policy.yaml)

Edit `policy.yaml` to add a new rule. Verify it takes effect without touching `agent.py`.
**Week 7 checkpoint:** You can describe the six patterns and explain why each one exists in production harnesses but not in most frameworks or demos.

---

## Summary — What you can do after 6 weeks

| Skill | Evidence |
|---|---|
| Explain agent architectures S1–S7 | Can describe each pattern and when to use it |
| Run any pattern end-to-end | Comfortable with Ollama + MCP + LangGraph/CrewAI |
| Interpret benchmark results | Can read D1/D2/D3 and name the root cause of each failure |
| Run controlled experiments | Have run EXP-001; can design EXP-002 |
| Extend to a new domain | Have generated insurance fixtures; know what a domain pack needs |
| Apply production runtime patterns | Can explain and demonstrate the 6 Week 7 patterns from arXiv 2609.00006 |

---

## Reference

| File | What it is |
|---|---|
| [README.md](README.md) | Architecture overview and quick start |
| [BENCHMARKS.md](BENCHMARKS.md) | Full dimension map and fixture layer design |
| [BENCHMARK_RADAR.md](BENCHMARK_RADAR.md) | Benchmark landscape — what harness-lab borrows from each |
| [results/FINDINGS.md](results/FINDINGS.md) | Evidence ledger — experiment results |
| [_shared/fixtures/incident_store.py](_shared/fixtures/incident_store.py) | Synthetic LOGS, METRICS, RUNBOOKS, DEPLOY_HISTORY |
| [_shared/fixtures/scoring_rubric.py](_shared/fixtures/scoring_rubric.py) | D1/D2/D3/cost scoring logic |
| [_shared/benchmark/benchmark.py](_shared/benchmark/benchmark.py) | Benchmark runner |
| [_shared/fixtures/fetch_insurance_fixtures.py](_shared/fixtures/fetch_insurance_fixtures.py) | HuggingFace insurance fixture fetcher |
| [requirements.txt](requirements.txt) | All Python dependencies |

---

*harness-lab is a teaching framework. The incident investigation scenario is the carrier wave — every pattern you learn here transfers directly to any domain where an agent must call tools in the right order and produce a grounded answer.*
