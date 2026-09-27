## Why

Architecture review candidate 4. `GraphStore` has 36 public methods serving four kinds of
caller: the indexer's writes, reads for routers and presenters, a pending-binding surface
of which only one path runs, and one feature's table. It also holds two features' SQL —
evidence strength rollup and mention clusters — and imports a feature module to build the
evidence proposals store. Row shapes leak: `mention_clusters` returns dicts keyed by SQL
aliases that a router unpacks, `props_for` returns tuples.

## What Changes

- Dead surface deleted: `resolution_keys_for`, `list_pending_for`, `promote_pending`,
  `ValidationService.resolve_pending`, and `RefResolver`'s two pending methods.
  `bind_pending`, `container_at_path` and `pending_link_texts` are internal helpers of the
  live binding path and become private.
- `GraphStore` keeps graph primitives. Feature SQL moves to the feature: mention clusters to
  `services/schema_suggestions.py`; the statement strength rollup to
  `graph_statement_index`; the proposals store is built by `app` over the shared connection
  and injected. `GraphStore` imports no feature.
- `GraphReads` / `GraphWrites` protocols. Read-only callers (the graph, meta and entity
  routers' reads, presenters, `Retrieval`, the evidence matcher, MCP resources, placement)
  hold `GraphReads`; the extraction pass holds `GraphWrites` (emit, never read).
- Typed results: `MentionCluster`; `props_for` returns a mapping.
- `Retrieval`'s claim narrows to what it adds: paging, suggestions, search.

## Capabilities

### Modified Capabilities

- `graph-index`: graph storage holds graph primitives; features own their queries.

## Impact

No wire change.
