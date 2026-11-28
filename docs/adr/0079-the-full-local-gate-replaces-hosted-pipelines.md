---
id: 0079
title: The full local gate replaces hosted pipelines
statement: The full local just check and hooks decide Done; no GitHub Actions checks or scheduled evals run (image build and deploy: ADR 0094).
concerns: [process]
status: accepted
decided_by: owner
updated: 2026-11-09
---

# 0079 — The full local gate replaces hosted pipelines

## Decision

1. Run `uv run just check` across the entire codebase locally before publishing. Keep all
   checks, coverage requirements and commit/push hooks. Record the tested commit and result
   in Beads; an old hosted status is not the release gate.
2. Remove all GitHub Actions workflows: checks, image publishing/deployment and evals.
   A source push no longer builds an image, restarts a server or runs real models.
3. Keep container sources and local `just eval` commands. A future image release, deployment
   or model run is an explicit operator action with its own authorization.
4. Record the deliberate absence of hosted CI as a blueprint `gate.ci` override naming
   this ADR. Other blueprint checks remain enforced.

## Why

The owner chose to rely on our own full checks rather than maintain hosted pipelines.
The pre-push hook already runs the full gate. This removes duplicate hosted execution and
its setup while retaining the whole-codebase quality requirement. It gives up independent
hosted runner verification and automatic image releases and scheduled eval reports.

## Rejected

- Keep hosted CI as a second release gate: contrary to the owner's explicit decision.
- Remove local checks too: the owner requested reliance on those checks.

## History

- 2026-11-09: accepted by the owner while reviewing PR4. Supersedes ADR 0066 decision 7's
  automatic image releases and ADR 0067 decision 3's hosted eval pipeline.
- 2026-11-28: ADR 0094 restores hosted image build and deploy (decision 2, image part); hosted
  checks and evals stay retired.
