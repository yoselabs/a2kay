## Why

Architecture review candidate 7, widened by two design passes with a second reviewer.
The graph's `edge` table held a reference's state in two places that could disagree, and
its lifecycle had holes:

- `origin` said both "bound yet?" (`pending`) and "how made"; once bound it copied `authored`.
- The UNIQUE key had a NULL in it on every row (target while waiting, text once bound), and
  DuckDB counts NULLs as distinct: `[[Acme]]` and `[[Acme Co]]` (an alias) on one note bound
  into two identical edges.
- Deleting or renaming a target left the links to it bound to a node that no longer exists.
- A second entity with a bound target's title left the old link bound, where a fresh
  rebuild leaves it waiting (ambiguous, ADR 0006): incremental ≠ full.
- A `link[company]` field looked for its target among every kind.
- `confidence` was always 1.0.

## What Changes

- **BREAKING** `edge` is one row per reference as written: `(source_uri, edge_type, key,
  text, origin, target_uri, source_span)`, UNIQUE `(source_uri, edge_type, key)`. `key` is
  what it names in the form resolution compares (`core.uri.resolution_key`); `origin` is
  `wikilink | frontmatter_ref | contained_in | derived`, set once. Waiting = `target_uri`
  NULL. `authored`, `confidence`, `target_name_text` are dropped.
- `node_key` holds every key a node answers to (`core.uri.node_keys`: `type/id`, id, title,
  aliases, legal name), rewritten only when they change. `resolve` is one lookup on it.
- Binding sets `target_uri`; unbinding clears it. A node created, deleted, or changing what
  it answers to unbinds every reference bound to it or naming one of its old or new keys;
  the same pass binds them again.
- Binding is scoped by the field's `link[kind]` (and a relation's type).
- `graph.backlinks`, `walk` and node queries report a linked pair once.
- Graph schema v15: the edge table is dropped and recreated; every node re-derives.

## Capabilities

### Modified Capabilities

- `graph-index`: edge identity, origin, binding and unbinding, scoped resolution.

## Impact

- Wire: unchanged keys; `origin` no longer takes the value `pending`.
- One full re-derivation on first open.
