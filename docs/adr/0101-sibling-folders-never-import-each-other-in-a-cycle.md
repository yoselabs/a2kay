---
id: 0101
title: Sibling folders never import each other in a cycle
statement: No sibling packages or modules of a2kay or a2kay_migrations import each other, directly or through a ring, at any depth (import-linter `acyclic_siblings`, no ignores); a cycle is broken by moving code to the side that owns it, never by an ignore or a late import.
concerns: [process]
status: proposed
decided_by: agent
updated: 2026-12-23
---

# 0101 — Sibling folders never import each other in a cycle

## Context

The layer contracts order the top folders but say nothing inside them. `services` had grown a ring of twelve folders, and
`serve`, `cli` and `owner` imported each other, so no part could be read, moved or tested without the others.

## Decision

1. **One contract over both packages**: `acyclic_siblings`, ancestors `a2kay` and `a2kay_migrations`, no `ignore_imports`, no
   skipped folder.
2. **What broke the rings became its own place**: `a2kay.vaultfiles` (the markdown file format, no entity store, a layer
   below `services`), `a2kay.verb_surface` (the verb grammar and flag table the CLI and `serve` share), `a2kay.mcp.loopback`
   (the jobs' spoke), `a2kay.bundled_jobs` (a2kay's own jobs, apart from the vault installer in `bootstrap`),
   `a2kay.transport.cli_endpoint` (the call to the server that owns the vault).
3. **The markdown format has two owners**: `services.files` (the file storage) and five named `vaultfiles` modules.

## Rejected

- **`ignore_imports` for the last rings**: the contract would then state a shape the code does not have.
- **One large move of `services` into domain folders first**: acyclicity needs only the moves above; the domain folders are a
  separate change.

## History

- 2026-12-23: drafted with the restructure; the owner has not yet accepted the layers and folders it names.
