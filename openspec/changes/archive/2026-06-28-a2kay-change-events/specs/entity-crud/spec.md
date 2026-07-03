## ADDED Requirements

### Requirement: Committed entity writes publish a ChangeEvent

A committed entity write SHALL publish exactly one `ChangeEvent` to the in-process
change bus, **after** the write is durable (file written, graph re-indexed, search
updated) and **only** on success. A write that is rejected (validation failure,
precondition/version mismatch, or any raised error) SHALL publish nothing. The
event SHALL carry the entity `kind`, `id`, resolved `uri`, the mutation `op`
(`created` for create, `updated` for update, `deleted` for delete, `moved` for
move — with the pre-move `old_uri`), the `instance`, and a timestamp. The write
verbs' return contracts are unchanged. (v0.1 emits from create / update / delete /
move; `convert` / `upload` emission is deferred and additive.)

#### Scenario: a successful create publishes a created event

- **WHEN** `create` writes a new entity through the validated path
- **THEN** a `ChangeEvent` with `op = "created"` and the new entity's `kind`/`id`/`uri` is published after the write commits

#### Scenario: a successful delete publishes a deleted event

- **WHEN** `delete` removes an entity
- **THEN** a `ChangeEvent` with `op = "deleted"` and that entity's `uri` is published

#### Scenario: a move publishes a moved event with the old uri

- **WHEN** `move` relocates an entity to a new id/parent
- **THEN** a `ChangeEvent` with `op = "moved"`, the new `uri`, and `old_uri` set to the pre-move uri is published

#### Scenario: a rejected write publishes nothing

- **WHEN** a write is refused before it commits (validation error or version mismatch)
- **THEN** no `ChangeEvent` is published

#### Scenario: no subscriber is a no-op

- **WHEN** a write commits and no subscriber is attached to the bus (e.g. a one-shot CLI verb)
- **THEN** publishing the event does nothing and the write returns normally
