# Benchmark Radar — harness-lab

> *What is happening in the benchmark space, what harness-lab borrows from each, and where the landscape has gaps we can fill.*

---

## Radar Table

| Benchmark | Category | What it tests | Harness-lab relevance | Borrow | Priority |
|---|---|---|---|---|---|
| [MCPAgentBench](#mcpagentbench) | General agent | Tool selection with distractor tools over MCP | **Direct** — same MCP architecture | Distractor tool condition for D2 | ★★★ |
| [AgentProcessBench](#agentprocessbench) | General agent | Step-level process quality, not just outcome | **Direct** — validates D2/D3 step scoring | Process signal methodology; pre-S8 design | ★★★ |
| [OntologyBench](#ontologybench) | Knowledge / context | Build → Use → Repair closed loop for ontologies | **Structural** — T1/T2/T3 loop maps to our fixture design | Three-condition experiment; T3 repair loop | ★★★ |
| [ToolSafe / TS-Bench](#toolsafe) | Safety / guardrails | Step-level harmful tool invocation detection | **Future** — relevant for S6/S7 side-effectful tools | Safety dimension; 65% harmful call reduction | ★★ |
| [AgencyBench](#agencybench) | General agent | Long-horizon agentic capabilities, Docker sandbox | **Structural** — open/closed model gap findings | Sandbox isolation pattern; held-out split design | ★★ |
| [UNDERWRITE](#underwrite) | Insurance | Underwriting agent decisions, domain expert built | **Domain** — directly relevant to insurance vertical | Domain expert fixture construction; pass^k variance | ★★★ |
| [Insurance AI Reliability Benchmark](#insurance-ai-reliability-benchmark) | Insurance | 510 scenarios: intent, routing, action, quality | **Domain** — ready-made insurance fixture set | Held-out fixture set for insurance pack | ★★★ |
| [Insurance Agent Benchmark (IAB)](#insurance-agent-benchmark-iab) | Insurance | Document reading on commercial insurance paperwork | **Domain** — with/without-ontology comparison design | Three-condition design proof; document comprehension gap | ★★ |
| [BankerToolBench](#bankertoolbench) | Finance / BFSI | End-to-end investment banking workflows, 100+ rubric criteria | **Domain** — BFSI extension pattern | Rubric design for multi-criteria workflow scoring | ★★ |
| [Open FinLLM Leaderboard (FINOS)](#open-finllm-leaderboard) | Finance / BFSI | FinLLM and FinAgent evaluation, Hugging Face hosted | **Reference** — public leaderboard comparison point | External credibility anchor for BFSI agents | ★ |
| [ATBench](#atbench) | Safety / trajectory | 1,000 trajectories, 1,954 tools, safety at turn level | **Future** — trajectory-level safety scoring | Trajectory safety dimension | ★ |

**Priority key:** ★★★ borrow now · ★★ borrow next iteration · ★ monitor

---

## General Agent Benchmarks

### MCPAgentBench
- **Paper:** arXiv:2512.24565 · Peking University / ZTE · ACL REALM 2026
- **Code:** https://github.com/Brunestuder/MCPAgentBench
- **What it does:** 178 curated test cases. For each task the agent gets correct tools plus distractor tools — functionally similar or easily confused alternatives. Measures whether the agent selects correctly and generates compliant call parameters.
- **Key finding:** Models struggle more with plausible distractors than with clearly wrong tools.
- **harness-lab integration:** Add a distractor condition to the MCP server. Inflate from 4 to 10+ tools, adding plausible alternatives like `check_service_status` (similar to `gather_evidence`) and `fetch_logs` (similar to `lookup_runbook`). Re-run D2 under distractor load. A D2 drop reveals the agent is relying on tool scarcity, not tool understanding — a production risk.

---

### AgentProcessBench
- **Paper:** arXiv:2603.14465 · March 2026
- **What it does:** Scores step-level *process quality* in tool-using agents. Authors argue that existing benchmarks only score final outcomes, missing intermediate reasoning errors. Process signals add value over outcome supervision in Best-of-N settings. Evaluated 20 LLMs.
- **Key finding:** Step-level process scoring reveals model differences invisible at the outcome level.
- **harness-lab integration:** Provides academic grounding for a future D4 dimension — step-level process correctness. Concretely: at each turn in the ReAct loop, did the agent's reasoning point toward the right root cause, not just the final answer? Currently D1–D3 score the trace after completion. D4 would score intermediate reasoning steps. Flag for S8 design.

---

### OntologyBench
- **Paper:** arXiv:2612.10226 · HKUST and 10 institutions · Dec 2026
- **Code:** https://github.com/HKUST-KnowComp/OntologyBench
- **What it does:** Closed-loop benchmark: T1 (build ontology from raw data), T2 (use ontology to answer 311 questions), T3 (repair from failures). 109 enterprise data units. Scores with 11 objective metrics + LLM subjective judge.
- **Key findings:**
  - Human-verified ontologies improve agent performance 8.2–13.2 points over raw data
  - Auto-built ontologies give no significant downstream gain
  - Repair gains (T3) do not generalise to held-out questions
- **harness-lab integration — three lessons:**
  1. **T3 repair loop:** when a fixture fails, feed the failure signal back and re-run; score the delta
  2. **Three-condition experiment:** `none` (no tools) · `tools` (MCP only) · `gold` (tools + curated runbooks); isolates what each layer contributes
  3. **Held-out fixture split:** designate 4–5 of 16 fixtures as held-out; improvements must transfer to count

---

### ToolSafe / TS-Bench
- **Paper:** arXiv:2601.10156 · Jan 2026
- **OECD catalogue:** https://oecd.ai/en/catalogue/tools/murraytomtoolsafe
- **What it does:** Step-level guardrail and benchmark for tool invocation safety in ReAct agents. TS-Flow framework integrates with AgentHarm and AgentDojo. Cuts harmful tool calls by 65% on average. Improves benign task completion ~10% under prompt injection.
- **harness-lab integration:** Relevant when harness-lab expands to business processes with side effects (ticket creation, service restart, alert suppression). Currently D2 catches *forbidden* calls for correctness reasons. TS-Bench adds a *safety* test: even if the tool call is correct, could it cause harm? Flag for S6/S7.

---

### AgencyBench
- **Paper:** arXiv:2601.11044 · GAIR-NLP · ACL 2026
- **Code:** https://github.com/GAIR-NLP/AgencyBench
- **What it does:** 6 agentic capabilities, 32 scenarios, 138 tasks. User-simulation agent + Docker sandbox for scoring. Closed-source models significantly outperform open-source (48.4% vs 32.1%).
- **harness-lab integration:** The open/closed gap finding is relevant when benchmarking Ollama (qwen2.5) vs Claude. The Docker sandbox pattern is worth studying for isolating fixture runs in production benchmark pipelines.

---

## Insurance Domain Benchmarks

### UNDERWRITE
- **Venue:** ACM CAIS 2026
- **Link:** https://www.caisconf.org/program/2026/papers/benchmarking-agents-in-insurance-underwriting-environments/
- **What it does:** Insurance underwriting benchmark built with domain experts. Evaluated 13 frontier models. Expert-verified ground truth for underwriting decisions.
- **Key findings:**
  1. Most accurate models are not most efficient — quality × cost tension confirmed in domain context
  2. Models hallucinate domain knowledge *despite* tool access — tool access alone does not stop hallucination without verified context
  3. pass^k drops 20% — agents cannot consistently reproduce correct underwriting decisions
- **harness-lab integration:**
  - The 20% pass^k drop becomes a benchmark for consistency testing: run each fixture 3× and measure variance, not just accuracy
  - The domain expert construction process is the standard for any insurance fixture set: golden questions must be reviewed by a domain expert (underwriter, actuary, claims manager) before being treated as gold
  - Finding 2 is the evidence base for the Context Hardening argument in the email

---

### Insurance AI Agent Reliability Benchmark
- **Dataset:** https://huggingface.co/datasets/pashas/insurance-ai-reliability-benchmark
- **What it does:** 510 test scenarios across 10 categories. Scores intent recognition, routing, action completeness, and response quality.
- **harness-lab integration:**
  - Immediate: use as the held-out fixture set for the insurance domain pack
  - Map its 10 categories to domain pack MCP tools (claims → `gather_claim_evidence`; underwriting → `lookup_underwriting_rule`; compliance → `check_regulatory_requirement`)
  - Run the three-condition experiment (none / tools / gold) over 50 scenarios drawn from this dataset to produce a credible "our agent improves by X points" proof point

---

### Insurance Agent Benchmark (IAB)
- **Source:** Cooper Labs · https://www.askcooper.ai/labs/insurance-agent-benchmark
- **What it does:** Phase 1: document comprehension on commercial insurance paperwork. 17 models benchmarked on 166 documents with and without Cooper, against human-verified ground truth.
- **harness-lab integration:**
  - The with/without comparison design is the three-condition experiment applied to documents: use it as the template for the gold vs. none condition in the insurance pack
  - Covers document comprehension (can the agent read a policy?). Notably absent: process behaviour (did the agent follow the right decision sequence?). That gap is harness-lab's contribution.

---

## Finance / BFSI Benchmarks

### BankerToolBench
- **Paper:** arXiv:2604.11304 · April 2026
- **Code:** https://github.com/Handshake-AI-Research/bankertoolbench
- **What it does:** End-to-end investment banking workflows (DCF, comparables, memo drafting) built with 502 bankers. 100+ rubric criteria for scoring. Open source.
- **Key finding:** Most accurate models are not most efficient — same finding as UNDERWRITE, confirming the quality × cost two-axis framing.
- **harness-lab integration:** The rubric design is directly borrowable for multi-step financial workflows. Organise criteria by workflow step, mirroring harness-lab's D1/D2/D3 structure at finer granularity.

---

### Open FinLLM Leaderboard
- **Paper:** arXiv:2602.19073 · FINOS · Feb 2026
- **Hosted:** Hugging Face
- **What it does:** Open platform evaluating FinLLMs and FinAgents across financial tasks, single-turn and multi-step. Flags "open-washing" as a compliance risk.
- **harness-lab integration:** Public leaderboard for external credibility. When demonstrating a BFSI agent, compare its scores against the FinLLM leaderboard baseline to establish where it sits relative to the field.

---

### ATBench
- **Paper:** arXiv:2604.02022 · 2026
- **What it does:** Trajectory-level safety benchmark. 1,000 trajectories, 1,954 tools, averaging 9.01 turns per trajectory. Safety at turn level across a full agent trace.
- **harness-lab integration:** Monitor for S6/S7 safety dimension. Methodology is relevant if harness-lab expands to multi-turn business processes.

---

## The Gap harness-lab fills

Every benchmark in this radar tests one of three things:
- **Outcome quality** — did the agent produce the right final answer?
- **Tool selection** — did the agent call the right tools?
- **Safety** — did the agent avoid harmful calls?

**No benchmark in this landscape tests process correctness in a business domain** — did the agent follow the right *sequence of decisions* for a domain-specific workflow, and can it consistently reproduce that sequence across runs?

That is harness-lab's specific contribution: D1/D2/D3 scoring combined with process contracts (pre/post conditions per step) applied to a domain-specific scenario. When extended to insurance or BFSI, harness-lab covers the gap that UNDERWRITE, IAB, and BankerToolBench all leave open.

---

## Wired now — zero new infrastructure

### 1. MCPAgentBench distractor condition

`[s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py` extends the standard server with 6 plausible distractor tools: `triage_alert`, `fetch_service_logs`, `search_knowledge_base`, `check_service_status`, `get_change_log`, `notify_oncall`.

**Run comparison:**

```bash
# Baseline — clean server (4 tools)
python3 _shared/benchmark/benchmark.py --probe _shared/benchmark/benchmark_probe_ollama.py --out results/clean.json

# Distractor condition — 10 tools, 6 are wrong
python3 _shared/benchmark/benchmark.py \
    --probe _shared/benchmark/benchmark_probe_ollama.py \
    --server "[s3]-[mcp-server]-[fastmcp]-[ollama]/server_with_distractors.py" \
    --out results/distractor.json
```

A drop in D2 (tool selection accuracy) between `clean.json` and `distractor.json` reveals over-reliance on tool scarcity. Per MCPAgentBench: models struggle more with plausible distractors than clearly wrong tools.

**Results:** see [results/FINDINGS.md — EXP-001](results/FINDINGS.md).

---

### 2. HuggingFace Insurance Reliability Benchmark → fixture set

`_shared/fixtures/fetch_insurance_fixtures.py` pulls the `pashas/insurance-ai-reliability-benchmark` dataset (510 scenarios, Apache 2.0) and converts a stratified sample to the harness-lab golden fixture format.

**Prerequisites:**

```bash
pip install datasets
```

**Run:**

```bash
# Default: 50 scenarios from the test split → _domains/insurance/fixtures_hf_sample.json
python3 _shared/fixtures/fetch_insurance_fixtures.py

# Minimal fixture set (16 for quick iteration)
python3 _shared/fixtures/fetch_insurance_fixtures.py --n 16

# Full 510 scenarios
python3 _shared/fixtures/fetch_insurance_fixtures.py --split all --n 510
```

The script maps each scenario to a fixture with `expected_tools` derived from the category (e.g., `claim_intake` → `classify_claim + gather_claim_evidence`) and `layer` derived from difficulty (Easy→canonical, Medium→distractor, Hard→edge_case). The `_domains/insurance/` folder and `server.py` with the matching tools are tracked in [GitHub Issue #45](https://github.com/inbravo/harness-lab/issues/45).

---

*Last updated: Dec 2026 · Maintained in harness-lab*
