## MODIFIED Requirements

### Requirement: Update preserves untouched fields

The system SHALL, on `update(ref, version, title?, parent?, fields?, unset?, body?, force?,
attach?)`, merge the supplied `fields` into the entity's existing fields (fields not named are
preserved; inline-item lists merge by key; `extra` merges by key), remove every field named in
`unset`, replace the title only if `title` is supplied and the body only if `body` is supplied,
place the entity under `parent` when it is supplied ("Reparenting is an update"), and emit an
audit log entry. A field named in both `fields` and `unset` SHALL fail `invalid_argument`
(`details.argument == "unset"`) before any write. A server-owned key in `fields` or `unset`
SHALL fail `server_owned_key`. An entity whose stored document does not parse SHALL fail the
update with `entity_unreadable` and SHALL NOT be overwritten. Updates run through validation and
may produce warnings without blocking. `version` is required and enforced per the
optimistic-concurrency capability (a stale token fails `version_conflict` carrying the current
entity; `force` bypasses). The result SHALL be `{ref, version, changed, warnings}` with the new
post-write version.

A plain read leaves `extra` out, so an `extra` sent as a mapping SHALL be applied to the stored
`extra` as a JSON merge patch (RFC 7396), in nested mappings too: a key with a value sets or
replaces that key, a key whose value is `null` is removed, and a key not sent is kept. An `extra`
the merge leaves with no keys SHALL be removed. Every other field, and an `extra` sent as
anything but a mapping, is replaced whole; lists are never merged this way.

#### Scenario: Partial frontmatter update preserves other keys

- **GIVEN** entity `project/136` has title "X" and fields `{status: "open", owner: "Robin Vale"}`
- **WHEN** `update(ref="project/136", version=…, fields={"status": "closed"})` is called
- **THEN** its title is still "X" and its fields become `{status: "closed", owner: "Robin Vale"}`

#### Scenario: unset removes a field

- **GIVEN** the same entity
- **WHEN** `update(ref="project/136", version=…, unset=["owner"])` is called
- **THEN** `owner` is gone, the title and `status` are unchanged, and the result reports `changed=true`

#### Scenario: A field both set and unset is refused

- **WHEN** `update(ref="project/136", version=…, fields={"owner": "Sam Okoro"}, unset=["owner"])` is called
- **THEN** it fails with `invalid_argument` and nothing is written

#### Scenario: Update of an unparseable entity leaves the file alone

- **GIVEN** the stored document of `project/136` holds frontmatter that is not a mapping
- **WHEN** `update(ref="project/136", version=…, fields={"status": "closed"})` is called
- **THEN** the call fails with code `entity_unreadable`
- **AND** the stored bytes are unchanged

#### Scenario: Adding a key to extra keeps the others

- **GIVEN** project `1` with `extra: {source: "Acme wiki", rows: {a: 1, b: 2}}`
- **WHEN** a plain read is taken and `update(ref="project/1", version=…, fields={"extra": {"reviewed": true, "rows": {"c": 3}}})` is called
- **THEN** `extra` is `{source: "Acme wiki", rows: {a: 1, b: 2, c: 3}, reviewed: true}`

#### Scenario: A null in extra removes that key

- **GIVEN** the same project
- **WHEN** `update(ref="project/1", version=…, fields={"extra": {"source": null, "rows": {"a": null}}})` is called
- **THEN** `extra` is `{rows: {b: 2}}`

#### Scenario: An update without extra leaves it untouched

- **GIVEN** the same project
- **WHEN** `update(ref="project/1", version=…, fields={"status": "closed"})` is called
- **THEN** `extra` is unchanged

#### Scenario: Removing the last key removes extra

- **GIVEN** project `1` with `extra: {source: "Acme wiki"}`
- **WHEN** `update(ref="project/1", version=…, fields={"extra": {"source": null}})` is called
- **THEN** the entity has no `extra` field

#### Scenario: A list inside extra is replaced, not merged

- **GIVEN** project `1` with `extra: {tags: ["a", "b"]}`
- **WHEN** `update(ref="project/1", version=…, fields={"extra": {"tags": ["c"]}})` is called
- **THEN** `extra.tags` is `["c"]`
