---
name: incident-triage
description: Tools for classifying and triaging production incidents
activation: p1
tools:
  - classify_incident
  - gather_evidence
---
When given an incident alert, always:
1. Call classify_incident first to determine the incident type and severity.
2. Use gather_evidence with the classification result before proposing a fix.
3. Do not propose a fix without evidence from tools.
4. If the classification is "unknown", ask for more information rather than guessing.
