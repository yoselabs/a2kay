## Why

Alex (2026-09-30): a timeline must be stored one way. kay-vault stores all 235 as a
`timeline.md` file in the parent's folder, but the indexer also reads a frontmatter key named
after any declared relation as that relation, so `timeline: [[…]]` on a project would be a second
spelling of the same child (a2kay-pwe). And the previous change treated every relation that names
a kind as a child, while the graph-index spec keeps a relation such as `employer: company` as a
frontmatter link.

## What Changes

- A **child relation** is a declared relation whose target kind is placed inside the parent's
  folder (its `file_pattern` starts with `{parent_path}`). Every other declared relation is a
  **link relation**, written as a frontmatter link (today only `person → profile`).
- A child is stored one way, as a file in the parent's folder. A frontmatter key named after a
  child relation is refused on write and reported by the doctor as `relation_as_field` (block).
  The indexer does not read such a key as the relation.
- `required_relation` checks a child relation by containment (validate_vault) and a link or
  wildcard relation as a frontmatter key (validate_entity).

## Capabilities

### Modified Capabilities

- `validation-service`: child vs link relations; `relation_as_field`.
- `graph-index`: a frontmatter key is read as a relation only for a link relation.

## Impact

kay-vault has no frontmatter key named after a child relation (checked with the doctor).
