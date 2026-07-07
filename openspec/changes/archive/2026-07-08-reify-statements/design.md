## Context

Step 3 of the structured-knowledge-ingestion sequence (see
`../structured-knowledge-ingestion/design.md`, D7/D8). The `statements:` field exists and
validates (step 2). The indexer already derives nodes + edges from frontmatter in a
two-pass scan (`services/graph_indexer.py`), persists them in a DuckDB sidecar
(`services/graph_store.py`), and resolves refs through a pending/promote path. This change
teaches that same machinery to reify each statement into a first-class graph node.

Constraints inherited from the codebase:
- **Files canonical, graph derived** — a statement node has no file; it is projected from
  its parent's frontmatter and must be fully re-derivable on `admin.reindex`.
- **Per-source edge refresh** — `index_vault` re-indexes an entity by
  `delete_edges_from(subject_uri)` then re-adding. Statement nodes break this assumption
  because their `about`/`supported_by` edges originate from the *statement* node, not the
  subject, so subject-scoped edge deletion cannot reach them.
- **Guarded in-place schema migration** — the sidecar bumps `SCHEMA_VERSION` and uses
  guarded `ADD COLUMN`/`RENAME` (see the `content_hash` and `projection_status`
  precedents); no full rebuild is forced.

## Goals / Non-Goals

**Goals:**
- Derive a fileless `statement` node + its three edge kinds per statement (D4/D7).
- Deterministic, reindex-stable node identity from `(subject uri, content)` (D8).
- Owner-scoped cleanup so edits/removals never orphan a node or edge.
- Route `supported_by`/`about` through pending→resolve→promote so late evidence auto-binds
  (the hook step 5 needs).

**Non-Goals:**
- `basis` computation from evidence strength (step 4) — no `basis` column, no ranking here.
- Reactive-verification matching UX and human confirm (step 5).
- Making `statement` a registered ontology kind with a `file_pattern` — it is a *derived*
  node type only; it has no authoring surface and no schema entry.
- Any change to the `statements:` field shape or its validation (owned by step 2).

## Decisions

**D1. Statement node identity = `kay://entity/statement/{key}`, `key = hash(subject_uri || "\n" || normalized_content)`.**
Deterministic function of `(subject, content)`, satisfying D8. `normalized_content` is the
`content` string stripped of leading/trailing whitespace (the required field; the human
identity of the statement). A short hex digest (first 16 hex chars of SHA-256) keys it.
*Consequences:* two identical `content` strings on the same subject collapse to one node
(they are the same statement — correct); editing `content` yields a new identity and the
old node is swept by owner-scoped cleanup (D3). *Alternative rejected:* an authored
`id:`/`key:` sub-field — pushes identity bookkeeping onto the author for no gain; content
is already the natural key and D8 permits "a stable content hash **or** authored key".

**D2. Edge vocabulary — three new `edge_type`s, split by role.**
| edge_type | direction | origin | resolves? |
|---|---|---|---|
| `has_statement` | subject → stmt | `derived` | no — structural, target is the derived node |
| `about` | stmt → `link` | `frontmatter_ref` / `pending` | yes — through resolve/promote |
| `supported_by` | stmt → each `evidence` | `frontmatter_ref` / `pending` | yes — through resolve/promote |
`has_statement` is structural (like `contained_in`) and gets a new `origin=derived` marker
so it is filterable and never mistaken for an author-written ref. `about`/`supported_by`
are genuine references to other entities, so they take the **same resolve path as any
frontmatter ref**: bound when the target exists, `origin=pending` with `target_name_text`
when it does not. *Why this matters:* a `pending` `supported_by` edge is exactly what
step 5 promotes when the evidence entity later lands — reusing `promote_pending` means step
5 needs no new resolution machinery. *Alternative rejected:* a bespoke `origin=derived` for
all three — would make `supported_by` opaque to the existing pending/promote flow and force
step 5 to reinvent it.

**D3. Owner-scoped cleanup via a new `derived_from` node column (schema v7→v8).**
`node` gains a nullable `derived_from TEXT` holding the subject URI a derived node was
projected from (`NULL` for ordinary file-backed nodes). Re-indexing a subject first
`DELETE FROM node WHERE derived_from = :subject` (and their outgoing edges), then
re-derives. This makes statement edits/removals consistent on a live store, not only on a
from-scratch rebuild. *Alternative rejected:* inferring ownership by walking
`has_statement` edges before deleting them — fragile (an interrupted prior pass could leave
a node with no inbound edge) and slower than an indexed column delete. The column also
generalizes to any future derived node.

**D4. Derived nodes are excluded from link resolution.**
`resolve()` gains `AND derived_from IS NULL` on the id/title match, so a statement node
whose `title` (= its `content`) coincides with a `[[wikilink]]` can never satisfy it. A
statement is a target of edges we author, never a resolution destination. *Alternative
rejected:* not storing `content` in `title` — but a legible `title` is what makes statement
nodes readable in `graph.query`/`walk` results, and the resolution guard is a one-clause
fix.

**D5. Statement nodes carry `type='statement'`, `title=content`, `path=NULL`.**
`path=NULL` marks them fileless. `schema_for('statement')` returns `None`, so
`id_mismatches`/`type_mismatches` skip them automatically (they only inspect nodes with a
registered schema). No `file_pattern` is registered — reification is the indexer's job, not
an ontology declaration.

**D6. `basis` is not computed here.** Step 3 lays only the node+edge substrate. The
`supported_by` edges are what step 4 will read to derive `basis`; no `basis` column or
evidence-strength logic is introduced now.

## Risks / Trade-offs

- **[Node-count growth]** every statement becomes a node → the node table grows with claim
  volume. → Acceptable: statements are deliberately promoted (only sourced findings), and
  DuckDB handles this scale trivially; derived nodes are cheap and rebuildable.
- **[Content-as-identity churn]** editing a statement's `content` changes its node URI, so
  any external reference to the old URI dangles. → Nothing in a2kay references a statement
  URI by hand (they are derived); step 4/5 consume them live from the graph, and cleanup
  removes the stale node. The alternative (stable authored key) trades this for author
  burden we rejected in D1.
- **[Owner-scoped delete correctness]** if the `derived_from` delete misses edges, orphans
  accrue. → Mitigated by deleting the derived nodes' outgoing edges in the same step and
  covered by an idempotency test (reindex twice → identical state; remove a statement →
  node and all its edges gone).
- **[Pending-edge fan-out]** a statement with several not-yet-existing evidence links emits
  several pending edges. → This is the intended step-5 substrate, not debt; pending edges
  already have a first-class home (`broken_refs`, `promote_pending`).

## Migration Plan

- Schema bump `SCHEMA_VERSION` 7→8 with a guarded `ALTER TABLE node ADD COLUMN
  derived_from TEXT` in `_migrate` (mirrors the `content_hash`/`projection_status` guards).
  Existing indexes upgrade in place; existing rows get `NULL`.
- No vault files change. A single `admin.reindex` (or the next incremental index of each
  subject) derives all statement nodes.
- Rollback: statement nodes/edges are purely derived — deleting the sidecar and reindexing
  under the prior code removes them with no data loss.

## Open Questions

- **Bare-assertion floor (parked, from parent Q4)** — a statement with no `evidence` emits
  no `supported_by` edge; its "asserted" standing is implicit in *having no evidence edge*.
  Whether step 4 wants an explicit asserted-by stub is deferred to step 4, not decided here.
- **Edge `source_span` for reified edges** — statement edges have no body char offset;
  they store `NULL` (or a synthetic subject-field marker). Left as `NULL` for step 3;
  revisit only if a consumer needs provenance back to the `statements[i]` slot.
