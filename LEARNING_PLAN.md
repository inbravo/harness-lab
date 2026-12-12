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
python3 _shared/benchmark.py --dry-run
```

---

## Week 1 — The Fixed Pipeline (S1)

**Theme:** Understand what an agent is, what a tool is, and why the order of tool calls matters.

### Day 1 — Read the scenario
- Read `README.md` fully (20 min)
- Read `_shared/incident_store.py` — this is the data the agent works with
- **Question to answer:** What are the 4 tools? What does each return?

### Day 2 — Run the fixed pipeline
```bash
cd [s1]-[fixed-pipeline]-[hand-built]-[ollama]
python3 agent.py
```
- Read the code before running. Trace the tool call sequence in your head first.
- **Question to answer:** What happens if the alert is about a database issue but the pipeline always calls `lookup_runbook("network")`?

### Day 3 — Break it intentionally
- Edit `agent.py`: swap the order of `gather_evidence` and `classify_incident`
- Run again. What breaks? Why?
- Restore the original order.
- **Insight:** Fixed pipelines are brittle. The order is hard-coded, not reasoned.

### Day 4 — Read the decomposition variant
```bash
cd [s1]-[decomposition]-[hand-built]-[ollama]
python3 agent.py
```
- Compare to the fixed pipeline. What is different about how the task is broken down?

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
```bash
cd [s1]-[dynamic-agent]-[langgraph]-[ollama]
python3 agent.py
```
- Watch the tool calls appear one by one. The model is deciding each step.
- Read `agent.py` and find where the LLM decides the next tool.

### Day 2 — Trace the loop manually
- Run again with a different alert (edit the input string in `agent.py`)
- Draw the loop on paper: Thought → Action → Observation → Thought …
- **Question:** How does the agent know when to stop?

### Day 3 — The raw ReAct loop (no framework)
```bash
cd [s2]-[react-loop]-[hand-built]-[ollama]
python3 agent.py
```
- This does the same thing as S1 dynamic but without LangGraph.
- Compare the two implementations. What does LangGraph give you for free?

### Day 4 — Failure modes
```bash
cd [s2]-[failure-modes]-[hand-built]-[ollama]
python3 agent.py
```
- Read `agent.py` before running. What failure is it demonstrating?
- **Common failures:** hallucinated tool calls, infinite loops, wrong parameters.

### Day 5 — Loop tracing
```bash
cd [s2]-[loop-tracing]-[hand-built]-[ollama]
python3 agent.py
```
- This version logs every turn in detail.
- **Week 2 checkpoint:** Can you read the trace and say at each turn: what did the model think, what did it do, and what did it learn?

---

## Week 3 — MCP: The Protocol Layer (S3)

**Theme:** Tools become services. Any client — not just this Python script — can call them.

### Day 1 — What is MCP?
- Read the top of `[s3]-[mcp-server]-[fastmcp]-[ollama]/server.py` (the docstring only)
- Key concepts to understand: stdio transport · JSON-RPC · tool descriptors · `@mcp.tool()`
- **Question:** What is the difference between calling a Python function and calling an MCP tool?

### Day 2 — Run the MCP server standalone
```bash
cd [s3]-[mcp-server]-[fastmcp]-[ollama]
python3 server.py --list-tools
```
- Then connect a client:
```bash
cd [s3]-[mcp-client]-[langgraph]-[ollama]
python3 agent.py
```
- The client doesn't import `server.py` — it talks to it over stdio.

### Day 3 — Tool design matters
```bash
cd [s3]-[tool-design]-[hand-built]-[ollama]
python3 agent.py
```
- Compare tool descriptions: a vague description vs. a precise one. How does the model behave differently?
- **Insight:** The tool's docstring is part of the prompt. Write it like instructions, not documentation.

### Day 4 — The distractor server
```bash
python3 "[s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py" --list-tools
```
- Read the 6 distractor tools. Why is each one plausible but wrong?
- **Question:** Which distractor is most dangerous? (Most likely to fool the model?)

### Day 5 — MCP Python SDK variant
```bash
cd [s3]-[mcp-server]-[mcp-python]-[ollama]
python3 server.py --list-tools
```
- Compare to the FastMCP version. Same tools, different SDK. What changes?
- **Week 3 checkpoint:** You can explain what MCP is to someone who knows Python but not agents.

---

## Week 4 — Benchmarking: Measure Everything (D1 · D2 · D3)

**Theme:** You cannot improve what you cannot measure. Run the benchmark, read the numbers, understand what each dimension tests.

### Day 1 — Read the scoring rubric
- Read `BENCHMARKS.md` fully
- Read `_shared/fixtures/scoring_rubric.py` (the docstring and Call flow only — skip the implementation for now)
- **Key question:** What is the difference between D1, D2, and D3?

### Day 2 — Read the fixtures
```bash
cat _shared/fixtures/golden_fixtures.json | python3 -m json.tool | head -60
```
- Pick one fixture. Read its `alert`, `expected_tools`, `golden_parameters`, `fix_must_contain`.
- **Question:** For this fixture, what would a perfect agent trace look like?

### Day 3 — Run the benchmark (dry run first, then live)
```bash
# Dry run — no LLM calls, validates wiring
python3 _shared/benchmark.py --probe _shared/benchmark_probe_ollama.py --dry-run

# Live run
python3 _shared/benchmark.py --probe _shared/benchmark_probe_ollama.py --out results/week4-baseline.json
```
- Write down your D1, D2, D3 scores before reading the analysis.

### Day 4 — Distractor experiment
```bash
python3 _shared/benchmark.py \
  --probe _shared/benchmark_probe_ollama.py \
  --server "[s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py" \
  --out results/week4-distractor.json
```
- Compare your D2 score clean vs. distractor.
- Read `results/FINDINGS.md` — EXP-001. Do your numbers match?

### Day 5 — Interpret and document
- For each failing fixture, read the trace output and answer: which dimension failed and why?
- **Week 4 checkpoint:** You can look at a D1/D2/D3 result and name one concrete change that would improve each failing dimension.

---

## Week 5 — Memory and Multi-Agent (S4 · S5)

**Theme:** Single agents with no memory are stateless. Real systems remember and delegate.

### Day 1 — Scratchpad memory
```bash
cd [s4]-[scratchpad]-[hand-built]-[ollama]
python3 agent.py
```
- The agent writes to a scratchpad during the loop. Read what it writes.
- **Question:** What information does it choose to remember? Is that the right choice?

### Day 2 — Episodic memory (SQLite)
```bash
cd [s4]-[episodic-memory]-[sqlite]-[ollama]
python3 agent.py
# Run twice with the same alert — does the second run behave differently?
```
- **Insight:** Episodic memory lets the agent say "I've seen this before."

### Day 3 — Semantic memory (ChromaDB)
```bash
cd [s4]-[semantic-memory]-[chromadb]-[ollama]
python3 agent.py
```
- Semantic memory retrieves by meaning, not by exact match.
- **Question:** When would you use episodic vs. semantic memory?

### Day 4 — Orchestrator-worker (LangGraph)
```bash
cd [s5]-[orchestrator-worker]-[langgraph]-[ollama]
python3 agent.py
```
- One orchestrator agent delegates to specialist workers.
- Trace who calls whom. Draw it on paper.

### Day 5 — Parallel workers (CrewAI)
```bash
cd [s5]-[parallel-workers]-[crewai]-[ollama]
python3 agent.py
```
- Workers run in parallel. When does parallel help? When does it hurt?
- **Week 5 checkpoint:** You can describe three different memory strategies and name a scenario where each is the right choice.

---

## Week 6 — Evals, Guardrails, and Domain Extension (S6 · S7)

**Theme:** Production agents need evals that run in CI, guardrails that catch bad behaviour, and the ability to be adapted to new domains without rewriting the core.

### Day 1 — LLM-as-judge eval
```bash
cd [s6]-[answer-grader]-[llm-judge]-[ollama]
python3 grader.py
```
- The model grades the model's own output. What can go wrong with this approach?
- Compare to the D1 keyword scorer in `scoring_rubric.py`. When is each appropriate?

### Day 2 — Replay suite and tool grader
```bash
cd [s6]-[replay-suite]-[custom]-[ollama]
python3 replay.py

cd [s6]-[tool-grader]-[code]-[ollama]
python3 grader.py
```
- **Question:** What is the difference between evaluating the final answer vs. evaluating the tool calls?

### Day 3 — Guardrails (S7)
```bash
cd [s7]-[approval-gate]-[hand-built]-[ollama]
python3 agent.py

cd [s7]-[budget-enforcer]-[hand-built]-[ollama]
python3 agent.py
```
- Approval gate: human-in-the-loop before high-risk tool calls.
- Budget enforcer: agent stops before exceeding step or token limits.

### Day 4 — Insurance domain fixtures
```bash
# Generate 16 insurance fixtures from HuggingFace
python3 _shared/fetch_insurance_fixtures.py --n 16

# Read 3-4 fixtures from the output
cat _domains/insurance/fixtures_hf_sample.json | python3 -m json.tool | head -80
```
- Compare an insurance fixture to an IT ops fixture. What is structurally the same? What differs?
- **Question:** What 4 MCP tools would an insurance domain server need?

### Day 5 — Design your own experiment
- Read `results/FINDINGS.md` — the three suggested next experiments (EXP-002, EXP-003, EXP-004).
- Pick one. Write a one-paragraph brief:
  - What are you testing?
  - What do you expect to find?
  - What would change in harness-lab to run it?
- **Week 6 checkpoint:** You have a written experiment brief. You understand the whole stack well enough to propose a new test.

---

## Summary — What you can do after 6 weeks

| Skill | Evidence |
|---|---|
| Explain agent architectures S1–S7 | Can describe each pattern and when to use it |
| Run any pattern end-to-end | Comfortable with Ollama + MCP + LangGraph/CrewAI |
| Interpret benchmark results | Can read D1/D2/D3 and name the root cause of each failure |
| Run controlled experiments | Have run EXP-001; can design EXP-002 |
| Extend to a new domain | Have generated insurance fixtures; know what a domain pack needs |

---

## Reference

| File | What it is |
|---|---|
| `README.md` | Architecture overview and quick start |
| `BENCHMARKS.md` | Full dimension map and fixture layer design |
| `BENCHMARK_RADAR.md` | Benchmark landscape — what harness-lab borrows from each |
| `results/FINDINGS.md` | Evidence ledger — experiment results |
| `_shared/scoring_rubric.py` | D1/D2/D3/cost scoring logic |
| `_shared/golden_fixtures.json` | 16 canonical IT ops benchmark scenarios |

---

*harness-lab is a teaching framework. The incident investigation scenario is the carrier wave — every pattern you learn here transfers directly to any domain where an agent must call tools in the right order and produce a grounded answer.*
