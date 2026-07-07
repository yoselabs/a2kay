## Context

Raised while implementing `evidence-strength-and-basis`: adding `strength`/`basis`
as physical node columns would make every future queryable ontology field an engine
change. The deferred `graph-property-query` thread (a2kay project 136) calls for the
graph to carry all entity properties generically. `node_key` is the existing
precedent — a generic `(node_uri, key)` index that lets new resolution strings skip
schema changes. This applies the same shape to filtering.

## Goals / Non-Goals

**Goals**
- Filter nodes by any ontology field with no a2kay schema/code change.
- Preserve the parameterized-only, no-raw-SQL safety guarantee.
- Keep the skeleton (`uri`/`type`/`id`/`title`/`path`) columnar and fast.

**Non-Goals**
- Range/`ORDER BY`/`LIKE` on property values — equality/membership only (the
  actual need). EAV makes ranges clumsy; deferred until wanted.
- Reading properties back into the `Node` on `get` — write-path only, mirroring
  `aliases` (not round-tripped). A property read surface is separate, later.
- Reifying properties into edges — a property is a literal, not a link.

## Decisions

**D1. EAV table `node_prop(node_uri, key, value)`, not a JSON column.** Mirrors
`node_key` exactly: one indexable `(key, value)`, trivial equality/membership
filters, no JSON-path plumbing, `UNIQUE(node_uri, key, value)`. A list field
becomes multiple rows (one per element), so membership (`where={tags:"x"}`) is a
plain equality match — the same multi-row shape `node_key` uses for `aliases`.
Index on `(key, value)` for the filter path; delete-by-`node_uri` for the rebuild.

**D2. `Node.props` carries the pairs; `upsert_node` folds them (replace-all).**
A new `props: tuple[tuple[str, str], ...] = ()` on `Node`, flattened by the indexer
(list fields pre-expanded). `upsert_node` deletes the node's prop rows and reinserts
— identical lifecycle to `node_key`, so props stay in lockstep with frontmatter on
every reindex. Not round-tripped on read (like `aliases`).

**D3. The indexer projects every scalar/list frontmatter field, minus the skeleton.**
Excluded: `id`, `type`, `title`, `path` (already columns), and `statements` (a
nested block, not a scalar — reified separately). Included: every other field whose
value is a scalar (`str`/`int`/`bool`/`float`) or a list of scalars, stringified.
`None`/empty is skipped. This deliberately *also* stores `legal_name`/`aliases` as
props (filtering) even though they are also `node_key` rows (resolution) — different
jobs, one table each, no coupling.

**D4. `where` resolution: structural key → column; else → node_prop subquery.**
`_QUERY_WHERE_FIELDS` (the structural set) still filters on the physical column via
the existing whitelisted-name path. Any other key compiles to
`EXISTS (SELECT 1 FROM node_prop p WHERE p.node_uri = n.uri AND p.key = ? AND
p.value = ?)` — **both** key and value bound as parameters. No key is rejected; an
unknown field simply matches nothing (no node carries it). This removes the
`unknown_filter_field` rejection (a MODIFIED requirement) while *strengthening*
safety: the generic path interpolates no identifier at all.

**D5. `set_prop(node_uri, key, value)` for a single derived property.** Deletes the
node's rows for `key`, inserts one `(node_uri, key, value)`. The write path for a
derived value that is not an authored frontmatter field (a computed `basis`),
callable in the indexer's edge pass after the initial upsert.

## Risks / Trade-offs

- **[EAV vs range queries]** equality/membership only (D-Non-Goals). Accepted:
  matches the need; ranges deferred.
- **[Duplication with node_key]** `legal_name`/`aliases` live in both tables.
  Accepted: each table has one clear job (resolve vs filter); merging them would
  overload `node_key`'s resolution semantics.
- **[Prop-row volume]** one row per field per node. Bounded — frontmatter is small;
  the same order as `node_key` already tolerates. Indexed on `(key, value)`.
- **[Behavior change]** callers relying on `unknown_filter_field` raising now get
  an empty result instead. Low risk (it was a guard, not a feature); the scenario
  is updated.

## Migration Plan

`node_prop` is created by `_SCHEMA_SQL` (`CREATE TABLE IF NOT EXISTS`) on every
open, so an existing index gains the empty table and repopulates on the next
reindex — no data migration, mirroring `node_key`'s introduction. `SCHEMA_VERSION`
bumps to 9 to record it.

## Open Questions

- Whether to eventually round-trip props onto `Node` for a describe/read surface —
  deferred (D-Non-Goals), not blocking.
