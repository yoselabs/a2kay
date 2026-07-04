# Design — two-gate-validation

## Context

D8 (node-model architecture) mandates save-time validation + a sync-gate backstop + a ratchet, reads never blocking. Save-time already exists: `entity.create`/`update` call `_validate_or_raise`, which runs `ValidationService.validate_entity` (warn-default, block raises `ValidationError`); severity is governed by `DEFAULT_SEVERITY` + `ALWAYS_BLOCK` + per-kind escalations. This change adds the second gate at the git commit boundary and the ratchet that makes it adoptable on a messy real vault. Change 2 (JSON Schema field validation) is already landed, so the gate inherits full field/type/enum checking.

## Goals

- No out-of-band edit reaches the remote with a *new* block-severity violation.
- Adoptable on the existing messy vault: pre-existing drift is grandfathered, only new drift blocks.
- Fail fast, no force path (explicit user decision); the only escape hatch is editing the versioned baseline.
- Reads never gated; `sync.py` stays git-mechanics-only (no `ValidationService` import).

## Decisions

### D-1 — The sync-gate is an injected callback; `sync.py` stays git-only

`synchronize` gains a `gate: SyncGate | None` parameter where `SyncGate = Callable[[list[str]], list[GateViolation]]` (given the relative paths about to be committed, return the *new* block-violations). Before the `full`-mode commit (today `sync.py:242-246`), when there are dirty entity nodes and a gate is present, `synchronize` calls `gate(dirty_paths)`; a non-empty result raises `SyncValidationError` and nothing is committed. `sync.py` never imports `ValidationService` — the `AdminRouter` builds the callback from its injected services and passes it in. This preserves the existing separation (sync.py is pure git mechanics) and keeps the gate unit-testable in isolation.

Rejected: importing `ValidationService` into `sync.py` — couples git mechanics to validation and breaks the module's stated "never re-indexes, never validates" contract. Rejected: gating inside `entity` verbs only — misses out-of-band edits entirely, which is the whole point.

### D-2 — Ratchet baseline: `.a2kay/validation-baseline.yml`, keyed on `(path, check)`

The baseline is a YAML mapping `{ "relative/path.md": ["required_field", "frontmatter_parse", …] }`. It lives in the vault's `.a2kay/` (versions in git, travels with the vault), is human-readable, and is the sole escape hatch. Violation identity is the pair `(relative_path, check_name)` — message text may vary run to run, but the pair is stable. Gate evaluation: for each dirty node, read it from disk, run `validate_entity`, collect the **block-severity** check names; a check is *new* iff `(path, check)` is not in the baseline. Only new checks block.

The gate is **read-only**: it never mutates the baseline. Tightening (removing a fixed entry) is a deliberate human act or a re-run of the seed command (D-3). This avoids a sync silently rewriting a versioned file.

Rejected: content-hash keys — a legacy file legitimately edited would change its hash and its accepted violation would re-block, defeating the ratchet. Rejected: storing the baseline outside the vault (e.g. DuckDB) — it must travel with the vault and be reviewable in git.

### D-3 — `admin.baseline_validation` (CLI-only) seeds and re-tightens the baseline

A CLI-only operator verb scans the whole vault (reusing the `validate_vault` aggregation), computes every current block-violation, and writes the full `(path → checks)` map to `.a2kay/validation-baseline.yml`. This is run once when adopting a messy vault ("accept everything currently broken") and again after a cleanup pass to drop entries that no longer apply. It is an operator act, not an agent act, so it is CLI-only.

### D-4 — Pre-commit hook (CLI-only `admin.install_precommit_hook`)

Installs `.git/hooks/pre-commit` that runs the same gate over the staged files and exits non-zero on a new violation, so an out-of-band `git commit` made *outside* `a2kay sync` is caught locally before it lands. The hook shells to a small a2kay CLI entrypoint that loads the ontology + baseline and evaluates the staged set. Installing is explicit (operator runs it once); a2kay never writes into `.git/` implicitly.

### D-5 — No force path; reads never gated

There is no `force`/`--no-verify`-style parameter on `sync` for the gate (distinct from the existing `if_version`/`force` on entity writes, which governs optimistic concurrency, not validation). A blocked sync leaves the working tree untouched; the user fixes the node (via `update` or the editor) and calls `sync` again, or deliberately accepts the drift by editing the baseline. `read`/`search`/`query` never invoke the gate.

## Flow

```
sync (full mode)
  ├─ dirty entity nodes?  ──no──▶ (nothing to commit) ─▶ pull/reconcile/push
  └─ yes
       gate(dirty_paths):
         for each node: read from disk → validate_entity → block-severity checks
         new = { (path,check) : block and (path,check) ∉ baseline }
       ├─ new nonempty ─▶ raise SyncValidationError  (NO commit, NO force)
       └─ empty ────────▶ git add -A && commit ─▶ pull ─▶ reconcile ─▶ push
```

## Risks

- **A legacy file edited out-of-band keeps a baselined violation but also gains a new one** — correct behavior: the new one blocks, the old one is still grandfathered. The user sees only the new violation to fix.
- **Baseline drift vs reality** (entries for deleted files) — harmless (they never match); the seed command prunes them on the next run.
- **Hook portability** — the pre-commit hook is POSIX `sh`; it is optional and operator-installed, so a platform without it simply relies on `sync` as the gate.
