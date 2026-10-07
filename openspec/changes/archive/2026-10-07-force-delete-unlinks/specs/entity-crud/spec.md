## MODIFIED Requirements

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `delete(ref, version?, force?)`, check whether the entity still contains
children — entities that link to it and whose kind is listed in its kind's `children:`. If any
do, the call fails `referenced_required`, `details.referrers` listing them as refs, unless the
caller passes `force=true`, which proceeds with deletion and surfaces all dangling references
as warnings on the next vault validation. A `[[…]]` link to the entity, in any other entity's
body or field, SHALL refuse the delete the same way, `details.links` listing each as `{ref, text}`,
since it would be a broken ref once the entity is gone. `force` proceeds, and in the same delete
turns each such link into its display text (`[[Alpha]]` → `Alpha`, `[[project/1|the first]]` →
`the first`; a link in a code span is not a link and is left), so no broken ref is left. When `version` is
supplied it is enforced per the optimistic-concurrency capability before deletion. The result
SHALL be `{ref, dangling_referrers}`: the children and every entity whose links the forced delete
turned into text, as refs.

#### Scenario: Delete blocked by required relation

- **GIVEN** a project `136` exists
- **AND** an ADR `adr/7` links to it and is its child (its kind is listed in the project's `children:`)
- **WHEN** `delete(ref="project/136")` is called without `force`
- **THEN** the call fails with code `referenced_required`, `details.referrers` listing `adr/7`

#### Scenario: Force delete proceeds and dangles refs

- **WHEN** `delete(ref="project/136", force=true)` is called in the same setup
- **THEN** the project is removed and the result lists `adr/7` in `dangling_referrers`
- **AND** the ADR's link to the project becomes a waiting reference

#### Scenario: Delete blocked by a body link

- **GIVEN** `project/2`'s body holds `See [[Alpha]]` and `Alpha` is `project/1`
- **WHEN** `delete(ref="project/1")` is called without `force`
- **THEN** the call fails `referenced_required` with `details.links == [{"ref": "project/2", "text": "Alpha"}]`

#### Scenario: Force delete reports the entities whose links it left

- **WHEN** `delete(ref="project/1", force=true)` is called in the same setup
- **THEN** the project is removed, `project/2`'s body reads `See Alpha`, no broken ref is left, and `dangling_referrers` lists `project/2`
