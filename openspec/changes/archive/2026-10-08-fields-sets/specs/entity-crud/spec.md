## MODIFIED Requirements

### Requirement: Update preserves untouched fields

The system SHALL, on `update(ref, version, title?, parent?, fields?, add?, remove?, body?, edits?,
force?, attach?)`, apply `fields` to the entity's existing fields (fields not named are
preserved), then `remove`, then `add`; replace the title only if `title` is supplied and the body
only if `body` or `edits` is supplied, place the entity under `parent` when it is supplied
("Reparenting is an update"), and emit an audit log entry. A server-owned key in `fields`, `add`
or `remove` SHALL fail `server_owned_key`. An entity whose stored document does not parse SHALL
fail the update with `entity_unreadable` and SHALL NOT be overwritten. Updates run through
validation and may produce warnings without blocking. `version` is required and enforced per the
optimistic-concurrency capability (a stale token fails `version_conflict` carrying the current
entity; `force` bypasses). The result SHALL be `{ref, version, changed, warnings, members?}` with
the new post-write version.

`fields` follows one rule at every depth. A value of `null` removes that key. An `object` field
(`extra` included, which a plain read leaves out) sent as a mapping SHALL be applied to the stored
mapping as a JSON merge patch (RFC 7396), in nested mappings too: a key with a value sets or
replaces that key, a key whose value is `null` is removed, and a key not sent is kept; a mapping
the merge leaves with no keys SHALL be removed. Every other value, a `list[...]` included, is
replaced whole. A non-null value for a `set[...]` field, at any depth, SHALL fail
`invalid_argument` (`details.argument == "fields"`, `details.field` naming it, as a dotted path
when nested) before any write, with a hint naming `add` and `remove`: a set is never replaced by
`fields`. `create` takes a set's members in `fields`.

#### Scenario: Partial frontmatter update preserves other keys

- **GIVEN** entity `project/136` has title "X" and fields `{status: "open", owner: "Robin Vale"}`
- **WHEN** `update(ref="project/136", version=…, fields={"status": "closed"})` is called
- **THEN** its title is still "X" and its fields become `{status: "closed", owner: "Robin Vale"}`

#### Scenario: unset removes a field

- **GIVEN** the same entity
- **WHEN** `update(ref="project/136", version=…, fields={"owner": null})` is called
- **THEN** `owner` is gone, the title and `status` are unchanged, and the result reports `changed=true`

#### Scenario: A field both set and unset is refused

- **GIVEN** a claim whose `evidence` (`set[link[signal]]`) holds `signal/1` and `signal/2`
- **WHEN** `update(ref=<the claim>, version=…, fields={"evidence": ["signal/3"]})` is called
- **THEN** it fails with `invalid_argument`, `details.field == "evidence"`, the hint names `add` and `remove`, and nothing is written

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

#### Scenario: A declared object merges the same way

- **GIVEN** a person with `relationship: {status: active, trust: high}`
- **WHEN** `update(fields={"relationship": {"trust": null, "status": "paused"}})` is called
- **THEN** `relationship` is `{status: paused}`

### Requirement: A write names the keys it changes

A caller SHALL change an entity by naming the fields to set or remove (`fields`, `null` removes),
the set members to add or remove (`add`, `remove`), and optionally a new body. A caller SHALL NOT
assemble a complete field mapping, or resend a whole set, in order to change one value.

The store SHALL merge field by field. The file storage SHALL apply the change to the document it
reads (read, patch, write), so author comments, key order and keys the entity model does not
carry survive in the parts of the stored document the write did not name.

#### Scenario: Setting one key preserves a comment on another

- **GIVEN** an entity whose stored `status` key carries a `# set by hand` comment above it
- **WHEN** `update` sets only the title
- **THEN** the stored file still carries the comment, and `status` is unchanged

#### Scenario: Removing a key leaves the rest intact

- **GIVEN** an entity with fields `stage`, `status` and `owner`
- **WHEN** `update` is called with `fields={"owner": null}`
- **THEN** `owner` is gone and `stage` and `status` are unchanged

#### Scenario: An unreadable timestamp survives a write

- **GIVEN** an entity whose stored `created` is `sometime in spring`, which is no timestamp
- **WHEN** `update` sets `status`
- **THEN** the entity's `meta` reports no `created`, and the stored document still carries `created: sometime in spring`

### Requirement: Update merges inline items by their key

`add` and `remove` SHALL change a `set[...]` field member by member, at any depth, in the same
nested shape as `fields` (`add={"relationship": {"influences": ["[[company/acme]]"]}}`). A link
member SHALL match a stored one when both name the same entity (a resolved ref, a name, or the
anchored form of either); a string member when equal; an inline item by its `id` when both have
one, else by the inline kind's key field. `add` SHALL append each member not already present and,
for an inline item that matches, replace the sent item fields and keep the rest; a member already
present is no change. `remove` SHALL drop each matching member; one that matches nothing is no
change, so a retried remove is not an error. A set left with no members SHALL be removed. `remove`
applies before `add`, so a caller replacing a set removes its members and adds the new ones in one
write. `add` or `remove` naming a field that is not a `set[...]` SHALL fail `invalid_argument`
(`details.argument` naming the parameter, `details.field` the field) before any write. `add`
members are resolved and checked like `fields` values: a link that names nothing is refused or
waits exactly as it would in `fields`. `remove` members are never resolved, so a link to an entity
that no longer exists can be removed. The result's `members` SHALL map each set the call's `add`
or `remove` named (a dotted path when nested) to its members after the write: a link as its ref
(its text while unbound), a string as itself, an inline item as its key value.

#### Scenario: One statement changes, its siblings stay

- **GIVEN** a person with three `employment` items (`set[employment]`, key `company`)
- **WHEN** `update` sends `add={"employment": [{company: "[[company/acme]]", until: "2026-09"}]}`
- **THEN** the Acme item gains `until` and keeps its `role`
- **AND** the other two items are unchanged

#### Scenario: An item is removed by key

- **WHEN** `update` sends `remove={"employment": [{company: "[[company/acme]]"}]}`
- **THEN** the Acme item is gone and the others remain

#### Scenario: Adding one link keeps the others

- **GIVEN** a claim whose `evidence` holds `signal/1` and `signal/2`
- **WHEN** `update(add={"evidence": ["signal/3"]})` is called
- **THEN** `evidence` holds `signal/1`, `signal/2` and `signal/3`, and `members` is `{"evidence": ["signal/1", "signal/2", "signal/3"]}`

#### Scenario: Adding a link already there changes nothing

- **WHEN** `update(add={"evidence": ["signal/1"]})` is called on the same claim
- **THEN** the result reports `changed=false`

#### Scenario: Removing one link keeps the others

- **WHEN** `update(remove={"evidence": ["[[signal/2]]"]})` is called
- **THEN** `evidence` holds `signal/1` only

#### Scenario: A set inside an object changes by add

- **GIVEN** a person with `relationship: {trust: high, influences: ["[[company/1]]"]}`
- **WHEN** `update(add={"relationship": {"influences": ["company/2"]}})` is called
- **THEN** `influences` holds both companies, `trust` is unchanged, and `members` has key `relationship.influences`

#### Scenario: add on a field that is not a set is refused

- **WHEN** `update(add={"status": ["open"]})` is called on a claim
- **THEN** it fails `invalid_argument` with `details.argument == "add"` and `details.field == "status"`, and nothing is written

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `delete(ref, version?, force?)`, refuse while the entity contains children
(entities whose parent it is): the call fails `referenced_required` with `details.reason`
`has_children` and `details.children` listing them as refs, **with or without `force`** — children
are moved or deleted first, never orphaned. A link to the entity, in any other entity's body (`[[…]]`)
or link field, SHALL refuse the delete the same way, `details.links` listing each as `{ref, text, via}` — `via` is `body` for a `[[link]]` in the body, `field:<name>` for a link field — and the hint saying how to remove each kind (`edits` for a body, `remove` for a set field, `fields` with `null` for another field),
since it would be a broken ref once the entity is gone. `force` proceeds over links, and in the same
delete turns each body link into its display text (`[[Alpha]]` → `Alpha`, `[[project/1|the first]]`
→ `the first`; a link in a code span is not a link and is left) and removes each field link (a list
keeps its other values; a field left empty is unset), so no broken ref is left and no name is left in
a link field to bind to a later entity of the same name. A forced delete that would leave a required
field of a referrer empty SHALL be refused `referenced_required` with `details.reason`
`required_link` and `details.emptied` listing `{ref, field}`, before anything is written. When
`version` is supplied it is enforced per the optimistic-concurrency capability before deletion. The
result SHALL be `{ref, dangling_referrers}`: every entity whose links the forced delete changed, as refs.

#### Scenario: Delete blocked by required relation

- **GIVEN** a project `136` with a decision `decision/1` under it
- **WHEN** `delete(ref="project/136")` is called without `force`
- **THEN** the call fails `referenced_required`, `details.children` listing `decision/1`

#### Scenario: Force delete proceeds and dangles refs

- **WHEN** `delete(ref="project/136", force=true)` is called in the same setup
- **THEN** the call fails the same way: `force` never orphans children
- **AND** after `decision/1` is moved elsewhere, the forced delete proceeds over any remaining links

#### Scenario: Delete blocked by a body link

- **GIVEN** `project/2`'s body holds `See [[Alpha]]` and `Alpha` is `project/1`
- **WHEN** `delete(ref="project/1")` is called without `force`
- **THEN** the call fails `referenced_required` with `details.links == [{"ref": "project/2", "text": "Alpha", "via": "body"}]`

#### Scenario: Force delete reports the entities whose links it left

- **WHEN** `delete(ref="project/1", force=true)` is called in the same setup
- **THEN** the project is removed, `project/2`'s body reads `See Alpha`, no broken ref is left, and `dangling_referrers` lists `project/2`

#### Scenario: A forced delete leaves no name to bind to a namesake

- **GIVEN** a claim whose `evidence` links a signal titled "Vendor blog post"
- **WHEN** the signal is deleted with `force`, then a new signal with the same title is created
- **THEN** the claim's `evidence` no longer holds the link, and the new signal has no backlink from the claim

### Requirement: A body write needs a read of the whole body

A read that returns less than the whole body — a plain read cut to its lead and outline, or any
`section=<id>` read — SHALL return its version with the suffix `~part`; a read that returns the
whole body (it fits, or `section="*"`) SHALL return the bare version. `update` with `body` and a
`~part` version SHALL fail `invalid_argument` (`details.argument == "body"`, `details.reason ==
"partial_read"`), `force` included, and write nothing. Every other write
(`fields`, `add`, `remove`, `title`, `parent`, `edits`, `delete`) SHALL accept a `~part` version as the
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
