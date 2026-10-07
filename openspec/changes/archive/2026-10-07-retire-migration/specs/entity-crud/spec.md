## ADDED Requirements

### Requirement: Only the store stamps created and updated

The system SHALL stamp an entity's lifecycle timestamps `created` and `updated`. They are part of the entity's meta, never its fields, and SHALL be set only by the entity store — never required of, and never taken from, an ordinary field write. Timestamps use the ISO-8601 UTC form produced by the shared `now_iso()` helper.

On create the store MUST set `updated` to the current time and set `created` to the current time; no verb takes a `created` value. On a write that changes the entity the store MUST set `updated` to the current time and MUST NOT modify `created`. A write that changes nothing MUST NOT move `updated`.

When the entity's file is changed outside a2kay (an editor, a `git pull`) and the change is observed by the vault watcher, the store MUST set `updated` to the time of the observed change, and MUST set `created` to that time when the file carries none. This stamp SHALL itself be a write that refreshes the derived indexes, so the watcher's observation of the stamp finds no further change and does not stamp again.

#### Scenario: Create stamps both timestamps

- **WHEN** `entity.create(type="note", slug="a", frontmatter={"title": "A"})` is called
- **THEN** the created entity's meta carries a `created` and an `updated` timestamp
- **AND** the written file carries both, as ISO-8601 UTC strings

#### Scenario: Update bumps updated but preserves created

- **GIVEN** an entity created earlier with `created = 2026-04-23T00:00:00Z`
- **WHEN** `entity.update` changes its body
- **THEN** `created` is still `2026-04-23T00:00:00Z`
- **AND** `updated` is refreshed to the current time

#### Scenario: A no-op skip does not bump updated

- **GIVEN** an entity
- **WHEN** `entity.update` writes values equal to the stored ones
- **THEN** the entity's `updated` timestamp is unchanged

#### Scenario: A hand edit moves updated

- **GIVEN** a running server and an entity whose `updated` is `2026-09-01T00:00:00Z`
- **WHEN** its file's body is edited in an editor and the watcher observes the change
- **THEN** the entity's `updated` is the time of the observed change
- **AND** `created` is unchanged

#### Scenario: The stamp does not re-trigger itself

- **GIVEN** the watcher has just stamped `updated` on a hand-edited entity
- **WHEN** the watcher observes the stamp's own write
- **THEN** it finds no divergence, stamps nothing, and publishes no further change event

## REMOVED Requirements

### Requirement: Committed writes stamp created and updated

**Reason**: a caller could seed `created` for the K migration; with the migration gone, no caller may.
**Migration**: replaced by "Only the store stamps created and updated".

### Requirement: A migration can restore an entity's stamps

**Reason**: the K migration is complete; `restamp` had no caller but the migration tooling.
**Migration**: none. `created` and `updated` are set only by the store.
