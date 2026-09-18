## 1. The query

- [x] 1.1 `GraphStore.mention_clusters(min_sources)` — group mention edges by node type pair, excluding pairs with a typed edge between the same entities
- [x] 1.2 Exclude `contained_in` and `has_statement` from "already typed": both are structural, not an authored relation

## 2. The verb

- [x] 2.1 `GraphRouter.mention_clusters` on the CLI surface, audited
- [x] 2.2 A row model in `routers/responses.py`

## 3. Prove it

- [x] 3.1 Test: a pair that already has a typed edge is excluded
- [x] 3.2 Test: `coverage` and `per_source` are computed against the type population
- [x] 3.3 Test: `min_sources` suppresses the tail
- [x] 3.4 Test: pending (unresolved) mentions do not appear — there is no target type
- [x] 3.5 `make check` green, no carve-outs
