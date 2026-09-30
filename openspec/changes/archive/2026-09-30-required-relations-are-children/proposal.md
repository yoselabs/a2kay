## Why

`a2kay doctor` on kay-vault reports `required_relation missing:timeline` for all 235 projects and
researches (a2kay-mtm). Each of them has its `timeline.md`. The check looks for a `timeline:`
frontmatter key, but ADR 0027 defines `required_relations` as the kind's composition: the
children it must contain, which `on_create_emit` writes as files under the parent. The rule reads
the wrong place, so every correct entity fails it and a real missing timeline is lost in the noise.

## What Changes

- A required relation with a `type` is composition. `validate_vault` reports `required_relation`
  when an entity contains fewer children of that kind than the relation's minimum, read from the
  index (`contained_in`). The reason names the relation and the child kind.
- `validate_entity` no longer checks typed required relations: one entity's frontmatter cannot
  show its children. A required relation without a `type` (a wildcard) is not composition and is
  still checked as a frontmatter key.
- Severity stays warn.

## Capabilities

### Modified Capabilities

- `validation-service`: required relations are checked as children.

## Impact

kay-vault's 235 findings disappear; a project whose timeline file is deleted is reported.
