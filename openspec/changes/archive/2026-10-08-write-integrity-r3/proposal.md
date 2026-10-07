## Why

mcp-feedback r3 §4 write bugs, re-raised in r5 (beads a2kay-p0h0.82–.85): a forced delete orphaned
children (W3); a move kept the version (W4); a partial read's version with `~part` stripped replaced the
whole body (W5); a link left by a forced delete bound to a later entity of the same name (W1 —
confirmed: field links held `Link` values the unlink never touched, and slug ids repeat titles).

## What Changes

- Delete: children always refuse, `force` included. Field links are removed by a forced delete,
  not left as names; a required field it would empty refuses the delete first. Field links also
  block a plain delete, like body links.
- Move: stamps `updated`, a second past the old stamp when needed, in both stores.
- Partial versions: a sealed token (hash of the version + `~part`), unsealed by the server.

## Impact

- Spec: entity-crud.
- Code: `routers/entity.py`, `core/version.py`, `core/entity.py` (`moved_stamp`), both entity stores.
- Agents: `delete` of a parent with children now needs its children moved first.
