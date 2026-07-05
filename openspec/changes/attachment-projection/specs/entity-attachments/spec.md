## ADDED Requirements

### Requirement: Storing a source attachment on a projecting kind marks the entity pending

The system SHALL, when `entity.create` or `entity.update` stores a new source attachment on an entity whose kind declares `projection` (ontology-engine), set `projection_status: pending` on that entity within the same write. This is the ingest replacement for the removed `upload` verb: a raw attachment goes in, and projection (attachment-projection) fills the body asynchronously. A kind that does not declare `projection` is unaffected — its attachments are plain sidecars with no status.

#### Scenario: create with a source attachment on a projecting kind marks pending

- **WHEN** `entity.create(type="artifact", file=<bytes>, attachment_name="deck.html")` is called and `artifact` declares projection
- **THEN** the created entity has `projection_status: pending`

#### Scenario: attachment on a non-projecting kind does not add status

- **WHEN** a source attachment is stored on an entity whose kind does not declare projection
- **THEN** the entity has no `projection_status`
