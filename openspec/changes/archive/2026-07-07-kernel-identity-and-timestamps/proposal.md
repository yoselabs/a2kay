## Why

The companies migration pilot pressure-tested the shipped ontology against real K data and surfaced three facts every entity carries that the current schema cannot hold without loss: lifecycle timestamps, alternate names, and an official name. These are entity *facts* (unlike K's `decay_score`/`status` machinery, which is dropped), and two of them — aliases and the canonical name — are what let K's heterogeneous cross-references (`company: Acme` by name vs `agency: 059-acme` by id) resolve to the same entity on import instead of dangling. Evolving the identity model is the gate before any content lands in the vault.

## What Changes

- **System-managed timestamps.** The entity write path stamps `created` + `updated` on `entity.create` and bumps `updated` on `entity.update`, for every kind. On create, an incoming `created` in frontmatter is respected (migration seeds real provenance from K); `updated` is always "now". Never hand-edited. Composes with migration idempotency: the writer skips unchanged entities by `source_hash`, so replay produces no spurious `updated` bumps.
- **Aliases as a resolution primitive.** A new optional `aliases: list[string]` kernel convention. The graph indexer loads aliases onto the node, and `resolve()` — today matching `id` OR `title` only — additionally matches aliases. K's mixed-form cross-references heal on import.
- **`legal_name` as an optional kernel field.** The one official/canonical name, distinct from `title` because it has a distinct use (documents/formal output — an alias list cannot say *which* alias is official). Also a resolution key. **Invariant:** `title` stays the short, friendly display name and is **never** auto-renamed; discovering a `legal_name` is an *add* (fill the field), never a rename of `title` and never a rewrite of any link — every name is a resolution key, so names are added, not swapped.
- **Enriched `company` + `person` kinds.** `company` gains optional `website` + `country`; `person` gains optional `website`. Both inherit the kernel `aliases`/`legal_name`/timestamps conventions.

Resolution contract after this change: `resolve()` matches `id | title | legal_name | aliases`.

## Capabilities

### New Capabilities
<!-- none — all behavior modifies existing capabilities -->

### Modified Capabilities
- `entity-crud`: `create`/`update` now stamp `created`/`updated`; create respects an incoming `created`.
- `id-links`: resolution matches `id | title | legal_name | aliases` (was `id | title`), preserving the unambiguity/pending rule.
- `graph-index`: the node index loads `aliases` + `legal_name` so the resolver can match them.
- `ontology-packs`: kernel kinds gain optional `aliases` + `legal_name`; `company` gains `website` + `country`; `person` gains `website`.

## Impact

- **Code:** `src/a2kay/routers/entity.py` + `routers/_entity_helpers.py` (timestamp stamping via the existing `now_iso()`); `src/a2kay/services/graph_store.py` (`resolve()` + node columns for aliases/legal_name); `src/a2kay/services/graph_indexer.py` (load the new keys); `src/a2kay/bootstrap/packs/kernel/ontology/*.yml` + `packs/k/ontology/{company,person}.yml` (field declarations).
- **Data:** existing vaults are unaffected on read (all new fields optional; timestamps only appear on the next write). The pilot vault at `~/Workspaces/a2kay-vault` carries frozen pre-evolution ontology copies in `.a2kay/ontology/` that must be re-synced (force reinstall or `ontology.update`) before the pilot, since install skips pre-existing files.
- **Out of scope:** the companies migration run itself (executes over the MCP wire after this merges); the strict-integration gate as code (the pilot's rules are deterministic drops, so every written entity is already compliant); all other K folders.
