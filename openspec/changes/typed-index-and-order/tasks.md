## 1. Tests first

- [x] 1.1 `time_interval`: each spelling is the span it names; bounds are naive UTC; anything else is not a time
- [x] 1.2 Meta-schema: `time:` must name a declared `datetime`; a field named `when` is refused; every bundled `time:` is valid
- [x] 1.3 A declared field is indexed typed (time span, int, ordered-enum rank, stamps)
- [x] 1.4 `when` is the kind's time field, else `created`, and crosses kinds
- [x] 1.5 Order by `when` both ways; by an int field numerically; keyset pages through ties and missing values once each
- [x] 1.6 A partial date matches its span; range operators on a time, an int and an ordered enum; `!=` includes a defaulted value
- [x] 1.7 `total` counts every match, also under a transitive parent
- [x] 1.8 A cursor replayed on another query is `cursor_mismatch`; a `k1` cursor is `bad_cursor`
- [x] 1.9 Refusals: unknown type, undeclared field (with or without `type`), value outside the enum, range on text, a time that is no time, `extra.*`, an unknown order field
- [x] 1.10 An untyped `node_prop` table is rebuilt and every node re-derives
- [x] 1.11 `test_query_unknown_where_field_is_refused` replaces "matches nothing"

## 2. Implementation

- [x] 2.1 `core/time_interval.py`
- [x] 2.2 `EntityType.time`, `time_fields`; meta-schema `time:` and the `when` reservation; `time:` in the bundled kinds
- [x] 2.3 Indexer: `typed_prop`, `domain_time`; typed defaults
- [x] 2.4 Schema v18; `GraphStore.query_page` with predicates, sort, keyset, `total`
- [x] 2.5 `services/query_filter.py`: `QueryShape`, `compile_where`, `compile_order`
- [x] 2.6 `core/cursor.py`: `k2` bound cursor
- [x] 2.7 `graph.query(order=)` returns `QueryPage`; rows carry `when`/`when_source`; spoke rehydrates `QueryPage`
- [x] 2.8 Bench shim maps `order_by: date` → `order: when`
- [x] 2.9 `make check` green; `openspec validate typed-index-and-order --strict`
