# Tasks — reify-statements

Tests-first per AGENTS.md §2. Each group lands with its tests green; `make check` clean at
the end (no carve-outs, §1).

## 1. Graph store: derived-node substrate (schema v7→v8)

- [x] 1.1 Add nullable `derived_from` to the `node` table in `_SCHEMA_SQL`; bump
  `SCHEMA_VERSION` 7→8; add a guarded `ALTER TABLE node ADD COLUMN derived_from TEXT` in
  `_migrate` (mirror the `content_hash`/`projection_status` guards).
- [x] 1.2 Thread `derived_from` through `Node`, `upsert_node`, `_row_to_node`, and every
  node `SELECT` column list (`get_node`, `all_nodes`, `contains`, `query_nodes`).
- [x] 1.3 Add `delete_derived_from(subject_uri)` — deletes derived nodes owned by the
  subject **and** their outgoing edges, in one method.
- [x] 1.4 Exclude derived nodes from `resolve()` (`AND derived_from IS NULL` on the
  id/title/`node_key` match).
- [x] 1.5 Add a synthetic statement-URI builder (`core/uri.py` or a helper in the store):
  `statement_uri(subject_uri, content)` → deterministic `kay://entity/statement/{hash16}`.
- [x] 1.6 Tests: migration adds the column in place (v7 index → v8, rows null); derived
  node round-trips; `delete_derived_from` removes nodes + their edges; `resolve` skips
  derived nodes; `statement_uri` is stable for equal `(subject, content)` and differs on
  content change.

## 2. Indexer: reify statements into nodes + edges

- [x] 2.1 In `index_vault` pass 1 (or a dedicated derive step), for each subject with a
  `statements` list, call `delete_derived_from(subject_uri)` then upsert one statement
  `Node` per entry (deterministic URI, `title=content`, `path=None`,
  `derived_from=subject_uri`).
- [x] 2.2 Emit the `has_statement` edge (subject→stmt, `origin="derived"`).
- [x] 2.3 Emit the `about` edge (stmt→`link`) and one `supported_by` edge per `evidence`
  entry, routing both through `store.resolve` → bound `frontmatter_ref` or `pending` with
  `target_name_text` (reuse the existing ref/pending logic; no new resolution path).
- [x] 2.4 Skip malformed statement entries defensively (non-dict, missing `content`) —
  validation already warns; the indexer must not crash the whole scan.
- [x] 2.5 Ensure ordering: statement nodes must exist before edge resolution so intra-vault
  `about`/`supported_by` targets that are themselves file-backed resolve in the edge pass.
- [x] 2.6 Tests (extend `tests/services/test_graph_indexer.py`): all three edge kinds for a
  fully-linked statement; pending `supported_by` promotes when the evidence entity later
  lands; a bare statement emits only `has_statement`; removing a statement sweeps its node
  + edges; reindex-twice is idempotent (identical node/edge state); two identical `content`
  strings collapse to one node.

## 3. Cross-cutting checks + close-out

- [x] 3.1 Confirm `id_mismatches`/`type_mismatches` skip statement nodes (no registered
  schema) — add a guard test so a future schema for `statement` cannot silently pull them
  in.
- [x] 3.2 Confirm `graph.query`/`backlinks`/`walk` surface statement nodes and the new edge
  types (a statement is reachable by `backlinks_of` its `about` target).
- [x] 3.3 `make check` green across the whole codebase (ruff, format, ty, a2lint, pytest) —
  no carve-outs.
- [x] 3.4 Update `graph-index` spec via archive sync (handled by `/opsx:archive`).
