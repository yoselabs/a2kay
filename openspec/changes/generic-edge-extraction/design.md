# Design — schema-driven, layered edge extraction

## Context

`_index_edges_for` (graph_indexer.py:331-393) emits four edge classes per entity:
`contained_in` (from the `parent_path` path-capture), a **generic frontmatter loop** (every
field not in `{id,type,title,tags,statements}` → `frontmatter_ref`), **body wikilinks**, and
**statement edges** (from `_index_statement_edges`, a hardcoded `link→about /
evidence→supported_by / attributed_to→attributed_to` table). The generic loop and the statement
table both push bare strings through `store.resolve`; unresolved ones become `origin="pending"`
edges. `graph_store.broken_refs()` (line 528) then returns *every* pending edge, and
`graph.py:181` renders each as a broken ref — the false-positive source.

Nothing in edge extraction consults the ontology. `schema.composition()` (schema.py:188) and the
raw `RelationSpec` tuples (schema.py:121-127) describe relations but are read only by validation,
discovery, and the ontology round-trip — never by the indexer.

## Goals / non-goals

- **Goal**: one rule for what becomes an edge — declared relation **or** explicit wikilink.
- **Goal**: relation-typed edges (`edge_type = relation name`) for declared relations.
- **Goal**: `broken_refs` reports only genuinely-broken explicit wikilinks.
- **Non-goal**: changing statement *reification* (node identity, `has_statement`, `basis` from
  `supported_by` strengths). Only which sub-values become resolvable edges changes.
- **Non-goal**: NER / proposed edges (still `[]` in v0.1).
- **Non-goal**: containment edges — `contained_in` from `parent_path` is unchanged.

## Decisions

### D-A: The edge rule (declared ∪ wikilink)

For each entity, after the unchanged `contained_in`, iterate frontmatter fields:

1. **Explicit wikilink value** — if a field's value (or any element of a list value) is authored
   as `[[…]]` (detected via `WIKILINK_RE` / `link_anchor` recognizing the bracket form), emit an
   edge for it. Resolved → `origin="wikilink"`; unresolved → `origin="pending"` **marked as
   wikilink-authored** (see D-C). `edge_type` is the relation name if the field is a declared
   relation, else `references`.
2. **Declared-relation bare value** — if the field name matches a declared relation
   (`RelationSpec.name` in the kind's `allowed_relations`/`required_relations`) and the value is a
   bare id/name string, emit an edge `edge_type = <relation name>`. Resolved → `frontmatter_ref`;
   unresolved → `origin="pending"` **marked as bare** (promotes on create, but not a broken ref).
3. **Everything else** — a bare scalar/list in an undeclared, non-wikilink field → `node_prop`
   only (already projected by `_frontmatter_props`), **no edge**.

The `{id,type,title,tags,statements}` edge skip-set is deleted: under this rule a bare undeclared
field is never an edge candidate, and `statements` is handled by its own subsystem.

> **Relation lookup.** Add `EntityType.relation_names() -> dict[str, RelationSpec]` (or reuse
> `composition()`) so the indexer can O(1) test a field name. The indexer already receives the
> `schemas` dict; thread the entity's own `EntityType` into `_index_edges_for`.

### D-B: Statement edges follow the same rule

`_index_statement_edges` keeps emitting `has_statement` (structural, always) and computing
`basis`. But `link`/`evidence`/`attributed_to` become edges **only when authored as explicit
`[[wikilinks]]`**:

- `link: [[Robin Vale]]` → `about` edge (wikilink/pending-wikilink).
- `evidence: ["[[acme-scan]]"]` → `supported_by` edge per wikilink element; a **bare** evidence
  string ("quarterly report p.4") is a statement property, **no edge, never a broken ref**.
- `attributed_to: [[morgan]]` → `attributed_to` edge; a **bare** name ("Robin Vale") is a
  statement property, no edge.

The sub-field → `edge_type` mapping (`link→about`, `evidence→supported_by`,
`attributed_to→attributed_to`) is the statement reification contract and stays declared in one
place — a module-level `STATEMENT_RELATIONS` constant, not scattered branching. This is the
minimal "delete hardcoded per-field logic" that keeps the statement contract intact while routing
edge creation through the same wikilink-gate as D-A. `basis` still derives from whichever
`supported_by` edges resolve.

> **Open question 1 (resolved: keep the constant).** We considered registering a `statement`
> pseudo-kind with real `allowed_relations` to drive this from ontology. Rejected: statements are
> derived/fileless with no `file_pattern`; a fake kind adds ceremony without removing the mapping
> (it just moves it into YAML). One documented module constant is honest and testable.

### D-C: Pending edges remember their authorship; broken_refs filters on it

The false-positive fix needs `broken_refs` to distinguish "an author wrote `[[X]]` and X is
missing" (report it) from "a declared relation's target isn't created yet" (pending, quiet) and
"a bare value that was never a link" (not an edge at all). Add a column so a pending edge
remembers whether it was **wikilink-authored**:

- Preferred: a nullable `authored` marker on `edge` (`'wikilink' | 'ref'`), set when the edge is
  created, surviving the pending→bound promotion. Guarded in-place schema migration
  (`SCHEMA_VERSION` bump), consistent with how `derived_from`/`projection_status` were added.
- `graph_store.broken_refs()` → `... WHERE origin='pending' AND authored='wikilink'`.

Bare declared-relation pending edges (`authored='ref'`) still exist for promote-on-create and are
reachable via `graph.query`, but never render as broken refs. Bare undeclared values were never
edges, so they can't appear regardless.

> **Alternative considered**: derive brokenness from `edge_type` (only `references`/`wikilink`
> count). Rejected — a declared relation authored as `[[…]]` and genuinely missing *should* be
> reported, and that carries a relation-typed `edge_type`; authorship is the correct axis, not
> edge_type.

### D-D: `validate_vault` grouping unchanged, input narrowed

`graph.py` `validate_vault` keeps its grouped-by-entity shape; it just consumes the narrowed
`broken_refs()`. No change to the `validation-service` `validate_refs` (body-wikilink) path — it
was already correct; the two broken-ref sources now agree.

## Migration / compatibility

- Graph is derived; `admin.reindex` rebuilds. Existing vaults get fewer, better-typed edges and a
  clean `validate_vault`. The `authored` column is added in place (existing pending rows default
  to `'wikilink'` so current genuine broken refs are preserved on upgrade, then corrected on the
  next full reindex).
- **Behavior change**: undeclared `[[wikilinks]]` in frontmatter still become edges (dynamic
  layer), so nothing authored as a link is lost. What changes: bare undeclared frontmatter values
  stop being edges (they were only ever noisy `frontmatter_ref`s and false broken refs).

## Risks

- **A real relation authored bare** (`employer: acme`, no brackets) only becomes an edge if
  `employer` is a *declared* relation on that kind. If the ontology hasn't declared it, that
  cross-reference silently degrades to a property. Mitigation: this is the intended contract
  (declare the relation to get a typed edge); `validate_vault` can later lint "bare ref-looking
  value in an undeclared field" as an advisory, out of scope here.
- **Test churn**: fixtures authoring `evidence`/`attributed_to` as bare strings expecting edges
  must switch to `[[…]]`. This aligns fixtures with the real statement contract (evidence *is*
  a link to an artifact/source), per tests-not-requirements.
