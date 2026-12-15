---
name: deploy-check
description: Check deployment history when an incident may be deploy-related
activation: deploy
tools:
  - check_deploy_history
  - rollback_deploy
---
When an incident alert mentions a deployment, rollback, or version change:
1. Call check_deploy_history to see recent deployments.
2. If the failing deploy is identified, call rollback_deploy with the previous stable version.
3. Always confirm the rollback target version before calling rollback_deploy.
4. Report the rollback ETA in your final answer.
