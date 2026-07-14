## Why

Graph edge extraction is convention-only and blind to the ontology. Every non-skipped
frontmatter field collapses to one untyped `frontmatter_ref` edge, so a kind's *declared*
relations (`employer`, `about`, …) are never typed and cannot be queried by relation. Worse,
every unresolved **bare** value — a person's name in a statement's `attributed_to`, a
free-text `evidence` provenance string, any scalar — is emitted as a `pending` edge, and
`graph_validate_vault` reports each one as a broken wikilink. That is a false-positive flood
over content that was never a link. Separately, the only name-aware edge typing that exists is
a **hardcoded** four-field table inside the statement subsystem.

There is one principle that fixes all three at once: **an edge exists only for a field the kind
declares as a relation, or a value authored as an explicit `[[wikilink]]`.** A bare, undeclared
scalar is a node property, never an edge — so it can never be a broken ref.

## What Changes

- **Schema-driven, layered edge extraction.** Replace the flat "every field → `frontmatter_ref`"
  loop (`graph_indexer.py:358-370`) with two layers:
  - **Declared layer** — a frontmatter field whose name matches one of the kind's declared
    relations (`allowed_relations`/`required_relations`) emits an edge **typed by the relation
    name**, its target resolved as an entity (pending-and-promote when absent).
  - **Dynamic layer** — any value authored as an explicit `[[wikilink]]` (in any field, declared
    or not, or in the body) emits an emergent link edge, exactly as today.
  - A bare scalar/list value in an **undeclared, non-wikilink** field becomes a `node_prop` only,
    **not** an edge. The `{id, type, title, tags, statements}` skip-set is retired — nothing bare
    is an edge candidate, so nothing needs skipping.
- **Fold the hardcoded statement edge table into the same rule.** The statement reification
  (fileless node, `has_statement`, `basis` from `supported_by`) is unchanged; but `link`,
  `evidence`, and `attributed_to` become resolvable edges **only when authored as explicit
  `[[wikilinks]]`**, driven by the declared statement relation shape rather than the hardcoded
  `refs` list (`_index_statement_edges`). Bare provenance stays a statement property.
- **Broken-ref reporting scoped to genuine links.** `graph.broken_refs()` / `graph_validate_vault`
  report only **unresolved explicit wikilinks**. An unresolved *declared-relation* value stays
  `pending` (still promotes on target creation) but is not reported as broken; a bare undeclared
  value is a property and never appears. **This deletes the false-positive class** (evidence
  strings, `attributed_to` names) the migration logged.

## Capabilities

### New Capabilities
<!-- none — this refactors existing graph-index behavior -->

### Modified Capabilities
- `graph-index`: edge extraction becomes schema-driven and layered (declared relations + explicit
  wikilinks only); statement edges follow the same rule instead of a hardcoded table; broken-ref
  reporting is scoped to unresolved explicit wikilinks.

## Impact

- **Code**: `src/a2kay/services/graph_indexer.py` (`_index_edges_for`, `_index_statement_edges`,
  the two skip-sets), `src/a2kay/services/graph_store.py` (`broken_refs` filtering, resolve path
  records wikilink-vs-bare authorship), `src/a2kay/routers/graph.py` (`validate_vault`),
  `src/a2kay/core/schema.py` (relation lookup helper, if not already exposed).
- **Data**: no vault data changes; the graph is rebuilt from files (`admin.reindex`). Existing
  vaults get *fewer, better-typed* edges and a clean `validate_vault`.
- **Tests**: `tests/services/test_graph_indexer.py` (statement + frontmatter edge cases),
  `tests/services/test_graph_store.py`, `tests/routers/test_graph_router.py`,
  `tests/services/test_validation.py`. Fixtures that author `evidence`/`attributed_to` as bare
  strings are corrected to `[[wikilinks]]` where an edge is intended (tests-not-requirements).
- **Downstream**: `graph.query(outgoing_of=…)` and `backlinks` now carry relation-typed
  `edge_type`s, enabling relation-scoped queries with no schema change.
