# Tasks — generic node properties

Tests-first (AGENTS.md §2): each requirement's scenario is a failing test before code.

## 1. `node_prop` table + store API (`services/graph_store.py`)

- [x] 1.1 Write `tests/services/test_graph_store.py` cases: `SCHEMA_VERSION == 9`;
      `node_prop` created on open; existing pre-v9 DB gains the table (migration);
      `upsert_node` with `props` writes rows (scalar + list expansion) and replace-all on
      re-upsert; `set_prop` upserts a single key; structural fields are not stored as props.
- [x] 1.2 Add `node_prop(node_uri, key, value, UNIQUE(node_uri, key, value))` + index on
      `(key, value)` to `_SCHEMA_SQL`; bump `SCHEMA_VERSION` to 9 (table is `IF NOT EXISTS`,
      rebuildable — no data migration).
- [x] 1.3 Add `props: tuple[tuple[str, str], ...] = ()` to `Node`; `upsert_node` folds it into
      `node_prop` (delete-all-for-node then insert), mirroring the `node_key` block.
- [x] 1.4 Add `set_prop(node_uri, key, value)`: delete the node's rows for `key`, insert one.

## 2. Generic `where` (`services/graph_store.py::query_nodes`)

- [x] 2.1 Write tests: structural key filters via column; a non-structural key filters via
      `node_prop`; an unknown key returns empty (no longer raises); combined structural + prop
      filters AND together.
- [x] 2.2 In `query_nodes`, keep structural keys (`_QUERY_WHERE_FIELDS`) on the column path;
      route any other key to `EXISTS (SELECT 1 FROM node_prop p WHERE p.node_uri = n.uri AND
      p.key = ? AND p.value = ?)` with both key and value bound. Remove the
      `unknown_filter_field` rejection.
- [x] 2.3 Update/replace the existing `unknown_filter_field` test to the new match-nothing
      behavior.

## 3. Project frontmatter → props (`services/graph_indexer.py`)

- [x] 3.1 Write `tests/services/test_graph_indexer.py` cases: a scalar field, a list field, and
      the structural-exclusion, are projected/omitted as specified (anonymized fixtures only).
- [x] 3.2 In pass 1, build `props` from `doc.frontmatter` (scalar or list-of-scalar, stringified;
      skip `id`/`type`/`title`/`path`/`statements`, `None`/empty) and pass to the entity `Node`.

## 4. Gate

- [x] 4.1 `openspec validate generic-node-properties --strict` passes.
- [x] 4.2 `make check` green across the whole codebase.
