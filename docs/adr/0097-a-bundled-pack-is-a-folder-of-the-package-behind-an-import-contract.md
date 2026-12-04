---
id: 0097
title: A bundled pack is a folder of the a2kay package behind an import contract
statement: An opt-in pack that needs dependencies ships inside the a2kay package under `backend/src/a2kay/packs/<name>/`, runs as a bundled job (ADR 0080), imports only the job SDK and shelf pieces, nothing in core imports it, and it is off until its config file exists.
concerns: [packs, jobs]
status: accepted
decided_by: owner
updated: 2026-12-03
---

# 0097 — A bundled pack is a folder of the a2kay package behind an import contract

## Context

ADR 0042 (proposed) lets a pack be copied into a vault. Jobs run in the server's own virtual environment with no sandbox, so a
pack copied into a vault cannot bring its dependencies (for the agent-session archive, boto3 and zstd).

## Decision

1. **A pack with dependencies is a folder in the package**: `backend/src/a2kay/packs/<name>/`, with its own tests and its own
   import-linter contract.
2. **It imports only the job SDK and shelf pieces**; no core module imports it, so deleting the folder breaks nothing else.
3. **It runs as a bundled job** (ADR 0080): no vault copy, no trust grant.
4. **It is off until its job config exists** (`ctx.config`, epic a2kay-7mxq): a fresh install does nothing.
5. **ADR 0042 stays proposed**: this decides where a dependency-carrying pack lives today; the vault-copied pack remains the open design.

## Rejected

- **A vault-copied pack with its own environment**: no job runtime for it; building one is a project of its own.
- **Optional dependencies in core**: every install would carry the archive's libraries, and core would import them.

## Consequences

- Core's dependency list grows by what the first pack needs; the import contract keeps that cost out of core's code.

## History

- 2026-12-03: accepted by the owner (grill for epic a2kay-7mxq).
