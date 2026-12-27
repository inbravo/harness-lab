"""
incident_store.py — Shared synthetic evidence store for incident-investigation examples.

Provides logs, metrics, runbooks, and deploy history for 8 services across three
incident categories (network, database, deployment). Consumed by:
  - [s1]-[dynamic-agent]-[langgraph]-[ollama]/agent.py
  - [s3]-[mcp-server]-[fastmcp]-[ollama]/server.py
  - _shared/fixtures/evidence_tools.py  (tools for the S4 memory agents)

Call flow:
    (data module — no functions)
    └─ import LOGS            → dict[service → list[log dicts]]    (8 services)
    └─ import METRICS         → dict[service → metric dict]         (8 services)
    └─ import RUNBOOKS        → dict[category → runbook dict]       (3 categories)
    └─ import DEPLOY_HISTORY  → dict[service → list[deploy dicts]]  (6 services)

Usage:
    from incident_store import LOGS, METRICS, RUNBOOKS, DEPLOY_HISTORY
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from __future__ import annotations

# ── logs ──────────────────────────────────────────────

LOGS: dict[str, list[dict]] = {
    "payment-api": [
        {"ts": "2026-12-06T08:01:22Z", "sev": "FATAL", "msg": "OOM Kill: process payment-api (pid 4821) score 892"},
        {"ts": "2026-12-06T08:01:20Z", "sev": "ERROR", "msg": "GC overhead limit exceeded; heap at 98%"},
        {"ts": "2026-12-06T08:01:15Z", "sev": "WARN",  "msg": "Connection pool exhausted (498/500) — waiting for slot"},
        {"ts": "2026-12-06T08:01:10Z", "sev": "WARN",  "msg": "Memory usage 3940/4096 MB — approaching limit"},
    ],
    "gateway": [
        {"ts": "2026-12-06T08:12:01Z", "sev": "ERROR", "msg": "Connection pool to db-primary exhausted; request queued"},
        {"ts": "2026-12-06T08:11:50Z", "sev": "WARN",  "msg": "p99 latency 5240 ms — SLA breach threshold crossed"},
        {"ts": "2026-12-06T08:11:45Z", "sev": "WARN",  "msg": "db-primary connections at max (500/500)"},
    ],
    "auth-service": [
        {"ts": "2026-12-06T09:00:01Z", "sev": "ERROR", "msg": "JWT signature verification failed — signing key mismatch"},
        {"ts": "2026-12-06T09:00:00Z", "sev": "ERROR", "msg": "HTTP 401 Unauthorized on 100% of incoming requests"},
        {"ts": "2026-12-06T08:59:55Z", "sev": "INFO",  "msg": "JWT signing key rotated by ops team (deploy d3f2a1)"},
    ],
    "search-api": [
        {"ts": "2026-12-06T10:05:00Z", "sev": "FATAL", "msg": "No elected master in Elasticsearch cluster — split-brain"},
        {"ts": "2026-12-06T10:04:55Z", "sev": "ERROR", "msg": "All requests timing out — cluster status RED"},
        {"ts": "2026-12-06T10:04:30Z", "sev": "WARN",  "msg": "Rolling restart of Elasticsearch nodes completed"},
    ],
    "db-primary": [
        {"ts": "2026-12-06T11:00:00Z", "sev": "ERROR", "msg": "Replication lag 45 min — slot pg_repl_0 stalled"},
        {"ts": "2026-12-06T10:58:00Z", "sev": "WARN",  "msg": "Long-running analytics query blocking WAL replay (42 min)"},
        {"ts": "2026-12-06T10:55:00Z", "sev": "WARN",  "msg": "Disk usage at 94% — WAL retention unusually high"},
    ],
    "redis": [
        {"ts": "2026-12-06T12:00:00Z", "sev": "WARN",  "msg": "Eviction rate 10 000/s — maxmemory 2048 MB reached"},
        {"ts": "2026-12-06T11:59:50Z", "sev": "WARN",  "msg": "Session keys being evicted under allkeys-lru policy"},
        {"ts": "2026-12-06T11:59:00Z", "sev": "INFO",  "msg": "Cluster resized 4→8 nodes; maxmemory config not updated"},
    ],
    "checkout-service": [
        {"ts": "2026-12-06T14:00:00Z", "sev": "ERROR", "msg": "Payment SDK v3.2.0 raised BreakingAPIError — rollback needed"},
        {"ts": "2026-12-06T13:59:55Z", "sev": "ERROR", "msg": "Error rate 22% since deploy v2.4.1 at 13:55"},
        {"ts": "2026-12-06T13:55:00Z", "sev": "INFO",  "msg": "Deployed checkout-service v2.4.1 — payment-sdk bumped 3.1.2→3.2.0"},
    ],
    "feature-flag-service": [
        {"ts": "2026-12-06T15:00:00Z", "sev": "ERROR", "msg": "Redis connection refused — REDIS_URL env var points to old cluster"},
        {"ts": "2026-12-06T15:00:00Z", "sev": "ERROR", "msg": "All flag evaluations returning HTTP 500"},
        {"ts": "2026-12-06T14:58:00Z", "sev": "INFO",  "msg": "Redis cluster migrated — REDIS_URL updated in configmap, pod not restarted"},
    ],
}

# ── metrics ───────────────────────────────────────────

METRICS: dict[str, dict] = {
    "payment-api": {
        "cpu_pct": 97.3, "mem_used_mb": 3940, "mem_limit_mb": 4096, "mem_pct": 96.2,
        "error_rate_pct": 42.1, "p99_latency_ms": 8820, "restarts_last_10m": 3,
        "conn_pool_active": 498, "conn_pool_max": 500,
    },
    "gateway": {
        "cpu_pct": 45.2, "p99_latency_ms": 5240, "error_rate_pct": 12.3,
        "db_conn_active": 500, "db_conn_max": 500, "request_queue_depth": 847,
    },
    "auth-service": {
        "cpu_pct": 22.1, "error_rate_pct": 100.0, "http_401_rate_pct": 100.0,
        "p99_latency_ms": 45, "restarts_last_10m": 0,
    },
    "search-api": {
        "cpu_pct": 0.1, "p99_latency_ms": 30000, "error_rate_pct": 100.0,
        "es_cluster_status": "red", "es_active_shards": 0, "es_unassigned_shards": 48,
    },
    "db-primary": {
        "cpu_pct": 34.1, "disk_used_pct": 94.0, "replication_lag_min": 45,
        "connections_active": 498, "connections_max": 500,
        "wal_size_gb": 128, "long_queries_running": 3,
    },
    "redis": {
        "cpu_pct": 78.4, "mem_used_mb": 2048, "mem_limit_mb": 2048,
        "eviction_rate_per_s": 10000, "hit_rate_pct": 12.3, "connected_clients": 342,
    },
    "checkout-service": {
        "cpu_pct": 55.0, "error_rate_pct": 22.0, "p99_latency_ms": 3200,
        "deploy_version": "v2.4.1", "restarts_last_10m": 0,
    },
    "feature-flag-service": {
        "cpu_pct": 15.0, "error_rate_pct": 100.0, "http_500_rate_pct": 100.0,
        "redis_conn_active": 0, "restarts_last_10m": 2,
    },
}

# ── runbooks ──────────────────────────────────────────

RUNBOOKS: dict[str, dict] = {
    "network": {
        "runbook_title": "Network Service Incident Response",
        "steps": [
            "1. Check pod/process restart count and exit codes in recent logs",
            "2. Review CPU and memory metrics — confirm OOM kill or CPU throttling",
            "3. Inspect connection pool stats for the affected and upstream services",
            "4. Review recent deploys or config changes in the last 60 minutes",
            "5. If OOM: increase memory limit or fix the leak; if connection: tune pool size",
        ],
        "escalation": "Platform Engineering on-call (#platform-oncall)",
    },
    "database": {
        "runbook_title": "Database Incident Response",
        "steps": [
            "1. Check replication lag and WAL retention on db-primary",
            "2. Identify and kill long-running queries blocking replication",
            "3. Review disk usage — WAL and dead-tuple bloat are common causes",
            "4. For cache (Redis): check eviction rate against maxmemory config",
            "5. Review recent schema changes, cluster resizes, or statistics updates",
        ],
        "escalation": "Database Reliability Engineering (#dbre-oncall)",
    },
    "deployment": {
        "runbook_title": "Deployment Incident Response",
        "steps": [
            "1. Identify the deploy that preceded the incident (use deploy history)",
            "2. Compare error rate before and after the deploy",
            "3. Check for breaking dependency changes: SDK bumps, env var changes",
            "4. If error rate > 10%: initiate rollback immediately",
            "5. After rollback: confirm error rate returns to baseline within 5 minutes",
        ],
        "escalation": "Release Engineering on-call (#releases-oncall)",
    },
}

# ── deploy history ────────────────────────────────────

DEPLOY_HISTORY: dict[str, list[dict]] = {
    "checkout-service": [
        {"version": "v2.4.1", "ts": "2026-12-06T13:55:00Z", "change": "Bumped payment-sdk 3.1.2→3.2.0"},
        {"version": "v2.4.0", "ts": "2026-12-05T10:00:00Z", "change": "UI polish, no backend changes"},
    ],
    "auth-service": [
        {"version": "d3f2a1", "ts": "2026-12-06T08:59:00Z", "change": "JWT signing key rotation (ops team)"},
        {"version": "d3f1b2", "ts": "2026-12-04T15:00:00Z", "change": "Rate limiting threshold update"},
    ],
    "feature-flag-service": [
        {"version": "v1.9.2", "ts": "2026-12-06T14:58:00Z", "change": "Redis cluster migration — REDIS_URL updated in configmap, pod not restarted"},
        {"version": "v1.9.1", "ts": "2026-12-01T09:00:00Z", "change": "Flag evaluation latency optimisation"},
    ],
    "gateway": [
        {"version": "v3.1.0", "ts": "2026-12-06T08:00:00Z", "change": "Increased db-primary pool from 200→500 (over-provisioned)"},
    ],
    "redis": [
        {"version": "cluster-resize", "ts": "2026-12-06T11:59:00Z", "change": "Scaled from 4→8 nodes; maxmemory config not updated post-resize"},
    ],
    "search-api": [
        {"version": "rolling-restart", "ts": "2026-12-06T10:04:00Z", "change": "Rolling restart triggered for config refresh — master election not awaited"},
    ],
}


# ── tracing ───────────────────────────────────────────
from _shared.observability.trace_decorator import trace_module
trace_module(globals())
