## Why

`update(fields={"evidence": [x]})` replaces the whole list. An agent that means "add one link"
silently deletes the others (a2kay-p0h0.79; backlog-mcp ADR 0037 hit the same). `fields` also
follows three rules today: lists replace, `extra` merges by key, inline-item lists merge by key with
a `$delete` marker; and `unset` and `null` are two ways to say a value is gone.

Prior art (Kubernetes listType, DynamoDB sets, Datomic cardinality-many, Firestore arrayUnion,
Jira/Linear add-remove): the schema says which fields are sets; a set changes by add and remove by
value; everything else is set, and objects merge by key.

## What Changes

- Type grammar gains `set[string]`, `set[link[...]]`, `set[<inline kind>]`. `set[object]` is refused.
- Every link list, `aliases`, `tags`, `participants` and `employment` become sets in the core, kernel
  and k packs. Ordered lists (`stages`, `audio`, `status_vocab`, an ask's `options`) and
  `stakeholders` (`list[object]`) stay lists.
- `update` gains `add` and `remove`, nested like `fields`, for set fields only. `fields` on a set is
  refused with a hint naming them. The result carries `members` for each set changed.
- `fields` follows one rule at every depth: `null` removes a key, an object merges by key (RFC 7396),
  anything else is replaced whole.
- **BREAKING** `unset` is removed (use `fields={"x": null}`). The `$delete` marker and the
  `extra`-only merge rule are removed. No shim.

## Impact

- `core/field_types.py`, `core/item_merge.py` (rewritten), both entity stores, `routers/entity.py`,
  `wire/models.py` (`WriteResult.members`), the adopt-inbox job, the packs, the live vault's ontology.
- Agents with a cached tool schema still see `unset` until they reconnect.
