## ADDED Requirements

### Requirement: One module owns every path the vault has

Resolving an entity's location, reading it, writing it, moving it, removing it, and
storing its attachments SHALL be the responsibility of a single entity store. No verb,
router, or wire model SHALL construct, join, or pattern-match a filesystem path for an
entity.

An entity SHALL be addressed above the store by `(type, id)` alone. `path` SHALL be a
value the store returns, never one a caller supplies. The identity a caller passes SHALL
be canonicalized once, on the way in, so a padded numeric id and its bare form name the
same entity everywhere.

The store SHALL be an interface with at least two adapters: one over the vault's
filesystem, and one holding entities in memory. A test SHALL be able to exercise the
entity verbs end to end against the in-memory adapter with no vault on disk.

#### Scenario: A verb writes without naming a location

- **GIVEN** a registered type whose `file_pattern` places entities in a folder
- **WHEN** `entity.create` is called for it
- **THEN** the verb passes the type, the identity and the content, and receives the resolved path back in the result

#### Scenario: A padded id and its bare form are one entity

- **GIVEN** an entity whose folder is `085` and whose frontmatter declares `id: 85`
- **WHEN** it is addressed as `085` and again as `85`
- **THEN** both resolve to the same entity, with the same uri

#### Scenario: The verbs run against no filesystem

- **GIVEN** the entity verbs wired to the in-memory adapter
- **WHEN** an entity is created, read back, updated and deleted
- **THEN** every verb answers as it does against a vault, and no file is written

### Requirement: A write names the keys it changes

A caller SHALL change an entity by naming the frontmatter keys to set, the keys to
remove, and optionally a new body. A caller SHALL NOT assemble a complete frontmatter
mapping in order to change one key.

The store SHALL merge key by key and SHALL preserve author comments and key order in the
parts of the document the write did not name.

#### Scenario: Setting one key preserves a comment on another

- **GIVEN** an entity whose frontmatter carries a `status` key with a `# set by hand` comment above it
- **WHEN** a write sets only `title`
- **THEN** the stored file still carries the comment, and `status` is unchanged

#### Scenario: Removing a key leaves the rest intact

- **GIVEN** an entity with keys `title`, `status` and `owner`
- **WHEN** a write unsets `owner`
- **THEN** `owner` is gone and `title` and `status` are unchanged

### Requirement: An unchanged write changes nothing and says so

A write whose merged content equals the entity's current content SHALL write no file,
refresh no derived index, and publish no change event. Every write result SHALL carry a
flag stating whether anything changed.

This exists because an agent re-sending content it already sent is ordinary, and today
it is indistinguishable from a real edit: it rewrites the file, re-indexes it, publishes
a `ChangeEvent`, and can re-fire a job trigger on its own unchanged output.

#### Scenario: Re-sending identical content is a no-op

- **GIVEN** an entity that was just written
- **WHEN** the identical frontmatter and body are written again
- **THEN** the result reports that nothing changed, the file's modification time is untouched, and no change event is published

#### Scenario: A real edit reports a change

- **GIVEN** the same entity
- **WHEN** one frontmatter value is written with a different value
- **THEN** the result reports that something changed, and a change event is published

### Requirement: `body` is a reserved frontmatter field name

An entity type SHALL NOT declare a frontmatter field named `body`. The body is the
entity's one unstructured-content field and is already a declared slot with its own
policy; a frontmatter field of the same name would give one entity two bodies.

#### Scenario: A type declaring a body field is refused

- **GIVEN** an ontology type definition declaring a field named `body`
- **WHEN** it is validated
- **THEN** it is refused, naming the reserved field

## MODIFIED Requirements

### Requirement: Committed entity writes publish a ChangeEvent

A committed entity write SHALL publish exactly one `ChangeEvent` to the in-process
change bus, **after** the write is durable (file written, graph re-indexed, search
updated) and **only** on success. A write that is rejected (validation failure,
precondition/version mismatch, or any raised error) SHALL publish nothing. A write that
changes nothing SHALL publish nothing either — an event states that an entity changed,
and an identical rewrite is not a change. The event SHALL carry the entity `type`, `id`,
resolved `uri`, the mutation `op` (`created` for create, `updated` for update, `deleted`
for delete, `moved` for move — with the pre-move `old_uri`), the `instance`, and a
timestamp. The write verbs' return contracts gain a flag stating whether the write
changed anything; they are otherwise unchanged.

#### Scenario: a successful create publishes a created event

- **WHEN** `create` writes a new entity through the validated path
- **THEN** a `ChangeEvent` with `op = "created"` and the new entity's `type`/`id`/`uri` is published after the write commits

#### Scenario: a successful delete publishes a deleted event

- **WHEN** `delete` removes an entity
- **THEN** a `ChangeEvent` with `op = "deleted"` and that entity's `uri` is published

#### Scenario: a move publishes a moved event with the old uri

- **WHEN** `move` relocates an entity
- **THEN** a `ChangeEvent` with `op = "moved"` carries both the current `uri` and the pre-move `old_uri`

#### Scenario: a rejected write publishes nothing

- **WHEN** a write is refused by validation or by a stale `if_version` precondition
- **THEN** no `ChangeEvent` is published

#### Scenario: an unchanged write publishes nothing

- **WHEN** an update writes content identical to what is stored
- **THEN** no `ChangeEvent` is published, and the result reports that nothing changed

#### Scenario: no subscriber is a no-op

- **WHEN** a write commits and no subscriber is attached to the bus (e.g. a one-shot CLI verb)
- **THEN** publishing the event does nothing and the write returns normally
