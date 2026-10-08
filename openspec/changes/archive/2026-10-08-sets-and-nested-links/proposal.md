## Why

Two holes left by fields-sets:
- a2kay-b8i1: a set may hold the same member twice. Only `add` deduplicates; `create`, and a file
  edited by hand, can store a duplicate, and nothing reports it.
- a2kay-w99n: the link walkers skip `object` fields, so a link inside one (`person.relationship.influences`)
  is never resolved, checked or read as `{ref, title}`. `update(add={"relationship": {"influences":
  ["[[person/nobody]]"]}})` stores a link to nothing with no refusal.

## What Changes

- A new check, `duplicate_member` (block): a set holding one member twice, at any depth, in a
  write or in `a2kay doctor`.
- The link walkers descend into `object` fields with declared sub-fields: such a link is parsed,
  resolved and refused like a top-level one, anchored on write, and read as `{ref, title}`.
- A link inside an object is not an edge. The one such field is private (`relationship`); an edge
  would show it in the target's backlinks to every caller.

## Impact

- `core/link.py` walkers, `services/link_resolution.py` read view, `services/validation.py`,
  `core/schema.py` check names.
- Deleting an entity a link inside an object names is not refused (no edge records it); the link
  then reads with its ref and no title.
