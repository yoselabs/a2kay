---
id: 0094
title: A push to main that changes the image builds it and deploys it on the homelab
statement: A push to main that changes the image's inputs builds, smoke-runs and publishes the image, then deploys it on the homelab; checks stay local (ADR 0079), rollback is a dispatch of the same workflow.
concerns: [process, server]
status: accepted
decided_by: owner
updated: 2026-11-29
---

# 0094 — A push to main that changes the image builds it and deploys it on the homelab

## Decision

1. **One hosted workflow, `.github/workflows/image.yml`, runs on a push to main that changes the image's inputs** (`backend/` packaging and `src/`, `frontend/`, `Dockerfile`, `.dockerignore`, `compose.yml`, the workflow itself); a docs-only push builds and deploys nothing. It builds the
   image, smoke-runs it, publishes `ghcr.io/yoselabs/a2kay:sha-<short>` and the compose under the same
   tag, then dispatches the homelab's `deploy.yml` for the stack `a2kay` and waits for it. It is
   the homelab's documented app-repo path (homelab `docs/runbooks/onboard-app-repo.md`).
2. **No check runs in it.** `just check` before the push stays the only gate (ADR 0079 decisions 1
   and 4 stand). The workflow neither tests nor lints source; the smoke run only proves the image
   boots to the empty-vault refusal.
3. **Deploys are ordered.** One deploy at a time (`concurrency: homelab-deploy`); a run whose commit is
   no longer main's head stops before dispatching, so an older build never overwrites a newer one.
4. **Rollback is a dispatch** of the same workflow with an earlier commit as `ref`. Image tags are
   never deleted.
5. **No deploy credential, no deploy.** Without `HOMELAB_DEPLOY_APP_ID` and `_KEY` the deploy job is
   skipped with a notice; the image is still built and published.
6. **The homelab keeps the pin.** The homelab's placement file (`version = "sha-…"`) stays the record of
   what runs; a2kay does not poll or pull from the host.

## Why

- The running Sol server fell weeks behind main once the manual release step was the only path:
  forgetting it is the failure, so the step has to fire without the owner.
- The homelab pins versions in git for audit and one-revert rollback. Pull-based updaters (a host
  watcher on the image or the repository) fight that pin.
- The hosted workflow carries no checks, so the 2026-11-09 reasons for retiring CI (a duplicate gate
  to maintain, no independent verifier wanted) are untouched.

## Rejected

- **A watcher on the host pulling the image or the repository every N minutes**: bypasses the pin,
  loses rollback and audit, and still needs an image built by someone.
- **A local `just release` the owner runs after merging**: still manual, which is the defect; also a
  Mac build may not match Sol's CPU architecture.
- **Restoring the old `ci.yml` and `evals.yml`**: contrary to ADR 0079's choice about checks and evals.

## Consequences

- Every merge restarts the server on Sol and ends MCP sessions; clients reconnect. A warm restart
  (index kept in its volume) stays inside the 15 s window of ADR 0044.
- A merge that passes the local gate but breaks the image fails the smoke run and is not deployed.
  One that boots but misbehaves is deployed: roll back by dispatch.
- A merge that bumps the vault format deploys without a manual step when the migration is lossless; a lossy one
  keeps the server refusing until the owner runs `a2kay migrate` (ADR 0051 item 3). Rolling an image back across
  a bump first reverts the migration commit in the vault (`docs/shared-server.md`).
- Supersedes ADR 0079 decision 2 as to image publishing and deployment, and restores ADR 0066
  decision 7's automatic releases. Scheduled evals and hosted checks stay retired.

## History

- 2026-11-29: Consequences note the format-bump path of ADR 0051 item 3 (epic a2kay-0fw0).
- 2026-11-28: a `paths:` filter added after the first deploy: a docs-only merge restarted Sol for no change.
- 2026-11-28: accepted by the owner ("deploy on every merge") after Sol was found at `sha-396b8d1`
  while main had moved on.
