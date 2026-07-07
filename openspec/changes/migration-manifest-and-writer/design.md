## Context

The engine already exposes everything the writer needs: `entity.create` (auto-mints ids,
composes companions, validates, reindexes), `entity.update` with `if_version`, and a
content-hash `version` token (optimistic-concurrency, ADR 0020). What's missing is the
**IR between AI and vault** (the manifest) and a **provenance-keyed upsert** so re-runs
are safe. This change adds only that; it introduces no new engine primitive. Spine:
`docs/design/k-migration-readiness.md` §3.

## Goals / Non-Goals

**Goals:**
- A committed, human-reviewable manifest that fully captures the AI's per-file decisions.
- A writer that is idempotent and dupe-proof under repeated runs and partial failures.
- Provenance on every migrated entity so identity is stable across re-writes.
- Cheap replay: re-writing costs no AI tokens; unchanged entries are skipped.

**Non-Goals:**
- The AI-prep *prompt* for real K files (pilot work). This ships the schema + validator.
- Bidirectional sync back to K. Migration is one-way (K → a2kay); K stays read-only-once-
  proven.
- Ontology packs (block 1) and the pilot run (block 3).

## Decisions

### D1. Manifest = a directory of per-entry files, not one big file
The manifest is `.<name>/entries/<source-slug>.yml` (one file per source), plus a
`manifest.yml` header (created-at, source-root, ontology pack, counts). *Why per-file:*
1000+ Researches entries in one YAML is unreviewable and merge-hostile; per-file diffs
cleanly, lets the AI-prep pass append incrementally, and lets a human edit one decision
without touching others. Each entry:
```
source_path: Researches/139-.../readme.md      # stable identity key
source_hash: <sha256 of source bytes>
target_kind: research
id: "139"                                        # or null → writer mints
frontmatter: {title: ..., status: ...}
clean_body: |
  ...                                            # AI-cleaned markdown
relations: [{name: adr, target: ...}]
action: create                                   # create | skip
```

### D2. `source_path` is the provenance key; the writer upserts on it
Every written entity gets frontmatter `source_path` + `source_hash`. Before writing an
entry, the writer looks up any existing entity with that `source_path` (a provenance index
over the graph). Found → `entity.update` in place; not found → `entity.create`. So a
second run of the same manifest produces **zero new entities**. *Alternative rejected:*
key on `(kind, id)` — breaks for id-less kinds and for K files whose id the AI assigns
late; `source_path` is stable from the first pass.

### D3. Content-hash skip via the existing version token
An entry whose `source_hash` equals the `source_hash` already on the target entity is
**skipped** (no write, no reindex). For the write itself the writer may pass `if_version`
(the entity's current content-hash) to catch concurrent out-of-band edits, but the primary
idempotency lever is the `source_hash` compare — cheap and needs no read of body content.

### D4. Writer is transactional-per-entry and resumable
Entries are written one at a time; a failure on entry N leaves 0..N-1 committed and the
manifest untouched. Re-running resumes: already-written entries skip (D3), the failed one
retries. No global rollback needed — the manifest is the source of truth and the vault is
git. *Why not batch-atomic:* per-entry commit is simpler, and partial progress is a feature
(a 1000-entry run that dies at 600 keeps 600).

### D5. Dry-run is a first-class mode
`migrate write --dry-run` reads the manifest, computes create/update/skip per entry
against the current vault, and reports counts + a per-entry plan **without writing**. This
is how the pilot inspects a run before committing, and how CI asserts idempotency (second
dry-run after a real run = all-skip).

### D6. a2kay ships the manifest schema + validator, not the model call
The AI-prep pass is agent-driven (Claude reads K files, emits entries conforming to the
schema). a2kay provides the schema, a validator (`migrate validate --manifest`), and the
writer. This keeps the expensive/non-deterministic half outside the engine and the
deterministic half in it — the whole point of the split.

## Risks / Trade-offs

- **[A K file moves/renames → `source_path` changes → looks like a new entity (dupe).]**
  → The AI-prep delta pass detects a vanished `source_path` + a new one with matching
  `source_hash` and emits a `move` hint; until that lands, renames are a known manual-fix
  case (documented, rare in a one-shot migration).
- **[Manifest drifts from the vault if someone edits entities post-migration.]** → The
  writer is authoritative only for machine-owned fields; `if_version` (D3) catches
  out-of-band edits and reports a conflict rather than clobbering. Post-migration the
  manifest is an audit record, not a live mirror.
- **[Per-file manifest = thousands of small files.]** → Acceptable; they live under a dot
  dir, are git-friendly, and are deleted after the migration is archived. Mirrors how the
  vault itself is thousands of small md files.
- **[Provenance index cost on a big run.]** → Build it once per writer invocation
  (scan frontmatter `source_path` across the vault into a map), not per-entry.

## Migration Plan

1. `services/migration/manifest.py`: entry + header models, per-file read/write, validator.
2. `services/migration/provenance.py`: scan vault → `{source_path: uri}` map.
3. `services/migration/writer.py`: consume manifest, upsert per D2/D3/D4, provenance
   frontmatter, skip/create/update accounting.
4. CLI: `a2kay migrate validate|write [--dry-run] --manifest <dir>`.
5. Tests: round-trip, idempotency (double-write, second run all-skip), provenance upsert,
   dry-run report, resume-after-failure.

**Rollback:** the writer only ever creates/updates entities carrying `source_path`
provenance; a botched run is reverted by `git` in the vault. The manifest is unaffected.

## Open Questions

- Manifest location: inside the target vault (`.a2kay/migration/`) vs a sibling repo? The
  target vault is git-committed and travels with the data — leaning **inside the vault**,
  removed on archive.
- Should `relations` be resolved in the AI-prep pass (targets as `source_path`) or by the
  writer (a second pass after all entities exist)? Leaning **two-pass writer**: create all
  nodes first, then wire relations, so forward-references resolve.
- Do we need a `migrate status` verb (how many of the manifest's entries are live in the
  vault) or is dry-run enough? Leaning dry-run is enough for the pilot.
