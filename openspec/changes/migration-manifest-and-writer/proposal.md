## Why

The K→a2kay migration needs AI judgment (classify kind, map frontmatter, resolve
`[[links]]`, clean bodies, decide edge cases) — deterministic-only import won't work. But
AI is expensive and non-deterministic, and Robin must **never re-pay for it** or risk
dupes when a2kay has a bug. The resolution (`docs/design/k-migration-readiness.md`):
spend the AI **once**, freeze its output in a committed **manifest**, and make everything
downstream a cheap, idempotent, deterministic **writer**. This change builds those two
pieces — the reusable machinery, not the pilot run itself.

## What Changes

- Define the **migration manifest** — a committed, reviewable artifact with **one entry
  per source file**: `source_path`, `source_hash`, `target_kind`, `id`, `frontmatter`,
  `clean_body`, `relations`, and `action` (`create` | `skip`). The manifest is the durable
  record of every AI decision; re-running the migration off it costs **zero tokens**.
- Define the **AI-prep pass** contract: read K files, emit manifest entries. The pass is
  the only expensive step, runs once, and is **review-before-write** — the manifest is a
  gate Robin eyeballs before anything touches the vault. Delta re-runs: only files whose
  `source_hash` drifted are re-sent to the AI.
- Build the **deterministic writer** — consumes the manifest and **upserts** each entry
  into the a2kay vault, keyed by `source_path`, so re-runs never create dupes. Every
  written entity carries **provenance frontmatter** (`source_path`, `source_hash`). Entries
  whose `source_hash` is unchanged since the last write are **skipped** (content-hash),
  reusing the existing optimistic-concurrency machinery (ADR 0020 / R144).
- The writer is safe to run repeatedly against a throwaway vault (`run → inspect →
  rm -rf → re-run`) off the same manifest — the mechanism that lets the pilot shake out
  a2kay bugs without re-importing.

## Capabilities

### New Capabilities
- `migration-manifest`: the manifest schema (per-file entry + provenance keys), the
  AI-prep-pass contract that produces it, the review-before-write gate, and the
  `source_hash`-delta re-run rule.
- `migration-writer`: the deterministic, idempotent writer that consumes the manifest —
  upsert-by-`source_path`, provenance frontmatter on every entity, content-hash skip of
  unchanged entries, and a dry-run/report mode. Reuses `entity.create`/`entity.update`
  and optimistic-concurrency; adds no new engine primitive.

## Impact

- **Code**: new `services/migration/` (manifest model + reader/writer + a
  provenance-index that maps `source_path` → existing entity uri), a CLI entrypoint
  (`a2kay migrate write --manifest <path>` + `--dry-run`), and a thin provenance lookup
  over the graph. The AI-prep pass is an **agent-driven** step (prompt + schema) that
  emits manifest entries — a2kay ships the schema + validator, not the model call.
- **Reuse**: `entity.create`/`entity.update` (writer output), optimistic-concurrency
  content-hash (skip unchanged), `frontmatter_io` (provenance fields). No new dependency.
- **Tests**: manifest round-trip + validation; writer idempotency (double-write → no
  dupe, second run all-skip); provenance-keyed upsert (edited entry updates in place);
  dry-run reports create/update/skip counts without writing.
- **Out of scope**: the actual K corpus prep + the Researches pilot run (block 3); the
  ontology packs (block 1, its own change); audio transcription (parked). The AI-prep
  *prompt engineering* for real K files is pilot work, not this machinery.
