## Context

`register_entity_resources(app, *, vault, ontology, graph)` (a2kay-mcp-resources) already registers `kay://entity` (kinds index) and `kay://entity/{kind}/{id}` (entity content), closing over `ontology` and `graph`. The graph `Node` carries `uri`, `kind`, `id`, `title`, `path` — so listing the entities of a kind needs only `graph.all_nodes()` filtered by `node.kind`, no file reads. This change adds the one missing tier in the same helper.

## Goals / Non-Goals

**Goals:**
- `kay://entity/{kind}` returns a compact markdown listing of that kind's entities: `id`, `title` (when present), and the `kay://entity/{kind}/{id}` address for each.
- Unknown kind → typed not-found (parity with the content resource); known-but-empty kind → empty listing, not an error.
- Reuse the existing registration helper and graph; no new module, no file reads.

**Non-Goals:**
- Pagination / cursoring (personal-vault scale; `entity.list` already offers a paged verb for large pulls). Deferred.
- Sorting/filtering beyond a stable id order.
- Returning entity bodies in the listing (that is the content tier's job).
- Any CLI/HTTP surface (MCP-only by construction).

## Decisions

**1. List from the graph, not the filesystem.**
`Node` already holds `id`/`title`/`uri` per entity; `graph.all_nodes()` filtered by kind yields the listing with zero file reads. Alternative (glob + read each file for its title) was rejected: O(kind-size) reads for data the graph already indexes.

**2. Unknown kind raises; empty kind does not.**
A kind not in the ontology is a client error → typed `NotFoundError` (same as the content resource for an unknown kind), surfaced by MCP as a resource failure. A registered kind with no entities is a valid, expected state → return the header with no rows. This mirrors how `entity.list` treats an empty kind (empty page, not an error).

**3. Stable id ordering.**
Rows are sorted by `id` so the listing is deterministic across reads (resources may be cached/compared by clients). No other ordering knob in this tier.

**4. Markdown table, same shape as the index.**
Consistent with `kay://entity`'s table styling: a heading, the address-shape hint, then `| id | title | uri |` rows. A client can read it or render it.

## Risks / Trade-offs

- **[A kind with thousands of entities yields a large resource]** → Acceptable at personal-vault scale; the table is pull-on-demand, not pushed. If a kind grows large, the deferred pagination / the existing paged `entity.list` verb covers it. Noted, not blocking.
- **[Graph title can lag a hand edit until reconcile]** → Same freshness contract as every other graph-backed read (intro, search); reconcile catches up. No new staleness surface.

## Migration Plan

Purely additive: one more resource registered at composition time. No data migration, no config, no change to existing resources or tools. Rollback = remove the one handler.

## Open Questions

- Should the listing include a per-entity updated/created timestamp? Deferred — the graph node does not carry it today, and the content tier exposes frontmatter anyway.
