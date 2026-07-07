## ADDED Requirements

### Requirement: Committed writes stamp created and updated

The system SHALL stamp lifecycle timestamps on the write path, as ordinary frontmatter, authored only by the system (never required of a hand-authored create). On `entity.create` the system MUST set `updated` to the current time and set `created` to the incoming frontmatter's `created` when present (preserving migration-seeded provenance) or the current time otherwise. On `entity.update` the system MUST set `updated` to the current time and MUST NOT modify `created`. Timestamps use the ISO-8601 UTC form produced by the shared `now_iso()` helper.

#### Scenario: Create stamps both timestamps

- **WHEN** `entity.create(type="note", slug="a", frontmatter={"title": "A"})` is called
- **THEN** the written entity's frontmatter carries a `created` and an `updated` timestamp
- **AND** both are ISO-8601 UTC strings

#### Scenario: Create respects an incoming created (migration provenance)

- **WHEN** `entity.create(type="company", id="085", slug="fabrikam", frontmatter={"title": "Fabrikam", "created": "2026-04-23T00:00:00Z"})` is called
- **THEN** the written `created` is `2026-04-23T00:00:00Z`
- **AND** `updated` is the current time, not the incoming value

#### Scenario: Update bumps updated but preserves created

- **GIVEN** an entity created earlier with `created = 2026-04-23T00:00:00Z`
- **WHEN** `entity.update` changes its body
- **THEN** `created` is still `2026-04-23T00:00:00Z`
- **AND** `updated` is refreshed to the current time

#### Scenario: A no-op skip does not bump updated

- **GIVEN** the migration writer skips an entity whose `source_hash` is unchanged (no `entity.update` is called)
- **THEN** the entity's `updated` timestamp is unchanged
