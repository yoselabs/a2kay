## Why

The owner's rule is zero broken refs, always, and `link_resolution` already says the vault holds
none. Only a manual `validate_vault` checked it. A probe showed three ways a write breaks a
`[[link]]` and is accepted: a body naming nothing (reported in `unresolved_mentions` only), a
rename of the entity a `[[Old Title]]` named, and a delete of an entity linked to
(`dangling_referrers: []`). The K-fields pass left 47 broken refs this way (bead a2kay-p0h0.66).

## What Changes

- create and update refuse a body that adds a `[[…]]` binding to no entity or to several:
  `validation_failed`, one `link_not_found` finding per link with near names the caller may see.
  Links the stored body already holds are not checked again, so an old broken link never blocks
  an unrelated write. A link to the entity itself binds. The links are read as the indexer reads
  them (code spans excluded).
- An update that renames an entity some `[[Old Title]]` links to adds the old title to its
  `aliases`, so the link still binds. A rename nothing links to adds nothing.
- delete is refused while any `[[…]]` links to the entity, `details.links` listing each
  `{ref, text}`; `force` deletes and lists those entities in `dangling_referrers`.
- Removed: "A write reports unresolved body mentions" no longer accepts such a write.

## Impact

- Spec: entity-crud (one modified, one removed, one added requirement).
- Code: `src/a2kay/services/link_resolution.py`, `src/a2kay/routers/entity.py`.
- Open: what `delete(force=true)` does to the links it leaves (unlink them, or refuse) is the
  owner's decision; until then they are reported and left broken.
- Known gap, filed separately: a link field whose target is deleted waits as plain text and is not
  counted as a broken ref.
