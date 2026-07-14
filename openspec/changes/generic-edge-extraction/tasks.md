# Tasks — schema-driven, layered edge extraction

Tests-first (AGENTS.md §2). Each MODIFIED/ADDED scenario becomes a failing test before the engine
change. `make check` green + a fresh `index_vault` with a clean `validate_vault` (no false
broken-refs on the real vault) is the gate.

## 1. Relation lookup on the schema

- [ ] 1.1 Write failing tests: `EntityType.relation_names()` returns `{relation_name: RelationSpec}`
      merged from `allowed_relations` + `required_relations`; empty for a kind with none.
- [ ] 1.2 Add `EntityType.relation_names()` (or reuse `composition()`) in `core/schema.py`.
- [ ] 1.3 Thread the entity's own `EntityType` into `_index_edges_for` (the `schemas` dict is
      already in scope in `index_vault`).

## 2. The edge rule (declared ∪ wikilink) for top-level frontmatter

- [ ] 2.1 Write failing tests for the ADDED "declared relations and explicit wikilinks only"
      requirement: declared-relation bare value → typed edge (`edge_type=relation`); undeclared
      bare value → `node_prop`, no edge; explicit `[[wikilink]]` in an undeclared field →
      `references` edge; `contained_in` and body wikilinks unchanged.
- [ ] 2.2 Rewrite the generic loop (`graph_indexer.py:358-370`): for each field, branch on
      (explicit-wikilink value) vs (declared-relation name) vs (else → skip, prop-only). Remove the
      `{id,type,title,tags,statements}` edge skip-set.
- [ ] 2.3 Add a wikilink-form detector (reuse `core/links.WIKILINK_RE`/`link_anchor`) that reports
      whether a raw value was authored as `[[…]]`; apply per element for list values.
- [ ] 2.4 Confirm `_frontmatter_props` still projects the now-non-edge bare fields as `node_prop`
      (no regression in the property path).

## 3. Authorship marker + narrowed broken_refs

- [ ] 3.1 Write failing tests for the ADDED "pending edges record authorship" requirement: bare
      declared-relation pending edge → `authored="ref"` and still promotes on create; wikilink
      pending edge → `authored="wikilink"`; in-place migration adds the column (existing rows
      default `wikilink`).
- [ ] 3.2 Add the nullable `authored` column to `edge` via a guarded `SCHEMA_VERSION`-bumped
      in-place migration (mirror `derived_from`/`projection_status`).
- [ ] 3.3 Set `authored` at edge creation on every path (frontmatter, body, statement); preserve it
      across the pending→bound promotion in the resolve path.
- [ ] 3.4 Write failing tests for the MODIFIED "Broken refs" requirement: bare evidence/attributed
      strings absent; bare declared-relation pending absent; genuine `[[wikilink]]` present with
      suggestions.
- [ ] 3.5 Narrow `graph_store.broken_refs()` to `origin='pending' AND authored='wikilink'`; confirm
      `graph.py` `validate_vault` consumes it unchanged.

## 4. Statement edges follow the same rule

- [ ] 4.1 Write failing tests for the MODIFIED "Statement edges" requirement: fully-linked
      statement (`link`/`evidence`/`attributed_to` as `[[…]]`) emits `about`/`supported_by`/
      `attributed_to`; bare provenance emits only `has_statement`; missing `[[evidence]]` is
      pending+`authored="wikilink"` and promotes; `basis` still derives from resolved
      `supported_by`.
- [ ] 4.2 Replace the hardcoded `refs` list in `_index_statement_edges` with a module-level
      `STATEMENT_RELATIONS` constant (`link→about`, `evidence→supported_by`,
      `attributed_to→attributed_to`) applied through the same wikilink-gate as §2.
- [ ] 4.3 Update existing statement fixtures that author `evidence`/`attributed_to` as bare strings
      to `[[…]]` where an edge is intended (tests-not-requirements); leave genuinely-free-text
      provenance bare and assert no edge.

## 5. Gate

- [ ] 5.1 `make check` green (no carve-outs) — all new + existing edge tests pass.
- [ ] 5.2 Fresh `index_vault` on the real vault; `graph_validate_vault` shows the evidence-string /
      `attributed_to`-name false-positive class **gone** (this is the migration defect logged in
      `docs/backlog.md`); no new real broken_refs introduced.
- [ ] 5.3 Manual smoke: a declared-relation bare value yields a typed edge queryable via
      `graph.query(outgoing_of=…)`; an undeclared bare value is a property; a bare evidence string
      does not appear in `broken_refs`.
