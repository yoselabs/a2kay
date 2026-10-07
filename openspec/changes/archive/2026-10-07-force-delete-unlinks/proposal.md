## Why

no-broken-links-on-write refuses a delete while `[[links]]` name the entity, but `force` still
deleted and left those links broken. The owner chose (a2kay-p0h0.72): a forced delete turns each
such link into its plain text, so the vault keeps zero broken refs.

## What Changes

- `delete(force=true)` rewrites, in the same delete, every `[[link]]` that named the entity —
  in bodies and in field values written as links — to its display text. Code spans are left.
- `dangling_referrers` lists the entities it rewrote; each gets an `updated` change event.

## Impact

- Spec: entity-crud "Delete refuses if required-relation incoming".
- Code: `src/a2kay/routers/entity.py`.
