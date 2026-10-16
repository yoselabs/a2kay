---
id: 0049
title: Core is greenfield; migrations live in an isolated package
statement: Core carries no backward compatibility; converting an older vault is the job of the separate a2kay_migrations package, run by `a2kay migrate`, which core never imports (an import-linter contract).
concerns: [process]
status: accepted
decided_by: owner
updated: 2026-10-16
---

# 0049 — Core is greenfield; migrations live in an isolated package

## Context

The `k` plugin was a compatibility layer for one K-era vault, shipped in the product, and it kept the owner's vault
non-native. The same habit had spread through `src/a2kay`: `init` migrated an existing vault on every run
(`register` to `list`, field renames, `children:` to `parents:`, `decided_by: owner`), the vault marker had an old
name, the meta-schema carried errors for retired kind keys, and the doctor read an `extra.k_frontmatter` residue.
Each made the current design harder to read and had to be kept working with every change.

## Decision

1. **Core is greenfield** (constitution article 11): no shim, fallback, lenient reader for a retired shape, alias for
   an old name, or error aimed at old vaults in `src/a2kay`. A design change is made everywhere at once.
2. **Converting an older vault is a migration**, and lives in the top-level package `src/a2kay_migrations/`. It ships
   in the same wheel and binary (`packages` in `pyproject.toml` lists both). It imports core freely.
3. **`a2kay migrate [--dry-run] [--refresh-jobs] [--refresh-ontology [KIND ...]]`** runs it. `a2kay init` only makes a
   vault and re-asserts its config and git files; it never rewrites an existing vault's content.
4. **An import-linter contract holds the boundary**: nothing in `a2kay` imports `a2kay_migrations`, except the one lazy
   import in `a2kay.__main__` that dispatches the command.
5. **A reader that only tolerated an old shape is deleted**, not moved: a vault goes through `migrate` first.

## Rejected

- Keeping migrations inside `a2kay.bootstrap`: core can then import them, and `init` runs them again by habit.
- A separate distribution: the owner wants one binary, and a vault must be migratable by the version that shipped the change.

## History

- 2026-10-16: decided (owner). Moved `bootstrap/migrate.py`, the `pack.yml` marker rename, the removed-concepts list and
  the `owner:` setting that only the migration read; deleted the retired-key errors and `extra.k_frontmatter`.
