## Why

mcp-feedback r3 §3 and §4, re-tested 2026-10-08 (a2kay-p0h0.89–.97): a same-title capture was created
silently (W7); a title kept a raw newline (W8); a new capture had no `arrived_at`, so the inbox order
mixed two fields (W9); `where` crashed (internal error) on a null or an operator map, and its syntax was
undocumented; `limit=-1` returned nothing silently; ids sorted as text (1, 10, 100, 2); `intro`'s
`max_entities_per_section` changed nothing most sections showed; `intro` stats and `find` totals
disagreed by the inline employment rows; the `find` description promised "every word" while words
match by stem.

## What Changes

- Create: same-title warning, one-line titles, `arrived_at` stamped.
- `find`: operator maps, null, plain values in `where`; negative limit refused; natural default order;
  description states stemming, the `where` syntax and the default order.
- `intro`: `max_entities_per_section` removed (sections list five); stats carry `inline_items`.
- W10 (the constitution told agents to write links to entities not created yet) is a text fix in the
  owner's constitution, left to the owner.

## Impact

- Specs: discovery-handshake, graph-index, entity-crud.
- Code: `routers/entity.py`, `routers/graph.py`, `routers/meta.py`, `services/query_filter.py`,
  `services/graph_store.py`, `services/discovery.py`, `wire/models.py`.
