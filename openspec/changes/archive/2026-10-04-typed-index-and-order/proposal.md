## Why

The agent review could not answer "the five oldest untriaged captures" or "decisions in July"
(`docs/research/mcp-feedback/02-time-and-order.md`, `04-loud-closed-world.md`):

- `graph_query` always ordered by uri text, returned no total, and its cursor was an unsigned
  last-uri that resumed any query.
- `node_prop` stored every value as `str(value)`: no number, no date, no range. No kind said
  which of its fields is *when it happened*.
- Writes refuse an unknown kind, field or enum value with the valid set; the same mistake in a
  `where` returned an empty page that reads as "no data". The specs contradicted each other:
  `self-correcting-errors` promised an `unknown_filter_field` refusal, `graph-index` pinned
  "an unknown where field matches nothing".

## What Changes

- `node_prop` gains typed columns `num`, `t_lo`, `t_hi`, filled from the ontology's
  declaration: `int` → number; an ordered enum → its rank; `datetime` and the `created` /
  `updated` stamps → a naive-UTC span `[lo, hi)` at the value's precision. A string field
  stays text even when YAML loaded a date. Declared defaults are typed too.
- A kind may declare `time:` — the `datetime` field (or ordered list of fields) that says
  when it happened. Every node gets `when` (the first non-empty one, else `created`) and
  `when_source`. `when` is reserved as a field name. `time:` is declared on call, capture,
  decision, journal, signal, register_item and source in the bundled packs.
- `graph_query` gains `order` (`when`, `-when`, `created`, `updated`, `id`, `title`, or any
  scalar field), operator suffixes on `where` keys (`=`, `!=`, `>=`, `>`, `<=`, `<`), partial
  dates as spans (`"2026-07"` is July), and `total`. Rows carry `when` and, when it fell back,
  `when_source`. Keyset paging on `(sort value, uri)`, missing values last.
- The cursor is bound to its query: a `k2.` cursor carries a fingerprint of the query; another
  query's cursor is refused as `cursor_mismatch`, an old `k1.` cursor as `bad_cursor`.
  (`graph_edges` keeps `k1`.)
- `where` and `order` are checked against the ontology. Unknown `type` → `UnknownTypeError`
  with `registered`. Otherwise `ValidationError` with `details.reason = "invalid_filter"` and
  every problem at once in `details.findings[]` (`check`, `field`, `reason`, `value?`,
  `allowed?`): `undeclared_field`, `invalid_value`, `bad_operator`, `type_coerce`,
  `not_filterable` (`extra`, `extra.*`). A bad `order` → reason `bad_order` with `allowed`.
- Graph schema v18: `node_prop` is dropped and recreated, `node` gains its time columns, and
  every entity re-derives once on the next boot.

## Capabilities

### New Capabilities

### Modified Capabilities
- `graph-index`: typed properties, domain time, ordered and counted queries, a query-bound
  cursor, and refusal of filters the ontology rules out (replaces "an unknown where field
  matches nothing").
- `ontology-engine`: a kind may declare `time:`; `when` is reserved.
- `self-correcting-errors`: an unknown filter field is refused as `invalid_filter` with
  findings that carry the allowed set.

## Impact

- New `core/time_interval.py`, `services/query_filter.py`. Changed `core/cursor.py`,
  `core/schema.py`, `core/meta_schema.py`, `services/graph_indexer.py`,
  `services/graph_store.py`, `services/graph_store_schema.py`, `services/retrieval.py`,
  `routers/graph.py`, `wire/models.py` (`QueryPage`, `EntitySummary.when/when_source`),
  `jobsdk/ctx.py` (spoke rehydrates `QueryPage`), bundled `time:` keys.
- Additive on the wire for callers that send no `order`; a caller holding a `k1` cursor from
  `graph_query` must restart from the first page. A `where` on an undeclared field, which
  used to return an empty page, is now refused.
- Tool list: +180 B (`graph_query` 2,116 → 2,296 B; the docstring was rewritten).
- Bench: q09 now runs (`order_by: date` → `order: when` in the shim) and returns 4 of the 5
  right refs; the miss is data (dates left in `extra` by the migration), so it stays xfail.
- mcp-wire-v2 pins the old "unknown fields match nothing" requirement; its delta must follow.
