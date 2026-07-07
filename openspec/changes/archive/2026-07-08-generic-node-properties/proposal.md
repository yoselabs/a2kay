# Generic node properties — filter the graph by any ontology field

## Why

The graph `node` table filters only on a fixed whitelist of physical columns
(`type`, `id`, `title`, `path`, `projection_status`). Every time an ontology
declares a new field an agent wants to filter by (`website`, `country`, and now
`strength`), making it queryable means an a2kay **engine** change: a schema
migration, a new column, a whitelist entry. That couples the kernel to every
downstream pack's ontology and taxes every new field — a layering violation the
graph should not carry.

The codebase already solved the analogous problem once: `node_key(node_uri, key)`
is a generic key-value index so a new *resolution* string never needs a schema
change. Resolution went generic; *filtering* did not. This change extends the same
pattern to arbitrary node properties, so `query(where={any_field: value})` works
for any ontology field — declared today or invented next year — with zero engine
change. (This is the deferred graph-property-query thread.)

## What Changes

- **New `node_prop(node_uri, key, value)` table** (schema v9), mirroring
  `node_key`: one indexed `(key, value)` row per scalar frontmatter field, and one
  row per element of a list field (so `where={tags: "x"}` matches a list member).
  Rebuilt with its node on every upsert; rebuildable from files, so an existing
  index migrates by simply gaining the empty table and repopulating on reindex.
- **The indexer projects every scalar/list frontmatter field into `node_prop`**,
  excluding the structural columns it already stores (`id`/`type`/`title`/`path`)
  and the nested `statements` block.
- **`query`'s `where` becomes generic.** A structural key still filters on its
  column; any other key filters via a fully-parameterized `node_prop` subquery
  (both key and value bind as `?` — strictly safer than the current whitelisted
  column-name interpolation). An unknown key no longer raises
  `unknown_filter_field`; it simply matches the nodes that carry that property.
- **A `set_prop(node_uri, key, value)` accessor** for a single derived property —
  the write path a derived value (e.g. a computed `basis`) uses when it is not an
  authored frontmatter field.

## Impact

- Affected specs: `graph-index` (new generic-property requirement; MODIFY the
  structured-query requirement — `where` accepts any key, unknown no longer
  rejected).
- Affected code: `services/graph_store.py` (v9 `node_prop` table + migration,
  `Node.props`, `upsert_node` fold, `set_prop`, generic `query_nodes` where),
  `services/graph_indexer.py` (build props from frontmatter in pass 1).
- Unblocks `evidence-strength-and-basis`: `strength` becomes an ordinary authored
  prop and `basis` a derived prop via `set_prop` — no per-field columns.
- The SQL-safety guarantee is preserved and strengthened (no interpolated field
  names on the generic path at all).
