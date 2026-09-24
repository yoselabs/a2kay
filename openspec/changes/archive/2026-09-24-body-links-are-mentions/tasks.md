## 1. Rename the edge type

- [x] 1.1 Emit `edge_type="mention"` for body links in `services/graph_indexer.py`
- [x] 1.2 Migrate stored rows in `services/graph_store_schema.py` — a CTAS + swap, **not** an UPDATE: `edge_type` is in the UNIQUE constraint and DuckDB's ART index raises FATAL on the real vault. Idempotent, guarded on rows existing
- [x] 1.3 Update every caller and test asserting `edge_type='wikilink'`
- [x] 1.4 Confirm `origin`/`authored` still carry `wikilink` and are untouched

## 2. Stop blocking on body mentions

- [x] 2.1 Empty `GATE_BLOCK` and delete `_has_unresolvable_link` in `services/validation.py`
- [x] 2.2 Keep `broken_ref` as a warn-severity finding in `validate_vault`
- [x] 2.3 Rewrite the `GATE_BLOCK` comment to record why a mention is not a gate check

## 3. Prove it

- [x] 3.1 Test: a vault with a dangling body `[[link]]` passes the gate
- [x] 3.2 Test: `validate_vault` still reports that link as a `broken_ref` warning
- [x] 3.3 Test: a body link produces an edge with `edge_type='mention'`, `origin='wikilink'`
- [x] 3.4 Test: the migration rewrites a pre-existing `wikilink` row and is idempotent
- [x] 3.5 `make check` green, no carve-outs
