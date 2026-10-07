## Why

A plain `read` leaves `extra` out (reads-fill-the-budget: it was 17% of all read bytes), and
`update` replaces a field's value whole. An agent that reads an entity, adds one key to `extra`
and writes `extra` back replaces every key it never saw. Nothing on the wire tells it so; our own
callers were only saved by tests (bead a2kay-p0h0.63).

## What Changes

- `update` merges a sent `extra` mapping into the stored one as a JSON merge patch (RFC 7396),
  at the top level and in nested mappings: a key with a value sets or replaces it, a key sent as
  `null` is removed, a key not sent is kept. A mapping left with no keys removes `extra`.
- Only `extra`. Lists and every other field keep replace semantics (inline-item lists keep their
  keyed merge). A non-mapping `extra` (a kind may override the field) is replaced as before.
- The merge lives in `core/item_merge.merge_fields`, which both entity stores call, so MCP, CLI
  and job `ctx` writes all get it.
- The `update` tool description names the rule.

## Impact

- Spec: entity-crud "Update preserves untouched fields".
- Code: `src/a2kay/core/item_merge.py`, both entity stores, `src/a2kay/routers/entity.py`
  (docstring).
- Replacing `extra` whole now takes `unset=["extra"]` and a second write, or a `null` per key.
