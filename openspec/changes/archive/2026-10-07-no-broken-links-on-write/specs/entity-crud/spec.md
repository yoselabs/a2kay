## MODIFIED Requirements

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `delete(ref, version?, force?)`, check whether the entity still contains
children — entities that link to it and whose kind is listed in its kind's `children:`. If any
do, the call fails `referenced_required`, `details.referrers` listing them as refs, unless the
caller passes `force=true`, which proceeds with deletion and surfaces all dangling references
as warnings on the next vault validation. A `[[…]]` link to the entity, in any other entity's
body or field, SHALL refuse the delete the same way, `details.links` listing each as `{ref, text}`,
since it would be a broken ref once the entity is gone; `force` proceeds. When `version` is
supplied it is enforced per the optimistic-concurrency capability before deletion. The result
SHALL be `{ref, dangling_referrers}`: the children and every entity whose link the forced delete
left, as refs.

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
- **THEN** the project is removed and `dangling_referrers` lists `project/2`

## REMOVED Requirements

### Requirement: A write reports unresolved body mentions

**Reason**: a mention that binds to nothing is a broken ref, and the vault holds zero.
**Migration**: such a write is refused by "A write may not add a broken body link"; create the
target first, link one that exists, or drop the brackets.

## ADDED Requirements

### Requirement: A write may not add a broken body link

create and update SHALL refuse a body that adds a `[[…]]` link (outside code spans, read as the
graph index reads it) binding to no entity or to several: `validation_failed`, one
`link_not_found` finding per link carrying `text` and `candidates` — the entities several answer
to, or the near names — as `{ref, title}`, never an entity the caller may not see. A link the
entity's stored body already holds is not checked again. A link naming the entity being written
(its title, an alias, its id or `type/id`) binds. Body mentions keep `[[…]]` as their syntax and
are stored as written.

#### Scenario: A mention of nothing is refused with near names

- **GIVEN** `project/1` is titled `Alpha`
- **WHEN** a project is created with body `See [[Alpa]]`
- **THEN** it fails `validation_failed` with a `link_not_found` finding, `text == "Alpa"`, candidates `project/1`, and nothing is created

#### Scenario: An ambiguous mention lists its candidates

- **GIVEN** a project and a decision both titled `Alpha`
- **WHEN** an entity is written with body `See [[Alpha]]`
- **THEN** it fails `validation_failed`, the finding listing both as candidates

#### Scenario: An old broken link does not block a write

- **GIVEN** an entity whose stored body holds `[[Alpha]]`, which names nothing
- **WHEN** it is updated with fields only, or with an edit elsewhere in the body
- **THEN** the update succeeds

#### Scenario: A link in code is not a link

- **WHEN** a body holds `` `[[Nothing]]` ``
- **THEN** the write succeeds

### Requirement: A rename keeps the old title a link names

An update that changes an entity's title SHALL add the old title to its `aliases` when a `[[…]]`
link naming the old title points at it, and SHALL NOT add one otherwise.

#### Scenario: A linked old title becomes an alias

- **GIVEN** `project/2`'s body holds `[[Alpha]]`, bound to `project/1` titled `Alpha`
- **WHEN** `project/1` is renamed `Gamma`
- **THEN** its `aliases` are `["Alpha"]` and the link still binds to it

#### Scenario: A rename nothing links to adds no alias

- **WHEN** an entity nothing links to is renamed
- **THEN** it has no `aliases`
