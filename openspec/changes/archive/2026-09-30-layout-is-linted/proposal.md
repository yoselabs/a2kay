## Why

ADR 0036 fixes how an entity is laid out as files: the id is written once, in a name padded by
the pattern (`{id:03}`). Rehearsing a2kay-e2l on a copy of kay-vault, refreshing the pack to
`{id:03}` dropped 48 entities out of the index (43 unpadded folders like `94-vestaboard`, 5
letter-suffixed ids like `146c`) while `validate_vault` reported nothing: a file whose name fits
no pattern is silently not an entity. And the check for an id written twice only fires when the
two copies disagree, so the redundant copy it exists to remove is invisible.

The validator is the linter for storage. A layout ADR 0036 forbids must be a finding, so a
migration is "validate, fix every finding, validate again".

## What Changes

- New finding `unplaced_file` (warn): an indexable file that declares `type:` of a registered
  file-stored kind but whose path fits none of that kind's `file_pattern`, so it is not an entity.
  The reason names the path, the kind and the pattern it should fit.
- `id_mismatch` becomes `id_written_twice` (warn): any frontmatter `id` on an entity whose name
  carries the id, whether it agrees or not. The reason names both values and says when they
  disagree; the name still wins.
- The check name `id_mismatch` is removed (no vault overrides it).

## Capabilities

### Modified Capabilities

- `validation-service`: two layout findings.
- `graph-index`: the folder-wins scenario names the new finding.

## Impact

- kay-vault reports 371 `id_written_twice` today, and 48 `unplaced_file` once its pack copies
  are refreshed. a2kay-e2l fixes both.
