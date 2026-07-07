## Context

The companies migration pilot compared the shipped `company`/`person` kinds against real K frontmatter. Three K facts have no compliant home today: hand-written `created`/`updated` dates, alternate names, and a formal/legal name. The engine is warn-not-block by default (a *ratchet* for existing content), but integration is the one moment we control fully, so these must be modeled — not passed through inert — before content lands. Two of the three (aliases, legal_name) are also what let K's heterogeneous cross-references resolve on import: a person links a company by display name, the company links its agency by id, and both must bind to the same node.

Existing hooks this builds on: `now_iso()` already exists in `routers/_entity_helpers.py`; `graph_store.resolve()` (services/graph_store.py:414) already matches `id` OR `title` via a single SQL `WHERE id = ? OR title = ?`; the node table already carries `id` + `title` columns populated by `graph_indexer`.

## Goals / Non-Goals

**Goals:**
- Every entity carries accurate, queryable `created`/`updated` without git archaeology.
- K's mixed-form cross-references (`by-name`, `by-id`) heal to a single node on import.
- The one official name is retrievable as such (for documents), distinct from the display label.
- All new fields are optional; existing vaults read unchanged.

**Non-Goals:**
- The companies migration run (separate, over the MCP wire, after this merges).
- A strict-integration gate as code (the pilot's rules are deterministic drops → every written entity is already compliant).
- Fuzzy/scored alias matching, alias uniqueness enforcement, or cross-entity alias collision policy (v0.2+).
- Auto-deriving aliases; they are authored/migrated, not inferred.

## Decisions

**D1. Timestamps are system-managed in the write path, not schema-required fields.**
`entity.create` stamps `updated = now_iso()` and `created = incoming.created or now_iso()` (respecting a migration-seeded `created`). `entity.update` sets `updated = now_iso()` and never touches `created`. They are written as ordinary frontmatter so they are queryable, but authored only by the write path. *Why not require them as schema fields?* Required fields would force every hand-authored create to supply them and would false-warn on absence; system-stamping guarantees presence and accuracy. *Why respect incoming `created`?* Migration must preserve real provenance from K; a create that carries `created` is seeding history, not overriding policy. *Idempotency:* the migration writer skips unchanged entities by `source_hash` before calling `update`, so replay never bumps `updated` (verified against migration-writer spec).

**D2. `aliases` + `legal_name` become resolution keys via a generic `node_key` index — no per-field columns.**
Add a `node_key(node_uri, key)` side table (one row per resolution string), populate it in `graph_indexer` from frontmatter (each alias + the legal_name), and widen `resolve()` to `id = ? OR title = ? UNION node_key.key = ?`. The unambiguity rule is unchanged: exactly one node matches → resolve; more than one → pending, never auto-bound. *Why a generic key index, not a `legal_name` column?* A per-field column hardcodes the ontology into the graph schema — every new queryable field would need a DDL migration, which does not scale when the graph is a primary query surface. The `node_key` index is keyed generically (by string, not field name), so aliases, legal_name, and any future identity string resolve without a schema change. The field's canonical home stays the entity frontmatter; the index is only what resolution consults. *(The broader question — should the graph carry every entity property for generic querying, reindexed on ontology drift? — is deliberately deferred to a separate exploration.)* *Why fold `full_name` into `aliases`, but keep `legal_name` as a distinct frontmatter field?* An alias list answers "does this string point here?"; it cannot answer "what is the official name?". `legal_name` has a distinct read use (formal output), so it earns a frontmatter field; `full_name`/nicknames have no distinct read use, so they are aliases. In the *graph*, both are just resolution keys.

**D3. `title` is the friendly display name and is never auto-renamed; names are added, not swapped.**
Discovering a `legal_name` fills the field; it does not mutate `title` and does not rewrite any link. This is safe *because* every name (`id`, `title`, `legal_name`, each alias) is a resolution key — a link binds through the entity, so a superseded name simply becomes an alias and keeps resolving. The existing "Display-name resync scan" (id-links) still handles the orthogonal concern of refreshing stale `[[anchor|display]]` text; it keys on `title`, which this change leaves as the display source of truth.

**D4. Field declarations live in the packs (the versioned home for the ontology), additive and optional.**
Kernel kinds gain optional `aliases: list[string]` + `legal_name: string`. The k pack's `company` gains `website` + `country` (+ the identity conventions); kernel/k `person` gains `website`. No field is required, so no shipped-ontology validation finding is introduced and no existing entity newly warns. *Why the packs and not only runtime `ontology.update`?* A runtime edit persists to a single vault's `.a2kay/ontology/`; the pack is the version-controlled source of truth. As the ontology author evolves fields over time, they belong back in the pack so the schema is git-tracked and distributable, not stranded per-vault. The resolver/indexer nonetheless key off frontmatter *presence* (D2), so aliases/legal_name resolve even on a kind that has not declared them — the declaration adds typing + discoverability, not the capability.

## Risks / Trade-offs

- **[Denormalized timestamps drift from git]** → They cannot: the write path is their only author (never hand-edited), and it always sets `updated` on write. `created` is set once. Git remains the deep history; frontmatter is the cheap queryable mirror.
- **[Alias collisions across entities make a link ambiguous]** → Preserve existing semantics: more-than-one match → pending, never auto-bound. An ambiguous alias is surfaced as unresolved, not mis-resolved. Uniqueness policy deferred to v0.2+.
- **[Indexer/resolver schema migration on an existing graph DB]** → The graph index is a derived DuckDB sidecar (rebuilt from files); adding columns/side-table is a reindex, not a data migration. Existing vaults reindex on next load.
- **[Pilot vault carries frozen pre-evolution ontology copies]** → Before the pilot, re-sync `~/Workspaces/a2kay-vault/.a2kay/ontology/` (force reinstall or `ontology.update` the kinds); install skips pre-existing files, so a plain re-init would keep the old copies.

## Migration Plan

1. Land the write-path timestamps + resolver/indexer changes + ontology field declarations behind the existing (optional) schema — no data migration, all additive.
2. `make check` green (new unit tests per spec scenario).
3. Merge to main.
4. Re-sync the pilot vault's ontology copies, then run the companies migration over the MCP wire.

## Open Questions

- None blocking. Alias uniqueness/collision policy and fuzzy matching are explicitly v0.2+.
