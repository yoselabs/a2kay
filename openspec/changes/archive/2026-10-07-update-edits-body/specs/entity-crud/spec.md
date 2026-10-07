## ADDED Requirements

### Requirement: Update edits the body by exact text

`update` SHALL accept `edits`, a non-empty list of `{old_string, new_string, replace_all}`
(`replace_all` defaults to false), and apply them in order to the entity's current body after
the version check. Each `old_string` SHALL be non-empty and SHALL occur in the body as the
preceding edits left it exactly once, or at least once when `replace_all` is true, in which case
every occurrence is replaced. An edit that matches nothing, or more than once without
`replace_all`, SHALL fail `invalid_argument` with `details.argument == "edits"`, `details.index` and
`details.found`, and nothing written; the edits SHALL apply all or none. `edits` together with `body` SHALL fail
`invalid_argument`. The result of the edits is written as `body` would be, with the same
validation, events and result.

#### Scenario: One edit changes one passage

- **GIVEN** `note/1` whose body is "Alpha.\n\nBeta.\n"
- **WHEN** `update(ref="note/1", version=…, edits=[{old_string: "Beta.", new_string: "Gamma."}])` is called
- **THEN** the body is "Alpha.\n\nGamma.\n" and the result reports `changed=true`

#### Scenario: An ambiguous edit is refused

- **GIVEN** a body containing "TODO" twice
- **WHEN** an edit with `old_string: "TODO"` and no `replace_all` is sent
- **THEN** it fails `invalid_argument` with `details.found == 2` and the body is unchanged

#### Scenario: A failed later edit writes nothing

- **WHEN** `edits` holds a matching first edit and a second edit that matches nothing
- **THEN** it fails `invalid_argument` with `details.index == 1` and the body is unchanged

#### Scenario: A stale version is a conflict before any edit

- **WHEN** `edits` are sent with a version the entity has moved past
- **THEN** it fails `version_conflict`, whatever the edits would have matched

### Requirement: A body write needs a read of the whole body

A read that returns less than the whole body — a plain read cut to its lead and outline, or any
`section=<id>` read — SHALL return its version with the suffix `~part`; a read that returns the
whole body (it fits, or `section="*"`) SHALL return the bare version. `update` with `body` and a
`~part` version SHALL fail `invalid_argument` (`details.argument == "body"`, `details.reason ==
"partial_read"`), `force` included, and write nothing. Every other write
(`fields`, `unset`, `title`, `parent`, `edits`, `delete`) SHALL accept a `~part` version as the
bare one. A write that took a `~part` version and did not send `body` SHALL return its new
version with `~part`.

#### Scenario: A body sent back after a cut read is refused

- **GIVEN** an entity whose body is over the read budget
- **WHEN** a plain read is taken and `update(body=<the read's body>, version=<its version>)` is called
- **THEN** it fails `invalid_argument` with `details.reason == "partial_read"`, naming `section='*'` and `edits`, and the body is unchanged

#### Scenario: Edits after a cut read succeed

- **GIVEN** the same entity and the `~part` version of its plain read
- **WHEN** `update(edits=[…])` is called with that version
- **THEN** the edit applies and the result's version ends in `~part`

#### Scenario: A whole read allows a body write

- **WHEN** `read(section="*")` is taken and its version is sent with `body`
- **THEN** the body is replaced
