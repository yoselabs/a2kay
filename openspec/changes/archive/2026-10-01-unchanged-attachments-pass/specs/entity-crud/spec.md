## MODIFIED Requirements

### Requirement: Server-owned values are not fields

`type`, `id`, `parent`, `created`, `updated`, `attachments`, `projection_status` and
`projection` SHALL be owned by the system. The store SHALL NOT expose them among an entity's fields,
and SHALL refuse a write that names any of them as a field to set or unset, with reason
`server_owned_key`.

While the wire carries a frontmatter mapping, the entity verbs SHALL map it: on create a
`created` key seeds the creation time; `projection_status` and `projection` keys become a
projection-state write; `type`, `id` and `updated` keys are dropped, since the verb's own
arguments and the store's stamp already decide them; on update a `created` key is
dropped, since an update never changes `created`; an `attachments` key equal to the
entity's stored attachments is dropped, since a read-edit-send-back carries it unchanged,
and any other `attachments` value is refused with reason `server_owned_key`, since
attachments are written by attaching. A `parent` key is
the verb's `parent` argument on create, and is refused on update with reason
`server_owned_key`, since an entity changes parent by `entity.move`.

A `parent:` key already in a file is a copy of what the placement says. The store SHALL
NOT read it as the entity's parent or expose it as a field, and SHALL remove it from the
file on the entity's next write.

#### Scenario: A stale `parent:` key leaves the file on the next write

- **GIVEN** a decision file under project `85` whose frontmatter still says `parent: project/85`
- **WHEN** its `status` is updated
- **THEN** the file no longer has a `parent:` key, and the entity's parent is still `kay://entity/project/85`

#### Scenario: A read never lists a server-owned value as a field

- **GIVEN** an entity file whose frontmatter has `type`, `created`, `updated`, `attachments` and `title`
- **WHEN** the store reads it
- **THEN** its fields contain `title` and none of the others

#### Scenario: A store write naming a server-owned key is refused

- **WHEN** a store write sets the field `updated`
- **THEN** it fails with reason `server_owned_key` and nothing is written

#### Scenario: Attachments cannot be written as frontmatter

- **GIVEN** project `85` has one attachment, `deck.pdf`
- **WHEN** `entity.update(type="project", id="85", frontmatter={"attachments": []})` is called
- **THEN** the call fails with reason `server_owned_key` and the entity's attachments are unchanged

#### Scenario: Unchanged attachments sent back are ignored

- **GIVEN** project `85` has one attachment and an agent read it
- **WHEN** the agent sends the read's whole `frontmatter` back with only `status` changed
- **THEN** the update succeeds, `status` changes, and the attachments are unchanged

#### Scenario: Sending back exactly what was read changes nothing

- **GIVEN** an agent read project `85`, attachments included
- **WHEN** it sends the read's `frontmatter` back unchanged
- **THEN** the result says `changed: false` and no change event is published
