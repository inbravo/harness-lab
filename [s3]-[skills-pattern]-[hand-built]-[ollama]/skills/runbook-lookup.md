---
name: runbook-lookup
description: Retrieve and apply remediation runbooks for classified incidents
activation: always
tools:
  - lookup_runbook
---
When you have classified an incident and gathered evidence:
1. Call lookup_runbook with the incident_type from classify_incident.
2. Present the runbook steps clearly in your final answer.
3. Include the escalation contact from the runbook if severity is P1 or P2.
4. Do not invent remediation steps — only use what the runbook provides.
