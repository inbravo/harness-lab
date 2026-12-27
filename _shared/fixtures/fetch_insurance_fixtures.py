"""
fetch_insurance_fixtures.py — Pull HuggingFace insurance benchmark → harness-lab fixture JSON.

Downloads the `pashas/insurance-ai-reliability-benchmark` dataset (510 scenarios, Apache 2.0)
and converts a sample to the harness-lab golden fixture format for the insurance domain pack.

Source dataset schema:
    id, category, subcategory, difficulty, input, expected_output,
    evaluation_criteria, metadata

Target fixture schema (golden_fixtures.json format):
    fixture_id, description, alert, layer, expected_tools,
    golden_parameters, fix_must_contain, fix_must_not_contain

Category → tool mapping (insurance domain pack, _domains/insurance/server.py):
    claim_intake       → classify_claim + gather_claim_evidence
    claim_status       → gather_claim_evidence + check_claims_history
    policy_inquiry     → lookup_underwriting_rule
    payment_processing → lookup_underwriting_rule + check_claims_history
    policy_change      → classify_claim + lookup_underwriting_rule
    document_request   → gather_claim_evidence + lookup_underwriting_rule
    escalation_trigger → classify_claim + gather_claim_evidence (human handoff)
    error_recovery     → classify_claim
    multi_turn_workflow → classify_claim + gather_claim_evidence + lookup_underwriting_rule
    edge_cases         → classify_claim + lookup_underwriting_rule

Difficulty → layer mapping:
    Easy   → canonical
    Medium → distractor
    Hard   → edge_case

Note:
    The dataset stores data as JSONL under data/ — the HuggingFace auto-detector misses them.
    This script passes explicit data_files paths to load_dataset to work around that.

Usage:
    pip install datasets
    python3 _shared/fixtures/fetch_insurance_fixtures.py                 # sample 50 from test split
    python3 _shared/fixtures/fetch_insurance_fixtures.py --split all     # full 510
    python3 _shared/fixtures/fetch_insurance_fixtures.py --n 16          # 16 for a minimal fixture set
    python3 _shared/fixtures/fetch_insurance_fixtures.py --out /path/to/out.json

Call flow:
    __main__
    └─ _parse_args()                                     → argparse Namespace
    └─ load_dataset("pashas/insurance-ai-reliability-benchmark")
          └─ dataset["test"]   (77 rows, default)
          └─ dataset["all"]    (concatenate all splits)
    └─ [sample up to --n rows, stratified by difficulty]
    └─ for row in sample:
          └─ _map_row(row, idx)                          → fixture dict
                └─ _map_category_to_tools(category)     → list[str]
                └─ _map_to_layer(difficulty)             → str
                └─ _extract_alert(row["input"])          → str
                └─ _extract_must_contain(row)            → list[str]
    └─ json.dump(fixtures, out_file)
    └─ print summary
"""

# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

# ── logging ───────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
log = logging.getLogger("harness.fetch-insurance-fixtures")

# ── constants ─────────────────────────────────────────
HF_DATASET   = "pashas/insurance-ai-reliability-benchmark"
DEFAULT_N    = 50
_ROOT        = Path(__file__).resolve().parent.parent.parent   # repo root (this file is in _shared/fixtures/)
sys.path.insert(0, str(_ROOT))                                  # so `_shared` resolves when run as a script
DEFAULT_OUT  = _ROOT / "_domains" / "insurance" / "fixtures_hf_sample.json"

# ── category → tool sequence ──────────────────────────
_CATEGORY_TOOLS: dict[str, list[str]] = {
    "claim_intake":        ["classify_claim", "gather_claim_evidence"],
    "claim_status":        ["gather_claim_evidence", "check_claims_history"],
    "policy_inquiry":      ["lookup_underwriting_rule"],
    "payment_processing":  ["lookup_underwriting_rule", "check_claims_history"],
    "policy_change":       ["classify_claim", "lookup_underwriting_rule"],
    "document_request":    ["gather_claim_evidence", "lookup_underwriting_rule"],
    "escalation_trigger":  ["classify_claim", "gather_claim_evidence"],
    "error_recovery":      ["classify_claim"],
    "multi_turn_workflow": ["classify_claim", "gather_claim_evidence", "lookup_underwriting_rule"],
    "edge_cases":          ["classify_claim", "lookup_underwriting_rule"],
}

# ── difficulty → layer ────────────────────────────────
_DIFFICULTY_LAYER: dict[str, str] = {
    "Easy":   "canonical",
    "Medium": "distractor",
    "Hard":   "edge_case",
}

# ── keyword hints per category for fix_must_contain ───
_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "claim_intake":        ["claim number", "claim type", "line of business"],
    "claim_status":        ["claim status", "adjuster", "loss date"],
    "policy_inquiry":      ["policy number", "coverage", "effective date"],
    "payment_processing":  ["premium", "payment", "due date"],
    "policy_change":       ["endorsement", "effective date", "coverage change"],
    "document_request":    ["document", "certificate", "declaration page"],
    "escalation_trigger":  ["escalate", "supervisor", "human agent"],
    "error_recovery":      ["error", "retry", "clarification"],
    "multi_turn_workflow": ["next step", "follow up", "confirmation"],
    "edge_cases":          ["excluded", "lapse", "catastrophe"],
}


def _map_category_to_tools(category: str) -> list[str]:
    return _CATEGORY_TOOLS.get(category, ["classify_claim"])


def _map_to_layer(difficulty: str) -> str:
    return _DIFFICULTY_LAYER.get(difficulty.title(), "canonical")


def _extract_alert(input_field: Any) -> str:
    """Pull the customer message from the input field (dict or string)."""
    if isinstance(input_field, dict):
        return (
            input_field.get("customer_message")
            or input_field.get("message")
            or input_field.get("text")
            or json.dumps(input_field)
        )
    return str(input_field)


def _extract_must_contain(row: dict) -> list[str]:
    """Build fix_must_contain from category keywords + expected_output hints."""
    keywords = list(_CATEGORY_KEYWORDS.get(row.get("category", ""), []))
    expected = row.get("expected_output", {})
    if isinstance(expected, dict):
        routing = expected.get("routing_decision", "")
        if routing:
            keywords.append(routing.replace("_", " "))
    return keywords


def _map_row(row: dict, idx: int) -> dict:
    category   = row.get("category", "edge_cases")
    difficulty = row.get("difficulty", "Medium")
    subcategory = row.get("subcategory", category)
    alert      = _extract_alert(row.get("input", ""))

    return {
        "fixture_id":           f"INS-{idx:03d}",
        "description":          f"{subcategory.replace('_', ' ').title()} — {difficulty}",
        "alert":                alert,
        "layer":                _map_to_layer(difficulty),
        "expected_tools":       _map_category_to_tools(category),
        "golden_parameters":    {
            "category":    category,
            "subcategory": subcategory,
            "difficulty":  difficulty,
        },
        "fix_must_contain":     _extract_must_contain(row),
        "fix_must_not_contain": [],
        "_source": {
            "dataset":  HF_DATASET,
            "id":       row.get("id", idx),
            "category": category,
        },
    }


def _stratified_sample(rows: list[dict], n: int) -> list[dict]:
    """Return up to n rows, stratified by difficulty (Easy/Medium/Hard ≈ 40/35/25)."""
    buckets: dict[str, list[dict]] = {"Easy": [], "Medium": [], "Hard": []}
    for r in rows:
        d = r.get("difficulty", "Medium")
        buckets.setdefault(d, []).append(r)

    targets = {
        "Easy":   max(1, int(n * 0.40)),
        "Medium": max(1, int(n * 0.35)),
        "Hard":   max(1, n - int(n * 0.40) - int(n * 0.35)),
    }
    sample: list[dict] = []
    for diff, target in targets.items():
        sample.extend(buckets[diff][:target])
    return sample[:n]


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fetch HuggingFace insurance benchmark → fixture JSON")
    p.add_argument("--split", default="test", choices=["train", "validation", "test", "all"],
                   help="Dataset split to sample from (default: test)")
    p.add_argument("--n", type=int, default=DEFAULT_N,
                   help=f"Maximum rows to convert (default: {DEFAULT_N})")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT,
                   help="Output JSON path (default: _domains/insurance/fixtures_hf_sample.json)")
    return p.parse_args()


def main() -> None:
    args = _parse_args()

    try:
        from datasets import load_dataset, concatenate_datasets
    except ImportError:
        log.error("datasets not installed. Run: pip install datasets")
        sys.exit(1)

    # Data files are JSONL under data/ — the auto-detector misses them without explicit paths.
    split_files = {
        "train":      "data/train.jsonl",
        "validation": "data/validation.jsonl",
        "test":       "data/test.jsonl",
    }

    log.info("loading %s …", HF_DATASET)

    if args.split == "all":
        ds = load_dataset(HF_DATASET, data_files=split_files)
        rows = list(concatenate_datasets(list(ds.values())))
    else:
        ds = load_dataset(
            HF_DATASET,
            data_files={args.split: split_files[args.split]},
        )
        rows = list(ds[args.split])

    log.info("loaded %d rows from split=%s", len(rows), args.split)

    sample = _stratified_sample(rows, args.n)
    if not sample and rows:
        log.warning("stratified sample returned 0 rows — using first %d rows", args.n)
        sample = rows[:args.n]
    log.info("sampled %d rows (stratified by difficulty)", len(sample))

    fixtures = [_map_row(row, i + 1) for i, row in enumerate(sample)]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(fixtures, f, indent=2, ensure_ascii=False)

    log.info("wrote %d fixtures → %s", len(fixtures), args.out)
    print(f"\n{len(fixtures)} fixtures written to {args.out}")

    # ── summary ───────────────────────────────────────
    from collections import Counter
    layers = Counter(x["layer"] for x in fixtures)
    cats   = Counter(x["_source"]["category"] for x in fixtures)
    print(f"\nLayer distribution: {dict(layers)}")
    print(f"Category sample:    {dict(cats.most_common(5))}")



# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())

if __name__ == "__main__":
    main()
