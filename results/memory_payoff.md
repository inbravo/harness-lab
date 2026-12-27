# S4 memory payoff

Model `qwen2.5:latest` (Ollama, temperature 0, seed 7) · 2026-12-27 · 8 test alerts · D1 passes at 0.70

| Agent | Memory | Answered | D1 passed | Mean D1 | Root cause | Model calls | Tool calls | Tokens | Seconds |
|---|---|---|---|---|---|---|---|---|---|
| episodic | off | 8/8 | 4/8 | 0.681 | 0.71 | 2.2 | 2.6 | 1,572 | 24.2 |
| episodic | on | 8/8 | 3/8 | 0.504 | 0.49 | 2.5 | 2.5 | 2,250 | 21.5 |
| semantic | off | 8/8 | 4/8 | 0.681 | 0.71 | 2.4 | 2.9 | 1,683 | 24.4 |
| semantic | on | 8/8 | 5/8 | 0.655 | 0.67 | 2.6 | 3.4 | 2,071 | 26.3 |

## Each alert

| Agent | Alert | Incident | D1 off | D1 on | Tokens off | Tokens on | Recalled when on |
|---|---|---|---|---|---|---|---|
| episodic | FIX-009 (distractor) | oom_kill | 0.88 | 1.00 | 1,631 | 2,084 | 3 |
| episodic | FIX-010 (distractor) | jwt_key_mismatch | 0.62 | 0.08 | 1,931 | 2,097 | 3 |
| episodic | FIX-011 (distractor) | db_connection_pool_exhausted | 0.75 | 0.75 | 1,355 | 2,772 | 3 |
| episodic | FIX-012 (distractor) | cache_eviction_maxmemory | 0.25 | 0.25 | 1,651 | 1,638 | 3 |
| episodic | FIX-013 (distractor) | stale_env_var_post_migration | 1.00 | 0.18 | 1,657 | 1,910 | 3 |
| episodic | FIX-014 (edge_case) | replication_lag | 0.81 | 0.81 | 1,315 | 2,684 | 3 |
| episodic | FIX-015 (edge_case) | bad_deploy_sdk_breaking_change | 0.67 | 0.54 | 1,340 | 2,460 | 3 |
| episodic | FIX-016 (edge_case) | cascade_gateway_to_payment | 0.47 | 0.41 | 1,696 | 2,356 | 3 |
| semantic | FIX-009 (distractor) | oom_kill | 0.88 | 0.88 | 1,631 | 1,939 | Network / Connection Refused |
| semantic | FIX-010 (distractor) | jwt_key_mismatch | 0.62 | 0.92 | 1,931 | 2,360 | Authentication / Authorization Failure |
| semantic | FIX-011 (distractor) | db_connection_pool_exhausted | 0.75 | 0.08 | 1,355 | 1,918 | Network / Connection Refused |
| semantic | FIX-012 (distractor) | cache_eviction_maxmemory | 0.25 | 0.08 | 2,540 | 1,888 | Network / Connection Refused |
| semantic | FIX-013 (distractor) | stale_env_var_post_migration | 1.00 | 1.00 | 1,657 | 1,890 | Network / Connection Refused |
| semantic | FIX-014 (edge_case) | replication_lag | 0.81 | 0.81 | 1,315 | 2,201 | Database Replication Lag |
| semantic | FIX-015 (edge_case) | bad_deploy_sdk_breaking_change | 0.67 | 0.92 | 1,340 | 2,464 | Network / Connection Refused |
| semantic | FIX-016 (edge_case) | cascade_gateway_to_payment | 0.47 | 0.55 | 1,696 | 1,910 | Network / Connection Refused |

Learning set (episodic, memory off): 3/8 passed, mean D1 0.467. These answers are what the episodic agent remembered.
