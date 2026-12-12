# Benchmark Findings

Evidence ledger — one entry per experiment. Methodology in [BENCHMARK_RADAR.md](../BENCHMARK_RADAR.md).

---

## EXP-001 — MCPAgentBench Distractor Condition

**Date:** 2026-12-12  
**Model:** Ollama (local) — qwen2.5 via OpenAI-compatible endpoint  
**Server:** S3 FastMCP (`[s3]-[mcp-server]-[fastmcp]-[ollama]/`)  
**Fixtures:** 16 (8 canonical · 5 distractor · 3 edge-case, it-ops scenario)  
**Raw results:** `clean.json` · `distractor.json`

### Setup

| Condition | Tools exposed | Description |
|---|---|---|
| Clean | 4 | `classify_incident`, `gather_evidence`, `lookup_runbook`, `check_deploy_history` |
| Distractor | 10 | Above + 6 plausible wrong tools: `triage_alert`, `fetch_service_logs`, `search_knowledge_base`, `check_service_status`, `get_change_log`, `notify_oncall` |

### Results

| Dimension | Clean (4 tools) | Distractor (10 tools) | Delta | Threshold |
|---|---|---|---|---|
| D1 — task quality | 0.647 | 0.551 | **−0.096** | ≥ 0.70 |
| D2 — tool selection | 0.859 | 0.866 | +0.007 | ≥ 0.80 |
| D3 — parameters | 0.710 | 0.731 | +0.021 | ≥ 0.90 |
| Cost | 0.938 | 0.915 | −0.023 | informational |
| Overall pass | 0/16 | 0/16 | — | all dims |

### Findings

**F1 — D2 is robust to distractor load.**
Tool selection accuracy did not degrade (+0.007) despite 6 plausible wrong tools being added. The model reads and understands tool descriptions — it is not selecting by elimination. Passes the MCPAgentBench distractor test.

**F2 — D1 degrades under distractor load (−0.096, −9.6 pts).**
Final answer quality dropped significantly even though tool selection stayed accurate. Likely cause: larger tool context (10 descriptions vs. 4) consumes token budget and reduces reasoning capacity available for the answer. This is a production-relevant finding — more tools registered in an MCP server can degrade output quality even when tool selection is unaffected.

**F3 — D3 and D1 are the active bottlenecks, not D2.**
Both runs fail overall_pass because D1 < 0.70 and D3 < 0.90. D2 passes in both conditions. Next experiments should focus on D1 (prompt/context tuning) and D3 (parameter prompt engineering) rather than tool selection.

### Next experiments suggested

| ID | What to test | Expected signal |
|---|---|---|
| EXP-002 | Run clean vs. distractor with Claude (Anthropic API) instead of Ollama | Does a larger model close the D1/D3 gap? Does D2 hold the same way? |
| EXP-003 | Add runbook content to system prompt (OntologyBench gold condition) | Does D1 recover toward 0.70+ when the agent has curated context? |
| EXP-004 | Distractor run with 16 insurance fixtures (`fixtures_hf_sample.json`) | Does D2 hold on a different domain, or is robustness scenario-specific? |

---

*Add new entries above this line, newest first.*
