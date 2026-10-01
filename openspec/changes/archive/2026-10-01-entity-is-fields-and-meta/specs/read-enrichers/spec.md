## MODIFIED Requirements

### Requirement: read responses carry a stable meta envelope

The system SHALL include a `meta` envelope (an object) on the `entity.read` response. The envelope SHALL be additive and stable: absent contributions leave it empty (`{}`), and a client that ignores it is unaffected. The envelope SHALL be built from the entity's typed meta, which the entity store produces when it reads the entity; there SHALL be one producer of these facts, and the read verb SHALL only map the typed meta onto the envelope. It SHALL NOT re-read the entity or derive them a second time.

Until the wire changes, the envelope SHALL carry exactly the keys it carried before: `attachments` (`{count, has_raw, names}`) when the entity has at least one attachment, and `projection` (`{status, engine?, fidelity?}`) when the entity has projection state.

#### Scenario: read includes an (possibly empty) meta envelope

- **WHEN** `entity.read(type, id)` returns
- **THEN** the response has a `meta` object field
- **AND** an entity with no attachments and no projection state yields `meta == {}`

#### Scenario: reading an entity with attachments reports them in meta

- **GIVEN** entity `(type="call", id="c1")` with two attachments
- **WHEN** `entity.read(type="call", id="c1")` is called
- **THEN** `meta["attachments"]` reports a count of 2, that raw attachments are present, and both names

#### Scenario: the store and the envelope agree

- **GIVEN** an entity the store reads with two attachments and projection status `done`
- **WHEN** `entity.read` is called for it
- **THEN** `meta["attachments"]["names"]` equals the names in the entity's typed meta, and `meta["projection"]["status"]` is `done`

## REMOVED Requirements

### Requirement: enrichers are first-party, read-only, and field-keyed

**Reason**: The enricher pipeline was a second producer for facts the store had already parsed (it re-read `attachments` and `projection_status` out of the frontmatter). The entity's typed meta is now built once, by the store's parse, so there is nothing left for a pipeline to run and no plug-in point to guard.

**Migration**: `meta.attachments` and `meta.projection` come from the entity store's read (see "read responses carry a stable meta envelope"). No vault-supplied code was ever loaded, so none is affected.

### Requirement: the attachments enricher surfaces attachment presence on read

**Reason**: Folded into the typed meta. Attachment presence is reported by the meta envelope, built from the entity's `meta.attachments`.

**Migration**: Covered by the scenario "reading an entity with attachments reports them in meta" under "read responses carry a stable meta envelope". The wire shape `{count, has_raw, names}` is unchanged.

### Requirement: the projection-status enricher surfaces projection state on read

**Reason**: Folded into the typed meta. Projection state is part of the entity's meta (attachment-projection, "Projection state is part of the entity's meta").

**Migration**: `meta["projection"]` on read is unchanged in shape; it is mapped from `meta.projection`.
